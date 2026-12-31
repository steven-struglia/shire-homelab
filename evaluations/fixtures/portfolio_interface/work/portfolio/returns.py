"""Return calculations."""


def simple_returns(prices, ticker):
    """Simple period returns p[t] / p[t-1] - 1 for one ticker, in date order."""
    series = sorted((d, p) for d, t, p in prices if t == ticker)
    return [b[1] / a[1] - 1 for a, b in zip(series, series[1:])]
