"""Per-ticker summary report."""
from portfolio.returns import simple_returns


def summary(prices):
    report = {}
    for ticker in sorted(prices):
        series = prices[ticker]
        total = 1.0
        for r in simple_returns(prices, ticker):
            total *= 1 + r
        report[ticker] = {"n": len(series), "last": series[-1][1], "total_return": total - 1}
    return report
