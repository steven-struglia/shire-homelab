"""hmm_regime_filter rebuilt walk-forward (DNA: data/strategies/hmm_regime_filter.yaml).

Pipeline (leak-free by construction):
1. Per-ticker features CO/HO/OL from daily OHLC (EOD substitute for the
   original intraday range features — documented in the DNA).
2. GMMHMM (4 states) fit per ticker on TRAIN-window features only.
3. State -> decision map from TRAIN-window per-state cumulative log-returns:
   buy > 1.1, sell <= 0.9, else hold (literal DNA thresholds; diagnostics
   report the mapping — a prime target for distillation variants).
4. Causal universe filter: trailing 28d buy_freq >= 0.90 at each rebalance.
5. MQU portfolio (pypfopt EfficientFrontier.max_quadratic_utility) on filtered
   tickers; expected returns/covariance from TRAIN window; risk_aversion grid
   selected on TRAIN Sharpe. L2 regularizer not exposed by pypfopt 1.6 MQU
   (DNA gap; variant candidate).
6. Rebalance every `rebalance_days` trading days; weights held between.

v0 simplifications (documented): KMeans-seeded GMM init skipped (DNA quirk);
long-only weights; coarse risk_aversion grid; tickers without train history
are excluded from the portfolio.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from hmmlearn.hmm import GMMHMM

from .. import metrics


def features(ohlc: dict, tickers: list) -> dict:
    """{ticker: DataFrame(CO, HO, OL)} from daily OHLC."""
    o, h, l, c = (ohlc[k] for k in ("Open", "High", "Low", "Close"))
    out = {}
    for t in tickers:
        oo, hh, ll, cc = o[t], h[t], l[t], c[t]
        out[t] = pd.DataFrame({"CO": (cc - oo) / oo, "HO": (hh - oo) / oo,
                               "OL": (oo - ll) / oo})
    return out


def _hysteresis(dec: pd.Series, n: int) -> pd.Series:
    """A decision only sticks after n consecutive days in the new state;
    single-day flicker is discarded (turnover reducer). Causal."""
    if n <= 1 or len(dec) == 0:
        return dec
    vals = dec.tolist()
    out, cur, cand, cnt = [vals[0]], vals[0], None, 0
    for v in vals[1:]:
        if v == cur:
            cand, cnt = None, 0
        elif v == cand:
            cnt += 1
            if cnt >= n:
                cur, cand, cnt = v, None, 0
        else:
            cand, cnt = v, 1
        out.append(cur)
    return pd.Series(out, index=dec.index)


def fit_hmms(ohlc: dict, tickers: list, train_dates, logret,
             n_states: int = 4, hyst_days: int = 1):
    """Per-ticker GMMHMM on train features. Returns (decisions, state_map).
    decisions: {ticker: Series(decision over test dates)}; state_map for diag."""
    feats = features(ohlc, tickers)
    decisions, state_map = {}, {}
    for i, t in enumerate(tickers):
        if (i + 1) % 50 == 0:
            print(f"  hmm fits: {i + 1}/{len(tickers)} ({len(decisions)} ok)", flush=True)
        f = feats[t]
        ftr = f.loc[f.index.isin(train_dates)].dropna()
        if len(ftr) < 50:
            continue
        model = GMMHMM(n_components=n_states, n_iter=100, random_state=1701)
        try:
            model.fit(ftr.values)
        except Exception:
            continue
        fte = f.loc[~f.index.isin(train_dates)].dropna()
        if fte.empty:
            continue
        try:
            te_states = model.predict(fte.values)
            tr_states = model.predict(ftr.values)
        except Exception:
            continue
        # train per-state cumulative log-returns -> decision map (DNA thresholds)
        lr = logret[t].reindex(ftr.index)
        cum = {s: float(np.nansum(lr.values[tr_states == s])) if (tr_states == s).any() else 0.0
               for s in range(n_states)}
        smap = {s: ("buy" if cum[s] > 1.1 else "sell" if cum[s] <= 0.9 else "hold")
                for s in range(n_states)}
        state_map[t] = (cum, smap)
        # decisions on both segments: train predictions are in-sample (the
        # original strategy decided over its whole history); needed so the
        # trailing universe filter and ra selection work on train dates.
        dec_tr = pd.Series([smap[s] for s in tr_states], index=ftr.index)
        dec_te = pd.Series([smap[s] for s in te_states], index=fte.index)
        decisions[t] = _hysteresis(pd.concat([dec_tr, dec_te]).sort_index(), hyst_days)
    return decisions, state_map


def _mqu_weights(dec_panel, close, mu, cov, rb, tickers, fw, thresh, ra,
                max_trail_ret=None, trail_lookback=126):
    """One rebalance point: trailing buy filter (+ optional parabola guard)
    -> long-only MQU weights."""
    from pypfopt import EfficientFrontier
    trail = dec_panel.iloc[max(0, rb - fw):rb]
    buy_freq = (trail == "buy").sum() / max(1, len(trail))
    keep = [t for t in tickers
            if buy_freq.get(t, 0.0) >= thresh
            and pd.notna(mu.get(t, np.nan))
            and pd.notna(close[t].iloc[max(0, rb - 1)])]
    if max_trail_ret is not None and rb - 1 - trail_lookback >= 0:
        keep = [t for t in keep
                if close[t].iloc[rb - 1] / close[t].iloc[rb - 1 - trail_lookback] - 1
                <= max_trail_ret]
    if len(keep) < 2:
        return pd.Series(0.0, index=tickers)
    m = mu[keep]
    ef = EfficientFrontier(m, cov.loc[keep, keep], weight_bounds=(0, 1))
    try:
        w = ef.max_quadratic_utility(risk_aversion=ra)
    except Exception:
        return pd.Series(0.0, index=tickers)
    return pd.Series({t: w.get(t, 0.0) for t in tickers})


def fit_decision_bundle(ohlc: dict, tickers: list, train_dates,
                        n_states: int = 4, hyst_days: int = 1) -> dict:
    """Fit per-ticker GMMHMMs and assemble everything the weight-building step
    needs. This is the expensive part (the HMM fits) and is cadence-independent:
    rebalance_days / filter params / risk_aversion grid are NOT used here, so one
    bundle can be reused across many rebalance cadences. Returns a dict bundle
    consumed by build_weights_from_bundle."""
    dates = ohlc["Close"].index
    close = ohlc["Close"][tickers]
    ret = close.pct_change()
    logret = np.log1p(ret)

    decisions, state_map = fit_hmms(ohlc, tickers, train_dates, logret, n_states,
                                    hyst_days=hyst_days)

    dec_panel = pd.DataFrame("hold", index=dates, columns=tickers)
    for t, dec in decisions.items():
        dec_panel.loc[dec.index, t] = dec.values

    mu = ret.loc[ret.index.isin(train_dates)].mean()
    cov = ret.loc[ret.index.isin(train_dates)].cov()

    return {"dec_panel": dec_panel, "mu": mu, "cov": cov, "state_map": state_map,
            "close": close, "ret": ret, "dates": dates, "tickers": tickers,
            "train_dates": train_dates}


def build_weights_from_bundle(bundle: dict, rebalance_days: int = 21,
                              filter_window: int = 28, buy_freq_thresh: float = 0.90,
                              ra_grid=(0.01, 0.1, 0.5),
                              max_trail_ret: float = None, trail_lookback: int = 126
                              ) -> tuple[pd.DataFrame, dict]:
    """Rebuild weights from a pre-fitted decision bundle at one rebalance cadence.
    Cheap (no HMM fits): the bundle is cadence-independent, so this can be called
    repeatedly per bundle to sweep rebalance_days. Train portion is in-sample
    (optimistic) — report both segments."""
    dec_panel = bundle["dec_panel"]
    mu, cov = bundle["mu"], bundle["cov"]
    close, ret, dates = bundle["close"], bundle["ret"], bundle["dates"]
    tickers = bundle["tickers"]
    train_dates, state_map = bundle["train_dates"], bundle["state_map"]

    n = len(dates)
    rebal = list(range(rebalance_days, n, rebalance_days))
    train_set = set(train_dates)

    def _apply(rebal_idx, ra):
        w = pd.DataFrame(0.0, index=dates, columns=tickers)
        for rb in rebal_idx:
            w.iloc[rb:] = _mqu_weights(dec_panel, close, mu, cov, rb, tickers,
                                       filter_window, buy_freq_thresh, ra,
                                       max_trail_ret=max_trail_ret,
                                       trail_lookback=trail_lookback)
        return w

    # select risk_aversion on TRAIN Sharpe (replay train rebalance points)
    train_rebal = [i for i in rebal if dates[i] in train_set]
    best_ra, best_sharpe = ra_grid[0], -np.inf
    for ra in ra_grid:
        w_tr = _apply(train_rebal, ra)
        sh = metrics.sharpe(metrics.portfolio_returns(w_tr, ret).loc[lambda s: s.index.isin(train_set)])
        if sh > best_sharpe:
            best_ra, best_sharpe = ra, sh

    weights = _apply(rebal, best_ra)
    diag = {"state_map": state_map, "chosen_risk_aversion": best_ra,
            "n_fitted": len(state_map), "n_tickers": len(tickers)}
    return weights, diag


def build_weights(ohlc: dict, tickers: list, train_dates,
                  rebalance_days: int = 21, filter_window: int = 28,
                  buy_freq_thresh: float = 0.90, ra_grid=(0.01, 0.1, 0.5),
                  n_states: int = 4, hyst_days: int = 1,
                  max_trail_ret: float = None, trail_lookback: int = 126
                  ) -> tuple[pd.DataFrame, dict]:
    """Fit on train, produce weights over the full timeline.
    Train portion is in-sample (optimistic) — report both segments.

    Thin wrapper over fit_decision_bundle + build_weights_from_bundle, kept for
    backward compatibility with existing callers."""
    bundle = fit_decision_bundle(ohlc, tickers, train_dates, n_states, hyst_days)
    return build_weights_from_bundle(bundle, rebalance_days, filter_window,
                                     buy_freq_thresh, ra_grid, max_trail_ret,
                                     trail_lookback)