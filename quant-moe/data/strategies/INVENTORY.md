# Strategy Inventory (Phase 0)

Reconstructed from LinkedIn bullets, the HMM strategy shared in the 2026-12-29
session, and source documents in `.orca/drops/`. Code is mostly lost; per the
project premise, the DNA below is the canonical artifact and implementations
are regenerable from it.

Status legend: `dna` = strategy DNA drafted, `pending` = needs source doc or
further detail.

## 1. resnet_regime_classifier — dna (2026-12-29)
- **Source:** `.orca/drops/resnet.pdf` (scanned, no text layer) converted to
  `.orca/drops/README.md` by owner 2026-12-29 — authoritative record.
- **Bullets:** ResNet-based future market regime classifier; augmented data
  from time-series shifted Gaussian copulas (TSCopulas); images generated
  from market data via t-SNE.
- **DNA:** `resnet_regime_classifier.yaml` — t-SNE + pyDeepInsight density
  images of 5 attributes per 10-day window; next-window Sharpe-proxy regime
  labels (rally/neutral/stressed); AutoKeras vanilla CNN (NOT ResNet);
  39.2% shuffled-holdout accuracy. README section 6 replication guidance
  captured in the YAML.

## 2. hmm_regime_filter — dna (drafted 2026-12-29 session)
- **Source:** strategy doc shared in prior conversation (HMM Filter for
  Portfolio Allocation Methods, S. Struglia)
- **Bullets:** GMHMM portfolio filtering algorithm boosting existing
  strategies; weight regularization, market exposure tolerance, custom
  lookback.
- **DNA:** GMMHMM (hmmlearn, 4 states) on intraday-range features
  CO/HO/OL per ticker; cumulative log-return state->decision mapping;
  28-day universe filter (>=90% buy); pypfopt max-quadratic-utility
  portfolio with L2 regularizer; grid search over risk aversion / L2.
  Known quirks: `best_filter_port = w` bug (should be w2), GMM init hack,
  `os.chdir('..')` fragility. Data dependency: `sifinfra` (proprietary).
- **Full YAML:** to be written as `hmm_regime_filter.yaml` (was in prior
  session; recoverable from session log).

## 3. eigen_vesting — dna (2026-12-29)
- **Source:** owner-confirmed basis work = Scott Rome, "Eigen-vesting III.
  Random Matrix Filtering in Finance" (saved: `refs/eigen3-scott-rome.html`).
  Original internal doc lost/inaccessible.
- **Bullets:** Eigen-vesting with random matrix theory: Marchenko-Pastur PCA
  denoising, hierarchical clustering, SHAP sensitivity scores in supervised
  optimization problems.
- **DNA:** `eigen_vesting.yaml` — RMT correlation filtering (MP edges/density,
  zero sub-threshold eigenvalues, reconstruct C and Sigma, MVP comparison).
  Owner extensions (clustering + SHAP) flagged TBD in the YAML.

## 4. correlation_regime_forecast — MERGED into #3 (owner, 2026-12-29)
- Correlation filtering is a **component of eigen_vesting**, not a separate
  strategy. The convex-optimization / approximation-theory aspect maps onto
  eigen_vesting's supervised-optimization extensions (SHAP/clustering work).
  No separate DNA file.

## 5. multifactor_alpha — DEFERRED (owner, 2026-12-29)
- **Bullets (Quant Analyst role):** high-Sharpe multi-factor alpha strategies
  for a pooled portfolio; ML pipelines via convex optimization, signal
  processing, and portfolio backtesting to improve long-short multi-factor
  equity portfolio alpha.
- **Decision:** traditional alpha trading, not ML-based — out of scope for the
  current distillation focus (ML strategies → LLM). Revisit if the corpus
  ever expands beyond ML strategies.

## 6. markowitz_convex_lectures — reference material (not a strategy)
- **Bullets:** live lectures on Markowitz Portfolio Theory, Convex
  Optimization, and Global Minima.
- **Use in corpus:** rationale/education material — useful as teacher
  prompts and as evaluation of the student model's domain fluency.

7. **hmm_regime_filter rebuilt on the v0 harness** — DONE 2026-12-29:
   `src/backtest/strategies/hmm_filter.py` + `scripts/run_hmm_filter.py`.
   Full universe (506 tickers, 5y EOD, 80/20 chronological split, buy-freq
   0.50 recalibrated, 5bps costs, ~monthly rebalance): test Sharpe 1.73 /
   cum +204% / MDD -49% vs equal_weight 1.28 / SPY 0.58 / prev_regime 8.1
   (low-exposure artifact). First fitted strategy on the harness; baseline
   floor for the distillation loop. DNA gaps recorded in the YAML
   (`eod_findings`): 0.90 filter never fires on EOD, pypfopt 1.6 has no L2
   knob, train decisions in-sample.
   **Overlay win**: `thin_universe_exposure` (exposure ∝ n_held/min_names)
   halves MDD (-49%→-21%) at unchanged return, Sharpe 1.73→2.15; robust across
   min_names 5–40. Fixes idiosyncratic thin-book momentum crash (Jun-2026),
   operationalizes the DNA's "market exposure tolerance". See YAML
   `eod_findings`; scripts: cache_hmm_fits.py, run_hmm_variants.py.

## Environment (settled 2026-12-29)
- Python env: **uv 0.14.0** (owner's choice), venv at `quant-moe/.venv`
  (CPython 3.12.3). Pins in `quant-moe/requirements.lock.txt`.
- Data stack: pandas 3.1.2, pyarrow 27.0.0, yfinance 1.9.0 (EOD only for now;
  torch/vectorbt/etc. added per-milestone, not up front).
- Downloader: `scripts/download_market_data.py` — verified 2026-12-29:
  SPY/QQQ/IWM (1254 rows, 5y daily) + BTC-USD/ETH-USD (1827 rows) into
  `data/market_data/*.parquet` (git-ignored; regenerable).

## Open questions
1. ~~Data access~~ — ANSWERED 2026-12-29: no `sifinfra` access; local EOD
   substitute via yfinance (Stooq as fallback if it breaks). No high-frequency
   until the trading platform is set up.
2. resnet.pdf is a scanned image PDF (14 pp., no text layer). Owner is having
   an external tool convert it to markdown — awaiting the converted file.
3. ~~Universe expansion~~ — DONE 2026-12-29: 503 S&P 500 symbols (Wikipedia,
   `configs/universe_sp500.txt`) + 3 ETF benchmarks (SPY/QQQ/IWM)
   = 506 parquet files, 5y daily EOD (git-ignored). 501 direct +
   BRK.B/BF.B via Yahoo hyphen symbols (BRK-B/BF-B), renamed to match the
   universe file. **Crypto excluded per owner directive 2026-12-29**
   (BTC-USD/ETH-USD removed; downloader default updated). Coverage: median
   1254 rows/ticker; 10 tickers have >50% missing closes (recent listings)
   — filter at build time, keep for now ("filter while we build").
