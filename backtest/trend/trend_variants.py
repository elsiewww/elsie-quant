"""Trend account variants: which SPY/BIL switch rule? (BACKLOG #9)

Same mechanics as the live trend book: signal at the close, switch at the next open,
6 bp per switch (5 bp slippage + 1 bp fee). Parameters are chosen on 2010-2022 (train)
by Sharpe; 2023-2026 (validate) is only looked at, never used to choose.

Variants
- ma a/b: SPY in when MA(a) > MA(b), else BIL (live rule is 10/200)
- px>200: SPY close above its 200-day average
- dual momentum: SPY when its 12-month return beats BIL's (absolute momentum, Antonacci's GEM
  without the foreign leg: there is no EFA in the panel)
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from quantlab.data import load_panel  # noqa: E402

COST = 0.0006
TRAIN = ("2010-01-01", "2022-12-31")
VALID = ("2023-01-01", "2026-12-31")


def run(on: pd.Series, o: pd.DataFrame, c: pd.DataFrame) -> pd.Series:
    """Daily returns. on[d] is decided at close d; held from open d+1."""
    pos = on.shift(1).fillna(False).astype(bool)          # what we hold during day d (from its open)
    prev = pos.shift(1).fillna(False).astype(bool)
    r_spy_cc, r_bil_cc = c["SPY"].pct_change(), c["BIL"].pct_change()
    # on a switch day: old asset close(d-1)->open(d), new asset open(d)->close(d)
    oc = {t: c[t] / o[t] - 1 for t in ("SPY", "BIL")}
    co = {t: o[t] / c[t].shift(1) - 1 for t in ("SPY", "BIL")}
    same = np.where(pos, r_spy_cc, r_bil_cc)
    sw = np.where(pos, (1 + co["BIL"]) * (1 + oc["SPY"]) - 1, (1 + co["SPY"]) * (1 + oc["BIL"]) - 1)
    switch = pos != prev
    r = pd.Series(np.where(switch, sw - COST, same), index=c.index)
    return r.fillna(0.0), int(switch.sum())


def stats(r: pd.Series) -> dict:
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    sh = r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else 0.0
    dd = (eq / eq.cummax() - 1).min()
    return {"cagr": cagr, "sharpe": sh, "max_dd": dd}


def main():
    p = load_panel()
    c, o = p.close[["SPY", "BIL"]].dropna(), p.open[["SPY", "BIL"]].dropna()
    idx = c.index.intersection(o.index)
    c, o = c.loc[idx], o.loc[idx]
    s = c["SPY"]
    ma = lambda n: s.rolling(n).mean()
    V = {f"ma {a}/{b}": ma(a) > ma(b) for a, b in [(10, 200), (50, 200), (20, 100), (10, 100), (20, 200)]}
    V["px>200"] = s > ma(200)
    V["dual momentum 12m"] = s.pct_change(252) > c["BIL"].pct_change(252)
    V["SPY hold"] = pd.Series(True, index=idx)
    rows = {}
    for name, on in V.items():
        r, n = run(on, o, c)
        row = {"switches": n}
        for lab, (a, b) in (("train", TRAIN), ("valid", VALID)):
            seg = r.loc[a:b]
            row[lab] = stats(seg)
            row[lab + "_switches"] = int((on.shift(1) != on.shift(2)).loc[a:b].sum())
        rows[name] = row
    cand = {k: v for k, v in rows.items() if k != "SPY hold"}
    best = max(cand, key=lambda k: cand[k]["train"]["sharpe"])
    live = "ma 10/200"
    f = lambda x: f"{x * 100:+.1f}%"
    lines = ["# 趋势账户：换哪条均线规则（BACKLOG #9）", "",
             f"SPY 和 BIL 二选一，收盘出信号、次日开盘换仓，每次换仓 6bp。训练 {TRAIN[0][:4]}–{TRAIN[1][:4]} 按夏普选，"
             f"验证 {VALID[0][:4]}–{c.index[-1]:%Y-%m-%d} 只看不选。数据到 {c.index[-1]:%Y-%m-%d}。", "",
             "| 规则 | 训练年化 | 训练回撤 | 训练夏普 | 训练换仓 | 验证年化 | 验证回撤 | 验证夏普 | 验证换仓 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for k, v in sorted(rows.items(), key=lambda kv: -kv[1]["train"]["sharpe"]):
        t, va = v["train"], v["valid"]
        tag = " （实跑）" if k == live else (" （训练最好）" if k == best else "")
        lines.append(f"| {k}{tag} | {f(t['cagr'])} | {f(t['max_dd'])} | {t['sharpe']:.2f} | {v['train_switches']} | "
                     f"{f(va['cagr'])} | {f(va['max_dd'])} | {va['sharpe']:.2f} | {v['valid_switches']} |")
    b, l = rows[best], rows[live]
    better_train = b["train"]["sharpe"] > l["train"]["sharpe"] + 0.05
    not_worse_valid = b["valid"]["sharpe"] >= l["valid"]["sharpe"] - 0.05
    switch = best != live and better_train and not_worse_valid
    lines += ["", f"训练期最好的是 **{best}**（夏普 {b['train']['sharpe']:.2f}，实跑的 10/200 是 {l['train']['sharpe']:.2f}）；"
              f"验证期 {b['valid']['sharpe']:.2f} 对 {l['valid']['sharpe']:.2f}。",
              "结论：" + (f"换成 {best}（训练期好出 0.05 以上，验证期不差）。" if switch else
                         "不换，实跑继续用 10/200（训练期没有好出 0.05 以上，或验证期变差）。"),
              "", "回测，不是投资建议。"]
    out = os.path.dirname(os.path.abspath(__file__))
    open(os.path.join(out, "REPORT.md"), "w").write("\n".join(lines) + "\n")
    json.dump({"best": best, "live": live, "switch": switch, "rows": rows}, open(os.path.join(out, "variants.json"), "w"),
              indent=1, default=float)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
