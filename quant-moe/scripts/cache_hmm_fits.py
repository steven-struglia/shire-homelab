#!/usr/bin/env python3
"""Fit the HMM pipeline once and cache results for cheap overlay experiments.

Usage: .venv/bin/python scripts/cache_hmm_fits.py [--buy-freq 0.50]
Writes data/cache/hmm_weights.parquet + hmm_diag.json.
"""
import argparse
import json
import sys
import warnings
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backtest import data  # noqa: E402
from backtest.strategies import hmm_filter  # noqa: E402

CACHE = Path(__file__).resolve().parents[1] / "data" / "cache"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buy-freq", type=float, default=0.50)
    ap.add_argument("--test-frac", type=float, default=0.2)
    ap.add_argument("--rebalance-days", type=int, default=21)
    ap.add_argument("--hyst-days", type=int, default=1,
                    help="decision sticks only after N consecutive days (1=off)")
    ap.add_argument("--max-trail-ret", type=float, default=None,
                    help="parabola guard: exclude names with trailing 6m return > cap")
    ap.add_argument("--tag", type=str, default="",
                    help="suffix for cache files (e.g. 'hyst5')")
    args = ap.parse_args()

    tickers = sorted(data.load_close_panel().columns)
    ohlc = data.load_ohlc_panels(tickers)
    close = ohlc["Close"]
    train_dates, test_dates = data.chronological_split(close.index, args.test_frac)
    print(f"fitting {len(tickers)} tickers...", flush=True)

    weights, diag = hmm_filter.build_weights(
        ohlc, tickers, train_dates, rebalance_days=args.rebalance_days,
        buy_freq_thresh=args.buy_freq, hyst_days=args.hyst_days,
        max_trail_ret=args.max_trail_ret)

    CACHE.mkdir(exist_ok=True)
    suffix = f"_{args.tag}" if args.tag else ""
    weights.to_parquet(CACHE / f"hmm_weights{suffix}.parquet")
    json.dump({"chosen_risk_aversion": diag["chosen_risk_aversion"],
               "n_fitted": diag["n_fitted"], "n_tickers": diag["n_tickers"],
               "train_end": str(train_dates[-1]),
               "buy_freq": args.buy_freq, "hyst_days": args.hyst_days,
               "max_trail_ret": args.max_trail_ret, "tag": args.tag},
              open(CACHE / f"hmm_diag{suffix}.json", "w"), indent=1)
    print(f"cached weights ({weights.shape}) + diag -> {CACHE}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())