#!/usr/bin/env python3
"""Compare hmm_filter base vs causal overlays on the cached fit.

Usage: .venv/bin/python scripts/run_hmm_variants.py
Requires scripts/cache_hmm_fits.py to have run first.
"""
import sys
import warnings
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backtest import data, metrics, overlays  # noqa: E402

CACHE = Path(__file__).resolve().parents[1] / "data" / "cache"
COSTS_BPS = 5.0


def mdd_window(r: pd.Series):
    cum = (1.0 + r).cumprod()
    peak = cum.cummax()
    dd = cum / peak - 1.0
    trough = dd.idxmin()
    prior_peak = cum.loc[:trough].idxmax()
    return prior_peak.date(), trough.date(), float(dd.min())


def main() -> int:
    close_full = data.load_close_panel()
    train_dates, test_dates = data.chronological_split(close_full.index, 0.2)
    tr_set, te_set = set(train_dates), set(test_dates)
    tags = {"base": "", "hyst5": "_hyst5", "parab3": "_parab3", "both": "_both"}
    rows = []
    for sig, suffix in tags.items():
        path = CACHE / f"hmm_weights{suffix}.parquet"
        if not path.exists():
            print(f"skip {sig}: {path.name} not cached yet")
            continue
        w = pd.read_parquet(path)
        returns = data.to_returns(close_full.reindex(columns=w.columns))
        for ov_name, ww in [("raw", w),
                            ("thin_uni5", overlays.thin_universe_exposure(w, 5))]:
            m_tr = metrics.evaluate(ww[ww.index.isin(tr_set)],
                                    returns[returns.index.isin(tr_set)], COSTS_BPS)
            m_te = metrics.evaluate(ww[ww.index.isin(te_set)],
                                    returns[returns.index.isin(te_set)], COSTS_BPS)
            pr = metrics.portfolio_returns(ww[ww.index.isin(te_set)],
                                           returns[returns.index.isin(te_set)])
            p, t, mdd = mdd_window(pr)
            rows.append({"signal": sig, "overlay": ov_name,
                         "train_sharpe": m_tr["sharpe"], "test_sharpe": m_te["sharpe"],
                         "test_cum": m_te["cum_return"], "test_mdd": mdd,
                         "turnover": m_te["turnover"]})
    print(pd.DataFrame(rows).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())