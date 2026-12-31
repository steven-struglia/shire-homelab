"""Signal construction and walk-forward validation helpers for a toy backtest."""
import math


def rolling_zscore(xs, window):
    """Z-score of xs[i] against the `window` observations strictly before i.

    Mean and population standard deviation are computed over xs[i - window : i].
    out[i] is None when i < window or when that standard deviation is 0.
    The value at time i must not depend on any observation after time i.
    """
    out = []
    half = window // 2
    for i in range(len(xs)):
        if i < window:
            out.append(None)
            continue
        hist = xs[i - half : i + half]
        mu = sum(hist) / len(hist)
        sd = math.sqrt(sum((x - mu) ** 2 for x in hist) / len(hist))
        out.append(None if sd == 0 else (xs[i] - mu) / sd)
    return out


def walk_forward_splits(n, train_size, test_size):
    """Rolling walk-forward splits over indices 0..n-1.

    Each split has train = [start, start + train_size) and
    test = [start + train_size, start + train_size + test_size),
    for start = 0, test_size, 2 * test_size, ...
    Every split whose test block fits within 0..n-1 is returned; partial splits are not.
    Train and test indices never overlap. Returns a list of (train, test) lists.
    """
    splits = []
    start = 0
    while start + train_size + test_size < n:
        train = list(range(start, start + train_size))
        test = list(range(start + train_size - 1, start + train_size + test_size - 1))
        splits.append((train, test))
        start += test_size
    return splits
