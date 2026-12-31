#!/usr/bin/env python3
"""Ablation: does the HMM filter add anything over the optimizer / momentum?

Usage:
  .venv/bin/python scripts/ablation_wf.py                 # full run (4 expanding folds)
  .venv/bin/python scripts/ablation_wf.py --smoke         # 40 tickers, last fold, 2 seeds

Same expanding walk-forward folds, costs and rebalance cadence as
walkforward_variants.py (base signal: hyst=1, buy_freq 0.50, rebal 21d, 5 bps).
Arms, all evaluated on the identical fold test windows:

  hmm         current base strategy: HMM buy-freq filter -> MQU (ra picked on train)
  nofilter    same MQU + ra selection, no HMM filter (every eligible ticker)
  random      at each rebalance, a random subset of the same SIZE as the HMM
              filter's keep set -> MQU with the hmm arm's chosen ra (n seeds)
  mom_top20   6-month trailing return, top 20, equal weight (no HMM, no MQU)
  ew          equal weight over all tickers with a price (benchmark)
  spy         100% SPY (benchmark)

Interpretation:
  hmm ~= nofilter          -> the filter is not what drives returns; MQU on
                              train-mean mu is (concentration / momentum).
  hmm inside random dist.  -> filter's selection is no better than chance
                              at matching breadth.
  hmm ~= mom_top20         -> HMM is a roundabout momentum signal.

Costs: net = gross - (actual daily one-sided turnover) * bps, applied the same
way to every arm (more exact than metrics.evaluate's mean-turnover drag, so
numbers differ slightly from walkforward_variants.py).

Known caveats NOT fixed here (by design, this isolates one question):
  - universe is today's S&P 500 (survivorship bias) -> affects ALL arms;
  - HMM decisions use Viterbi over the test window (look-ahead) -> only
    flatters the hmm arm.

Outputs (results/):
  ablation_{tag}_perfold.csv, ablation_{tag}_summary.csv,
  ablation_{tag}_stitched_oos_returns.csv
HMM decision panels are cached per fold in data/cache/ablation/ so reruns
skip the (slow) per-ticker fits.
"""
import argparse
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backtest import data, metrics  # noqa: E402
from backtest.strategies import hmm_filter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache" / "ablation"
RESULTS = ROOT / "results"

COSTS_BPS = 5.0
REBALANCE_DAYS = 21
FILTER_WINDOW = 28
BUY_FREQ = 0.50
RA_GRID = (0.01, 0.1, 0.5)
MOM_LOOKBACK = 126
MOM_TOP_N = 20


# ---------------------------------------------------------------- helpers
def net_returns(w: pd.DataFrame, returns: pd.DataFrame) -> pd.Series:
    """Gross portfolio return minus actual daily turnover * costs."""
    w = w.reindex(returns.index).fillna(0.0)
    gross = (w * returns.reindex(columns=w.columns)).sum(axis=1)
    to = w.diff().abs().sum(axis=1).fillna(w.abs().sum(axis=1))
    return gross - to * COSTS_BPS / 1e4


def mdd(r: pd.Series) -> float:
    return metrics.max_drawdown(r) if len(r) else 0.0


def concentration(w: pd.DataFrame) -> tuple[float, float]:
    """(median names held, median largest weight) over days with a position."""
    held = (w > 1e-4).sum(axis=1)
    live = held > 0
    if not live.any():
        return 0.0, 0.0
    return float(held[live].median()), float(w.max(axis=1)[live].median())


def rebal_points(n: int) -> list[int]:
    # identical global grid to hmm_filter.build_weights_from_bundle
    return list(range(REBALANCE_DAYS, n, REBALANCE_DAYS))


def relevant_rebals(rebal: list[int], dates, test_dates) -> list[int]:
    """Rebalance indices whose weights are live during the test window:
    the last one at/before test start plus every one inside it."""
    i0 = dates.get_loc(test_dates[0])
    i1 = dates.get_loc(test_dates[-1])
    before = [r for r in rebal if r <= i0]
    inside = [r for r in rebal if i0 < r <= i1]
    return ([before[-1]] if before else []) + inside


def fill_weights(rows: dict, dates, tickers) -> pd.DataFrame:
    """rows: {rebal_idx: Series weights} -> daily panel held between rebals."""
    w = pd.DataFrame(0.0, index=dates, columns=tickers)
    for rb in sorted(rows):
        w.iloc[rb:] = rows[rb].reindex(tickers).fillna(0.0).values
    return w


def eligible(mu, close, rb, tickers):
    """Same eligibility as hmm_filter._mqu_weights (minus the buy filter)."""
    return [t for t in tickers
            if pd.notna(mu.get(t, np.nan)) and pd.notna(close[t].iloc[max(0, rb - 1)])]


