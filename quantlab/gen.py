"""Daily factor generator: tests a fresh batch of machine-built factors every day.

Each candidate is a spec string, so a factor can be rebuilt from its name alone:

    g.<op>.<field>.<n>[.<m>][_sn][_e10]

    op     mean | std | skew | z | pos | ratio | corr | tsrank | max | min
    field  ret absret ovn intra rng clv dvol vol px xret vret sret vxr hi52
           (hi52 = close / its 252-day high - 1, George-Hwang 52-week-high distance)
           (sret = return minus its sector's average; vxr = return x abnormal log volume)
           (xret = return minus the day's cross-sectional mean; vret = return / its past 63d volatility)   (corr uses a pair: "ret~dvol")
    _sn    sector-neutral rank       _e10   10-day EMA of the signal

Rules (docs/PRD.md):
- every spec is tested once; the registry (state/mining/registry.csv) remembers it
- generated factors need |IC t| >= 3.0 on the train window (stricter than the
  hand-picked zoo, because we test many), plus the normal miner gates and novelty
- the validate window only sets the status (validated / probation)
- accepted factors go to state/mining/accepted.json and into the factor library

usage: python -m quantlab.gen [--n 40]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import random
from datetime import datetime

import numpy as np
import pandas as pd

from .data import ROOT, SECTOR, load_panel, load_settings, membership
from .factors import sector_neutral, smoothed
from .metrics import evaluate, forward_returns, rebalance_dates

DIR = os.path.join(ROOT, "state", "mining")
REG = os.path.join(DIR, "registry.csv")
ACC = os.path.join(DIR, "accepted.json")
DAILY = os.path.join(DIR, "daily.json")
LIB = os.path.join(ROOT, "state", "factor_library.json")
MIN_T = 3.0
WINDOWS = [5, 10, 21, 63, 126, 252]
FIELDS = ["ret", "absret", "ovn", "intra", "rng", "clv", "dvol", "vol"]
RATIOS = [(5, 21), (5, 63), (10, 63), (21, 126), (21, 252), (63, 252)]
PAIRS = ["ret~dvol", "ret~vol", "absret~dvol", "ovn~intra", "ret~rng", "intra~vol"]


# ---------------------------------------------------------------- fields and ops
def field(p, name: str) -> pd.DataFrame:
    c, o, h, l, v = p.close, p.open, p.high, p.low, p.volume
    if name == "px":
        return c
    if name == "ret":
        return c.pct_change(fill_method=None)
    if name == "xret":
        r = c.pct_change(fill_method=None)
        return r.sub(r.mean(axis=1), axis=0)
    if name == "vret":
        r = c.pct_change(fill_method=None)
        return r / r.rolling(63, min_periods=30).std().shift(1).replace(0, np.nan)
    if name == "sret":   # return minus the stock's sector average that day
        r = c.pct_change(fill_method=None)[p.stocks]
        sec = pd.Series({t: SECTOR.get(t, "Other") for t in r.columns})
        return r - r.T.groupby(sec).transform("mean").T
    if name == "vxr":    # return x abnormal log volume (volume-confirmed moves)
        lv = np.log(v.replace(0, np.nan))
        return c.pct_change(fill_method=None) * (lv - lv.rolling(63, min_periods=30).mean().shift(1))
    if name == "hi52":   # distance to the 52-week high (George & Hwang 2004)
        return c / c.rolling(252, min_periods=126).max() - 1
    if name == "absret":
        return c.pct_change(fill_method=None).abs()
    if name == "ovn":
        return o / c.shift(1) - 1
    if name == "intra":
        return c / o - 1
    if name == "rng":
        return (h - l) / c
    if name == "clv":
        return ((2 * c - h - l) / (h - l).replace(0, np.nan))
    if name == "dvol":
        return np.log((c * v).replace(0, np.nan))
    if name == "vol":
        return np.log(v.replace(0, np.nan))
    raise KeyError(name)


def _base(op: str, fld: str, a: int, b: int | None):
    def f(p):
        if op == "corr":
            x, y = (field(p, n) for n in fld.split("~"))
            return x.rolling(a, min_periods=a // 2).corr(y)
        x = field(p, fld)
        r = x.rolling(a, min_periods=max(3, a // 2))
        if op == "mean":
            return r.mean()
        if op == "std":
            return r.std()
        if op == "skew":
            return r.skew()
        if op == "z":
            return (x - r.mean()) / r.std().replace(0, np.nan)
        if op == "max":    # Bali-Cakici-Whitelaw MAX: biggest daily move in the window
            return r.max()
        if op == "min":
            return r.min()
        if op == "tsrank":
            return x.rolling(a, min_periods=max(3, a // 2)).rank(pct=True)
        if op == "pos":
            lo, hi = r.min(), r.max()
            return (x - lo) / (hi - lo).replace(0, np.nan)
        if op == "ratio":
            return x.rolling(a, min_periods=a // 2).mean() / x.rolling(b, min_periods=b // 2).mean().replace(0, np.nan) - 1
        raise KeyError(op)
    return f


def build(name: str):
    """Rebuild a generated factor's function from its spec name."""
    spec, sn, ema = name, False, None
    if spec.endswith("_e10"):
        spec, ema = spec[:-4], 10
    if spec.endswith("_sn"):
        spec, sn = spec[:-3], True
    parts = spec.split(".")
    if parts[0] != "g":
        raise KeyError(name)
    op, fld, a = parts[1], parts[2], int(parts[3])
    b = int(parts[4]) if len(parts) > 4 else None
    fn = _base(op, fld, a, b)
    if sn:
        fn = sector_neutral(fn)
    if ema:
        fn = smoothed(fn, ema)
    return fn


