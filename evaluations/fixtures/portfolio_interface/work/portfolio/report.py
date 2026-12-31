"""Per-ticker summary report."""
from portfolio.returns import simple_returns


def summary(prices):
    """Return {ticker: {"n": number of prices, "last": latest price, "total_return": last / first - 1}}."""
    tickers = sorted({t for _, t, _ in prices})
    report = {}
    for ticker in tickers:
        series = sorted((d, p) for d, t, p in prices if t == ticker)
        rets = simple_returns(prices, ticker)
        total = 1.0
        for r in rets:
            total *= 1 + r
        report[ticker] = {"n": len(series), "last": series[-1][1], "total_return": total - 1}
    return report
