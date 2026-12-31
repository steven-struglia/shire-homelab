"""Metrics for the quant-moe backtester v0.

All metrics take a daily portfolio return series (simple returns).
Sharpe is annualized with sqrt(252); no risk-free subtraction (documented,
matching the resnet notebook's sharpe proxy convention).
"""
import numpy as np
import pandas as pd

TRADING_DAYS = 252


def portfolio_returns(weights: pd.DataFrame, returns: pd.DataFrame) -> pd.Series:
    """Daily portfolio return = sum w[t]*r[t]. Missing weights = 0 (cash)."""
    w = weights.reindex(returns.index).fillna(0.0)
    return (w * returns).sum(axis=1)


def sharpe(r: pd.Series) -> float:
    sd = r.std()
    if not np.isfinite(sd) or sd == 0:
        return 0.0
    return float(r.mean() / sd * np.sqrt(TRADING_DAYS))


def cumulative_return(r: pd.Series) -> float:
    return float((1.0 + r).prod() - 1.0)


def max_drawdown(r: pd.Series) -> float:
    cum = (1.0 + r).cumprod()
    peak = cum.cummax()
    return float((cum / peak - 1.0).min())


def turnover(weights: pd.DataFrame) -> float:
    """Mean absolute weight change per rebalance day (one-sided)."""
    w = weights.fillna(0.0)
    diff = w.diff().abs().sum(axis=1).iloc[1:]
    return float(diff.mean()) if len(diff) else 0.0


def evaluate(weights: pd.DataFrame, returns: pd.DataFrame,
             costs_bps: float = 0.0) -> dict:
    """Metric set for one weight panel. Costs scale turnover by costs_bps."""
    w = weights.reindex(returns.index)
    to = turnover(w)
    gross = portfolio_returns(w, returns)
    cost_drag = to * (costs_bps / 1e4) if costs_bps else 0.0  # mean per-day drag
    net = gross - cost_drag  # per-rebalance-day approximation
    return {
        "cum_return": cumulative_return(net),
        "sharpe": sharpe(net),
        "max_drawdown": max_drawdown(net),
        "turnover": to,
        "cost_drag_ann": float(cost_drag * TRADING_DAYS),
        "n_days": int(len(net)),
    }