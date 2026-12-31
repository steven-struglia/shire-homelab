#!/usr/bin/env python3
"""Run the hmm_regime_filter strategy walk-forward against the baselines.

Usage (from quant-moe/):
    .venv/bin/python scripts/run_hmm_filter.py --limit 30   # smoke test
    .venv/bin/python scripts/run_hmm_filter.py              # full universe
"""
import argparse
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")  # hmmlearn 'degenerate mixture covariance' spam

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backtest import baselines, data, metrics  # noqa: E402
from backtest.strategies import hmm_filter  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tickers-file", default=None)
    ap.add_argument("--limit", type=int, default=None,
                    help="use first N tickers alphabetically (smoke test)")
    ap.add_argument("--test-frac", type=float, default=0.2)
    ap.add_argument("--rebalance-days", type=int, default=21)
    ap.add_argument("--buy-freq", type=float, default=0.90,
                    help="DNA default 0.90; never fires on EOD data "
                         "(max observed ~0.79) — use ~0.50 for EOD")
    ap.add_argument("--costs-bps", type=float, default=5.0)
    args = ap.parse_args()

    tickers = None
    if args.tickers_file:
        tickers = [t.strip() for t in open(args.tickers_file) if t.strip()]
    all_t = sorted(data.load_close_panel().columns)
    if args.limit:
        tickers = all_t[: args.limit]
    else:
        tickers = tickers or all_t

    ohlc = data.load_ohlc_panels(tickers)
    close = ohlc["Close"]
    returns = data.to_returns(close)
    train_dates, test_dates = data.chronological_split(close.index, args.test_frac)
    print(f"universe: {len(tickers)} tickers, {close.shape[0]} days; "
          f"train {len(train_dates)}d / test {len(test_dates)}d")

    weights, diag = hmm_filter.build_weights(
        ohlc, tickers, train_dates, rebalance_days=args.rebalance_days,
        buy_freq_thresh=args.buy_freq)
    print(f"HMM fitted: {diag['n_fitted']}/{diag['n_tickers']} tickers; "
          f"chosen risk_aversion={diag['chosen_risk_aversion']}")

    # state-map summary: how many tickers got each decision mix
    mixes = pd.Series(["+".join(sorted(set(s for s in m[1].values())))
                       for m in diag["state_map"].values()]).value_counts()
    print("state->decision mixes:", mixes.to_dict())

    tr = returns.loc[returns.index.isin(train_dates)]
    te = returns.loc[returns.index.isin(test_dates)]
    rows = []
    for name, w in [("hmm_filter", weights),
                    ("equal_weight", baselines.equal_weight(close)),
                    ("spy", baselines.spy_buy_and_hold(close)),
                    ("prev_regime", baselines.previous_window_regime(close))]:
        w_tr = w.loc[w.index.isin(train_dates)]
        w_te = w.loc[w.index.isin(test_dates)]
        m_tr = metrics.evaluate(w_tr, tr, args.costs_bps)
        m_te = metrics.evaluate(w_te, te, args.costs_bps)
        rows.append({"strategy": name, "train_sharpe": m_tr["sharpe"],
                     "test_sharpe": m_te["sharpe"], "test_cum": m_te["cum_return"],
                     "test_mdd": m_te["max_drawdown"], "turnover": m_te["turnover"]})
    print(pd.DataFrame(rows).set_index("strategy").round(4).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())