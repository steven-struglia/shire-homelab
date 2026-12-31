"""Price loading."""


def load_prices(rows):
    """Parse 'date,ticker,price' rows into {ticker: [(date, price), ...]} sorted by date."""
    out = {}
    for row in rows:
        date, ticker, price = row.strip().split(",")
        out.setdefault(ticker, []).append((date, float(price)))
    for series in out.values():
        series.sort()
    return out
