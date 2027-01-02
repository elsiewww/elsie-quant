"""Paper-derived ETF / cross-asset / leveraged-ETF strategies and their gate.

Every strategy is a function returning daily target weights (decided at day t's close,
earning day t+1's close-to-close return). Leveraged sleeves use a synthetic L-times
version of the underlying (daily reset, financing at BIL, drag calibrated to real
TQQQ/UPRO in backtest/leverage/REPORT.md), so 2010-2022 training is not limited by
when TQQQ/UPRO launched.

Gate (config/settings.json "strategy_gates"), training period only decides pass/fail:
  1. CAGR > SPY CAGR and Sharpe > SPY Sharpe, net of costs.
  2. Max drawdown no worse than the cap.
  3. Block-bootstrap probability that Sharpe beats SPY's >= min_boot_prob, where the
     bar rises with the number of strategies ever tested (multiple testing).
  4. Family robustness: >= min_family_share of the family's parameter variants also
     beat SPY's Sharpe (one lucky parameter set does not count).
Validation (2023-2026) only sets the status: validated if it beats SPY there on CAGR
and Sharpe, else probation. Every variant is tested once and logged in
state/strategies/registry.csv.

usage: python -m quantlab.strategies            # run everything, write report
       python -m quantlab.strategies --only vrp  # one family
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import date

import numpy as np
import pandas as pd

from .data import ROOT

ETF_FILE = os.path.join(ROOT, "data", "etf_prices.csv.gz")
RESEARCH_FILE = os.path.join(ROOT, "data", "research_etfs.csv.gz")   # wider research universe, optional
OUT = os.path.join(ROOT, "state", "strategies")
REPORT = os.path.join(ROOT, "reports", "STRATEGIES.md")
COST = 5 / 1e4           # per unit of one-way turnover
DRAG = 0.019 / 252       # extra daily drag of a 3x fund beyond L*r - (L-1)*cash (calibrated)
SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]


def settings():
    with open(os.path.join(ROOT, "config", "settings.json")) as f:
        s = json.load(f)
    g = s.get("strategy_gates", {})
    return s["train"], s["validate"], {
        "max_dd": g.get("max_dd", 0.60),
        "min_boot_prob": g.get("min_boot_prob", 0.90),
        "min_family_share": g.get("min_family_share", 0.6),
        "trials_penalty": g.get("trials_penalty", 0.02),
    }


# ---------- data ----------
def load():
    d = pd.read_csv(ETF_FILE, parse_dates=["date"])
    if os.path.exists(RESEARCH_FILE):
        x = pd.read_csv(RESEARCH_FILE, parse_dates=["date"])
        d = pd.concat([d, x[~x["ticker"].isin(d["ticker"].unique())]], ignore_index=True)
    close = d.pivot(index="date", columns="ticker", values="close").sort_index()
    opn = d.pivot(index="date", columns="ticker", values="open").sort_index()
    return close, opn


class Mkt:
    def __init__(self):
        close, opn = load()
        # ^VIX prints on some exchange holidays; drop days with no SPY close so returns
        # are not NaN on the holiday and the day after (found 2026-12-28).
        keep = close["SPY"].notna()
        self.close, self.open = close[keep], opn[keep]
        self.vix = self.close["^VIX"].ffill()
        self.ret = self.close.drop(columns=["^VIX"]).pct_change()
        self.cash = self.ret["BIL"].fillna(0)
        self.idx = self.ret.index

    def lev(self, t, L):
        """Synthetic daily-reset L-times return of ticker t."""
        r = self.ret[t]
        if L == 1:
            return r
        return L * r - (L - 1) * self.cash - DRAG * (L / 3)


# ---------- engine ----------
def run_weights(m: Mkt, w: pd.DataFrame, rets: dict[str, pd.Series], cost=COST):
    """w: columns = sleeve names; rets: sleeve -> daily return series. Weight at t earns t+1."""
    w = w.reindex(m.idx).ffill().fillna(0)
    R = pd.DataFrame({k: rets[k] for k in w.columns}).reindex(m.idx).fillna(0)
    held = w.shift(1).fillna(0)
    gross = (held * R).sum(axis=1)
    rest = 1 - held.sum(axis=1)               # unallocated in cash (BIL); negative = borrowed at cash
    gross = gross + rest * m.cash
    turn = w.diff().abs().sum(axis=1).fillna(0).shift(1).fillna(0)
    return gross - turn * cost, turn


def stats(r: pd.Series):
    r = r.dropna()
    if len(r) < 60:
        return dict(cagr=np.nan, sharpe=np.nan, mdd=np.nan, vol=np.nan)
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    vol = r.std() * math.sqrt(252)
    sharpe = r.mean() / r.std() * math.sqrt(252) if r.std() > 0 else 0
    mdd = (eq / eq.cummax() - 1).min()
    return dict(cagr=cagr, sharpe=sharpe, mdd=mdd, vol=vol)


def boot_prob(r, b, n=400, block=21, seed=7):
    """Stationary-block bootstrap P(Sharpe(r) > Sharpe(b)) on paired daily returns."""
    x = np.column_stack([r.values, b.values])
    x = x[~np.isnan(x).any(axis=1)]
    T = len(x)
    rng = np.random.default_rng(seed)
    wins = 0
    for _ in range(n):
        idx = np.empty(T, dtype=int)
        i = 0
        while i < T:
            s = rng.integers(T)
            k = min(block, T - i)
            idx[i:i + k] = (np.arange(s, s + k)) % T
            i += k
        y = x[idx]
        sr = y.mean(0) / y.std(0)
        wins += sr[0] > sr[1]
    return wins / n


# ---------- strategies (each returns weights DataFrame + sleeve returns) ----------
def sma(s, n):
    return s.rolling(n).mean()


def s_buyhold(m, t="SPY", L=1):
    k = f"{t}x{L}"
    return pd.DataFrame({k: 1.0}, index=m.idx), {k: m.lev(t, L)}


def s_trend(m, t="QQQ", L=3, n=200, sig=None):
    """Faber (2007) / Gayed-Bilello (2016) 'Leverage for the long run': hold L-x when
    the underlying is above its n-day SMA, else cash. Incumbent of the aggr book."""
    sig = sig or t
    up = (m.close[sig] > sma(m.close[sig], n)).astype(float)
    k = f"{t}x{L}"
    return pd.DataFrame({k: up}), {k: m.lev(t, L)}


def s_vrp(m, t="SPY", L=3, rv_n=10, iv_n=60, trend_n=None):
    """Quantpedia 2025 'Leveraged ETFs in low-volatility environments': hold 3x when the
    n-day average VIX (lagged 1 day) is above realized vol (variance risk premium
    positive), else cash. Optional trend filter."""
    rv = m.ret[t].rolling(rv_n).std() * math.sqrt(252) * 100
    iv = m.vix.shift(1).rolling(iv_n).mean()
    on = (iv > rv)
    if trend_n:
        on &= m.close[t] > sma(m.close[t], trend_n)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on.astype(float)}), {k: m.lev(t, L)}


def s_volmanaged(m, t="SPY", L=3, target=0.45, n=20, trend_n=200):
    """Moreira & Muir (2017) volatility-managed portfolios: exposure = target / realized
    vol, capped at L, optional trend filter. Exposure above 1 is borrowed at the cash rate
    plus the leveraged-fund drag."""
    rv = m.ret[t].rolling(n).std() * math.sqrt(252)
    e = (target / rv).clip(upper=L)
    if trend_n:
        e = e.where(m.close[t] > sma(m.close[t], trend_n), 0.0)
    k = f"{t}_vm"
    return pd.DataFrame({k: e}), {k: m.ret[t] - DRAG * (e.shift(1).fillna(0) - 1).clip(lower=0) / 2}


def s_tsmom(m, universe=("SPY", "QQQ", "IWM", "TLT", "IEF", "GLD", "HYG"), lb=252, target=0.10,
            gross_cap=2.0, L=1):
    """Moskowitz, Ooi & Pedersen (2012) time-series momentum, long-only version: each
    asset with positive lb-day return gets weight target/vol_i / N, rebalanced monthly."""
    me = m.close.index.to_series().groupby(m.close.index.to_period("M")).max()
    W = {}
    for t in universe:
        mom = m.close[t].pct_change(lb)
        vol = m.ret[t].rolling(63).std() * math.sqrt(252)
        W[t] = ((mom > 0) * (target / vol) / len(universe))
    w = pd.DataFrame(W)
    w = w.loc[w.index.isin(me.values)]
    s = w.sum(axis=1)
    w = w.div(np.maximum(s / gross_cap, 1), axis=0)
    rets = {t: m.lev(t, L) if L > 1 else m.ret[t] for t in universe}
    return w.reindex(m.idx).ffill(), rets


def s_sector_mom(m, top=3, lb=252, skip=0, trend_n=200, L=1):
    """Moskowitz & Grinblatt (1999) / Faber sector rotation: monthly, hold top-k sectors
    by lb-day return (skip most recent days), only when SPY above trend, else cash."""
    me = m.close.index.to_series().groupby(m.close.index.to_period("M")).max().values
    px = m.close[SECTORS]
    mom = px.shift(skip) / px.shift(lb) - 1
    rank = mom.rank(axis=1, ascending=False)
    w = (rank <= top).astype(float) / top
    if trend_n:
        w = w.mul((m.close["SPY"] > sma(m.close["SPY"], trend_n)).astype(float), axis=0)
    w = w.loc[w.index.isin(me)].reindex(m.idx).ffill()
    rets = {t: m.lev(t, L) for t in SECTORS}
    return w, rets


def _tdom(idx):
    """trading day of month (1-based) and days-to-month-end (1 = last day)."""
    s = pd.Series(1, index=idx)
    per = idx.to_period("M")
    fwd = s.groupby(per).cumsum()
    back = s[::-1].groupby(per[::-1]).cumsum()[::-1]
    return fwd, back


def s_tom(m, t="SPY", L=3, before=1, after=3):
    """Turn of the month (Lakonishok & Smidt 1988; McConnell & Xu 2008): hold the last
    `before` days of a month and first `after` days of the next, else cash. Weight at t
    earns t+1, so to hold day D we set weight on D-1."""
    fwd, back = _tdom(m.idx)
    hold = (back <= before) | (fwd <= after)
    k = f"{t}x{L}"
    w = pd.Series(hold.astype(float).values, index=m.idx).shift(-1).fillna(0)
    return pd.DataFrame({k: w}), {k: m.lev(t, L)}


def s_sector_intramonth(m, top=3, lb=252):
    """Quantpedia 2026 'Sectoral intramonth momentum cycle', long-only: hold the top-3
    12-month sectors from D-10 to D-5 (by month-end rank of the previous month), and the
    bottom-3 losers from D+1 to D+3 (reversal), cash otherwise."""
    fwd, back = _tdom(m.idx)
    px = m.close[SECTORS]
    mom = px / px.shift(lb) - 1
    last = (back == 1).values
    rank_me = mom.rank(axis=1, ascending=False)[last].reindex(m.idx).ffill()
    win = (rank_me <= top).astype(float) / top
    lose = (rank_me > len(SECTORS) - top).astype(float) / top
    # days-to-end 10..5 hold winners (rank from the previous month-end, via ffill);
    # trading days 2..4 of the month = returns of D+1..D+3 after the new month-end rank
    hold_w = pd.Series(((back >= 5) & (back <= 10)).values.astype(float), index=m.idx)
    hold_l = pd.Series(((fwd >= 2) & (fwd <= 4)).values.astype(float), index=m.idx)
    w = win.mul(hold_w, axis=0) + lose.mul(hold_l, axis=0)
    w = w.shift(-1).fillna(0)
    return w, {t: m.ret[t] for t in SECTORS}


def s_overnight(m, t="SPY"):
    """Overnight drift (Cliff, Cooper & Gulen 2008; Lou, Polk & Skouras 2019): own the
    ETF close->open only, every day (two trades a day, charged here)."""
    on = m.open[t] / m.close[t].shift(1) - 1
    k = f"{t}_night"
    return pd.DataFrame({k: 1.0}, index=m.idx), {k: on - 2 * COST - m.cash}


def s_dualmom(m, risky=("SPY", "QQQ", "IWM"), safe="IEF", lb=252, L=1):
    """Antonacci (2014) dual momentum: hold the best risky asset if its lb return beats
    cash, else the safe asset. Monthly."""
    me = m.close.index.to_series().groupby(m.close.index.to_period("M")).max().values
    mom = pd.DataFrame({t: m.close[t].pct_change(lb) for t in risky})
    cashm = m.close["BIL"].pct_change(lb)
    best = mom.fillna(-9).idxmax(axis=1)
    W = pd.DataFrame(0.0, index=m.idx, columns=list(risky) + [safe])
    ok = mom.max(axis=1) > cashm
    for t in risky:
        W[t] = ((best == t) & ok).astype(float)
    W[safe] = (~ok & mom.notna().all(axis=1)).astype(float)
    W = W.loc[W.index.isin(me)].reindex(m.idx).ffill()
    rets = {t: (m.lev(t, L) if t != safe else m.ret[t]) for t in W.columns}
    return W, rets


def s_hfea(m, L=3, eq=0.55, trend_n=None):
    """'HFEA' risk-parity of 3x stocks + 3x long bonds (UPRO/TMF, Bogleheads 2019),
    monthly rebalance; optional trend filter on SPY (stocks to cash when below)."""
    me = m.close.index.to_series().groupby(m.close.index.to_period("M")).max().values
    w = pd.DataFrame({"SPYx": eq, "TLTx": 1 - eq}, index=m.idx)
    if trend_n:
        up = (m.close["SPY"] > sma(m.close["SPY"], trend_n)).astype(float)
        w["SPYx"] = eq * up
    w = w.loc[w.index.isin(me)].reindex(m.idx).ffill()
    return w, {"SPYx": m.lev("SPY", L), "TLTx": m.lev("TLT", L)}


def s_autocorr(m, t="QQQ", L=3, n=60, trend_n=200):
    """Hsieh, Chang & Chen (2025, arXiv 2504.20116): leveraged ETFs gain when returns are
    positively autocorrelated. Hold L-x when trailing n-day lag-1 autocorrelation > 0
    (and above trend), else 1x when above trend, else cash."""
    ac = m.ret[t].rolling(n).apply(lambda x: pd.Series(x).autocorr(), raw=True)
    up = m.close[t] > sma(m.close[t], trend_n)
    hi = (ac > 0) & up
    lo = (~(ac > 0)) & up
    return (pd.DataFrame({"L": hi.astype(float), "one": lo.astype(float)}),
            {"L": m.lev(t, L), "one": m.ret[t]})


def s_vixband(m, t="QQQ", L=3, vmax=20, trend_n=200):
    """VIX regime filter: hold L-x only when VIX < vmax and above trend; 1x when above
    trend but VIX high; cash below trend."""
    up = m.close[t] > sma(m.close[t], trend_n)
    calm = m.vix < vmax
    return (pd.DataFrame({"L": (up & calm).astype(float), "one": (up & ~calm).astype(float)}),
            {"L": m.lev(t, L), "one": m.ret[t]})


def s_vrp_vm(m, t="QQQ", L=3, target=0.30, rv_n=20, iv_n=10):
    """Combination of the VRP gate (Quantpedia 2025) and volatility management (Moreira &
    Muir 2017): exposure = min(L, target / realized vol) while average VIX > realized
    vol, else cash."""
    rv = m.ret[t].rolling(rv_n).std() * math.sqrt(252)
    iv = m.vix.shift(1).rolling(iv_n).mean() / 100
    e = (target / rv).clip(upper=L).where(iv > rv, 0.0)
    k = f"{t}_vm"
    return pd.DataFrame({k: e}), {k: m.ret[t] - DRAG * (e.shift(1).fillna(0) - 1).clip(lower=0) / 2}


def s_credit_gate(m, t="QQQ", L=3, n=50, trend_n=200):
    """Credit-relief gate (in the spirit of Xiong 2026, arXiv 2607.06117, and the
    'credit leads equity' literature): hold L-x only when HYG/IEF is above its n-day
    average and the underlying is above its trend; 1x when only the trend agrees."""
    cr = m.close["HYG"] / m.close["IEF"]
    ok = cr > sma(cr, n)
    up = m.close[t] > sma(m.close[t], trend_n) if trend_n else pd.Series(True, index=m.idx)
    return (pd.DataFrame({"L": (ok & up).astype(float), "one": (~ok & up).astype(float)}),
            {"L": m.lev(t, L), "one": m.ret[t]})


def s_ensemble(m, t="QQQ", L=3):
    """Signal diversification: equal-weight the exposures of trend(200), VRP gate and
    vol-managed sleeves, so no single parameter choice decides the position."""
    up = (m.close[t] > sma(m.close[t], 200)).astype(float) * L
    rv10 = m.ret[t].rolling(10).std() * math.sqrt(252) * 100
    vrp = (m.vix.shift(1).rolling(60).mean() > rv10).astype(float) * L
    rv20 = m.ret[t].rolling(20).std() * math.sqrt(252)
    vm = (0.30 / rv20).clip(upper=L)
    e = (up + vrp + vm) / 3
    k = f"{t}_ens"
    return pd.DataFrame({k: e}), {k: m.ret[t] - DRAG * (e.shift(1).fillna(0) - 1).clip(lower=0) / 2}


def _month_ends(m):
    return m.close.index.to_series().groupby(m.close.index.to_period("M")).max().values


def s_xasset(m, t="SPY", bond="TLT", lb=252, L=3):
    """Pitkajarvi, Suominen & Vaittinen (2020, JFE) cross-asset time-series momentum:
    hold equities only when both the equity and the bond lb-day excess returns are
    positive; hold bonds when bonds are up and equities down; else cash. Monthly."""
    ex = lambda x: m.close[x].pct_change(lb) - m.close["BIL"].pct_change(lb)
    eq, bd = ex(t), ex(bond)
    w = pd.DataFrame({"EQ": ((eq > 0) & (bd > 0)).astype(float), "BD": ((bd > 0) & (eq <= 0)).astype(float)})
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill()
    return w, {"EQ": m.lev(t, L), "BD": m.ret[bond]}


def s_corr_stress(m, t="SPY", L=3, fast=21, slow=126, thr=0.10):
    """Quantpedia 2026 'Correlation acceleration': average pairwise correlation of the
    sector ETFs over `fast` days rising more than `thr` above its `slow`-day level flags
    market stress -> cash; otherwise hold L-x."""
    r = m.ret[SECTORS]
    def avgc(n):
        c = r.rolling(n).corr()
        k = len(SECTORS)
        return c.groupby(level=0).apply(lambda x: (x.values.sum() - k) / (k * (k - 1)))
    acc = avgc(fast) - avgc(slow)
    k = f"{t}x{L}"
    return pd.DataFrame({k: (acc <= thr).astype(float)}), {k: m.lev(t, L)}


def s_vix_spike(m, t="SPY", L=3, k=1.3, n=10, hold=10):
    """Buy-the-panic (Connors & Alvarez 2009; Whaley 2000 'fear gauge' mean reversion):
    1x normally, L-x for `hold` days after VIX closes above k x its n-day average."""
    spike = m.vix > k * m.vix.rolling(n).mean()
    on = spike.astype(float).rolling(hold, min_periods=1).max() > 0
    return (pd.DataFrame({"L": on.astype(float), "one": (~on).astype(float)}),
            {"L": m.lev(t, L), "one": m.ret[t]})


def s_halloween(m, t="SPY", L=3, summer=0.0):
    """Bouman & Jacobsen (2002, AER) 'Sell in May': hold L-x November-April, `summer`
    x the underlying May-October (0 = cash)."""
    mo = pd.Series(m.idx.month, index=m.idx)
    win = mo.isin([11, 12, 1, 2, 3, 4]).astype(float)
    nxt = win.shift(-1).fillna(win)          # weight at t earns t+1
    return (pd.DataFrame({"L": nxt, "one": (1 - nxt) * summer}),
            {"L": m.lev(t, L), "one": m.ret[t]})


def s_breadth(m, t="SPY", L=3, n=200, mode="scale", thr=0.6):
    """Sector breadth (Zweig 1986 breadth thrust; Alpha Architect 2014 'Breadth thrust
    signals and stock market returns'): share of the nine sector ETFs above their n-day
    SMA. 'scale': exposure = L x share. 'gate': L-x when share >= thr, else cash."""
    px = m.close[SECTORS]
    share = (px > px.rolling(n).mean()).sum(axis=1) / len(SECTORS)
    e = L * share if mode == "scale" else L * (share >= thr).astype(float)
    k = f"{t}_br"
    return pd.DataFrame({k: e}), {k: m.ret[t] - DRAG * (e.shift(1).fillna(0) - 1).clip(lower=0) / 2}


def s_beta_rotation(m, t="SPY", L=3, lb=20, defensive="BIL"):
    """Gayed (2014, Dow Award) 'An intermarket approach to beta rotation': when
    utilities (XLU) beat the market over the last lb days, rotate to the defensive asset;
    otherwise hold L-x equities. Rebalanced weekly (Fridays)."""
    rel = m.close["XLU"].pct_change(lb) - m.close[t].pct_change(lb)
    risk_on = (rel <= 0).astype(float)
    fri = m.idx.dayofweek == 4
    on = risk_on.where(fri).ffill().fillna(0)
    w = pd.DataFrame({"EQ": on, "DEF": 1 - on})
    return w, {"EQ": m.lev(t, L), "DEF": m.ret[defensive]}


def s_timing_ens(m, t="SPY", L=2):
    """Pre-specified combination (chosen 12-16 before testing): equal-weight the on/off
    signals of four weakly correlated timing rules (trend 200d, VRP 10/60, correlation
    stress 0.10, utilities beta rotation) and hold that fraction of L-x. The literature
    (Out-of-Sample Alphas, ASU 2025) finds combinations of many signals survive OOS
    better than single anomalies."""
    sigs = [s_trend(m, t=t, L=1, n=200)[0].iloc[:, 0],
            s_vrp(m, t=t, L=1, rv_n=10, iv_n=60)[0].iloc[:, 0],
            s_corr_stress(m, t=t, L=1, thr=0.10)[0].iloc[:, 0],
            s_beta_rotation(m, t=t, L=1)[0]["EQ"]]
    e = pd.concat(sigs, axis=1).reindex(m.idx).fillna(0).mean(axis=1)
    k = f"{t}x{L}"
    return pd.DataFrame({k: e}), {k: m.lev(t, L)}


BROAD = ("SPY", "QQQ", "IWM", "EFA", "EEM", "EWJ", "VGK", "VNQ", "TLT", "IEF", "LQD", "HYG", "TIP",
         "EMB", "GLD", "SLV", "DBC", "USO", "DBA", "UUP", "FXE", "FXY", "XLE", "XLK", "XLV", "XLU")


def s_mtsmom(m, lb=252, target=0.10, L=1, gross_cap=2.0):
    """Moskowitz-Ooi-Pedersen (2012) / Pitkajarvi et al. (2020) applied to a broad ETF
    universe (26 equity, bond, credit, commodity and FX ETFs): long-only, each asset
    with positive lb-day return gets inverse-vol weight, the book is scaled to `target`
    annual vol (63-day estimate) and run at L-x."""
    u = [t for t in BROAD if t in m.close]
    me = _month_ends(m)
    mom = m.close[u].pct_change(lb)
    vol = m.ret[u].rolling(63).std() * math.sqrt(252)
    raw = ((mom > 0).astype(float) / vol).where(mom.notna(), 0).fillna(0)
    w = raw.div(raw.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    pv = (w.shift(1) * m.ret[u]).sum(axis=1).rolling(63).std() * math.sqrt(252)
    scale = (target / pv).clip(upper=gross_cap).fillna(0)
    w = w.mul(scale, axis=0)
    w = w.loc[w.index.isin(me)]
    return w.reindex(m.idx).ffill().fillna(0), {t: m.lev(t, L) for t in u}


def _m13612(m, u):
    me = pd.Index(_month_ends(m))
    c = m.close[u].loc[me]
    return (12 * c.pct_change(1) + 4 * c.pct_change(3) + 2 * c.pct_change(6) + c.pct_change(12)), me


def s_vaa(m, top=2, B=4, L=1):
    """Keller & Keuning (2017) Vigilant Asset Allocation, G12 universe: 13612W momentum;
    each offensive asset with negative momentum moves 1/B of the book to the best
    defensive asset (SHY/IEF/LQD); the rest goes equally to the top `top` offensive."""
    off = ["SPY", "IWM", "QQQ", "VGK", "EWJ", "EEM", "VNQ", "DBC", "GLD", "TLT", "HYG", "LQD"]
    dfn = ["SHY", "IEF", "LQD"]
    mo, me = _m13612(m, off)
    md, _ = _m13612(m, dfn)
    rows = {}
    for d in me[13:]:
        o, q = mo.loc[d].dropna(), md.loc[d].dropna()
        if len(o) < len(off):
            continue
        bad = int((o <= 0).sum())
        cf = min(1.0, bad / B)
        w = pd.Series(0.0, index=off + ["SHY", "IEF"])
        for t in o.sort_values(ascending=False).index[:top]:
            w[t] += (1 - cf) / top
        w[q.idxmax()] += cf
        rows[d] = w
    w = pd.DataFrame(rows).T
    return w.reindex(m.idx).ffill().fillna(0), {t: m.lev(t, L) for t in w.columns}


def s_daa(m, top=6, L=1):
    """Keller & Keuning (2018) Defensive Asset Allocation: canary assets EEM and AGG
    (13612W). Both bad -> all in the best of SHY/IEF/LQD; one bad -> half; else the top
    `top` of the G12 risky universe equally."""
    risky = ["SPY", "IWM", "QQQ", "VGK", "EWJ", "EEM", "VNQ", "DBC", "GLD", "TLT", "HYG", "LQD"]
    mr, me = _m13612(m, risky)
    mc, _ = _m13612(m, ["EEM", "AGG"])
    md, _ = _m13612(m, ["SHY", "IEF", "LQD"])
    rows = {}
    for d in me[13:]:
        r, c, q = mr.loc[d].dropna(), mc.loc[d].dropna(), md.loc[d].dropna()
        if len(r) < len(risky) or len(c) < 2 or q.empty:
            continue
        cf = (c <= 0).sum() / 2
        w = pd.Series(0.0, index=risky + ["SHY", "IEF"])
        for t in r.sort_values(ascending=False).index[:top]:
            w[t] += (1 - cf) / top
        w[q.idxmax()] += cf
        rows[d] = w
    w = pd.DataFrame(rows).T
    return w.reindex(m.idx).ffill().fillna(0), {t: m.lev(t, L) for t in w.columns}


def _rsi(c, n):
    d = c.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / n).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n).mean()
    return 100 - 100 / (1 + up / dn)


def s_rsi2(m, t="SPY", L=3, lo=10, trend_n=200):
    """Connors & Alvarez (2009) RSI(2), the most common rule in open-source strategy repos
    (e.g. je-suis-tm/quant-trading): above the trend SMA, buy L-x when RSI(2) < lo and
    exit when the close is above its 5-day SMA."""
    c = m.close[t]
    entry = (_rsi(c, 2) < lo) & (c > sma(c, trend_n))
    exit_ = c > sma(c, 5)
    pos, on = [], 0.0
    for e, x in zip(entry.values, exit_.values):
        on = 1.0 if e else (0.0 if x else on)
        pos.append(on)
    k = f"{t}x{L}"
    return pd.DataFrame({k: pd.Series(pos, index=c.index)}), {k: m.lev(t, L)}


def s_macd(m, t="SPY", L=3, fast=12, slow=26, sig=9):
    """MACD crossover (Appel 1979), the other staple of open-source repos: hold L-x when
    the MACD line is above its signal line, else cash."""
    c = m.close[t]
    mac = c.ewm(span=fast).mean() - c.ewm(span=slow).mean()
    k = f"{t}x{L}"
    return pd.DataFrame({k: (mac > mac.ewm(span=sig).mean()).astype(float)}), {k: m.lev(t, L)}


def s_quarter_month(m, t="SPY", L=2, comp=2):
    """Quantpedia (2026-12-04) 'Earnings-calendar seasonality in SPY': month-of-quarter
    rules, long-only, monthly. Composite 2: own M1 (Jan/Apr/Jul/Oct, earnings season)
    always, own M2 only if this quarter's M1 return was positive, never M3. Composite 4
    adds December when November was positive. Else cash."""
    c = m.close[t]
    me = pd.Index(_month_ends(m))
    mr = c.loc[me].pct_change()            # return of the month ending at each month-end
    rows = {}
    for i, d in enumerate(me[:-1]):
        nxt = me[i + 1]                    # month to be held, decided at close d
        pos = (nxt.month - 1) % 3          # 0=M1, 1=M2, 2=M3
        prev = mr.iloc[i]
        if pos == 0:
            on = 1.0
        elif pos == 1:
            on = float(prev > 0)
        else:
            on = float(comp == 4 and nxt.month == 12 and prev > 0)
        rows[d] = on
    w = pd.Series(rows)
    k = f"{t}x{L}"
    return pd.DataFrame({k: w}).reindex(m.idx).ffill().fillna(0), {k: m.lev(t, L)}


def s_vixm_rsi(m, t="SPY", L=1, n=6, thr=80, w=0.5):
    """Quantpedia (2026-12-16) 'Timing volatility with RSI': hold t continuously; when
    RSI(n) of VIXM (mid-term VIX futures ETF) crosses up through thr, add a one-day long
    VIXM position of weight w. Thresholds/lookbacks are the paper's two best (in-sample
    to them)."""
    v = m.close["VIXM"]
    r = _rsi(v, n)
    sig = ((r >= thr) & (r.shift(1) < thr)).astype(float).fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: pd.Series(1.0, index=m.idx), "VIXM": sig * w}), {k: m.lev(t, L), "VIXM": m.ret["VIXM"]}


def s_factor_mom(m, top=2, lb=252, L=1, trend_n=200):
    """Gupta & Kelly (2019) / Arnott et al. (2023) factor momentum on factor ETFs: each
    month hold the top `top` of MTUM, VLUE, QUAL, USMV, SIZE, SPY by lb-day return (only
    those above their trend SMA; the rest in cash), at L-x. Factor ETFs start 2013, so
    training is 2014-2022."""
    u = [t for t in ("MTUM", "VLUE", "QUAL", "USMV", "SIZE", "SPY") if t in m.close]
    mom = m.close[u].pct_change(lb)
    up = m.close[u] > m.close[u].rolling(trend_n).mean()
    rk = mom.rank(axis=1, ascending=False)
    w = ((rk <= top) & up).astype(float) / top
    w = w.where(mom.notna(), 0)
    w = w.loc[w.index.isin(_month_ends(m))]
    return w.reindex(m.idx).ffill().fillna(0), {t: m.lev(t, L) for t in u}


def s_sb_corr(m, L=3, n=63, eq=0.55, trend_n=200):
    """Brixton, Brooks, Hecht, Ilmanen, Maloney & McQuinn (AQR 2023) 'A changing
    stock-bond correlation': bonds hedge equities only when the stock-bond correlation
    is negative. Hold L-x SPY/TLT at eq/(1-eq) when the n-day SPY-TLT correlation is
    below zero; otherwise hold L-x SPY alone above its trend SMA, else cash."""
    c = m.ret["SPY"].rolling(n).corr(m.ret["TLT"])
    up = m.close["SPY"] > sma(m.close["SPY"], trend_n)
    neg = c < 0
    w = pd.DataFrame({"EQ": np.where(neg, eq, up.astype(float)), "BD": np.where(neg, 1 - eq, 0.0)}, index=m.idx)
    w = w.mul(c.notna().astype(float), axis=0)
    w = w.loc[w.index.isin(_month_ends(m))]
    return w.reindex(m.idx).ffill().fillna(0), {"EQ": m.lev("SPY", L), "BD": m.lev("TLT", L)}


def s_opex(m, t="SPY", L=3, base=0.0):
    """Stivers & Sun (2013) / Quantpedia 'option-expiration week effect': large-cap
    equities earn more in the week ending on the monthly options expiration (third
    Friday). Hold L-x from the close of the Friday before through expiration Friday;
    hold `base` (0 = cash, 1 = 1x) at other times."""
    idx = m.idx
    third_fri = pd.Series(False, index=idx)
    third_fri[(idx.dayofweek == 4) & (idx.day >= 15) & (idx.day <= 21)] = True
    # week of expiration: Monday..Friday of the week containing the third Friday
    wk = idx.to_period("W-FRI")
    opw = pd.Series(wk.isin(wk[third_fri.values]), index=idx)
    hold = opw.shift(-1).fillna(False).astype(bool)   # decided at close t, earns t+1
    k = f"{t}x{L}"
    w = pd.DataFrame({k: hold.astype(float), "base": (~hold).astype(float) * base})
    return w, {k: m.lev(t, L), "base": m.ret[t]}


def s_risk_appetite(m, t="SPY", L=3, n=50, need=2):
    """Intermarket risk-appetite gate (Gayed & Bilello 2015 'Lumber/gold' style; Ned
    Davis-type breadth of ratios): three ratios, high-yield vs Treasuries (HYG/IEF),
    discretionary vs staples (XLY/XLP), equities vs long bonds (SPY/TLT). Hold L-x when
    at least `need` of them are above their n-day SMA, else cash. Weekly (Friday)."""
    pairs = (("HYG", "IEF"), ("XLY", "XLP"), ("SPY", "TLT"))
    votes = sum(((m.close[a] / m.close[b]) > sma(m.close[a] / m.close[b], n)).astype(int) for a, b in pairs)
    on = (votes >= need).astype(float).where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on}), {k: m.lev(t, L)}


def s_turn_of_year(m, L=3, base="SPY", base_L=1):
    """Keim (1983) / Reinganum (1983) turn-of-the-year effect: small caps outperform from
    mid-December to the end of January. Hold L-x IWM from Dec 15 to Jan 31, otherwise
    base_L-x of `base` (BIL = cash)."""
    idx = m.idx
    on = pd.Series(((idx.month == 12) & (idx.day >= 15)) | (idx.month == 1), index=idx)
    hold = on.shift(-1).fillna(False).astype(bool)
    w = pd.DataFrame({"IWM": hold.astype(float), "B": (~hold).astype(float)}, index=idx)
    return w, {"IWM": m.lev("IWM", L), "B": m.lev(base, base_L) if base != "BIL" else m.cash}


def s_industry_lead(m, t="QQQ", L=3, lead="SMH", lb=63):
    """Hong, Torous & Valkanov (2007, JFE) 'Do industries lead stock markets?': industry
    returns predict the market. Hold L-x t when the leading industry ETF has beaten SPY
    over the last lb days, else cash. Weekly (Friday)."""
    rel = m.close[lead].pct_change(lb) - m.close["SPY"].pct_change(lb)
    on = (rel > 0).astype(float).where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on}), {k: m.lev(t, L)}


def s_dd_control(m, t="SPY", L=3, dd=0.10, n=252):
    """Grossman & Zhou (1993) drawdown control: hold L-x t while the underlying is within
    `dd` of its n-day high; once it falls more than dd below, drop to 1x until it is
    back within dd/2."""
    c = m.close[t]
    gap = 1 - c / c.rolling(n, min_periods=20).max()
    state, out = 1.0, []
    for g in gap.fillna(0).values:
        if g > dd:
            state = 0.0
        elif g < dd / 2:
            state = 1.0
        out.append(state)
    s = pd.Series(out, index=c.index)
    k = f"{t}x{L}"
    return pd.DataFrame({k: s, "one": 1 - s}), {k: m.lev(t, L), "one": m.ret[t]}


def s_mom_vm(m, t="MTUM", target=0.20, n=126, cap=3):
    """Barroso & Santa-Clara (2015) / Feng, Huang & Su (Alpha Architect 2026-12-18):
    volatility-managed momentum. Hold the momentum factor ETF scaled to `target` annual
    vol using n-day realized vol, capped at `cap`x. MTUM starts 2013 (train 2014-2022)."""
    rv = m.ret[t].rolling(n).std() * math.sqrt(252)
    w = (target / rv).clip(upper=cap).fillna(0)
    w = w.loc[w.index.isin(_month_ends(m))]
    return pd.DataFrame({t: w}).reindex(m.idx).ffill().fillna(0), {t: m.ret[t]}


def s_dollar_gate(m, t="SPY", L=3, n=200, base=1.0):
    """Avdjiev, Du, Koch & Shin (2019, AER:Insights) 'The dollar, bank leverage and
    deviations from covered interest parity'; Lustig, Roussanov & Verdelhan (2014): a
    strong dollar tightens global financial conditions. Hold L-x t while UUP (dollar
    index ETF) is below its n-day SMA, else `base`-x. Weekly (Friday). UUP from 2007."""
    u = m.close["UUP"]
    weak = (u < sma(u, n)).astype(float).where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: weak, "one": (1 - weak) * base}), {k: m.lev(t, L), "one": m.ret[t]}


def s_metal_gold(m, t="SPY", L=3, n=100, base=0.0):
    """Gundlach copper/gold ratio as a growth gauge (Erb & Harvey 2013 on gold; growth-
    sensitive metals vs gold). Uses XME (metals & mining) / GLD. Hold L-x t while the
    ratio is above its n-day SMA, else `base`-x. Weekly (Friday)."""
    r = m.close["XME"] / m.close["GLD"]
    on = (r > sma(r, n)).astype(float).where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on, "one": (1 - on) * base}), {k: m.lev(t, L), "one": m.ret[t]}


def s_lead_ratio(m, t="QQQ", L=3, lead="KRE", n=100):
    """Intermarket relative-strength gates (Gayed & Bilello 2015-16 'risk-on/risk-off'
    ratios; Hong, Torous & Valkanov 2007 for industries leading the market). Leaders:
    regional banks (KRE, credit stress), small caps (IWM, breadth), emerging markets
    (EEM, global risk). Hold L-x t while lead/SPY is above its n-day SMA, else cash.
    Weekly (Friday)."""
    r = m.close[lead] / m.close["SPY"]
    on = (r > sma(r, n)).astype(float).where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on}), {k: m.lev(t, L)}


def s_macro_vote(m, t="QQQ", L=3, mode="prop"):
    """Many weak macro gates combined (the 'breadth of signals' survivors in the
    literature; Grinold 1989 fundamental law). Four votes, each from a family already
    tested on its own: EEM/SPY above 100d SMA, UUP below 200d SMA, HYG/IEF above 50d
    SMA, SPY above 200d SMA. mode 'prop' holds L * votes/4; 'need3' holds L-x when at
    least 3 agree, else cash. Weekly (Friday)."""
    c = m.close
    r1, r3 = c["EEM"] / c["SPY"], c["HYG"] / c["IEF"]
    votes = ((r1 > sma(r1, 100)).astype(int) + (c["UUP"] < sma(c["UUP"], 200)).astype(int)
             + (r3 > sma(r3, 50)).astype(int) + (c["SPY"] > sma(c["SPY"], 200)).astype(int))
    w = votes / 4 if mode == "prop" else (votes >= 3).astype(float)
    w = w.where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: w}), {k: m.lev(t, L)}


def s_pre_holiday(m, t="SPY", L=3, base=1.0):
    """Ariel (1990, JF) 'High stock returns before holidays'; Kim & Park (1994):
    returns on the trading day before an exchange holiday are several times a normal
    day. A holiday is found from the calendar: the next trading day is more than one
    business day away. Hold L-x t on pre-holiday days, `base`-x otherwise."""
    idx = m.idx
    nxt = pd.Series(idx[1:].append(idx[-1:]), index=idx)
    gap = np.busday_count(idx.values.astype("datetime64[D]"), nxt.values.astype("datetime64[D]"))
    pre = pd.Series(gap > 1, index=idx)
    pre.iloc[-1] = False
    on = pre.shift(-1).fillna(False).astype(float)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on, "one": (1 - on) * base}), {k: m.lev(t, L), "one": m.ret[t]}


def s_bond_vol(m, t="QQQ", L=3, n=20, lb=252):
    """Bond-volatility gate: rate volatility (the MOVE index) tends to lead equity
    volatility and tighter financial conditions (Bekaert & Hoerova 2014; Nomura/BofA
    MOVE studies). MOVE is not in the free data, so TLT n-day realized vol stands in.
    Hold L-x t while that vol is below its lb-day median, else cash. Weekly (Friday)."""
    rv = m.ret["TLT"].rolling(n).std()
    calm = (rv < rv.rolling(lb, min_periods=60).median()).astype(float)
    on = calm.where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on}), {k: m.lev(t, L)}


def s_risk_parity(m, eq="SPY", target=0.12, n=63, cap=3.0, trend_n=None, extra=()):
    """Asness, Frazzini & Pedersen (2012, FAJ) 'Leverage aversion and risk parity':
    inverse-volatility weights across equities, Treasuries (TLT) and gold (GLD), then
    levered to a target portfolio vol (gross capped at `cap`, financed at the cash
    rate). Optional: an asset below its trend_n-day SMA gets zero weight. Monthly."""
    u = [eq, "TLT", "GLD", *extra]
    R = m.ret[u]
    iv = 1 / R.rolling(n).std()
    if trend_n:
        iv = iv * (m.close[u] > m.close[u].rolling(trend_n).mean()).astype(float)
    w = iv.div(iv.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    pv = (w * R).sum(axis=1).rolling(n).std() * math.sqrt(252)
    w = w.mul((target / pv).clip(upper=cap).fillna(0), axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {a: m.ret[a] for a in u}


def s_risk_parity4(m, eq="SPY", target=0.12, trend_n=None):
    """risk_parity with a fourth sleeve, broad commodities (DBC), as in Asness,
    Frazzini & Pedersen (2012), whose risk-parity portfolio spans equities, bonds and
    commodities. DBC from 2006."""
    return s_risk_parity(m, eq=eq, target=target, trend_n=trend_n, extra=("DBC",))


def s_rp_tsmom(m, eq="SPY", target=0.12, lb=252):
    """Clare, Seaton, Smith & Thomas (2016, J. Behav. & Exp. Finance) 'The trend is
    our friend: risk parity, momentum and trend following in global asset allocation':
    inverse-vol weights across equities, TLT and GLD, an asset gets zero weight when its
    lb-day return is below cash (absolute momentum), levered to the target vol. Monthly."""
    u = [eq, "TLT", "GLD"]
    R = m.ret[u]
    iv = 1 / R.rolling(63).std()
    ex = m.close[u].pct_change(lb).sub(m.close["BIL"].pct_change(lb), axis=0)
    iv = iv * (ex > 0).astype(float)
    w = iv.div(iv.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    pv = (w * R).sum(axis=1).rolling(63).std() * math.sqrt(252)
    w = w.mul((target / pv).clip(upper=3.0).fillna(0), axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {a: m.ret[a] for a in u}


def s_dispersion(m, t="QQQ", L=3, n=21, lb=252):
    """Cross-sectional dispersion of sector returns as a risk gauge (Garcia,
    Mantilla-Garcia & Martellini 2014, JFQA 'A model-free measure of aggregate
    idiosyncratic volatility'; Stivers 2003). Dispersion = cross-sectional std of the
    nine original SPDR sectors' n-day returns. Hold L-x t while it is below its lb-day
    median, else cash. Weekly (Friday)."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    d = m.close[sec].pct_change(n).std(axis=1)
    calm = (d < d.rolling(lb, min_periods=60).median()).astype(float)
    on = calm.where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on}), {k: m.lev(t, L)}


