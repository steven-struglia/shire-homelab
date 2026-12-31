"""Signal construction and walk-forward validation helpers for a toy backtest."""
import math


def rolling_zscore(xs, window):
    out = []
    for i in range(len(xs)):
        if i < window:
            out.append(None)
            continue
        hist = xs[i - window : i]
        mu = sum(hist) / len(hist)
        sd = math.sqrt(sum((x - mu) ** 2 for x in hist) / len(hist))
        out.append(None if sd == 0 else (xs[i] - mu) / sd)
    return out


def walk_forward_splits(n, train_size, test_size):
    splits = []
    start = 0
    while start + train_size + test_size <= n:
        train = list(range(start, start + train_size))
        test = list(range(start + train_size, start + train_size + test_size))
        splits.append((train, test))
        start += test_size
    return splits