def space() -> list[str]:
    out = []
    for op, fld, n in itertools.product(["mean", "std", "skew", "z"], FIELDS, WINDOWS):
        if op == "skew" and n < 21:
            continue
        out.append(f"g.{op}.{fld}.{n}")
    for fld, n in itertools.product(["px", "dvol", "vol", "rng"], WINDOWS[1:]):
        out.append(f"g.pos.{fld}.{n}")
    for fld, (a, b) in itertools.product(["px", "dvol", "vol", "rng", "absret"], RATIOS):
        out.append(f"g.ratio.{fld}.{a}.{b}")
    for pair, n in itertools.product(PAIRS, [21, 63, 126]):
        out.append(f"g.corr.{pair}.{n}")
    full = _variants(out)
    random.Random(20261215).shuffle(full)   # fixed order: same queue every run
    # 2026-12-18 extension (BACKLOG #4): market-relative and vol-adjusted returns, time-series rank.
    # Shuffled on its own and interleaved, so the original queue keeps its order.
    ext = []
    for op, fld, n in itertools.product(["mean", "z"], ["xret", "vret"], WINDOWS):
        ext.append(f"g.{op}.{fld}.{n}")
    for fld, n in itertools.product(["px", "dvol", "vol", "rng", "xret"], [21, 63, 126, 252]):
        ext.append(f"g.tsrank.{fld}.{n}")
    for fld, (a, b) in itertools.product(["xret", "vret"], RATIOS):
        ext.append(f"g.ratio.{fld}.{a}.{b}")
    for pair, n in itertools.product(["xret~dvol", "vret~vol"], [21, 63, 126]):
        ext.append(f"g.corr.{pair}.{n}")
    ext = _variants(ext)
    random.Random(20261218).shuffle(ext)
    # 2026-12-18 second extension: sector-relative strength and volume x return interaction.
    ext2 = []
    for op, fld, n in itertools.product(["mean", "z"], ["sret", "vxr"], WINDOWS):
        ext2.append(f"g.{op}.{fld}.{n}")
    for (a, b) in RATIOS:
        ext2.append(f"g.ratio.sret.{a}.{b}")
    for n in [21, 63, 126, 252]:
        ext2.append(f"g.tsrank.sret.{n}")
    ext2 = _variants(ext2)
    random.Random(202612182).shuffle(ext2)
    # 2026-12-18 third extension (M2 needs 1,500 tested by 01-31; space was 1,360):
    # MAX/MIN effect, idiosyncratic (market- and sector-relative) volatility and skew, 52-week-high distance.
    ext3 = []
    for op, fld, n in itertools.product(["max", "min"], ["ret", "xret", "vret"], [5, 10, 21, 63]):
        ext3.append(f"g.{op}.{fld}.{n}")
    for op, fld, n in itertools.product(["std", "skew"], ["xret", "vret", "sret"], [21, 63, 126, 252]):
        ext3.append(f"g.{op}.{fld}.{n}")
    ext3 += ["g.mean.hi52.5", "g.mean.hi52.21"]
    for op, n in itertools.product(["z", "tsrank"], [63, 126, 252]):
        ext3.append(f"g.{op}.hi52.{n}")
    ext3 = _variants(ext3)
    random.Random(202612183).shuffle(ext3)
    blocks, merged = [full, ext, ext2, ext3], []
    for i in range(max(map(len, blocks))):
        for b in blocks:
            merged += b[i:i + 1]
    return merged


