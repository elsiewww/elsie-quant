"""MINER harness: mine candidate factors; only candidates that clear every gate
(IC, IC t-stat, hit ratio, turnover, novelty vs library) enter the library.

Gates are judged on the TRAIN window only. The VALIDATE window is reported and
sets a status (validated / probation), it never changes the training verdict.

usage: python -m quantlab.miner [--combos]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
from datetime import datetime

import numpy as np
import pandas as pd

from .data import ROOT, load_panel, load_settings, membership
from .factors import Candidate, smooth_candidate, zoo
from .metrics import evaluate, forward_returns, rebalance_dates

LIB_PATH = os.path.join(ROOT, "state", "factor_library.json")
LOG_PATH = os.path.join(ROOT, "state", "miner_log.csv")


def xs_corr(a: pd.DataFrame, b: pd.DataFrame, dates) -> float:
    ra, rb = a.loc[dates].rank(axis=1), b.loc[dates].rank(axis=1)
    return float(ra.corrwith(rb, axis=1).mean())


def combo_candidates(passed: list[Candidate]) -> list[Candidate]:
    out = []
    for a, b in itertools.combinations(passed, 2):
        if a.family == b.family:
            continue
        def fn(p, a=a, b=b):
            return a.fn(p).rank(axis=1, pct=True) * a.direction + b.fn(p).rank(axis=1, pct=True) * b.direction
        c = Candidate(f"{a.name}+{b.name}", f"{a.family}x{b.family}",
                      f"combine: {a.hypothesis}; and {b.hypothesis}", f"{a.source} | {b.source}",
                      fn, sorted(set(a.tags + b.tags)))
        out.append(c)
    return out


def check_gates(m: dict, g: dict) -> list[str]:
    fails = []
    if m.get("n", 0) < 10:
        return ["too few observations"]
    if abs(m["ic_mean"]) < g["min_abs_ic"]:
        fails.append(f"|IC| {abs(m['ic_mean']):.4f} < {g['min_abs_ic']}")
    if abs(m["ic_t"]) < g["min_ic_t"]:
        fails.append(f"|IC t| {abs(m['ic_t']):.2f} < {g['min_ic_t']}")
    if m["hit_ratio"] < g["min_hit_ratio"]:
        fails.append(f"hit {m['hit_ratio']:.3f} < {g['min_hit_ratio']}")
    # Post-mortem 2026-12-15: a flat turnover cap threw out the strongest signals (short-term
    # reversal, overnight) although they pay for their trading. High turnover is allowed when the
    # long-short spread still earns enough AFTER costs.
    if m["turnover"] > g["max_turnover"] and not m.get("ls_net_sharpe", 0) >= g.get("min_net_sharpe_if_high_turnover", 9):
        fails.append(f"turnover {m['turnover']:.2f} > {g['max_turnover']} and net LS Sharpe "
                     f"{m.get('ls_net_sharpe', float('nan')):.2f} < {g.get('min_net_sharpe_if_high_turnover')}")
    return fails


def run(combos: bool = False, verbose: bool = True) -> dict:
    s = load_settings()
    g, h = s["miner_gates"], s["horizon_days"]
    panel = load_panel()
    stocks = panel.stocks
    member = membership(panel)
    fwd = forward_returns(panel.close[stocks], h)
    idx = panel.close.index
    tr = rebalance_dates(idx[(idx >= s["train"][0]) & (idx <= s["train"][1])], h)
    va = rebalance_dates(idx[(idx >= s["validate"][0]) & (idx <= s["validate"][1])], h)
    va = va[va <= idx[-1 - h]] if len(idx) > h else va

    library, log, values = [], [], {}

    def consider(c: Candidate):
        f = c.fn(panel)[stocks].replace([np.inf, -np.inf], np.nan).where(member)
        m = evaluate(f, fwd, tr, h)
        if m.get("n", 0) < 10:
            log.append({"name": c.name, "verdict": "reject", "reasons": "too few observations"}); return
        direction = 1 if m["ic_mean"] >= 0 else -1
        c.direction = direction
        f = f * direction
        m = evaluate(f, fwd, tr, h)
        fails = check_gates(m, g)
        corr_to = None
        for lib in library:
            cor = xs_corr(f, values[lib["name"]], tr)
            if abs(cor) > g["max_corr_to_library"]:
                corr_to = (lib["name"], cor)
                fails.append(f"corr {cor:.2f} with {lib['name']} > {g['max_corr_to_library']}")
                break
        v = evaluate(f, fwd, va, h) if len(va) > 10 else {}
        row = {"name": c.name, "family": c.family, "direction": direction,
               **{f"train_{k}": round(x, 4) for k, x in m.items()},
               **{f"val_{k}": round(x, 4) for k, x in v.items()}}
        if fails:
            log.append({**row, "verdict": "reject", "reasons": "; ".join(fails)})
            return
        oos_ok = v.get("ic_mean", 0) >= s["validation_gate"]["min_ic_same_sign"]
        status = "validated" if oos_ok else "probation"
        library.append({"name": c.name, "family": c.family, "direction": direction,
                        "hypothesis": c.hypothesis, "source": c.source, "tags": c.tags,
                        "status": status, "train": m, "validate": v,
                        "added": datetime.now().isoformat(timespec="seconds")})
        values[c.name] = f
        c.passed = True
        log.append({**row, "verdict": f"accept:{status}", "reasons": ""})

    cands = zoo()
    # Evaluate strongest-first so the novelty gate keeps the better of two twins.
    pre = []
    for c in cands:
        f = c.fn(panel)[stocks].replace([np.inf, -np.inf], np.nan).where(member)
        m = evaluate(f, fwd, tr, h)
        pre.append((abs(m.get("ic_t", 0)), c))
    for _, c in sorted(pre, key=lambda x: -x[0]):
        consider(c)
    # Turnover repair: a candidate that failed ONLY the turnover gate gets one
    # EMA-smoothed retry (one variant per idea, to limit multiple testing).
    turnover_only = [r["name"] for r in log if r.get("verdict") == "reject"
                     and r.get("reasons", "").startswith("turnover") and ";" not in r.get("reasons", "")]
    by_name = {c.name: c for c in cands}
    for n in turnover_only:
        consider(smooth_candidate(by_name[n], 10))
    if combos:
        passed = [c for c in cands if getattr(c, "passed", False)]
        for c in combo_candidates(passed):
            consider(c)

    # keep factors the daily generator accepted (quantlab/gen.py); they were checked when added
    gen_path = os.path.join(ROOT, "state", "mining", "accepted.json")
    if os.path.exists(gen_path):
        have = {x["name"] for x in library}
        library += [x for x in json.load(open(gen_path)) if x["name"] not in have]

    os.makedirs(os.path.dirname(LIB_PATH), exist_ok=True)
    with open(LIB_PATH, "w", encoding="utf-8") as fh:
        json.dump({"generated": datetime.now().isoformat(timespec="seconds"),
                   "train": s["train"], "validate": s["validate"], "gates": g,
                   "factors": library}, fh, indent=2, ensure_ascii=False, default=float)
    pd.DataFrame(log).to_csv(LOG_PATH, index=False)
    if verbose:
        print(f"candidates={len(log)} accepted={len(library)} -> {LIB_PATH}")
        for f in library:
            print(f"  {f['name']:<28} dir={f['direction']:+d} trainIC={f['train']['ic_mean']:.4f} "
                  f"hit={f['train']['hit_ratio']:.2f} to={f['train']['turnover']:.2f} "
                  f"valIC={f['validate'].get('ic_mean', float('nan')):.4f} [{f['status']}]")
    return {"library": library, "log": log}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--combos", action="store_true", help="also mine pairwise combos of accepted factors")
    run(ap.parse_args().combos)
