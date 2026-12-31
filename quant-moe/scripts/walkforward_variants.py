#!/usr/bin/env python3
"""Walk-forward backtest of HMM variants across expanding-window folds.

Usage:
  .venv/bin/python scripts/walkforward_variants.py [--n-splits 4] [--dry-run]
  .venv/bin/python scripts/walkforward_variants.py --mode rolling --n-splits 4 --train-len 500

Expanding-window (anchored) splits from data.walk_forward_splits: each fold
trains on all history before the test block and tests on the next block.
With the default settings the last fold reproduces the original 80/20 split,
so its weights can be reused from data/cache (fit by cache_hmm_fits.py).

Per fold x variant x overlay, metrics mirror scripts/run_hmm_variants.py:
train/test Sharpe, test cumulative return, test MDD (trough method), turnover,
at COSTS_BPS. A stitched out-of-sample equity curve (concatenating each
fold's disjoint test-window portfolio returns) is summarized separately.

Results (run-tagged, e.g. tag = wf_expanding_n8 or wf_rolling_n4_tl500):
  {tag}_perfold.csv   per fold x signal x overlay, incl. MDD window dates
  {tag}_summary.csv   per signal x overlay, incl. stitched-OOS MDD window
  {tag}_stitched_oos_returns.csv  concatenated out-of-sample return series
"""
import argparse
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backtest import data, metrics, overlays  # noqa: E402
from backtest.strategies import hmm_filter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache"
RESULTS = ROOT / "results"
COSTS_BPS = 5.0
REBALANCE_DAYS = 21
BUY_FREQ = 0.50  # matches cache_hmm_fits.py default and cached diag files

# tag -> (hyst_days, max_trail_ret); hyst_days=1 disables hysteresis,
# max_trail_ret=None disables the parabola guard.
VARIANTS = {
    "base": (1, None),
    "hyst5": (5, None),
    "parab3": (1, 3.0),
    "both": (5, 3.0),
}

# Cache file suffixes as written by cache_hmm_fits.py: base was cached with
# no --tag (empty suffix); variants used f"_{tag}".
CACHE_SUFFIX = {"base": "", "hyst5": "_hyst5", "parab3": "_parab3", "both": "_both"}
OVERLAYS = ("raw", "thin_uni5")


def mdd_window(r: pd.Series):
    """(peak, trough, depth, peak_to_trough_td, recovery|None) via cum-peak."""
    cum = (1.0 + r).cumprod()
    dd = cum / cum.cummax() - 1.0
    trough = dd.idxmin()
    prior_peak = cum.loc[:trough].idxmax()
    depth = float(dd.min())
    duration = int(r.index.get_loc(trough) - r.index.get_loc(prior_peak))
    reached = cum.loc[trough:] >= cum.loc[prior_peak]
    recovery = reached.idxmax() if bool(reached.any()) else None
    return prior_peak, trough, depth, duration, recovery


def cached_weights(tag, train_dates, hyst_days, max_trail_ret):
    """Load cached weights iff they were fit on exactly this train window
    with the same variant parameters. Returns DataFrame or None."""
    suffix = CACHE_SUFFIX[tag]
    wp = CACHE / f"hmm_weights{suffix}.parquet"
    dp = CACHE / f"hmm_diag{suffix}.json"
    if not wp.exists() or not dp.exists():
        return None
    diag = json.load(open(dp))
    if (str(train_dates[-1]) != diag.get("train_end")
            or diag.get("buy_freq") != BUY_FREQ
            or diag.get("hyst_days", 1) != hyst_days
            or diag.get("max_trail_ret") != max_trail_ret):
        return None
    return pd.read_parquet(wp)


