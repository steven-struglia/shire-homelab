"""Backtest data layer: universe loading, returns, chronological splits.

v0 conventions (deliberately simple, documented for the distillation loop):
- Prices are EOD close, wide panel (index=date, columns=ticker).
- Weights at row t are applied to returns at row t (weights assumed known
  at t-1 close). Fitted strategies must respect this — no same-day leakage.
- Splits are chronological; train never overlaps test.
"""
from pathlib import Path

import pandas as pd

MARKET_DATA = Path(__file__).resolve().parents[2] / "data" / "market_data"


def load_close_panel(tickers=None, data_dir=MARKET_DATA) -> pd.DataFrame:
    """Wide frame of daily close prices. tickers=None -> whole directory."""
    frames = {}
    for f in sorted(Path(data_dir).glob("*.parquet")):
        t = f.stem
        if tickers is not None and t not in tickers:
            continue
        df = pd.read_parquet(f, columns=["Close"])
        df.index = pd.to_datetime(df.index)
        frames[t] = df["Close"]
    if not frames:
        raise FileNotFoundError(f"no parquet files in {data_dir}")
    panel = pd.concat(frames, axis=1).sort_index()
    panel.index.name = "date"
    return panel


def load_ohlc_panels(tickers=None, data_dir=MARKET_DATA) -> dict:
    """Wide panels for Open/High/Low/Close. Values: {field: DataFrame}."""
    frames = {"Open": {}, "High": {}, "Low": {}, "Close": {}}
    for f in sorted(Path(data_dir).glob("*.parquet")):
        t = f.stem
        if tickers is not None and t not in tickers:
            continue
        df = pd.read_parquet(f, columns=["Open", "High", "Low", "Close"])
        df.index = pd.to_datetime(df.index)
        for c in frames:
            frames[c][t] = df[c]
    return {k: pd.concat(v, axis=1).sort_index() for k, v in frames.items()}


def to_returns(close: pd.DataFrame) -> pd.DataFrame:
    """Simple daily returns; first row dropped (NaN)."""
    return close.pct_change().iloc[1:]


def chronological_split(dates: pd.DatetimeIndex, test_frac: float = 0.2):
    """Single chronological train/test split by date."""
    cut = int(len(dates) * (1 - test_frac))
    return dates[:cut], dates[cut:]


def walk_forward_splits(dates: pd.DatetimeIndex, n_splits: int = 4,
                        min_train: int = 250):
    """Expanding-window walk-forward splits. Returns (train_dates, test_dates) list."""
    n = len(dates)
    block = max(1, (n - min_train) // n_splits)
    out = []
    for k in range(1, n_splits + 1):
        test_start = min_train + (k - 1) * block
        test_end = min(test_start + block, n)
        if test_start >= n:
            break
        out.append((dates[:test_start], dates[test_start:test_end]))
    return out


def rolling_walk_forward_splits(dates: pd.DatetimeIndex, n_splits: int = 4,
                                train_len: int = 500):
    """Fixed-memory walk-forward splits: each fold trains on exactly the
    `train_len` days preceding its test block (memory does not grow).
    Test blocks are disjoint. Returns (train_dates, test_dates) list."""
    n = len(dates)
    train_len = min(train_len, n - 1)
    block = max(1, (n - train_len) // n_splits)
    out = []
    for k in range(n_splits):
        test_start = train_len + k * block
        if test_start >= n:
            break
        test_end = min(test_start + block, n)
        train = dates[max(0, test_start - train_len):test_start]
        out.append((train, dates[test_start:test_end]))
    return out