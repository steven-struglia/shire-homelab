"""Price loading."""


def load_prices(rows):
    """Parse 'date,ticker,price' rows (no header) into (date, ticker, price) tuples, in input order.

    Dates are ISO strings (YYYY-MM-DD), so string order is date order. Prices are floats.
    """
    out = []
    for row in rows:
        date, ticker, price = row.strip().split(",")
        out.append((date, ticker, float(price)))
    return out