def evaluate_fold(w, close_full, returns, train_dates, test_dates):
    """Metrics for one fold's weights over both segments, per overlay."""
    tr_set, te_set = set(train_dates), set(test_dates)
    rows, stitched = [], {}
    for ov_name, ww in [("raw", w),
                        ("thin_uni5", overlays.thin_universe_exposure(w, 5))]:
        ww_tr = ww[ww.index.isin(tr_set)]
        ww_te = ww[ww.index.isin(te_set)]
        m_tr = metrics.evaluate(ww_tr, returns[returns.index.isin(tr_set)], COSTS_BPS)
        m_te = metrics.evaluate(ww_te, returns[returns.index.isin(te_set)], COSTS_BPS)
        pr = metrics.portfolio_returns(ww_te, returns[returns.index.isin(te_set)])
        pk, tr_, mdd, dur, _ = mdd_window(pr)
        rows.append({"overlay": ov_name,
                     "train_sharpe": m_tr["sharpe"], "test_sharpe": m_te["sharpe"],
                     "test_cum": m_te["cum_return"], "test_mdd": mdd,
                     "mdd_peak": str(pk.date()), "mdd_trough": str(tr_.date()),
                     "mdd_peak_to_trough_d": dur,
                     "turnover": m_te["turnover"]})
        stitched[ov_name] = pr
    return rows, stitched


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-splits", type=int, default=4)
    ap.add_argument("--min-train", type=int, default=250)
    ap.add_argument("--mode", choices=("expanding", "rolling"), default="expanding",
                    help="expanding: train on all history; rolling: fixed train_len")
    ap.add_argument("--train-len", type=int, default=500,
                    help="fixed train window in trading days (rolling mode only)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the split plan and cache-reuse plan, fit nothing")
    args = ap.parse_args()
    print("cmd:", " ".join(sys.argv), flush=True)

    close_full = data.load_close_panel()
    tickers = sorted(close_full.columns)
    ohlc = data.load_ohlc_panels(tickers)
    returns = data.to_returns(close_full.reindex(columns=tickers))
    dates = close_full.index
    if args.mode == "rolling":
        splits = data.rolling_walk_forward_splits(dates, n_splits=args.n_splits,
                                                  train_len=args.train_len)
    else:
        splits = data.walk_forward_splits(dates, n_splits=args.n_splits,
                                          min_train=args.min_train)
    tag = f"wf_{args.mode}_n{args.n_splits}"
    if args.mode == "rolling":
        tag += f"_tl{args.train_len}"

    print(f"universe={len(tickers)} dates={len(dates)} "
          f"folds={len(splits)} costs_bps={COSTS_BPS}", flush=True)
    for k, (tr, te) in enumerate(splits, 1):
        print(f"  fold {k}: train {tr[0].date()}..{tr[-1].date()} ({len(tr)}d)  "
              f"test {te[0].date()}..{te[-1].date()} ({len(te)}d)", flush=True)

    if args.dry_run:
        for k, (tr, te) in enumerate(splits, 1):
            reuse = []
            for sig, (hyst, cap) in VARIANTS.items():
                src = "cache" if cached_weights(sig, tr, hyst, cap) is not None else "fit"
                reuse.append(f"{sig}:{src}")
            print(f"  fold {k} plan: {', '.join(reuse)}", flush=True)
        return 0

    RESULTS.mkdir(exist_ok=True)
    rows, stitched_all = [], {}
    for k, (tr, te) in enumerate(splits, 1):
        tr_set, te_set = set(tr), set(te)
        for sig, (hyst, cap) in VARIANTS.items():
            w = cached_weights(sig, tr, hyst, cap)
            src = "cache"
            if w is None:
                print(f"fold {k} {sig}: fitting ({len(tickers)} tickers)...", flush=True)
                w, _ = hmm_filter.build_weights(
                    ohlc, tickers, tr, rebalance_days=REBALANCE_DAYS,
                    buy_freq_thresh=BUY_FREQ, hyst_days=hyst, max_trail_ret=cap)
                src = "fit"
            else:
                print(f"fold {k} {sig}: reusing cache", flush=True)
            fold_rows, stitched = evaluate_fold(w, close_full, returns, tr, te)
            for r in fold_rows:
                r.update({"fold": k, "signal": sig, "source": src,
                          "train_start": str(tr[0].date()), "train_end": str(tr[-1].date()),
                          "test_start": str(te[0].date()), "test_end": str(te[-1].date())})
                rows.append(r)
            for ov_name, pr in stitched.items():
                stitched_all.setdefault((sig, ov_name), []).append(pr)
            del w

    per_fold = pd.DataFrame(rows)
    per_fold.to_csv(RESULTS / f"{tag}_perfold.csv", index=False)

    # Summary per signal x overlay: fold dispersion + stitched OOS curve.
    summary = []
    stitched_frame = {}
    for (sig, ov_name), parts in stitched_all.items():
        stitched_r = pd.concat(parts).sort_index()
        stitched_frame[f"{sig}|{ov_name}"] = stitched_r
        pk, tr_, sdepth, sdur, rec = mdd_window(stitched_r)
        sub = per_fold[(per_fold["signal"] == sig) & (per_fold["overlay"] == ov_name)]
        summary.append({
            "signal": sig, "overlay": ov_name,
            "test_sharpe_mean": sub["test_sharpe"].mean(),
            "test_sharpe_std": sub["test_sharpe"].std(),
            "frac_folds_positive": (sub["test_sharpe"] > 0).mean(),
            "test_cum_mean": sub["test_cum"].mean(),
            "stitched_cum": metrics.cumulative_return(stitched_r),
            "stitched_sharpe": metrics.sharpe(stitched_r),
            "stitched_mdd": sdepth,
            "stitched_mdd_peak": str(pk.date()), "stitched_mdd_trough": str(tr_.date()),
            "stitched_mdd_days": sdur,
            "stitched_mdd_recovered": str(rec.date()) if rec is not None else "no",
            "n_test_days": len(stitched_r),
        })
    pd.DataFrame(stitched_frame).to_csv(RESULTS / f"{tag}_stitched_oos_returns.csv")
    summary_df = pd.DataFrame(summary).sort_values(
        ["signal", "overlay"]).reset_index(drop=True)
    summary_df.to_csv(RESULTS / f"{tag}_summary.csv", index=False)

    print("\n=== per fold ===")
    print(per_fold.to_string(index=False))
    print("\n=== summary (stitched OOS = concatenated fold test windows) ===")
    print(summary_df.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    print("\n=== stitched OOS MDD windows ===")
    print(summary_df[["signal", "overlay", "stitched_mdd", "stitched_mdd_peak",
                      "stitched_mdd_trough", "stitched_mdd_days",
                      "stitched_mdd_recovered"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
