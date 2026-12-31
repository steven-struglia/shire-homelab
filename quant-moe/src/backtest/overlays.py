"""Causal weight overlays for the hmm strategy (post-processing, no refit).

All overlays use only information available at t-1 (shifted), so weights at
row t remain applied to returns at row t without leakage.
"""
import numpy as np
import pandas as pd

from . import metrics

TRADING_DAYS = 252


def exposure_cap(weights: pd.DataFrame, cap: float = 0.8) -> pd.DataFrame:
    """Scale each day's book down to `cap` gross exposure (DNA: 'market
    exposure tolerance'). Uses weights only — trivially causal."""
    gross = weights.abs().sum(axis=1)
    scale = (cap / gross.replace(0, np.nan)).clip(upper=1.0).fillna(1.0)
    return weights.mul(scale, axis=0)


def weight_cap(weights: pd.DataFrame, max_w: float = 0.05) -> pd.DataFrame:
    """Per-name concentration cap with renormalization (MDD reducer).
    Exposure preserved; concentration removed."""
    w = weights.clip(upper=max_w)
    tot = w.abs().sum(axis=1).replace(0, np.nan)
    return w.div(tot, axis=0).fillna(0.0)


def vol_target(weights: pd.DataFrame, returns: pd.DataFrame,
               target_vol: float = 0.15, lookback: int = 21) -> pd.DataFrame:
    """Scale exposure by target/realized vol, realized vol from t-1 back."""
    pr = metrics.portfolio_returns(weights, returns)
    rv = (pr.rolling(lookback).std() * np.sqrt(TRADING_DAYS)).shift(1)
    scale = (target_vol / rv.replace(0, np.nan)).clip(0.2, 1.0).fillna(1.0)
    return weights.mul(scale, axis=0)


def trailing_stop(weights: pd.DataFrame, close: pd.DataFrame,
                  stop_pct: float = -0.25, lookback: int = 60) -> pd.DataFrame:
    """Per-name trailing stop: zero a name's weight when its price (through
    t-1) sits stop_pct below its rolling lookback-peak. Re-arms on a bounce
    back above the stop line (v0; hysteresis = later variant). Causal."""
    px = close.reindex(index=weights.index, columns=weights.columns)
    peak = px.rolling(lookback, min_periods=1).max().shift(1)
    stopped = px.shift(1) < peak * (1.0 + stop_pct)
    return weights.mask(stopped, 0.0)


def thin_universe_exposure(weights: pd.DataFrame, min_names: int = 20) -> pd.DataFrame:
    """Scale gross exposure by how many names pass the filter (DNA: 'market
    exposure tolerance'). Thin book -> proportional cash, never all-in on 2
    names. Uses weights only — trivially causal."""
    n = (weights > 0).sum(axis=1)
    scale = (n / min_names).clip(0.0, 1.0)
    return weights.mul(scale, axis=0)


def dd_guard(weights: pd.DataFrame, returns: pd.DataFrame,
            trigger: float = -0.15, recovery: float = -0.05,
            scale: float = 0.5) -> pd.DataFrame:
    """Drawdown guard with hysteresis: when equity (through t-1) is <=
    trigger below peak, scale exposure by `scale` until it recovers above
    `recovery`. State machine iterated causally day by day."""
    pr = metrics.portfolio_returns(weights, returns)
    eq = (1.0 + pr).cumprod()
    dd = (eq / eq.cummax() - 1.0).shift(1).reindex(weights.index)  # info through t-1 only
    in_guard = pd.Series(False, index=weights.index)
    flag = False
    for d in weights.index:
        v = dd.loc[d]
        if not np.isfinite(v):
            continue
        if flag and v >= recovery:
            flag = False
        elif not flag and v <= trigger:
            flag = True
        in_guard.loc[d] = flag
    return weights.mul(np.where(in_guard, scale, 1.0), axis=0)