"""Point-in-time fundamental factors from data/fundamentals.csv.gz (SEC EDGAR).

A number becomes usable on the first trading day AFTER its filing date, so a
signal computed at that day's close never sees a filing before the market did.
Flows (income, cash flow) use the latest 10-K annual value; balance-sheet items
use the latest reported value. Values older than ~15 months are dropped.

Run `python -m quantlab.fundamentals` for a gate report on these candidates
(same train/validate windows and gates as the miner).
"""
from __future__ import annotations

import os
from functools import lru_cache

import numpy as np
import pandas as pd

from .data import ROOT, Panel

PATH = os.path.join(ROOT, "data", "fundamentals.csv.gz")
SPLITS = os.path.join(ROOT, "data", "splits.csv.gz")
STALE_DAYS = 320  # trading days a value stays usable
EAR_HOLD = 60     # trading days the filing-reaction signal stays on


def available() -> bool:
    return os.path.exists(PATH)


@lru_cache(maxsize=1)
def _raw() -> pd.DataFrame:
    df = pd.read_csv(PATH, parse_dates=["end", "filed"], dtype={"start": str})
    df["start"] = pd.to_datetime(df["start"], errors="coerce")
    df["days"] = (df["end"] - df["start"]).dt.days
    return df


def _usable(idx: pd.DatetimeIndex, filed: pd.Series) -> np.ndarray:
    """First trading day strictly after the filing date."""
    pos = idx.searchsorted(filed.values, side="right")
    return pos


def _to_panel(rows: pd.DataFrame, idx: pd.DatetimeIndex, cols: list[str], stale=STALE_DAYS) -> pd.DataFrame:
    """rows: ticker, filed, val -> date x ticker, last known value, forward-filled."""
    out = pd.DataFrame(np.nan, index=idx, columns=cols)
    if rows.empty:
        return out
    rows = rows.copy()
    rows["pos"] = _usable(idx, rows["filed"])
    rows = rows[rows["pos"] < len(idx)]
    rows = rows.sort_values(["ticker", "pos", "end"]).drop_duplicates(["ticker", "pos"], keep="last")
    for t, g in rows.groupby("ticker"):
        if t not in out.columns:
            continue
        s = pd.Series(g["val"].values, index=idx[g["pos"].values])
        out[t] = s.reindex(idx).ffill(limit=stale)
    return out


def _annual(item: str) -> pd.DataFrame:
    d = _raw()
    return d[(d["item"] == item) & d["days"].between(330, 400)]


def _ttm_rows(item: str) -> pd.DataFrame:
    """Trailing-twelve-month value at every 10-Q / 10-K filing (BACKLOG #2, 2026-12-16).

    TTM = last annual + this year-to-date - last year's same year-to-date. The annual
    used must end between last year's YTD end and this YTD end (the fiscal year in
    between) and be filed by this filing's date, so nothing is known early.
    Returns ticker, filed, end, val (and prev = the TTM a year earlier when known).
    """
    d = _raw()
    d = d[(d["item"] == item) & d["days"].notna()]
    ann = d[d["days"].between(330, 400)]
    ytd = d[d["days"].between(80, 290)]
    # per period end keep the longest duration (YTD, not the 3-month figure)
    ytd = ytd.sort_values("days").drop_duplicates(["ticker", "end"], keep="last")
    out = []
    for t, g in ytd.groupby("ticker"):
        a = ann[ann["ticker"] == t]
        for r in g.itertuples():
            p = g[(abs((r.end - g["end"]).dt.days - 365) <= 20) & (abs(g["days"] - r.days) <= 15)
                  & (g["filed"] <= r.filed)]
            if p.empty:
                continue
            p = p.iloc[-1]
            aa = a[(a["end"] > p["end"]) & (a["end"] < r.end) & (a["filed"] <= r.filed)]
            if aa.empty:
                continue
            out.append({"ticker": t, "filed": r.filed, "end": r.end,
                        "val": aa["val"].iloc[-1] + r.val - p["val"]})
    for r in ann.itertuples():
        out.append({"ticker": r.ticker, "filed": r.filed, "end": r.end, "val": r.val})
    o = pd.DataFrame(out, columns=["ticker", "filed", "end", "val"]).sort_values(["ticker", "end", "filed"])
    o = o.drop_duplicates(["ticker", "end"], keep="first")
    # the same figure one year earlier, for growth
    prev = []
    for t, g in o.groupby("ticker"):
        for r in g.itertuples():
            q = g[(abs((r.end - g["end"]).dt.days - 365) <= 20) & (g["filed"] <= r.filed)]
            prev.append(q["val"].iloc[-1] if len(q) else np.nan)
    o = o.sort_values(["ticker", "end", "filed"])
    o["prev"] = prev
    return o


