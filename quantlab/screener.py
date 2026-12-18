"""SCREENER harness: judge the market regime first, then pick a de-duplicated
set of library factors that have worked in that regime, then build target weights.

Dedup is two-sided:
  * value redundancy: average cross-sectional rank correlation of factor values;
  * semantic redundancy: TF-IDF cosine similarity of family + hypothesis + tags,
    so two factors that tell the same economic story are not both chosen even when
    their values happen to diverge a little.

usage: python -m quantlab.screener [--date YYYY-MM-DD] [--backtest]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
from collections import Counter

import numpy as np
import pandas as pd

from .data import ROOT, SECTOR, load_panel, load_settings, membership
from .factors import resolve
from .metrics import forward_returns, perf_summary, rank_ic_series, rebalance_dates

LIB_PATH = os.path.join(ROOT, "state", "factor_library.json")
REGIMES = ["bull_calm", "bull_volatile", "bear_calm", "bear_volatile"]


# ------------------------------------------------------------------ regime
def regime_series(panel) -> pd.Series:
    """bull/bear = SPY vs its 200d average; calm/volatile = VIX (or SPY 21d vol) vs 20."""
    spy = panel.close["SPY"]
    trend = np.where(spy > spy.rolling(200).mean(), "bull", "bear")
    if "^VIX" in panel.close:
        vol = panel.close["^VIX"].ffill()
    else:
        vol = spy.pct_change().rolling(21).std() * math.sqrt(252) * 100
    calm = np.where(vol < 20, "calm", "volatile")
    s = pd.Series([f"{a}_{b}" for a, b in zip(trend, calm)], index=panel.close.index)
    return s[spy.rolling(200).mean().notna()]


# ------------------------------------------------------------------ semantic dedup
def _tokens(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", t.lower().replace("_", " "))


def text_similarity(texts: dict[str, str]) -> pd.DataFrame:
    docs = {k: Counter(_tokens(v)) for k, v in texts.items()}
    df = Counter(w for d in docs.values() for w in d)
    n = len(docs)
    vec = {k: {w: c * math.log((1 + n) / (1 + df[w])) + 0.0 for w, c in d.items()} for k, d in docs.items()}
    norm = {k: math.sqrt(sum(x * x for x in v.values())) or 1 for k, v in vec.items()}
    names = list(texts)
    m = pd.DataFrame(0.0, index=names, columns=names)
    for a in names:
        for b in names:
            m.loc[a, b] = sum(vec[a][w] * vec[b].get(w, 0) for w in vec[a]) / (norm[a] * norm[b])
    return m


# ------------------------------------------------------------------ factor values
def library_factors(panel, lib: dict) -> dict[str, pd.DataFrame]:
    dirs = {x["name"]: x["direction"] for x in lib["factors"]}
    member = membership(panel)
    out = {}
    for f in lib["factors"]:
        if "+" in f["name"]:
            a, b = f["name"].split("+")
            v = (resolve(a).fn(panel).rank(axis=1, pct=True) * dirs.get(a, 1)
                 + resolve(b).fn(panel).rank(axis=1, pct=True) * dirs.get(b, 1))
        else:
            v = resolve(f["name"]).fn(panel)
        out[f["name"]] = (v[panel.stocks] * f["direction"]).replace([np.inf, -np.inf], np.nan).where(member)
    return out


class Screener:
    def __init__(self, panel, settings=None, lib=None):
        self.p = panel
        self.s = settings or load_settings()
        self.cfg = self.s["screener"]
        self.h = self.s["horizon_days"]
        if lib is None:
            with open(LIB_PATH, encoding="utf-8") as fh:
                lib = json.load(fh)
        self.lib = lib
        self.meta = {f["name"]: f for f in lib["factors"]}
        self.vals = library_factors(panel, lib)
        self.regime = regime_series(panel)
        fwd = forward_returns(panel.close[panel.stocks], self.h)
        dates = rebalance_dates(self.regime.index, self.h)
        self.ic = pd.DataFrame({k: rank_ic_series(v, fwd, dates) for k, v in self.vals.items()})
        self.text_sim = text_similarity({k: f"{m['family']} {m['hypothesis']} {' '.join(m['tags'])}"
                                         for k, m in self.meta.items()})

    def _value_corr(self, a, b, asof) -> float:
        d = self.vals[a].loc[:asof].index[-260::20]
        return float(self.vals[a].loc[d].rank(axis=1).corrwith(self.vals[b].loc[d].rank(axis=1), axis=1).mean())

    def select(self, asof) -> dict:
        asof = pd.Timestamp(asof)
        asof = self.regime.index[self.regime.index <= asof][-1]
        reg = self.regime.loc[asof]
        # Only use ICs whose forward window has fully closed by `asof`.
        known_until = self.regime.index[max(0, self.regime.index.get_loc(asof) - self.h)]
        hist = self.ic.loc[:known_until]
        lb = self.cfg.get("ic_lookback_years")   # None = expanding window (all history)
        if lb:
            hist = hist.loc[known_until - pd.DateOffset(years=int(lb)):]
        rh = self.regime.reindex(hist.index)
        same = hist[rh == reg]
        min_obs = 12 if self.h >= 21 else 26
        use = same if len(same) >= min_obs else hist   # fall back to all history if regime is rare
        score = (use.mean() / use.std() * np.sqrt(len(use))).dropna().sort_values(ascending=False)
        chosen, dropped = [], []
        for name in score.index:
            if self.meta[name]["status"] != "validated" and not self.cfg.get("use_probation", False):
                dropped.append({"factor": name, "reason": f"status {self.meta[name]['status']}: watch only (use_probation=false)"})
                continue
            if score[name] <= 0:
                dropped.append({"factor": name, "reason": f"non-positive IC t ({score[name]:.2f}) in regime {reg}"})
                continue
            why = None
            for c in chosen:
                ts = self.text_sim.loc[name, c]
                vc = self._value_corr(name, c, asof)
                if vc > self.cfg["dedup_value_corr"]:
                    why = f"value corr {vc:.2f} with {c}"
                elif ts > self.cfg["dedup_text_sim"]:
                    why = f"semantic sim {ts:.2f} with {c}"
                elif ts > self.cfg["dedup_text_and_corr"] and vc > self.cfg["dedup_text_and_corr"]:
                    why = f"semantic {ts:.2f} + value corr {vc:.2f} with {c}"
                if why:
                    break
            if why:
                dropped.append({"factor": name, "reason": why}); continue
            chosen.append(name)
            if len(chosen) >= self.cfg["max_factors"]:
                break
        return {"asof": str(asof.date()), "regime": reg, "regime_obs": int(len(same)),
                "factors": [{"name": c, "score_t": round(float(score[c]), 2),
                             "status": self.meta[c]["status"]} for c in chosen],
                "dropped": dropped}

    def targets(self, asof) -> dict:
        """核心+卫星: core_sleeve.weight 的资金按 regime 档位持有 core_sleeve.ticker (默认 SPY),
        其余资金走因子组合; 两部分没投出去的钱都进 defensive_asset."""
        t = self._factor_targets(asof)
        core = self.cfg.get("core_sleeve") or {}
        cw = float(core.get("weight", 0) or 0)
        if cw <= 0:
            return t
        da = self.cfg.get("defensive_asset")
        expo = self.cfg["exposure_by_regime"][t["regime"]]
        w = {k: v * (1 - cw) for k, v in t["weights"].items() if k != da}
        tk = core.get("ticker", "SPY")
        w[tk] = w.get(tk, 0) + cw * expo
        w = {k: round(v, 4) for k, v in w.items() if v > 0}
        if da:
            w[da] = round(1 - sum(w.values()), 4)
        return {**t, "core_sleeve": {"ticker": tk, "weight": cw, "exposure": expo},
                "exposure": round(sum(w.values()), 4), "weights": w}

    def _factor_targets(self, asof) -> dict:
        sel = self.select(asof)
        d = pd.Timestamp(sel["asof"])
        if not sel["factors"]:
            da = self.cfg.get("defensive_asset")
            return {**sel, "exposure": 1.0 if da else 0.0, "weights": {da: 1.0} if da else {}}
        if self.cfg.get("combine", "ic_t") == "equal":
            wts = np.ones(len(sel["factors"]))
        else:  # ic_t: weight each factor by its regime IC t-stat (floor 0.1)
            wts = np.array([max(f["score_t"], 0.1) for f in sel["factors"]])
        comp = sum(self.vals[f["name"]].loc[d].rank(pct=True) * w for f, w in zip(sel["factors"], wts)) / wts.sum()
        comp = comp.dropna()
        top = comp.nlargest(self.cfg["top_n_stocks"]).index
        vol = self.p.close[top].pct_change().loc[:d].tail(60).std()
        w = (1 / vol).fillna(0)
        w = w / w.sum()
        cap = self.s["trader"]["max_weight_per_name"]
        for _ in range(10):  # iterative cap + renormalise
            over = w > cap
            if not over.any():
                break
            excess = (w[over] - cap).sum()
            w[over] = cap
            w[~over] += excess * w[~over] / w[~over].sum()
        sec_cap = self.s["trader"]["max_weight_per_sector"]
        sec = pd.Series({t: SECTOR.get(t, "Other") for t in w.index})
        for name, tot in w.groupby(sec).sum().items():
            if tot > sec_cap:
                w[sec == name] *= sec_cap / tot
        tf = self.cfg.get("stock_trend_filter")
        if tf:
            # backtest/ 规则回测: 样本内 "SPY 开关 + 个股 10/200 均线" 优于只用 SPY 开关 (夏普 0.56 vs 0.46)
            px = self.p.close.loc[:asof, list(w.index)].ffill(limit=3)
            slow = px.rolling(tf["slow"], min_periods=int(tf["slow"] * 0.9)).mean().iloc[-1]
            up = px.rolling(tf["fast"]).mean().iloc[-1] > slow
            dropped_tf = [t for t in w.index if not up.get(t, False)]
            w = w[[t for t in w.index if up.get(t, False)]]
            sel = {**sel, "trend_filtered": dropped_tf}
        expo = self.cfg["exposure_by_regime"][sel["regime"]]
        w = w * expo
        out = {k: round(float(v), 4) for k, v in w.items() if v > 0}
        if self.cfg.get("defensive_asset"):
            out[self.cfg["defensive_asset"]] = round(1 - sum(out.values()), 4)
        return {**sel, "exposure": round(float(sum(out.values())), 4), "weights": out}


# ------------------------------------------------------------------ walk-forward backtest
def backtest(panel, start, end, cost_bps=6.0, settings=None):
    sc = Screener(panel, settings=settings)
    idx = panel.close.loc[start:end].index
    rets = panel.close.pct_change(fill_method=None)
    rebal = set(idx[::sc.h])
    w = pd.Series(dtype=float)
    daily, log = [], []
    for i, d in enumerate(idx[:-1]):
        if d in rebal:
            t = sc.targets(d)
            new = pd.Series(t["weights"], dtype=float)
            turn = new.sub(w, fill_value=0).abs().sum()
            w = new
            log.append({"date": d, "regime": t["regime"], "factors": ",".join(f["name"] for f in t["factors"]),
                        "exposure": t["exposure"], "turnover": turn})
            cost = turn * cost_bps / 1e4
        else:
            cost = 0.0
        nxt = idx[i + 1]
        r = (w * rets.loc[nxt, w.index].fillna(0)).sum() - cost
        daily.append((nxt, r))
        # drift weights
        if len(w):
            g = w * (1 + rets.loc[nxt, w.index].fillna(0))
            w = g / (1 + r + cost) if (1 + r + cost) != 0 else g
    s = pd.Series(dict(daily))
    return s, pd.DataFrame(log)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--backtest", action="store_true")
    a = ap.parse_args()
    panel = load_panel()
    s = load_settings()
    if a.backtest:
        # 对照: 去掉 BIL 防御资产 / 去掉个股趋势过滤, 看各自贡献
        import copy
        for label, patch in {"no_bil": {"defensive_asset": None}, "no_trend_filter": {"stock_trend_filter": None},
                             "core50": {"core_sleeve": {"ticker": "SPY", "weight": 0.5}},
                             "core70": {"core_sleeve": {"ticker": "SPY", "weight": 0.7}}}.items():
            if all(s["screener"].get(k) == v for k, v in patch.items()):
                continue
            sv = copy.deepcopy(s)
            sv["screener"].update(patch)
            rv, _ = backtest(panel, *s["validate"], settings=sv)
            print(f"variant {label:16s}", perf_summary(rv))
        r, log = backtest(panel, *s["validate"])
        spy = panel.close["SPY"].pct_change().reindex(r.index)
        ew = panel.close[panel.stocks].pct_change(fill_method=None).where(membership(panel).shift(1, fill_value=False)).mean(axis=1).reindex(r.index)
        print("strategy", perf_summary(r))
        print("SPY     ", perf_summary(spy))
        print("EW S&P500 members", perf_summary(ew))
        os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
        pd.DataFrame({"strategy": r, "SPY": spy, "EW": ew}).to_csv(os.path.join(ROOT, "reports", "screener_backtest_daily.csv"))
        log.to_csv(os.path.join(ROOT, "reports", "screener_backtest_rebalances.csv"), index=False)
        return
    sc = Screener(panel)
    t = sc.targets(a.date or panel.close.index[-1])
    path = os.path.join(ROOT, "state", f"targets_{t['asof']}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(t, fh, indent=2, ensure_ascii=False)
    print(json.dumps(t, indent=2, ensure_ascii=False))
    print("->", path)


if __name__ == "__main__":
    main()
