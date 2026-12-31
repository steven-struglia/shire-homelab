# Quantitative Finance Mixture of Experts (MoE) LLM

## Overview

This project implements a Mixture of Experts (MoE) architecture for quantitative finance, designed to:
1. **Encode your professional trading research** into an LLM
2. **Generate new trading strategies** based on your vetted foundation
3. **Run locally** on consumer hardware (RTX 4080, 16GB VRAM)
4. **Be open-source** for the community to contribute

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Quantitative Finance MoE                  │
├─────────────────────────────────────────────────────────────┤
│  Input: Trading Strategy Ideas + Market Context              │
│         ↓                                                    │
│  Router (Gating Network):                                    │
│  - Identifies relevant strategy patterns                     │
│  - Selects top-K experts based on problem type               │
│         ↓                                                    │
│  Expert Pool (8 experts, 7B params total):                  │
│  - Expert 1: Statistical Arbitrage (cointegration, pairs)    │
│  - Expert 2: Mean Reversion (momentum decay, reversion)      │
│  - Expert 3: Trend Following (MA, breakouts)                 │
│  - Expert 4: Volatility Arb (vol surfaces, options)          │
│  - Expert 5: Macro/Regime (rates, econ indicators)           │
│  - Expert 6: Market Microstructure (order flow, liquidity)   │
│  - Expert 7: Alternative Data (sentiment, fundamentals)      │
│  - Expert 8: Risk Management (position sizing, stops)        │
│         ↓                                                    │
│  Output: New Strategy Ideas (code + rationale)               │
└─────────────────────────────────────────────────────────────┘
```

## Quick Start

### 1. Set Up Market Data

```bash
# Install market data source
cd quant-moe
pip install -e .

# Download initial market data (yfinance, free)
python scripts/download_market_data.py --years 5 --assets SPY QQQ IWM BTC-USD ETH-USD

# For paid data (Polygon.io):
# python scripts/setup_polygon_api.py
```

### 2. Convert Notebooks to Training Data

```bash
# Convert your research notebooks to structured format
python scripts/convert_notebooks.py --input-dir /path/to/notebooks --output-dir data/strategies
```

### 3. Set Up Backtesting Framework

```bash
# Run backtest on your existing strategies
python scripts/backtest_existing.py --strategy-file strategies/pairs_trading.ipynb
```

### 4. Train MoE Model

```bash
# Pretrain on strategy corpus
python scripts/train.py --mode pretrain --epochs 10 --batch-size 4

# Fine-tune for strategy generation
python scripts/train.py --mode fine_tune --epochs 5 --batch-size 4
```

## Project Structure

```
quant-moe/
├── data/                          # Raw and processed data
│   ├── strategies/                # Converted notebook strategies
│   ├── market_data/               # OHLCV data
│   └── processed/                 # Feature-engineered data
├── models/                        # Model checkpoints
│   ├── base/                      # Dense base model
│   └── moe/                       # MoE checkpoints
├── src/
│   ├── data/                      # Data loading pipelines
│   ├── models/                    # Model definitions
│   ├── training/                  # Training loops
│   ├── backtest/                  # Backtesting engine
│   └── utils/                     # Utilities
├── scripts/                       # CLI scripts
├── notebooks/                     # Interactive analysis
└── configs/                       # Configuration files
```

## Market Data Sources

| Source | Cost | Assets | Speed |
|--------|------|--------|-------|
| yfinance | Free | Stocks, Crypto | EOD |
| Polygon.io | Paid | Stocks, Crypto, Forex | Real-time |
| Alpaca | Free/Paid | Stocks, Crypto | Real-time |
| Alpha Vantage | Free | Stocks, Crypto, Forex | EOD |

## Backtesting Framework

The backtesting engine supports:
- **Event-driven simulation**
- **Transaction costs** (commissions, slippage)
- **Position sizing** (fixed, Kelly, volatility-targeted)
- **Multiple timeframes** (1min, 5min, daily, weekly)
- **Regime detection** (volatility, trend, mean-reversion)

## Contributing

This is an open-source project. See `CONTRIBUTING.md` for guidelines.

## License

MIT License - See `LICENSE` for details.