def _instant(item: str) -> pd.DataFrame:
    d = _raw()
    return d[(d["item"] == item) & d["start"].isna()]


def _adj_shares(idx, cols) -> pd.DataFrame:
    """Shares in today's (split-adjusted) units, so shares x adjusted close = market cap."""
    sh = _instant("shares").copy()
    if os.path.exists(SPLITS):
        sp = pd.read_csv(SPLITS, parse_dates=["date"])
        mult = []
        by = {t: g for t, g in sp.groupby("ticker")}
        for t, end in zip(sh["ticker"], sh["end"]):
            g = by.get(t)
            mult.append(float(np.prod(g.loc[g["date"] > end, "ratio"])) if g is not None else 1.0)
        sh["val"] = sh["val"] * np.array(mult)
    return _to_panel(sh, idx, cols)


class F:
    """Lazily built fundamental panels aligned to a price panel."""

    def __init__(self, p: Panel):
        self.idx, self.cols = p.close.index, p.stocks
        self.close = p.close[self.cols]
        self._c = {}

    def get(self, key):
        if key in self._c:
            return self._c[key]
        i, c = self.idx, self.cols
        if key == "mcap":
            v = self.close * _adj_shares(i, c)
            v = v.where(v > 0)
        elif key in ("ni", "cfo", "rev", "cogs", "gp_raw"):
            v = _to_panel(_annual("gp" if key == "gp_raw" else key), i, c)
        elif key == "gp":
            gp = self.get("gp_raw")
            v = gp.fillna(self.get("rev") - self.get("cogs"))
        elif key in ("ttm_ni", "ttm_cfo"):
            v = _to_panel(_ttm_rows(key[4:]), i, c, stale=130)
        elif key == "ni_growth":
            r = _ttm_rows("ni")
            v = _to_panel(r.assign(val=r["val"] - r["prev"]).dropna(subset=["val"]), i, c, stale=130)
        elif key in ("assets", "equity"):
            v = _to_panel(_instant(key), i, c)
        elif key == "assets_growth":
            a = _instant("assets").sort_values("end")
            rows = []
            for t, g in a.groupby("ticker"):
                for _, r in g.iterrows():
                    prev = g[(r["end"] - g["end"]).dt.days.between(330, 400) & (g["filed"] <= r["filed"])]
                    if len(prev) and prev["val"].iloc[-1] > 0:
                        rows.append({"ticker": t, "filed": r["filed"], "end": r["end"],
                                     "val": r["val"] / prev["val"].iloc[-1] - 1})
            v = _to_panel(pd.DataFrame(rows, columns=["ticker", "filed", "end", "val"]), i, c)
        elif key == "filing_ret":
            # abnormal return from the close before the filing to the close of the next day
            d = _raw()
            f = d[d["item"].isin(["ni", "rev"]) & d["form"].isin(["10-K", "10-Q"])][["ticker", "filed"]]
            f = f.drop_duplicates()
            v = pd.DataFrame(np.nan, index=i, columns=c)
            for t, g in f.groupby("ticker"):
                if t not in v.columns:
                    continue
                px = self.close[t]
                pos = i.searchsorted(g["filed"].values, side="left")  # filing day (or next trading day)
                for k in pos:
                    if k < 1 or k + 1 >= len(i):
                        continue
                    car = px.iloc[k + 1] / px.iloc[k - 1] - 1
                    v.iloc[k + 2:k + 2 + EAR_HOLD, v.columns.get_loc(t)] = car
            v = v.sub(v.mean(axis=1), axis=0)  # vs the cross-section (market move removed)
        else:
            raise KeyError(key)
        self._c[key] = v
        return v


