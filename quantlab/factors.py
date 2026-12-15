"""Candidate factor zoo, each tied to the paper it comes from.

Every candidate returns a DataFrame (date x ticker) computed only from data up to
and including that date. The miner decides the sign (direction) from the
training-period IC, so a raw signal is registered once.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from .data import SECTOR, Panel


@dataclass
class Candidate:
    name: str
    family: str
    hypothesis: str
    source: str
    fn: Callable[[Panel], pd.DataFrame]
    tags: list[str] = field(default_factory=list)

    def text(self) -> str:
        return f"{self.family} {self.hypothesis} {' '.join(self.tags)}"


# ---------------------------------------------------------------- helpers
def _ret(p: Panel) -> pd.DataFrame:
    return p.close.pct_change(fill_method=None)


def _rsi(close: pd.DataFrame, n: int) -> pd.DataFrame:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def _market(p: Panel) -> pd.Series:
    return p.close["SPY"].pct_change(fill_method=None)


def _rolling_beta_resid(p: Panel, n: int):
    r = _ret(p)[p.stocks]
    m = _market(p)
    cov = r.rolling(n).cov(m)
    var = m.rolling(n).var()
    beta = cov.div(var, axis=0)
    resid = r - beta.shift(1).mul(m, axis=0)
    return beta, resid


# ---------------------------------------------------------------- factor fns
def mom(L, skip):
    return lambda p: p.close.shift(skip) / p.close.shift(L) - 1


def reversal(n):
    return lambda p: -(p.close / p.close.shift(n) - 1)


def low_vol(n):
    return lambda p: -_ret(p).rolling(n).std()


def dist_high(n):
    return lambda p: p.close / p.close.rolling(n).max()


def ma_gap(n):
    return lambda p: p.close / p.close.rolling(n).mean() - 1


def trend_hzz(p):
    lags = [3, 5, 10, 20, 50, 100, 200]
    return sum(p.close.rolling(L).mean() / p.close for L in lags) / len(lags) * -1 + 1


def rsi_level(n):
    return lambda p: _rsi(p.close, n)


def rsi_divergence(n, look):
    # Bullish divergence: price at a lower low than `look` days ago but RSI higher.
    def f(p):
        r = _rsi(p.close, n)
        dp = p.close / p.close.shift(look) - 1
        dr = (r - r.shift(look)) / 100
        return dr - dp
    return f


def macd_hist(fast=12, slow=26, sig=9):
    def f(p):
        c = p.close
        macd = c.ewm(span=fast, adjust=False).mean() - c.ewm(span=slow, adjust=False).mean()
        return (macd - macd.ewm(span=sig, adjust=False).mean()) / c
    return f


def stoch_k(n):
    return lambda p: (p.close - p.low.rolling(n).min()) / (p.high.rolling(n).max() - p.low.rolling(n).min())


def volume_shock(s, l):
    return lambda p: p.volume.rolling(s).mean() / p.volume.rolling(l).mean() - 1


def amihud(n):
    return lambda p: (_ret(p).abs() / (p.close * p.volume)).rolling(n).mean() * 1e9


def max_effect(n):
    return lambda p: -_ret(p).rolling(n).max()


def neg_skew(n):
    return lambda p: -_ret(p).rolling(n).skew()


def low_beta(n):
    return lambda p: -_rolling_beta_resid(p, n)[0]


def low_idio_vol(n):
    return lambda p: -_rolling_beta_resid(p, n)[1].rolling(n).std()


def resid_mom(L=252, skip=21):
    def f(p):
        _, e = _rolling_beta_resid(p, 252)
        s = e.shift(skip).rolling(L - skip)
        return s.sum() / s.std()
    return f


def overnight_mom(n):
    return lambda p: np.log(p.open / p.close.shift(1)).rolling(n).sum()


def intraday_rev(n):
    return lambda p: -np.log(p.close / p.open).rolling(n).sum()


def frog_in_pan(L=252, skip=21):
    # Da, Gurun & Warachka (2014): momentum built from many small moves persists.
    def f(p):
        r = _ret(p).shift(skip)
        pret = p.close.shift(skip) / p.close.shift(L) - 1
        pos = (r > 0).rolling(L - skip).mean()
        neg = (r < 0).rolling(L - skip).mean()
        info_disc = np.sign(pret) * (neg - pos)
        return pret.rank(axis=1, pct=True) - info_disc.rank(axis=1, pct=True)
    return f


def parkinson_lowvol(n):
    return lambda p: -np.sqrt((np.log(p.high / p.low) ** 2).rolling(n).mean())


# ---------------------------------------------------------------- the zoo
JT = "Jegadeesh & Titman (1993) JF; Carhart (1997)"


def _base_zoo() -> list[Candidate]:
    C = Candidate
    out = [
        C("mom_12_1", "momentum", "past 12m winners skipping last month keep winning", JT, mom(252, 21), ["trend", "price"]),
        C("mom_6_1", "momentum", "past 6m winners keep winning", JT, mom(126, 21), ["trend", "price"]),
        C("mom_3_0", "momentum", "past 3m winners keep winning", JT, mom(63, 0), ["trend", "price"]),
        C("rev_5d", "reversal", "last week losers bounce back, liquidity provision", "Lehmann (1990) QJE; Jegadeesh (1990) JF", reversal(5), ["reversal", "short-term"]),
        C("rev_21d", "reversal", "last month losers bounce back", "Jegadeesh (1990) JF", reversal(21), ["reversal", "short-term"]),
        C("lowvol_60", "low_risk", "low volatility stocks earn higher risk-adjusted returns", "Ang, Hodrick, Xing & Zhang (2006) JF; Frazzini & Pedersen (2014) JFE", low_vol(60), ["volatility", "risk"]),
        C("lowvol_252", "low_risk", "low long-run volatility stocks outperform", "Baker, Bradley & Wurgler (2011) FAJ", low_vol(252), ["volatility", "risk"]),
        C("low_beta_252", "low_risk", "betting against beta: low beta outperforms after leverage", "Frazzini & Pedersen (2014) JFE", low_beta(252), ["beta", "risk"]),
        C("low_ivol_63", "low_risk", "low idiosyncratic volatility outperforms", "Ang et al. (2006) JF", low_idio_vol(63), ["volatility", "idiosyncratic"]),
        C("park_lowvol_21", "low_risk", "low high-low range volatility outperforms", "Parkinson (1980) range estimator + low-vol anomaly", parkinson_lowvol(21), ["volatility", "range"]),
        C("high_52w", "anchoring", "stocks near 52-week high keep rising, anchoring bias", "George & Hwang (2004) JF", dist_high(252), ["trend", "anchoring"]),
        C("ma_gap_50", "trend", "price above 50d average signals trend continuation", "Brock, Lakonishok & LeBaron (1992) JF", ma_gap(50), ["moving average", "trend"]),
        C("ma_gap_200", "trend", "price above 200d average signals trend continuation", "Brock, Lakonishok & LeBaron (1992) JF; Faber (2007)", ma_gap(200), ["moving average", "trend"]),
        C("trend_hzz", "trend", "average of normalized moving averages across horizons", "Han, Zhou & Zhu (2016) JFE trend factor", trend_hzz, ["moving average", "trend"]),
        C("rsi_14", "oscillator", "RSI level; overbought or oversold", "Wilder (1978); Shu & Mulvey (2024) arXiv:2410.14841 feature", rsi_level(14), ["rsi", "oscillator"]),
        C("rsi_2", "oscillator", "very short RSI mean reversion", "Connors & Alvarez (2009)", rsi_level(2), ["rsi", "oscillator", "short-term"]),
        C("rsi_div_14_20", "oscillator", "bullish RSI divergence: price lower low, RSI higher low", "classic TA divergence; tested here", rsi_divergence(14, 20), ["rsi", "divergence"]),
        C("macd_hist", "oscillator", "MACD histogram momentum", "Appel (1979); Shu & Mulvey (2024) feature", macd_hist(), ["macd", "oscillator"]),
        C("stoch_k_14", "oscillator", "stochastic %K location in recent range", "Lane (1950s); Shu & Mulvey (2024) feature", stoch_k(14), ["stochastic", "oscillator"]),
        C("vol_shock_5_60", "volume", "high abnormal volume precedes higher returns (visibility)", "Gervais, Kaniel & Mingelgrin (2001) JF", volume_shock(5, 60), ["volume", "attention"]),
        C("amihud_21", "liquidity", "illiquid stocks earn a premium", "Amihud (2002) JFM", amihud(21), ["liquidity", "volume"]),
        C("max_21", "lottery", "lottery-like stocks with big max daily return underperform", "Bali, Cakici & Whitelaw (2011) JFE", max_effect(21), ["lottery", "tail"]),
        C("neg_skew_63", "lottery", "positively skewed stocks are overpriced", "Boyer, Mitton & Vorkink (2010) RFS", neg_skew(63), ["skewness", "tail"]),
        C("resid_mom", "momentum", "residual (beta-hedged) momentum is more stable than raw", "Blitz, Huij & Martens (2011) JEF", resid_mom(), ["trend", "residual"]),
        C("overnight_mom_21", "intraday", "overnight returns persist (clientele)", "Lou, Polk & Skouras (2019) JFE", overnight_mom(21), ["overnight", "clientele"]),
        C("intraday_rev_5", "intraday", "intraday moves revert", "Lou, Polk & Skouras (2019) JFE", intraday_rev(5), ["intraday", "reversal"]),
        C("frog_in_pan", "momentum", "momentum from continuous small moves persists more", "Da, Gurun & Warachka (2014) RFS", frog_in_pan(), ["trend", "information discreteness"]),
    ]
    from .fundamentals import candidates as fundamental_candidates  # empty until data/fundamentals.csv.gz exists
    return out + fundamental_candidates()


def sector_neutral(fn):
    """Percentile rank minus its sector mean: removes industry bets from a signal."""
    def f(p):
        v = fn(p)[p.stocks].replace([np.inf, -np.inf], np.nan)
        r = v.rank(axis=1, pct=True)
        sec = pd.Series({t: SECTOR.get(t, "Other") for t in r.columns})
        return r - r.T.groupby(sec).transform("mean").T
    return f


def zoo(include_neutral: bool = True) -> list[Candidate]:
    base = _base_zoo()
    if not include_neutral:
        return base
    sn = [Candidate(c.name + "_sn", c.family, c.hypothesis + " within sector", c.source,
                    sector_neutral(c.fn), c.tags + ["sector-neutral"]) for c in base]
    return base + sn


def smoothed(fn, span=10):
    """EMA of the daily signal: keeps the idea, cuts turnover (miner 'turnover repair')."""
    return lambda p: fn(p).ewm(span=span, min_periods=span).mean()


def smooth_candidate(c: Candidate, span=10) -> Candidate:
    return Candidate(f"{c.name}_ema{span}", c.family, c.hypothesis + f", smoothed {span}d", c.source,
                     smoothed(c.fn, span), c.tags + ["smoothed"])


def resolve(name: str) -> Candidate:
    """Rebuild a library factor from its name: base[_sn][_emaN], or a+b combos."""
    if name.startswith("g."):
        from .gen import build, describe
        return Candidate(name, "generated", describe(name), "quantlab.gen", build(name), ["generated"])
    by_name = {c.name: c for c in zoo()}
    if name in by_name:
        return by_name[name]
    if "_ema" in name:
        base, span = name.rsplit("_ema", 1)
        return smooth_candidate(resolve(base), int(span))
    raise KeyError(name)