def hmm_keep(dec_panel, mu, close, rb, tickers):
    trail = dec_panel.iloc[max(0, rb - FILTER_WINDOW):rb]
    buy_freq = (trail == "buy").sum() / max(1, len(trail))
    return [t for t in eligible(mu, close, rb, tickers)
            if buy_freq.get(t, 0.0) >= BUY_FREQ]


def mqu(keep, mu, cov, ra, tickers) -> pd.Series:
    from pypfopt import EfficientFrontier
    if len(keep) < 2:
        return pd.Series(0.0, index=tickers)
    ef = EfficientFrontier(mu[keep], cov.loc[keep, keep], weight_bounds=(0, 1))
    try:
        w = ef.max_quadratic_utility(risk_aversion=ra)
    except Exception:
        return pd.Series(0.0, index=tickers)
    return pd.Series(w).reindex(tickers).fillna(0.0)


# ---------------------------------------------------------------- HMM bundle (cached)
def load_or_fit_bundle(ohlc, tickers, train_dates, fold, tag):
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / f"dec_panel_{tag}_fold{fold}_end{train_dates[-1].date()}.parquet"
    close = ohlc["Close"][tickers]
    ret = close.pct_change()
    tr_mask = ret.index.isin(train_dates)
    if p.exists():
        dec_panel = pd.read_parquet(p)
        print(f"  fold {fold}: HMM decisions from cache ({p.name})", flush=True)
        return {"dec_panel": dec_panel, "mu": ret.loc[tr_mask].mean(),
                "cov": ret.loc[tr_mask].cov(), "state_map": {}, "close": close,
                "ret": ret, "dates": close.index, "tickers": tickers,
                "train_dates": train_dates}
    t0 = time.time()
    print(f"  fold {fold}: fitting HMMs ({len(tickers)} tickers)...", flush=True)
    b = hmm_filter.fit_decision_bundle(ohlc, tickers, train_dates, n_states=4, hyst_days=1)
    b["dec_panel"].to_parquet(p)
    print(f"  fold {fold}: fits done in {time.time() - t0:.0f}s -> {p.name}", flush=True)
    return b


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-splits", type=int, default=4)
    ap.add_argument("--min-train", type=int, default=250)
    ap.add_argument("--n-seeds", type=int, default=20, help="random-filter seeds")
    ap.add_argument("--smoke", action="store_true",
                    help="40 tickers, last fold only, 2 seeds (pipeline check)")
    args = ap.parse_args()
    print("cmd:", " ".join(sys.argv), flush=True)

    close_full = data.load_close_panel()
    tickers = sorted(close_full.columns)
    if args.smoke:
        tickers = sorted(set(tickers[:39]) | {"SPY"})
        args.n_seeds = 2
    ohlc = data.load_ohlc_panels(tickers)
    close = close_full[tickers]
    returns = data.to_returns(close)
    dates = close.index
    splits = data.walk_forward_splits(dates, n_splits=args.n_splits, min_train=args.min_train)
    if args.smoke:
        splits = splits[-1:]
    tag = ("smoke_" if args.smoke else "") + f"expanding_n{args.n_splits}"
    rebal = rebal_points(len(dates))
    print(f"universe={len(tickers)} dates={len(dates)} folds={len(splits)} "
          f"seeds={args.n_seeds} costs_bps={COSTS_BPS}", flush=True)

    rows, stitched = [], {}

    def record(fold, arm, w, te):
        r = net_returns(w.loc[te], returns.reindex(te))
        names, maxw = concentration(w.loc[te])
        rows.append({"fold": fold, "arm": arm,
                     "test_start": str(te[0].date()), "test_end": str(te[-1].date()),
                     "sharpe": metrics.sharpe(r), "cum": metrics.cumulative_return(r),
                     "mdd": mdd(r), "median_names": names, "median_max_w": maxw})
        stitched.setdefault(arm, []).append(r)

    for k, (tr, te) in enumerate(splits, 1):
        fold = len(data.walk_forward_splits(dates, args.n_splits, args.min_train)) if args.smoke else k
        print(f"fold {fold}: train ..{tr[-1].date()} ({len(tr)}d) test "
              f"{te[0].date()}..{te[-1].date()} ({len(te)}d)", flush=True)
        b = load_or_fit_bundle(ohlc, tickers, tr, fold, "smoke" if args.smoke else "full")
        mu, cov, dec_panel = b["mu"], b["cov"], b["dec_panel"]
        rbs = relevant_rebals(rebal, dates, te)

        # (a) hmm: existing pipeline, ra selected on train
        w_hmm, diag = hmm_filter.build_weights_from_bundle(
            b, REBALANCE_DAYS, FILTER_WINDOW, BUY_FREQ, RA_GRID)
        ra_hmm = diag["chosen_risk_aversion"]
        record(fold, "hmm", w_hmm, te)

        # (b) nofilter: same MQU + its own train ra selection, filter disabled
        w_nf, diag_nf = hmm_filter.build_weights_from_bundle(
            b, REBALANCE_DAYS, FILTER_WINDOW, 0.0, RA_GRID)
        record(fold, "nofilter", w_nf, te)

        # (c) random filter, matched breadth, hmm's ra
        sizes = {rb: len(hmm_keep(dec_panel, mu, close, rb, tickers)) for rb in rbs}
        for s in range(args.n_seeds):
            rng = np.random.default_rng(1000 + s)
            wrows = {}
            for rb in rbs:
                pool = eligible(mu, close, rb, tickers)
                n = min(sizes[rb], len(pool))
                keep = list(rng.choice(pool, size=n, replace=False)) if n >= 2 else []
                wrows[rb] = mqu(keep, mu, cov, ra_hmm, tickers)
            record(fold, f"random_s{s}", fill_weights(wrows, dates, tickers), te)

        # (d) 6m momentum top-N equal weight (info through rb-1)
        wrows = {}
        for rb in rbs:
            if rb - 1 - MOM_LOOKBACK < 0:
                continue
            m = (close.iloc[rb - 1] / close.iloc[rb - 1 - MOM_LOOKBACK] - 1).dropna()
            m = m.drop("SPY", errors="ignore")
            top = m.nlargest(MOM_TOP_N).index
            wrows[rb] = pd.Series(1.0 / len(top), index=top)
        record(fold, f"mom_top{MOM_TOP_N}", fill_weights(wrows, dates, tickers), te)

        # (e) equal weight over names with a price at rb-1; (f) SPY
        wrows = {}
        for rb in rbs:
            live = close.iloc[rb - 1].dropna().index.drop("SPY", errors="ignore")
            wrows[rb] = pd.Series(1.0 / len(live), index=live)
        record(fold, "ew", fill_weights(wrows, dates, tickers), te)
        w_spy = pd.DataFrame(0.0, index=dates, columns=tickers)
        w_spy["SPY"] = 1.0
        record(fold, "spy", w_spy, te)

        print(f"  fold {fold}: ra hmm={ra_hmm} nofilter={diag_nf['chosen_risk_aversion']} "
              f"hmm keep sizes median={int(np.median(list(sizes.values())))}", flush=True)

    per_fold = pd.DataFrame(rows)
    RESULTS.mkdir(exist_ok=True)
    per_fold.to_csv(RESULTS / f"ablation_{tag}_perfold.csv", index=False)

    summ, frame = [], {}
    for arm, parts in stitched.items():
        r = pd.concat(parts).sort_index()
        frame[arm] = r
        sub = per_fold[per_fold["arm"] == arm]
        summ.append({"arm": arm, "stitched_sharpe": metrics.sharpe(r),
                     "stitched_cum": metrics.cumulative_return(r), "stitched_mdd": mdd(r),
                     "fold_sharpe_mean": sub["sharpe"].mean(),
                     "fold_sharpe_min": sub["sharpe"].min(),
                     "median_names": sub["median_names"].median(),
                     "median_max_w": sub["median_max_w"].median()})
    summary = pd.DataFrame(summ)
    pd.DataFrame(frame).to_csv(RESULTS / f"ablation_{tag}_stitched_oos_returns.csv")

    # collapse random seeds into a distribution row
    rnd = summary[summary["arm"].str.startswith("random_s")]
    core = summary[~summary["arm"].str.startswith("random_s")].copy()
    if len(rnd):
        hmm_sh = float(core.loc[core["arm"] == "hmm", "stitched_sharpe"].iloc[0])
        pct = float((rnd["stitched_sharpe"] < hmm_sh).mean())
        agg = {"arm": f"random(n={len(rnd)}) median"}
        agg.update({c: rnd[c].median() for c in rnd.columns if c != "arm"})
        core = pd.concat([core, pd.DataFrame([agg])], ignore_index=True)
        print(f"\nhmm stitched Sharpe beats {pct:.0%} of random-filter seeds "
              f"(random Sharpe p10/p50/p90 = "
              f"{rnd['stitched_sharpe'].quantile(.1):.2f}/"
              f"{rnd['stitched_sharpe'].median():.2f}/"
              f"{rnd['stitched_sharpe'].quantile(.9):.2f})")
    summary.to_csv(RESULTS / f"ablation_{tag}_summary.csv", index=False)

    fmt = lambda x: f"{x:.3f}"  # noqa: E731
    print("\n=== per fold (excluding random seeds) ===")
    print(per_fold[~per_fold["arm"].str.startswith("random_s")]
          .to_string(index=False, float_format=fmt))
    print("\n=== stitched OOS summary ===")
    print(core.to_string(index=False, float_format=fmt))
    print(f"\nwrote results/ablation_{tag}_{{perfold,summary,stitched_oos_returns}}.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
