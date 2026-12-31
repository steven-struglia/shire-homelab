#!/usr/bin/env python3
"""Sweep rebalance_days for the HMM regime-filter variants.

Uses hmm_filter.fit_decision_bundle / build_weights_from_bundle (the refactor)
so the per-ticker GMMHMM fits happen ONCE per (fold, hysteresis) and weights are
rebuilt cheaply at each cadence. rebalance_days is NOT part of the decision
bundle, so this sweep is immune to the weights-cache keying (which omits it) --
the earlier cache-reuse bug cannot corrupt these results.

Usage:
  .venv/bin/python scripts/sweep_rebalance.py [--mode expanding|rolling]
      [--n-splits 4] [--train-len 500] [--cadences 5,10,21,42,63] [--dry-run]

Cross-check: the cadence=21 column should reproduce wf_expanding_n4 (same fit,
same seed, same params), which validates both the refactor and this script.

Results (run-tagged, tag = sweep_rebal_{mode}_n{n}[_tl{L}]):
  {tag}_perfold.csv    fold x signal x cadence x overlay
  {tag}_summary.csv    signal x cadence x overlay (fold dispersion + stitched OOS)
  {tag}_stitched_oos_returns.csv
"""
import argparse
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from backtest import data, metrics, overlays  # noqa: E402
from backtest.strategies import hmm_filter  # noqa: E402

RESULTS = ROOT / "results"
COSTS_BPS = 5.0
BUY_FREQ = 0.50  # matches cache_hmm_fits.py default and cached diag files

# signal -> (hyst_days, max_trail_ret); hyst=1 disables hysteresis,
# max_trail_ret=None disables the parabola guard.
VARIANTS = {
    "base": (1, None),
    "hyst5": (5, None),
    "parab3": (1, 3.0),
    "both": (5, 3.0),
}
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


def evaluate_fold(w, close_full, returns, train_dates, test_dates):
    """Metrics for one fold's weights over both segments, per overlay.
    Mirrors scripts/walkforward_variants.py::evaluate_fold."""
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
    ap.add_argument("--cadences", type=str, default="5,10,21,42,63",
                    help="comma-separated rebalance_days values")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the split plan and bundle-fit plan, fit nothing")
    args = ap.parse_args()
    cadences = [int(x) for x in args.cadences.split(",")]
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
    tag = f"sweep_rebal_{args.mode}_n{args.n_splits}"
    if args.mode == "rolling":
        tag += f"_tl{args.train_len}"

    hystereses = sorted({h for (h, _) in VARIANTS.values()})
    print(f"universe={len(tickers)} dates={len(dates)} folds={len(splits)} "
          f"cadences={cadences} costs_bps={COSTS_BPS}", flush=True)
    for k, (tr, te) in enumerate(splits, 1):
        print(f"  fold {k}: train {tr[0].date()}..{tr[-1].date()} ({len(tr)}d)  "
              f"test {te[0].date()}..{te[-1].date()} ({len(te)}d)", flush=True)
    print(f"  bundles/fold: hystereses={hystereses} "
          f"(base/parab3 share hyst=1; hyst5/both share hyst=5)", flush=True)

    if args.dry_run:
        print(f"  plan: {len(splits)} folds x {len(hystereses)} bundle-fits "
              f"= {len(splits)*len(hystereses)} GMMHMM passes; then "
              f"{len(splits)}x{len(VARIANTS)}x{len(cadences)} cheap weight rebuilds",
              flush=True)
        return 0

    RESULTS.mkdir(exist_ok=True)
    rows, stitched_all = [], {}
    for k, (tr, te) in enumerate(splits, 1):
        # Fit one decision bundle per distinct hysteresis; reuse across variants
        # and across every cadence (the bundle is cadence-independent).
        bundles = {}
        for h in hystereses:
            print(f"fold {k}: fitting decision bundle (hyst_days={h}, "
                  f"{len(tickers)} tickers)...", flush=True)
            bundles[h] = hmm_filter.fit_decision_bundle(
                ohlc, tickers, tr, n_states=4, hyst_days=h)

        for sig, (hyst, cap) in VARIANTS.items():
            bundle = bundles[hyst]
            for cad in cadences:
                w, _ = hmm_filter.build_weights_from_bundle(
                    bundle, rebalance_days=cad, buy_freq_thresh=BUY_FREQ,
                    max_trail_ret=cap)
                fold_rows, stitched = evaluate_fold(w, close_full, returns, tr, te)
                for r in fold_rows:
                    r.update({"fold": k, "signal": sig, "cadence": cad,
                              "train_start": str(tr[0].date()), "train_end": str(tr[-1].date()),
                              "test_start": str(te[0].date()), "test_end": str(te[-1].date())})
                    rows.append(r)
                for ov_name, pr in stitched.items():
                    stitched_all.setdefault((sig, cad, ov_name), []).append(pr)
                del w
        print(f"fold {k}: done ({len(VARIANTS)}x{len(cadences)} weight rebuilds)", flush=True)

    per_fold = pd.DataFrame(rows)
    per_fold.to_csv(RESULTS / f"{tag}_perfold.csv", index=False)

    # Summary per signal x cadence x overlay: fold dispersion + stitched OOS curve.
    summary, stitched_frame = [], {}
    for (sig, cad, ov_name), parts in stitched_all.items():
        stitched_r = pd.concat(parts).sort_index()
        stitched_frame[f"{sig}|cad{cad}|{ov_name}"] = stitched_r
        pk, tr_, sdepth, sdur, rec = mdd_window(stitched_r)
        sub = per_fold[(per_fold["signal"] == sig) & (per_fold["cadence"] == cad)
                       & (per_fold["overlay"] == ov_name)]
        summary.append({
            "signal": sig, "cadence": cad, "overlay": ov_name,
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
        ["signal", "cadence", "overlay"]).reset_index(drop=True)
    summary_df.to_csv(RESULTS / f"{tag}_summary.csv", index=False)

    print("\n=== per fold ===")
    print(per_fold.to_string(index=False))
    print("\n=== summary (stitched OOS = concatenated fold test windows) ===")
    print(summary_df.to_string(index=False, float_format=lambda x: f"{x:.4f}"))

    # Cadence-response pivots: the headline "what does cadence do" view.
    for metric in ["stitched_sharpe", "stitched_mdd", "stitched_cum"]:
        piv = summary_df.pivot(index=["signal", "overlay"], columns="cadence",
                               values=metric)
        print(f"\n=== {metric} by signal x overlay (cols = cadence) ===")
        print(piv.to_string(float_format=lambda x: f"{x:.3f}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())