def _variants(specs):
    out = []
    for s in specs:
        out += [s, s + "_sn", s + "_e10", s + "_sn_e10"]
    return out


def describe(name: str) -> str:
    words = {"mean": "average", "std": "volatility", "skew": "skewness", "z": "z-score",
             "pos": "position in range", "tsrank": "rank within its own history", "ratio": "short/long average ratio", "corr": "rolling correlation",
             "max": "largest value", "min": "smallest value"}
    spec = name.replace("_sn", "").replace("_e10", "")
    p = spec.split(".")
    s = f"{words.get(p[1], p[1])} of {p[2]} over {'/'.join(p[3:])}d"
    if "_sn" in name:
        s += ", within sector"
    if "_e10" in name:
        s += ", smoothed 10d"
    return s


# ---------------------------------------------------------------- run
def _xs_corr(a, b, dates):
    return float(a.loc[dates].rank(axis=1).corrwith(b.loc[dates].rank(axis=1), axis=1).mean())


def run(n: int = 40, verbose: bool = True) -> dict:
    os.makedirs(DIR, exist_ok=True)
    s = load_settings()
    g, h = s["miner_gates"], s["horizon_days"]
    reg = pd.read_csv(REG) if os.path.exists(REG) else pd.DataFrame(columns=["name"])
    done = set(reg["name"])
    queue = [x for x in space() if x not in done][:n]
    today = datetime.now().strftime("%Y-%m-%d")
    if not queue:
        if verbose:
            print("generator: search space exhausted, extend quantlab/gen.py")
        return {"tested": 0, "accepted": []}

    panel = load_panel()
    stocks, member = panel.stocks, membership(panel)
    fwd = forward_returns(panel.close[stocks], h)
    idx = panel.close.index
    tr = rebalance_dates(idx[(idx >= s["train"][0]) & (idx <= s["train"][1])], h)
    va = rebalance_dates(idx[(idx >= s["validate"][0]) & (idx <= s["validate"][1])], h)
    va = va[va <= idx[-1 - h]]

    lib = json.load(open(LIB)) if os.path.exists(LIB) else {"factors": []}
    acc = json.load(open(ACC)) if os.path.exists(ACC) else []
    from .screener import library_factors
    known = library_factors(panel, lib)            # values of everything already in the library

    rows, new = [], []
    for name in queue:
        row = {"date": today, "name": name}
        try:
            f = build(name)(panel)[stocks].replace([np.inf, -np.inf], np.nan).where(member)
            m = evaluate(f, fwd, tr, h)
            if m.get("n", 0) < 10:
                rows.append({**row, "verdict": "reject", "reasons": "too few observations"}); continue
            d = 1 if m["ic_mean"] >= 0 else -1
            f = f * d
            m = evaluate(f, fwd, tr, h)
            v = evaluate(f, fwd, va, h) if len(va) > 10 else {}
            fails = []
            if abs(m["ic_t"]) < MIN_T:
                fails.append(f"|IC t| {abs(m['ic_t']):.2f} < {MIN_T}")
            if abs(m["ic_mean"]) < g["min_abs_ic"]:
                fails.append(f"|IC| {abs(m['ic_mean']):.4f} < {g['min_abs_ic']}")
            if m["hit_ratio"] < g["min_hit_ratio"]:
                fails.append(f"hit {m['hit_ratio']:.3f} < {g['min_hit_ratio']}")
            if m["turnover"] > g["max_turnover"] and not m.get("ls_net_sharpe", 0) >= g.get("min_net_sharpe_if_high_turnover", 9):
                fails.append(f"turnover {m['turnover']:.2f} > {g['max_turnover']}")
            if not fails:
                for k, kv in known.items():
                    c = _xs_corr(f, kv, tr)
                    if abs(c) > g["max_corr_to_library"]:
                        fails.append(f"corr {c:.2f} with {k}"); break
            status = "validated" if v.get("ic_mean", 0) >= s["validation_gate"]["min_ic_same_sign"] else "probation"
            row.update({"direction": d, "train_ic": round(m["ic_mean"], 4), "train_t": round(m["ic_t"], 2),
                        "hit": round(m["hit_ratio"], 3), "turnover": round(m["turnover"], 3),
                        "val_ic": round(v.get("ic_mean", np.nan), 4), "val_t": round(v.get("ic_t", np.nan), 2)})
            if fails:
                rows.append({**row, "verdict": "reject", "reasons": "; ".join(fails)}); continue
            entry = {"name": name, "family": "generated", "direction": d, "hypothesis": describe(name),
                     "source": "quantlab.gen (machine-generated, |t|>=3)", "tags": ["generated"],
                     "status": status, "train": m, "validate": v, "added": datetime.now().isoformat(timespec="seconds")}
            new.append(entry)
            known[name] = f
            rows.append({**row, "verdict": f"accept:{status}", "reasons": ""})
        except Exception as e:  # a broken spec is logged, never stops the batch
            rows.append({**row, "verdict": "error", "reasons": f"{type(e).__name__}: {e}"[:200]})

    reg = pd.concat([reg, pd.DataFrame(rows)], ignore_index=True)
    reg.to_csv(REG, index=False)
    acc += new
    json.dump(acc, open(ACC, "w"), indent=1, default=float)
    if new:
        names = {x["name"] for x in lib["factors"]}
        lib["factors"] += [x for x in new if x["name"] not in names]
        json.dump(lib, open(LIB, "w"), indent=2, ensure_ascii=False, default=float)
    daily = json.load(open(DAILY)) if os.path.exists(DAILY) else []
    daily = [x for x in daily if x["date"] != today] + [{
        "date": today, "tested": int((reg["date"] == today).sum()),
        "accepted": int(reg.loc[reg["date"] == today, "verdict"].astype(str).str.startswith("accept").sum()),
        "validated": int((reg.loc[reg["date"] == today, "verdict"] == "accept:validated").sum()),
        "left": len(space()) - len(reg)}]
    json.dump(daily, open(DAILY, "w"), indent=1)
    if verbose:
        print(f"generator: tested {len(rows)}, accepted {len(new)} "
              f"({sum(x['status'] == 'validated' for x in new)} validated); total tested {len(reg)}")
        for x in new:
            print(f"  + {x['name']} [{x['status']}] t={x['train']['ic_t']:.2f} valIC={x['validate'].get('ic_mean', float('nan')):.4f}")
    return {"tested": len(rows), "accepted": new}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=40)
    run(ap.parse_args().n)
