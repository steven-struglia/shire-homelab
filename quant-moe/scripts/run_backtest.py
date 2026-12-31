#!/usr/bin/env python3
"""Run baseline backtests on the EOD universe and print a metrics table.

Usage (from quant-moe/):
    .venv/bin/python scripts/run_backtest.py
    .venv/bin/python scripts/run_backtest.py --tickers-file configs/universe_sp500.txt --costs-bps 5
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backtest import baselines, data, metrics  # noqa: E402

STRATEGIES = {
    "equal_weight": baselines.equal_weight,
    "spy": baselines.spy_buy_and_hold,
    "prev_regime": baselines.previous_window_regime,
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tickers-file", default=None)
    ap.add_argument("--tickers", nargs="+", default=None)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--costs-bps", type=float, default=0.0)
    ap.add_argument("--test-frac", type=float, default=0.2)
    ap.add_argument("--strategy", choices=list(STRATEGIES), default=None,
                    help="run one strategy (default: all)")
    args = ap.parse_args()

    tickers = None
    if args.tickers_file:
        tickers = [t.strip() for t in open(args.tickers_file) if t.strip()]
    elif args.tickers:
        tickers = args.tickers

    data_dir = args.data_dir or data.MARKET_DATA
    close = data.load_close_panel(tickers, data_dir)
    returns = data.to_returns(close)
    train_dates, test_dates = data.chronological_split(close.index, args.test_frac)
    print(f"universe: {close.shape[1]} tickers, {close.shape[0]} days "
          f"({close.index[0].date()}..{close.index[-1].date()})")
    print(f"split: train {len(train_dates)}d / test {len(test_dates)}d "
          f"(chronological, test_frac={args.test_frac})\n")

    names = [args.strategy] if args.strategy else list(STRATEGIES)
    rows = []
    for name in names:
        w = STRATEGIES[name](close)
        full = metrics.evaluate(w, returns, args.costs_bps)
        tr = returns.loc[returns.index.isin(train_dates)]
        te = returns.loc[returns.index.isin(test_dates)]
        w_tr = w.loc[w.index.isin(train_dates)]
        w_te = w.loc[w.index.isin(test_dates)]
        m_tr = metrics.evaluate(w_tr, tr, args.costs_bps)
        m_te = metrics.evaluate(w_te, te, args.costs_bps)
        rows.append({"strategy": name,
                     "full_sharpe": full["sharpe"], "full_cum": full["cum_return"],
                     "train_sharpe": m_tr["sharpe"], "test_sharpe": m_te["sharpe"],
                     "test_cum": m_te["cum_return"], "test_mdd": m_te["max_drawdown"],
                     "turnover": full["turnover"]})
    df = pd.DataFrame(rows).set_index("strategy")
    print(df.round(4).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())