_CACHE: dict[int, F] = {}


def _f(p: Panel) -> F:
    k = id(p.close)
    if k not in _CACHE:
        _CACHE.clear()
        _CACHE[k] = F(p)
    return _CACHE[k]


def _pos(x):
    return x.where(x > 0)


def _rank_mean(*frames):
    """Average of cross-sectional percentile ranks; a stock needs at least half the inputs."""
    rs = [f.replace([np.inf, -np.inf], np.nan).rank(axis=1, pct=True) for f in frames]
    n = sum(r.notna().astype(int) for r in rs)
    tot = sum(r.fillna(0) for r in rs)
    return (tot / n).where(n >= (len(rs) + 1) // 2)


FACTORS = {
    # name: (fn, family, hypothesis, source)
    "f_ey": (lambda p: _f(p).get("ni") / _f(p).get("mcap"), "value",
             "high earnings yield (annual net income / market cap) outperforms",
             "Basu (1977) JF; Fama & French (1992) JF"),
    "f_bm": (lambda p: _pos(_f(p).get("equity")) / _f(p).get("mcap"), "value",
             "high book-to-market outperforms", "Fama & French (1992, 1993)"),
    "f_cfp": (lambda p: _f(p).get("cfo") / _f(p).get("mcap"), "value",
              "high operating cash flow yield outperforms", "Lakonishok, Shleifer & Vishny (1994) JF"),
    "f_gpa": (lambda p: _f(p).get("gp") / _pos(_f(p).get("assets")), "quality",
              "gross profits to assets predicts returns", "Novy-Marx (2013) JFE"),
    "f_roa": (lambda p: _f(p).get("ni") / _pos(_f(p).get("assets")), "quality",
              "profitable firms outperform", "Fama & French (2015) RMW; Haugen & Baker (1996)"),
    "f_accruals": (lambda p: -(_f(p).get("ni") - _f(p).get("cfo")) / _pos(_f(p).get("assets")), "quality",
                   "low accruals (earnings backed by cash) outperform", "Sloan (1996) AR"),
    "f_asset_growth": (lambda p: -_f(p).get("assets_growth"), "investment",
                       "low asset growth outperforms", "Cooper, Gulen & Schill (2008) JF"),
    "f_filing_drift": (lambda p: _f(p).get("filing_ret"), "drift",
                       "price reaction to a 10-Q/10-K filing keeps drifting for ~3 months",
                       "Bernard & Thomas (1989); Chan, Jegadeesh & Lakonishok (1996) JF"),
    # quarterly TTM (BACKLOG #2, 2026-12-16): fresher than the last 10-K
    "f_ttm_ey": (lambda p: _f(p).get("ttm_ni") / _f(p).get("mcap"), "value",
                 "high trailing-12-month earnings yield outperforms", "Basu (1977) JF"),
    "f_ttm_roa": (lambda p: _f(p).get("ttm_ni") / _pos(_f(p).get("assets")), "quality",
                  "high trailing-12-month ROA outperforms", "Fama & French (2015)"),
    "f_ttm_cfp": (lambda p: _f(p).get("ttm_cfo") / _f(p).get("mcap"), "value",
                  "high trailing-12-month cash flow yield outperforms", "Lakonishok, Shleifer & Vishny (1994)"),
    "f_ni_growth": (lambda p: _f(p).get("ni_growth") / _pos(_f(p).get("assets")), "drift",
                    "year-over-year growth in TTM earnings (scaled by assets) keeps drifting",
                    "Foster, Olsen & Shevlin (1984) AR; Chan, Jegadeesh & Lakonishok (1996) JF"),
    # composites (BACKLOG #2, 2026-12-16): single signals were close but under the gates
    "f_quality": (lambda p: _rank_mean(_f(p).get("gp") / _pos(_f(p).get("assets")),
                                       _f(p).get("ni") / _pos(_f(p).get("assets")),
                                       -(_f(p).get("ni") - _f(p).get("cfo")) / _pos(_f(p).get("assets")),
                                       -_f(p).get("assets_growth")), "quality",
                  "a composite of profitability, low accruals and low investment outperforms",
                  "Asness, Frazzini & Pedersen (2019) RAST 'Quality minus junk'"),
    "f_qv": (lambda p: _rank_mean(_f(p).get("gp") / _pos(_f(p).get("assets")),
                                  -(_f(p).get("ni") - _f(p).get("cfo")) / _pos(_f(p).get("assets")),
                                  _f(p).get("cfo") / _f(p).get("mcap"),
                                  _f(p).get("ni") / _f(p).get("mcap")), "quality",
             "cheap and profitable outperforms", "Novy-Marx (2013) JFE; Piotroski & So (2012) RFS"),
}


def candidates():
    from .factors import Candidate
    if not available():
        return []
    return [Candidate(n, fam, hyp, src, fn, ["fundamental", fam]) for n, (fn, fam, hyp, src) in FACTORS.items()]


def report(out_md: str | None = None):
    """Evaluate fundamental candidates (+ sector-neutral) under the miner's gates."""
    from .data import load_panel, load_settings, membership
    from .factors import sector_neutral, Candidate
    from .metrics import evaluate, forward_returns, rebalance_dates
    from .miner import check_gates

    s = load_settings(); g, h = s["miner_gates"], s["horizon_days"]
    panel = load_panel(); stocks = panel.stocks; member = membership(panel)
    fwd = forward_returns(panel.close[stocks], h)
    idx = panel.close.index
    tr = rebalance_dates(idx[(idx >= s["train"][0]) & (idx <= s["train"][1])], h)
    va = rebalance_dates(idx[(idx >= s["validate"][0]) & (idx <= s["validate"][1])], h)
    va = va[va <= idx[-1 - h]]
    cs = candidates()
    cs += [Candidate(c.name + "_sn", c.family, c.hypothesis + " within sector", c.source,
                     sector_neutral(c.fn), c.tags + ["sector-neutral"]) for c in cs]
    lines = ["| factor | coverage | train IC | t | hit | turnover | net LS Sharpe | val IC | val t | gates |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    res = []
    for c in cs:
        f = c.fn(panel)[stocks].replace([np.inf, -np.inf], np.nan).where(member)
        cov = float(f.loc[tr].notna().sum(axis=1).mean())
        m = evaluate(f, fwd, tr, h)
        d = 1 if m.get("ic_mean", 0) >= 0 else -1
        m = evaluate(f * d, fwd, tr, h)
        v = evaluate(f * d, fwd, va, h)
        fails = check_gates(m, g) if m.get("n", 0) >= 10 else ["too few observations"]
        oos = v.get("ic_mean", 0) >= s["validation_gate"]["min_ic_same_sign"]
        verdict = "pass" if not fails else "fail: " + "; ".join(fails)
        if not fails:
            verdict += " · validated" if oos else " · probation"
        res.append({"name": c.name, "dir": d, **{f"tr_{k}": x for k, x in m.items()},
                    **{f"va_{k}": x for k, x in v.items()}, "verdict": verdict, "coverage": cov})
        lines.append(f"| {c.name} ({'+' if d > 0 else '−'}) | {cov:.0f} | {m.get('ic_mean', np.nan):.4f} | "
                     f"{m.get('ic_t', np.nan):.2f} | {m.get('hit_ratio', np.nan):.2f} | "
                     f"{m.get('turnover', np.nan):.2f} | {m.get('ls_net_sharpe', np.nan):.2f} | "
                     f"{v.get('ic_mean', np.nan):.4f} | {v.get('ic_t', np.nan):.2f} | {verdict} |")
    text = "\n".join(lines)
    print(text)
    if out_md:
        with open(out_md, "w", encoding="utf-8") as fh:
            fh.write("# 基本面因子（SEC EDGAR）\n\n"
                     f"训练期 {s['train'][0]}–{s['train'][1]}，验证期 {s['validate'][0]}–{s['validate'][1]}，"
                     f"持有 {h} 天，门槛同 miner。数据按申报日的下一个交易日才可用。coverage = 训练期每个调仓日平均有值的股票数。\n\n"
                     + text + "\n")
    return res


if __name__ == "__main__":
    report(os.path.join(ROOT, "reports", "FUNDAMENTALS.md"))
