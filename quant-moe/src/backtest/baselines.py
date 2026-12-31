"""Baseline strategies for honest comparison (resnet README replication
guidance: compare majority-class / previous-regime baselines before testing
new variants). All are leak-free by construction (no fitted parameters).
"""
import pandas as pd


def equal_weight(close: pd.DataFrame) -> pd.DataFrame:
    """Daily-rebalanced equal weight across all tickers present."""
    n = close.notna().sum(axis=1)
    w = close.notna().astype(float).div(n, axis=0)
    return w.fillna(0.0)


def spy_buy_and_hold(close: pd.DataFrame, benchmark: str = "SPY") -> pd.DataFrame:
    """100% benchmark ticker; falls back to equal weight if absent."""
    if benchmark in close.columns:
        w = pd.DataFrame(0.0, index=close.index, columns=close.columns)
        w[benchmark] = 1.0
        return w
    return equal_weight(close)


def previous_window_regime(close: pd.DataFrame, window: int = 10,
                           threshold: float = 0.25) -> pd.DataFrame:
    """Momentum baseline: equal-weight long all tickers whose trailing-window
    return exceeds +threshold. Mirrors the resnet label rule (rally s > 0.25)
    applied to raw trailing returns instead of t-SNE images."""
    ret = close.pct_change(window).iloc[window:]
    n = close.notna().sum(axis=1).reindex(ret.index)
    sel = (ret > threshold) & close.notna().reindex(ret.index)
    invm = (1.0 / n).reindex(ret.index)
    w = sel.astype(float).mul(invm, axis=0)
    return w.fillna(0.0)