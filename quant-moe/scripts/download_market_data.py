#!/usr/bin/env python3
"""Download EOD daily market data and store as per-ticker parquet files.

Starter universe for the quant-moe strategy corpus (see data/strategies/INVENTORY.md).
EOD only by design: intraday data waits until the trading platform is set up.

Run (from quant-moe/):
    .venv/bin/python scripts/download_market_data.py
    .venv/bin/python scripts/download_market_data.py --tickers SPY QQQ --period 2y
"""
import argparse
from pathlib import Path

import pandas as pd
import yfinance as yf

# Crypto excluded per owner directive 2026-12-29: equities/ETFs only.
DEFAULT_TICKERS = ["SPY", "QQQ", "IWM"]
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "data" / "market_data"


def fetch_one(ticker: str, period: str, interval: str) -> pd.DataFrame | None:
    df = yf.download(ticker, period=period, interval=interval, progress=False)
    if df is None or df.empty:
        return None
    # yfinance 1.x returns (field, ticker) MultiIndex columns; keep the field level
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.index.name = "date"
    return df


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tickers", nargs="+", default=None)
    ap.add_argument("--tickers-file", default=None,
                    help="file with one ticker per line (e.g. configs/universe_sp500.txt)")
    ap.add_argument("--period", default="5y", help="yfinance period: 1y, 5y, 10y, max, ...")
    ap.add_argument("--interval", default="1d", choices=["1d", "1wk", "1mo"])
    ap.add_argument("--sleep", type=float, default=0.25,
                    help="seconds between ticker requests (rate-limit politeness)")
    ap.add_argument("--out", default=None, help="output dir (default: data/market_data/)")
    args = ap.parse_args()

    import time
    if args.tickers_file:
        args.tickers = [t.strip() for t in open(args.tickers_file) if t.strip()]
    elif args.tickers is None:
        args.tickers = DEFAULT_TICKERS

    out = Path(args.out) if args.out else DEFAULT_OUT
    out.mkdir(parents=True, exist_ok=True)

    ok, failed = [], []
    for t in args.tickers:
        try:
            df = fetch_one(t, args.period, args.interval)
            if df is None:
                failed.append(t)
                print(f"[FAIL] {t}: empty result")
                continue
            path = out / f"{t.replace('/', '_')}.parquet"
            df.to_parquet(path)
            ok.append(t)
            print(f"[ok]   {t}: {df.shape[0]} rows  "
                  f"{df.index[0].date()}..{df.index[-1].date()}  -> {path.name}")
        except Exception as e:  # noqa: BLE001 - report and continue other tickers
            failed.append(t)
            print(f"[FAIL] {t}: {e}")
        if args.tickers.index(t) < len(args.tickers) - 1 and args.sleep:
            time.sleep(args.sleep)

    print(f"\n{len(ok)} ok, {len(failed)} failed" + (f": {failed}" if failed else ""))
    return 1 if failed and not ok else 0


if __name__ == "__main__":
    raise SystemExit(main())