def s_kelly(m, t="SPY", frac=0.5, lb=252, n=63, cap=3.0):
    """Merton (1969) / Kelly sizing: leverage = frac * (trailing lb-day mean excess
    return) / (n-day variance), clipped to [0, cap]. Uses past returns only (Rotando &
    Thorp 1992 applied Kelly to the S&P 500). Monthly."""
    ex = m.ret[t] - m.cash
    lev = (frac * ex.rolling(lb).mean() / m.ret[t].rolling(n).var()).clip(lower=0, upper=cap).fillna(0)
    lev = lev.loc[lev.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return pd.DataFrame({t: lev}), {t: m.ret[t]}


def s_sector_season(m, top=2, L=1, min_years=5):
    """Heston & Sadka (2008, JFE) 'Seasonality in the cross-section of stock returns',
    applied to sectors (Quantpedia 'sector seasonality'): at each month end, rank the nine
    original SPDR sectors by their average return in the same calendar month (next month)
    over all prior years (at least min_years), hold the top `top` equally at L-x."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    mr = m.close[sec].resample("ME").last().pct_change()
    rows = {}
    for i, d in enumerate(mr.index):
        nxt = (d.month % 12) + 1
        past = mr.iloc[:i + 1]
        past = past[past.index.month == nxt]
        if len(past.dropna(how="all")) < min_years:
            continue
        pick = past.mean().nlargest(top).index
        rows[d] = pd.Series({s_: (L / top if s_ in pick else 0.0) for s_ in sec})
    W = pd.DataFrame(rows).T.reindex(columns=sec).fillna(0)
    me = _month_ends(m)
    W.index = [me[me <= d][-1] if (me <= d).any() else d for d in W.index]
    W = W[~W.index.duplicated(keep="last")]
    return W.reindex(m.idx).ffill().fillna(0), {s_: m.ret[s_] for s_ in sec}


def s_vol_of_vol(m, t="QQQ", L=3, n=21, lb=252):
    """Volatility of volatility (Park 2015, RFS 'Volatility of volatility and tail risk
    premiums'; Huang, Schlag, Shaliastovich & Thimme 2019, RFS 'Volatility-of-volatility
    risk'). VVIX is not in the free data, so use the n-day std of daily log changes in
    VIX. Hold L-x t while it is below its lb-day median, else cash. Weekly (Friday)."""
    vv = np.log(m.vix).diff().rolling(n).std()
    calm = (vv < vv.rolling(lb, min_periods=60).median()).astype(float)
    on = calm.where(m.idx.dayofweek == 4).ffill().fillna(0)
    k = f"{t}x{L}"
    return pd.DataFrame({k: on}), {k: m.lev(t, L)}


def s_ulcer(m, t="SPY", target=0.03, n=63, cap=3.0):
    """Ulcer-index position sizing (Martin & McCann 1989, 'The investor's guide to
    fidelity funds'): the Ulcer Index is the root-mean-square percentage drawdown from
    the running n-day high, a downside-only risk measure. Leverage = target / UI,
    clipped to [0, cap]. Monthly."""
    c = m.close[t]
    dd = c / c.rolling(n, min_periods=20).max() - 1
    ui = np.sqrt((dd ** 2).rolling(n).mean())
    lev = (target / ui.replace(0, np.nan)).clip(upper=cap).fillna(cap)
    lev = lev.where(ui.notna(), 0)
    lev = lev.loc[lev.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return pd.DataFrame({t: lev}), {t: m.ret[t]}


def s_lowvol_sector(m, top=3, L=2.0, n=63):
    """Low-volatility anomaly at the sector level (Baker, Bradley & Wurgler 2011, FAJ
    'Benchmarks as limits to arbitrage'; Frazzini & Pedersen 2014 'Betting against
    beta'): hold the `top` lowest n-day-volatility sectors of the nine original SPDRs,
    equally weighted, levered L-x (financed at cash). Monthly."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    vol = m.ret[sec].rolling(n).std()
    rk = vol.rank(axis=1)
    w = (rk <= top).astype(float) * (L / top)
    w = w.where(vol.notna().all(axis=1), 0.0, axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


def s_bab_sector(m, top=3, n=252, cap=2.0):
    """Frazzini & Pedersen (2014, JFE) 'Betting against beta' at the sector level: hold
    the `top` lowest-beta (vs SPY, n-day daily betas) of the nine original SPDR sectors,
    equally weighted, and lever the sleeve so its beta is 1 (leverage = 1/avg beta,
    capped at `cap`, financed at cash). Monthly."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    R = m.ret[sec]
    mk = m.ret["SPY"]
    beta = R.rolling(n).cov(mk).div(mk.rolling(n).var(), axis=0)
    rk = beta.rank(axis=1)
    pick = (rk <= top)
    avgb = beta.where(pick).mean(axis=1)
    lev = (1 / avgb).clip(lower=0, upper=cap)
    w = pick.astype(float).mul(lev / top, axis=0)
    w = w.where(beta.notna().all(axis=1), 0.0, axis=0).fillna(0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


def s_minvar_sector(m, n=252, target=0.12, shrink=0.0, cap=3.0):
    """Clarke, de Silva & Thorley (2006, JPM) 'Minimum-variance portfolios in the U.S.
    equity market': long-only minimum-variance weights over the nine original SPDR
    sectors from the n-day covariance (optionally shrunk toward its diagonal, Ledoit &
    Wolf 2004), approximated by clipping negative weights of the unconstrained solution
    and renormalising; then levered to a target vol (cap, financed at cash). Monthly."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    R = m.ret[sec]
    me = set(_month_ends(m))
    rows = {}
    for i, d in enumerate(R.index):
        if d not in me or i < n:
            continue
        X = R.iloc[i - n + 1:i + 1].dropna()
        if len(X) < n * 0.9:
            continue
        S = X.cov().values
        S = (1 - shrink) * S + shrink * np.diag(np.diag(S))
        w = np.linalg.solve(S, np.ones(len(sec)))
        w = np.clip(w, 0, None)
        if w.sum() <= 0:
            continue
        w = w / w.sum()
        vol = math.sqrt(w @ S @ w * 252)
        rows[d] = pd.Series(w * min(cap, target / vol), index=sec)
    W = pd.DataFrame(rows).T
    return W.reindex(m.idx).ffill().fillna(0), {s_: m.ret[s_] for s_ in sec}


def s_conservative_sector(m, top=3, L=1.5, n=252):
    """Van Vliet & Blitz (2018, JPM) 'The Conservative Formula': low volatility combined
    with 12-1 month momentum (payout yield is not available for ETFs). Rank the nine
    original SPDR sectors on n-day volatility (low is good) and 12-1 momentum (high is
    good), average the two ranks, hold the best `top` equally at L-x. Monthly."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    vol = m.ret[sec].rolling(n).std()
    px = m.close[sec]
    mom = px.shift(21) / px.shift(252) - 1
    score = vol.rank(axis=1) + mom.rank(axis=1, ascending=False)
    ok = vol.notna().all(axis=1) & mom.notna().all(axis=1)
    rk = score.rank(axis=1, method="first")
    w = (rk <= top).astype(float) * (L / top)
    w = w.where(ok, 0.0, axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


def s_fip_sector(m, top=3, L=1.5, keep=5):
    """Da, Gurun & Warachka (2014, RFS) 'Frog in the Pan': momentum built from many small
    moves (continuous information) persists; momentum from a few jumps does not. Sector
    version: 12-1 month return PRET and information discreteness
    ID = sign(PRET) * (%negative days - %positive days) over the same window. Keep the
    `keep` sectors with the highest PRET, then hold the `top` with the lowest ID equally
    at L-x. Monthly."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    r = m.ret[sec]; px = m.close[sec]
    pret = px.shift(21) / px.shift(252) - 1
    pos = (r > 0).astype(float).rolling(231).mean().shift(21)
    neg = (r < 0).astype(float).rolling(231).mean().shift(21)
    idisc = np.sign(pret) * (neg - pos)
    cand = pret.rank(axis=1, ascending=False) <= keep
    rk = idisc.where(cand).rank(axis=1, method="first")
    ok = pret.notna().all(axis=1) & idisc.notna().all(axis=1)
    w = (rk <= top).astype(float) * (L / top)
    w = w.where(ok, 0.0, axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


def s_high52_sector(m, top=3, L=1.5, n=252):
    """George & Hwang (2004, JF) '52-Week High and Momentum Investing': nearness to the
    52-week high predicts returns better than past returns. Sector version: rank the nine
    original SPDR sectors on close / max(close over n days), hold the `top` nearest their
    high equally at L-x. Monthly."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    px = m.close[sec]
    near = px / px.rolling(n).max()
    rk = near.rank(axis=1, ascending=False, method="first")
    w = (rk <= top).astype(float) * (L / top)
    w = w.where(near.notna().all(axis=1), 0.0, axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


def s_skew_sector(m, top=3, L=1.5, n=63):
    """Amaya, Christoffersen, Jacobs & Vasquez (2015, JFE) 'Does realized skewness predict
    the cross-section of equity returns?': assets with low realized skewness earn more
    than lottery-like high-skew assets. Sector version: n-day skewness of daily returns,
    hold the `top` lowest-skew SPDR sectors equally at L-x. Monthly."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    sk = m.ret[sec].rolling(n).skew()
    rk = sk.rank(axis=1, method="first")
    w = (rk <= top).astype(float) * (L / top)
    w = w.where(sk.notna().all(axis=1), 0.0, axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


def s_max_sector(m, top=3, L=1.5, n=21):
    """Bali, Cakici & Whitelaw (2011, JFE) 'Maxing out': assets with the largest recent
    daily gains (lottery demand) earn less. Sector version: MAX = mean of the 5 largest
    daily returns over n days; hold the `top` SPDR sectors with the lowest MAX equally
    at L-x. Monthly."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    mx = m.ret[sec].rolling(n).apply(lambda a: np.sort(a)[-5:].mean(), raw=True)
    rk = mx.rank(axis=1, method="first")
    w = (rk <= top).astype(float) * (L / top)
    w = w.where(mx.notna().all(axis=1), 0.0, axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


def s_sector_reversal(m, top=3, L=1.5, n=5):
    """Short-term reversal (Jegadeesh 1990 JF; Lehmann 1990 QJE), applied to sectors:
    Da, Liu & Schaumburg (2014, MS) show the reversal is strongest when the move is
    not news-driven, as with broad industry baskets. Every Friday, hold the `top` SPDR
    sectors with the worst n-day return equally at L-x until the next Friday."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    px = m.close[sec]
    past = px / px.shift(n) - 1
    rk = past.rank(axis=1, method="first")
    w = (rk <= top).astype(float) * (L / top)
    w = w.where(past.notna().all(axis=1), 0.0, axis=0)
    fri = m.idx[m.idx.dayofweek == 4]
    w = w.loc[w.index.isin(fri)].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


def s_dip_lever(m, a="SPY", d=0.10, L=2.0, base=1.0):
    """Cheapness timing: Asness, Ilmanen & Maloney (2017, JOIM) 'Market Timing: Sin a
    Little' find a small value-timing tilt helps; the drawdown from the 52-week high is
    used here as a price-only cheapness proxy. Hold `base`-x of `a`; raise to L-x while
    the drawdown from the 252-day high exceeds d. Decided at the close."""
    px = m.close[a]
    dd = px / px.rolling(252).max() - 1
    w = pd.Series(np.where(dd < -d, L, base), index=m.idx).where(dd.notna(), 0.0)
    return pd.DataFrame({a: w}), {a: m.ret[a]}


def s_sector_trend(m, L=1.5, n=210, full=True):
    """Faber (2007, JWM) 'A Quantitative Approach to Tactical Asset Allocation', applied
    to the nine original SPDR sectors: each sector gets L/9 of capital when it closes
    above its n-day SMA at month end, else that slice sits in cash (full=True). With
    full=False the capital is spread over the sectors in trend instead (L / count)."""
    sec = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    px = m.close[sec]
    up = (px > px.rolling(n).mean()).astype(float)
    if full:
        w = up * (L / len(sec))
    else:
        w = up.div(up.sum(axis=1).replace(0, np.nan), axis=0).fillna(0) * L
    w = w.where(px.rolling(n).mean().notna().all(axis=1), 0.0, axis=0)
    w = w.loc[w.index.isin(_month_ends(m))].reindex(m.idx).ffill().fillna(0)
    return w, {s_: m.ret[s_] for s_ in sec}


FAMILIES = {
    "trend": [dict(t=t, L=L, n=n) for t in ("QQQ", "SPY") for L in (2, 3) for n in (150, 200, 250)],
    "vrp": [dict(t=t, L=3, rv_n=rv, iv_n=iv, trend_n=tn) for t in ("SPY", "QQQ")
            for rv, iv in ((10, 60), (20, 60), (10, 10)) for tn in (None, 200)],
    "tsmom": [dict(lb=lb, target=tg, L=L) for lb in (126, 252) for tg in (0.10, 0.15) for L in (1, 2)],
    "sector_mom": [dict(top=k, lb=lb, trend_n=tn, L=L) for k in (2, 3) for lb in (126, 252)
                   for tn in (None, 200) for L in (1, 3)],
    "tom": [dict(t=t, L=L, before=b, after=a) for t in ("SPY", "QQQ") for L in (1, 3)
            for b, a in ((1, 3), (2, 4))],
    "sector_intramonth": [dict(top=3, lb=252), dict(top=2, lb=252), dict(top=3, lb=126)],
    "overnight": [dict(t=t) for t in ("SPY", "QQQ", "IWM")],
    "dualmom": [dict(lb=lb, L=L) for lb in (126, 252) for L in (1, 2, 3)],
    "hfea": [dict(eq=e, trend_n=tn) for e in (0.4, 0.55) for tn in (None, 200)],
    "autocorr": [dict(t=t, n=n) for t in ("QQQ", "SPY") for n in (20, 60)],
    "vixband": [dict(t=t, vmax=v) for t in ("QQQ", "SPY") for v in (20, 25)],
    "volmanaged": [dict(t=t, target=tg, trend_n=tn) for t in ("QQQ", "SPY") for tg in (0.30, 0.45)
                   for tn in (None, 200)],
    "vrp_vm": [dict(t=t, target=tg, rv_n=rv, iv_n=iv) for t in ("QQQ", "SPY") for tg in (0.30, 0.45)
               for rv, iv in ((20, 10), (10, 60))],
    "credit_gate": [dict(t=t, n=n, trend_n=tn) for t in ("QQQ", "SPY") for n in (20, 50) for tn in (None, 200)],
    "ensemble": [dict(t=t, L=L) for t in ("QQQ", "SPY") for L in (2, 3)],
    "xasset": [dict(t=t, bond=b, lb=lb, L=L) for t in ("SPY", "QQQ") for b in ("TLT", "IEF")
               for lb in (126, 252) for L in (1, 3)],
    "corr_stress": [dict(t=t, thr=th, L=L) for t in ("SPY", "QQQ") for th in (0.05, 0.10) for L in (2, 3)],
    "vix_spike": [dict(t=t, k=k, hold=h) for t in ("SPY", "QQQ") for k in (1.2, 1.4) for h in (5, 10)],
    "halloween": [dict(t=t, L=L, summer=su) for t in ("SPY", "QQQ") for L in (2, 3) for su in (0.0, 1.0)],
    "breadth": [dict(t=t, L=L, mode=md) for t in ("SPY", "QQQ") for L in (2, 3) for md in ("scale", "gate")],
    "beta_rotation": [dict(t=t, L=L, lb=lb, defensive=d) for t in ("SPY", "QQQ") for L in (2, 3)
                      for lb in (20,) for d in ("BIL", "IEF")],
    "timing_ens": [dict(t=t, L=L) for t in ("SPY", "QQQ") for L in (1.5, 2, 3)],
    "mtsmom": [dict(lb=lb, target=tg, L=L) for lb in (126, 252) for tg in (0.10, 0.15) for L in (1, 2)],
    "vaa": [dict(top=k, B=b, L=L) for k in (2, 3) for b in (1, 4) for L in (1, 2)],
    "daa": [dict(top=k, L=L) for k in (2, 6) for L in (1, 2)],
    "rsi2": [dict(t=t, L=L, lo=lo) for t in ("SPY", "QQQ") for L in (2, 3) for lo in (5, 10)],
    "macd": [dict(t=t, L=L) for t in ("SPY", "QQQ") for L in (2, 3)],
    "risk_appetite": [dict(t=t, L=L, n=n, need=k) for t in ("SPY", "QQQ") for L in (2, 3)
                      for n in (50, 100) for k in (2,)],
    "turn_of_year": [dict(L=L, base=b, base_L=bl) for L in (2, 3) for b, bl in (("BIL", 1), ("SPY", 1), ("QQQ", 2))],
    "industry_lead": [dict(t=t, L=L, lead=ld, lb=63) for t in ("SPY", "QQQ") for L in (2, 3)
                      for ld in ("SMH", "XLF")],
    "dd_control": [dict(t=t, L=L, dd=d) for t in ("SPY", "QQQ") for L in (2, 3) for d in (0.07, 0.12)],
    "dollar_gate": [dict(t=t, L=L, n=n, base=1.0) for t in ("SPY", "QQQ") for L in (2, 3) for n in (100, 200)],
    "metal_gold": [dict(t=t, L=L, n=n, base=0.0) for t in ("SPY", "QQQ") for L in (2, 3) for n in (50, 100)],
    "lead_ratio": [dict(t=t, L=L, lead=ld, n=100) for t in ("SPY", "QQQ") for L in (2, 3) for ld in ("KRE", "IWM", "EEM")],
    "macro_vote": [dict(t=t, L=L, mode=md) for t in ("SPY", "QQQ") for L in (2, 3) for md in ("prop", "need3")],
    "pre_holiday": [dict(t=t, L=L, base=b) for t in ("SPY", "QQQ") for L in (2, 3) for b in (0.0, 1.0)],
    "bond_vol": [dict(t=t, L=L, n=n) for t in ("SPY", "QQQ") for L in (2, 3) for n in (20, 63)],
    "risk_parity": [dict(eq=e, target=tg, trend_n=tn) for e in ("SPY", "QQQ") for tg in (0.12, 0.18) for tn in (None, 200)],
    "risk_parity4": [dict(eq=e, target=tg, trend_n=tn) for e in ("SPY", "QQQ") for tg in (0.12, 0.18) for tn in (None, 200)],
    "rp_tsmom": [dict(eq=e, target=tg, lb=lb) for e in ("SPY", "QQQ") for tg in (0.12, 0.18) for lb in (126, 252)],
    "dispersion": [dict(t=t, L=L, n=n) for t in ("SPY", "QQQ") for L in (2, 3) for n in (21, 63)],
    "kelly": [dict(t=t, frac=f, lb=lb) for t in ("SPY", "QQQ") for f in (0.5, 1.0) for lb in (126, 252)],
    "sector_season": [dict(top=k, L=L) for k in (1, 2, 3) for L in (1, 2)],
    "vol_of_vol": [dict(t=t, L=L, n=n) for t in ("SPY", "QQQ") for L in (2, 3) for n in (21, 63)],
    "ulcer": [dict(t=t, target=tg, n=n) for t in ("SPY", "QQQ") for tg in (0.03, 0.05) for n in (63, 126)],
    "lowvol_sector": [dict(top=k, L=L, n=n) for k in (2, 3) for L in (1.5, 2.0) for n in (63, 252)],
    "bab_sector": [dict(top=k, n=n, cap=c) for k in (2, 3) for n in (252, 504) for c in (2.0, 3.0)],
    "minvar_sector": [dict(n=n, target=tg, shrink=sh) for n in (126, 252) for tg in (0.12, 0.18) for sh in (0.0, 0.5)],
    "conservative_sector": [dict(top=k, L=L, n=n) for k in (2, 3) for L in (1.5, 2.0) for n in (126, 252)],
    "fip_sector": [dict(top=k, L=L, keep=q) for k in (2, 3) for L in (1.5, 2.0) for q in (5, 9)],
    "high52_sector": [dict(top=k, L=L, n=n) for k in (2, 3) for L in (1.5, 2.0) for n in (126, 252)],
    "skew_sector": [dict(top=k, L=L, n=n) for k in (2, 3) for L in (1.5, 2.0) for n in (63, 252)],
    "max_sector": [dict(top=k, L=L, n=n) for k in (2, 3) for L in (1.5, 2.0) for n in (21, 63)],
    "sector_reversal": [dict(top=k, L=L, n=n) for k in (2, 3) for L in (1.5, 2.0) for n in (5, 21)],
    "dip_lever": [dict(a=a, d=d, L=L) for a in ("SPY", "QQQ") for d in (0.10, 0.20) for L in (2.0, 3.0)],
    "sector_trend": [dict(L=L, n=n, full=f) for L in (1.5, 2.0) for n in (105, 210) for f in (True, False)],
    "mom_vm": [dict(t=t, target=tg, n=n) for t in ("MTUM", "QQQ") for tg in (0.20, 0.30) for n in (63, 126)],
    "opex": [dict(t=t, L=L, base=b) for t in ("SPY", "QQQ") for L in (2, 3) for b in (0.0, 1.0)],
    "sb_corr": [dict(L=L, n=n, eq=e) for L in (2, 3) for n in (63, 126) for e in (0.55, 0.7)],
    "factor_mom": [dict(top=k, lb=lb, L=L) for k in (1, 2) for lb in (126, 252) for L in (1, 3)],
    "quarter_month": [dict(t=t, L=L, comp=c) for t in ("SPY", "QQQ") for L in (2, 3) for c in (2, 4)],
    "vixm_rsi": [dict(t=t, L=L, n=n, thr=th, w=w) for t in ("SPY",) for L in (1, 3)
                 for n, th in ((6, 80), (5, 85)) for w in (0.5, 1.0)],
}
FUNCS = {"trend": s_trend, "vrp": s_vrp, "tsmom": s_tsmom, "sector_mom": s_sector_mom,
         "tom": s_tom, "sector_intramonth": s_sector_intramonth, "overnight": s_overnight,
         "dualmom": s_dualmom, "hfea": s_hfea, "autocorr": s_autocorr, "vixband": s_vixband, "volmanaged": s_volmanaged,
         "vrp_vm": s_vrp_vm, "credit_gate": s_credit_gate, "ensemble": s_ensemble,
         "xasset": s_xasset, "corr_stress": s_corr_stress, "vix_spike": s_vix_spike, "halloween": s_halloween,
         "breadth": s_breadth, "beta_rotation": s_beta_rotation, "timing_ens": s_timing_ens,
         "mtsmom": s_mtsmom, "vaa": s_vaa, "daa": s_daa, "rsi2": s_rsi2, "macd": s_macd,
         "quarter_month": s_quarter_month, "factor_mom": s_factor_mom, "sb_corr": s_sb_corr, "opex": s_opex, "mom_vm": s_mom_vm, "dd_control": s_dd_control, "sector_trend": s_sector_trend, "dip_lever": s_dip_lever, "sector_reversal": s_sector_reversal, "max_sector": s_max_sector, "skew_sector": s_skew_sector, "high52_sector": s_high52_sector, "fip_sector": s_fip_sector, "conservative_sector": s_conservative_sector, "minvar_sector": s_minvar_sector, "bab_sector": s_bab_sector, "lowvol_sector": s_lowvol_sector, "ulcer": s_ulcer, "vol_of_vol": s_vol_of_vol, "sector_season": s_sector_season, "kelly": s_kelly, "dispersion": s_dispersion, "rp_tsmom": s_rp_tsmom, "risk_parity4": s_risk_parity4, "risk_parity": s_risk_parity, "bond_vol": s_bond_vol, "pre_holiday": s_pre_holiday, "macro_vote": s_macro_vote, "lead_ratio": s_lead_ratio, "dollar_gate": s_dollar_gate, "metal_gold": s_metal_gold, "industry_lead": s_industry_lead, "turn_of_year": s_turn_of_year, "risk_appetite": s_risk_appetite, "vixm_rsi": s_vixm_rsi}
SOURCES = {
    "trend": "Faber 2007; Gayed & Bilello 2016 (leverage for the long run)",
    "vrp": "Quantpedia 2025, leveraged ETFs in low-volatility environments",
    "tsmom": "Moskowitz, Ooi & Pedersen 2012",
    "sector_mom": "Moskowitz & Grinblatt 1999; Faber 2010",
    "tom": "Lakonishok & Smidt 1988; McConnell & Xu 2008",
    "sector_intramonth": "Quantpedia 2026, sectoral intramonth momentum cycle",
    "overnight": "Cliff, Cooper & Gulen 2008; Lou, Polk & Skouras 2019",
    "dualmom": "Antonacci 2014",
    "hfea": "Bogleheads HFEA 2019 (UPRO/TMF risk parity)",
    "autocorr": "Hsieh, Chang & Chen 2025, arXiv 2504.20116",
    "vixband": "VIX regime filter (common practitioner rule)",
    "volmanaged": "Moreira & Muir 2017, volatility-managed portfolios",
    "vrp_vm": "VRP gate + Moreira & Muir 2017",
    "credit_gate": "Credit relief gate (Xiong 2026, arXiv 2607.06117)",
    "ensemble": "Signal diversification of trend, VRP and vol management",
    "xasset": "Pitkajarvi, Suominen & Vaittinen 2020 (JFE), cross-asset TSMOM",
    "corr_stress": "Quantpedia 2026, correlation acceleration of ETFs",
    "vix_spike": "Connors & Alvarez 2009; Whaley 2000, VIX spike mean reversion",
    "halloween": "Bouman & Jacobsen 2002 (AER), Sell in May",
    "breadth": "Zweig 1986; Alpha Architect 2014, sector breadth",
    "beta_rotation": "Gayed 2014 (Dow Award), utilities beta rotation",
    "mtsmom": "Moskowitz, Ooi & Pedersen 2012; Pitkajarvi et al. 2020, on 26 ETFs",
    "vaa": "Keller & Keuning 2017, Vigilant Asset Allocation (G12)",
    "daa": "Keller & Keuning 2018, Defensive Asset Allocation (canary EEM/AGG)",
    "rsi2": "Connors & Alvarez 2009 RSI(2); open-source repos (je-suis-tm/quant-trading)",
    "macd": "Appel 1979 MACD crossover; open-source repos",
    "risk_appetite": "Gayed & Bilello 2015 intermarket ratios; risk-appetite vote of 3 ratios",
    "turn_of_year": "Keim 1983; Reinganum 1983, turn-of-the-year small-cap effect",
    "industry_lead": "Hong, Torous & Valkanov 2007 (JFE), industries lead stock markets",
    "dollar_gate": "Avdjiev, Du, Koch & Shin 2019 AER:Insights; Lustig, Roussanov & Verdelhan 2014 dollar factor",
    "metal_gold": "Copper/gold growth gauge (Gundlach); Erb & Harvey 2013 'The golden dilemma'",
    "lead_ratio": "Gayed & Bilello 2015-16 intermarket risk-on/off ratios; Hong, Torous & Valkanov 2007 JFE",
    "macro_vote": "Grinold 1989 fundamental law (breadth); votes from lead_ratio, dollar_gate, risk_appetite, trend families",
    "pre_holiday": "Ariel 1990 JF 'High stock returns before holidays'; Kim & Park 1994",
    "bond_vol": "Bekaert & Hoerova 2014 JoE (variance risk premium & uncertainty); MOVE-leads-VIX practitioner studies; TLT realized vol as proxy",
    "risk_parity": "Asness, Frazzini & Pedersen 2012 FAJ 'Leverage aversion and risk parity'",
    "risk_parity4": "Asness, Frazzini & Pedersen 2012 FAJ, with commodities (DBC) as the fourth asset class",
    "rp_tsmom": "Clare, Seaton, Smith & Thomas 2016 JBEF 'The trend is our friend: risk parity, momentum and trend following'",
    "dispersion": "Garcia, Mantilla-Garcia & Martellini 2014 JFQA; Stivers 2003 (cross-sectional dispersion)",
    "kelly": "Merton 1969; Rotando & Thorp 1992 'The Kelly criterion and the stock market'",
    "sector_season": "Heston & Sadka 2008 JFE return seasonality, applied to sectors (Quantpedia)",
    "vol_of_vol": "Park 2015 RFS; Huang, Schlag, Shaliastovich & Thimme 2019 RFS (vol-of-vol), VIX-change std as VVIX proxy",
    "ulcer": "Martin & McCann 1989 Ulcer Index (downside-only risk) used for position sizing",
    "lowvol_sector": "Baker, Bradley & Wurgler 2011 FAJ; Frazzini & Pedersen 2014 JFE betting against beta (sector level, levered)",
    "bab_sector": "Frazzini & Pedersen 2014 JFE 'Betting against beta', sector level, levered to beta 1",
    "minvar_sector": "Clarke, de Silva & Thorley 2006 JPM minimum-variance; Ledoit & Wolf 2004 shrinkage",
    "conservative_sector": "Van Vliet & Blitz 2018 JPM 'The Conservative Formula' (low vol + momentum), sector level",
    "fip_sector": "Da, Gurun & Warachka 2014 RFS 'Frog in the Pan' (information discreteness), sector level",
    "high52_sector": "George & Hwang 2004 JF '52-Week High and Momentum Investing', sector level",
    "skew_sector": "Amaya, Christoffersen, Jacobs & Vasquez 2015 JFE realized skewness, sector level",
    "max_sector": "Bali, Cakici & Whitelaw 2011 JFE 'Maxing out' (MAX effect), sector level",
    "sector_reversal": "Jegadeesh 1990 JF / Lehmann 1990 QJE short-term reversal; Da, Liu & Schaumburg 2014 MS, weekly sector level",
    "dip_lever": "Asness, Ilmanen & Maloney 2017 JOIM 'Market Timing: Sin a Little' (drawdown as cheapness proxy)",
    "sector_trend": "Faber 2007 JWM 'A Quantitative Approach to Tactical Asset Allocation', per-sector 10-month SMA",
    "dd_control": "Grossman & Zhou 1993, optimal investment with drawdown control",
    "mom_vm": "Barroso & Santa-Clara 2015; Feng, Huang & Su (Alpha Architect 2026-12-18)",
    "opex": "Stivers & Sun 2013, option-expiration week effect",
    "sb_corr": "Brixton et al. (AQR 2023), a changing stock-bond correlation",
    "factor_mom": "Gupta & Kelly 2019; Arnott, Kalesnik & Linnainmaa 2023, factor momentum",
    "quarter_month": "Quantpedia 2026-12-04, earnings-calendar seasonality in SPY",
    "vixm_rsi": "Quantpedia 2026-12-16, timing volatility with RSI (VIXM)",
    "timing_ens": "Combination of 4 timing signals; Out-of-Sample Alphas (ASU 2025) on combining",
}


def name_of(fam, p):
    return fam + "(" + ",".join(f"{k}={v}" for k, v in p.items()) + ")"


def evaluate(only=None, write=True):
    train, val, G = settings()
    m = Mkt()
    spy = m.ret["SPY"]
    tr = slice(train[0], train[1])
    va = slice(val[0], val[1])
    bench = {"train": stats(spy[tr]), "val": stats(spy[va])}
    os.makedirs(OUT, exist_ok=True)
    reg_path = os.path.join(OUT, "registry.csv")
    reg = pd.read_csv(reg_path) if os.path.exists(reg_path) else pd.DataFrame()
    seen = set(reg["name"]) if len(reg) else set()
    rows = []
    fams = [only] if only else list(FAMILIES)
    curves = {}
    for fam in fams:
        for p in FAMILIES[fam]:
            nm = name_of(fam, p)
            try:
                w, rets = FUNCS[fam](m, **p)
            except KeyError as e:          # ticker not downloaded yet (research universe)
                print("skip", nm, "missing", e)
                continue
            r, turn = run_weights(m, w, rets)
            st, sv = stats(r[tr]), stats(r[va])
            row = dict(name=nm, family=fam, train_cagr=st["cagr"], train_sharpe=st["sharpe"],
                       train_mdd=st["mdd"], val_cagr=sv["cagr"], val_sharpe=sv["sharpe"],
                       val_mdd=sv["mdd"], turnover_yr=turn[tr].sum() / (len(turn[tr]) / 252),
                       boot=boot_prob(r[tr], spy[tr]))
            rows.append(row)
            curves[nm] = r
    df = pd.DataFrame(rows)
    n_trials = len(seen | set(df["name"]))
    need = min(0.99, G["min_boot_prob"] + G["trials_penalty"] * math.log10(max(n_trials, 1)))
    bt = bench["train"]
    df["beat_train"] = (df.train_cagr > bt["cagr"]) & (df.train_sharpe > bt["sharpe"])
    fam_share = df.groupby("family").apply(lambda g: (g.train_sharpe > bt["sharpe"]).mean())
    df["family_share"] = df.family.map(fam_share)
    df["pass"] = (df.beat_train & (df.train_mdd >= -G["max_dd"]) & (df.boot >= need)
                  & (df.family_share >= G["min_family_share"]))
    bv = bench["val"]
    df["status"] = np.where(~df["pass"], "fail",
                            np.where((df.val_cagr > bv["cagr"]) & (df.val_sharpe > bv["sharpe"]),
                                     "validated", "probation"))
    if write:
        today = date.today().isoformat()
        new = df[~df.name.isin(seen)].assign(tested=today)
        reg = pd.concat([reg, new], ignore_index=True) if len(reg) else new
        reg.to_csv(reg_path, index=False)
        df.to_csv(os.path.join(OUT, "latest.csv"), index=False)
        passed = df[df["pass"]].sort_values("train_sharpe", ascending=False)
        with open(os.path.join(OUT, "passed.json"), "w") as f:
            json.dump(passed[["name", "family", "status", "train_cagr", "train_sharpe", "train_mdd",
                              "val_cagr", "val_sharpe", "val_mdd", "boot"]].to_dict("records"),
                      f, indent=1, default=float)
        write_report(df, bench, need, n_trials)
    return df, bench, need, curves


def _pct(x):
    return "" if pd.isna(x) else f"{x*100:.1f}%"


def write_report(df, bench, need, n_trials):
    bt, bv = bench["train"], bench["val"]
    L = ["# 论文策略：ETF、板块、跨资产、杠杆 ETF 择时", "",
         f"更新 {date.today().isoformat()}。代码 `quantlab/strategies.py`。只做模拟盘。", "",
         "门槛只看训练期 2010–2022（扣 5bp 单边成本）：年化和夏普都超过 SPY、最大回撤不超过 60%、"
         f"分块自助法里夏普超过 SPY 的概率 ≥ {need:.2f}（累计测过 {n_trials} 个变体，测得越多门槛越高）、"
         "同一族参数里 ≥ 60% 的变体夏普也超过 SPY。验证期 2023–2026 只定状态：也跑赢 SPY 为 validated，否则 probation。", "",
         f"SPY 训练期：年化 {_pct(bt['cagr'])}，夏普 {bt['sharpe']:.2f}，回撤 {_pct(bt['mdd'])}；"
         f"验证期：年化 {_pct(bv['cagr'])}，夏普 {bv['sharpe']:.2f}，回撤 {_pct(bv['mdd'])}。", "",
         "## 通过的", ""]
    hdr = "| 策略 | 状态 | 训练年化 | 训练夏普 | 训练回撤 | 验证年化 | 验证夏普 | 验证回撤 | P(夏普>SPY) |"
    sep = "|---|---|---|---|---|---|---|---|---|"
    p = df[df["pass"]].sort_values("val_sharpe", ascending=False)
    if len(p):
        L += [hdr, sep]
        for _, r in p.iterrows():
            L.append(f"| `{r['name']}` | {r.status} | {_pct(r.train_cagr)} | {r.train_sharpe:.2f} | {_pct(r.train_mdd)} | "
                     f"{_pct(r.val_cagr)} | {r.val_sharpe:.2f} | {_pct(r.val_mdd)} | {r.boot:.2f} |")
    else:
        L.append("没有。")
    L += ["", "## 每一族最好的变体（按训练夏普）和没过的原因", "",
          "| 族 | 来源 | 最好的变体 | 训练年化 | 训练夏普 | 训练回撤 | 验证年化 | 验证夏普 | P | 族内过 SPY 比例 | 结果 |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for fam, g in df.groupby("family"):
        r = g.sort_values("train_sharpe", ascending=False).iloc[0]
        why = []
        if not r.beat_train:
            why.append("没跑赢 SPY")
        if r.train_mdd < -0.60:
            why.append("回撤太大")
        if r.boot < need:
            why.append("显著性不够")
        if r.family_share < 0.6:
            why.append("参数不稳")
        L.append(f"| {fam} | {SOURCES[fam]} | `{r['name']}` | {_pct(r.train_cagr)} | {r.train_sharpe:.2f} | "
                 f"{_pct(r.train_mdd)} | {_pct(r.val_cagr)} | {r.val_sharpe:.2f} | {r.boot:.2f} | "
                 f"{r.family_share:.0%} | {'通过' if r['pass'] else '、'.join(why)} |")
    notes = os.path.join(os.path.dirname(REPORT), "STRATEGIES_NOTES.md")
    if os.path.exists(notes):           # hand-written findings survive the daily rewrite
        L += ["", open(notes).read().strip()]
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    df, bench, need, _ = evaluate(a.only, write=not a.no_write)
    pd.set_option("display.width", 250)
    print(bench)
    print("required bootstrap prob", round(need, 3))
    print(df[["name", "train_cagr", "train_sharpe", "train_mdd", "val_cagr", "val_sharpe", "boot",
              "family_share", "pass", "status"]].round(3).to_string())
