"""Small synthetic module for local-agent evaluation. Contains a deliberate bug."""


def ewma(x, alpha):
    """Exponentially weighted moving average.

    ema[0] = x[0]; ema[i] = alpha * x[i] + (1 - alpha) * ema[i-1]
    """
    if not 0 < alpha <= 1:
        raise ValueError("alpha must be in (0, 1]")
    out = []
    prev = None
    for v in x:
        prev = v if prev is None else alpha * v + (1 - alpha) * prev
        out.append(prev)
    return out
