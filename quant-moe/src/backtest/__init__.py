"""quant-moe backtester v0: data layer, metrics, baselines.

Strategy contract for the distillation loop:
    strategy(close_panel, returns_panel, params) -> weights DataFrame
    (index=date, columns=ticker, values=target weight; row t applied to
    returns at row t — weights must be known at t-1 close, no leakage).
"""
from . import baselines, data, metrics  # noqa: F401