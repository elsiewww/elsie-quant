"""Paper trader: several strategy books traded every US trading day.

Each book is a paper account with its own cash, positions, orders, trade log and
equity history (state/books/<book>.json). One code path for everything:

  for every trading day not yet processed:
    1. fill yesterday's orders at today's open (+/- slippage, commission)
    2. intraday stops / targets from today's high-low
    3. mark to today's close (options: Black-Scholes with VIX as the vol)
    4. read today's close -> orders for tomorrow's open

The first run replays from REPLAY_FROM, so every book has a track record. Days on
or after LIVE_FROM were decided by the daily job as they happened; those trades
are marked live=True. Paper only: there is no broker path.

usage: python -m quantlab.books            # process new days for all books
       python -m quantlab.books --reset    # wipe book state and replay again
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import date, timedelta

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

from .data import ROOT, load_panel

STATE = os.path.join(ROOT, "state", "books")
REPLAY_FROM = "2026-01-02"
LIVE_FROM = "2026-12-15"
SLIP = 5 / 1e4       # 5 bp against us on every fill
FEE = 1 / 1e4        # 1 bp commission
OPT_FEE = 0.65       # per option contract per leg (typical broker fee)

BOOKS = {
    "trader": {"name": "交易员：交易计划", "cash": 100_000, "sweep": True,  # idle cash earns ~T-bill - 0.5% (from 12-16)
               "desc": "多 AVGO/META/ORCL/MSFT（站上 50 日线后回踩 10 日线、收盘重新站上前一天高点才进，2 ATR 止损，3R 止盈，跌破 20 日线出）；"
                       "SPY/IWM 在 200 日线下方反弹到 20 日线失败时做空（止损在反弹高点上 0.5 ATR，2R 止盈，最多拿 10 天）。"
                       "每笔风险 0.5% 净值，AI 三只合计不超过 1.5%。"},
    "small": {"name": "小资金：Robinhood $6,000", "cash": 6_000,
              "desc": "90% 核心仓按 B2 档位：SPY 在 200 日线上方全仓股票；下方 VIX<20 拿 70%，VIX≥20 拿 50%，其余 BIL。"
                      "10% 期权：SPY 在 200 日线上方且 VIX<30 时，每月卖一张 $5 宽的 SPY 看跌价差（约 0.20 delta，约 35 天到期），"
                      "赚到一半或剩 21 天平仓，亏到收入的 2 倍止损；期权累计亏掉一半预算就停。"},
    "trend": {"name": "趋势：SPY 均线 10/200", "cash": 100_000,
              "desc": "10 日线在 200 日线上方满仓 SPY，否则全部 BIL。回测里唯一在验证期站得住的规则。"},
    # Elsie 2026-12-15: "$5,000 给你…小资金 3 倍…目标是发财". Picked by backtest/leverage/REPORT.md.
    "aggr": {"name": "激进 3 倍：$5,000", "cash": 5_000, "live_from": "2026-12-16", "needs": ["TQQQ", "QQQ", "BIL"],
             "desc": "QQQ 收盘在 150 日线上方时满仓 TQQQ（3 倍纳指），跌破就全部换成 BIL，零碎股（12-18 起由 200 日线改为 150 日线）。"
                     "回测（按真实 TQQQ 校准）2008–2017 年化 +34%、2018 年起 +35%，最大回撤约 −56%。"},
    "aggr_vt": {"name": "3 倍·控波动：$5,000", "cash": 5_000, "live_from": "2026-12-16", "needs": ["TQQQ", "QQQ", "BIL"],
                "desc": "QQQ 在 150 日线上方时，杠杆 = 45% ÷ QQQ 近 20 日年化波动，最多 3 倍（用 TQQQ 和 QQQ 配出来），其余 BIL；"
                        "跌破 150 日线全部 BIL（12-18 起，原 200 日线）。回测 2008–17 年化 +30%、2018 起 +29%，最大回撤约 −49%。和激进账户对照。"},
    # 12-28 论文线程交来（quantlab/strategies.py s_lowvol_sector，ab25b22）：训练期过门槛，验证期跑输 SPY → 只当观察账户。
    "lowvol": {"name": "观察：低波动行业 1.5 倍", "cash": 5_000, "live_from": "2026-12-29", "borrow": 0.5,
               "needs": ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"],
               "desc": "观察账户（probation，不算进上真钱的候选）：每月最后一个交易日，在 9 个行业 ETF 里选过去 252 日波动最低的 3 个，"
                       "等权，总仓位 1.5 倍（多出的 0.5 按现金利率 +0.5% 借）。论文：Baker, Bradley & Wurgler 2011；Frazzini & Pedersen 2014。"
                       "回测训练期 2010–22 年化 +19.9%、回撤 −42%；验证期 2023–26 年化 +10.2%，跑输 SPY 的 +17.1%。"},
    # 12-29 期权线程交来（PR 4 backtest/options/combo.py，registry 里 vrp(t=SPY,L=3,rv_n=10,iv_n=10) status=fail）：影子账户，没过门槛。
    "vix_switch": {"name": "影子·没过门槛：VIX 对实现波动 → UPRO", "cash": 5_000, "live_from": "2026-12-30",
                   "needs": ["UPRO", "BIL", "SPY", "^VIX"],
                   "desc": "影子账户（shadow, not passed，不算进上真钱的候选）：每天收盘，^VIX 近 10 日均值 > SPY 近 10 日实现波动"
                           "（日对数收益标准差 × √252 × 100）就下一个开盘满仓 UPRO（3 倍标普），否则全部 BIL。"
                           "信号用当天收盘，成交价是下一个交易日开盘价加 5bp 滑点、1bp 佣金。期权线程回测 2008–26 年化 +35%、"
                           "夏普 0.88（SPY 0.72）、最大回撤 −66%，2026 年 −10%；晚一天交易夏普掉到 0.72。"},
    "vix_switch_late": {"name": "影子·晚一天：同上，信号用前一天收盘", "cash": 5_000, "live_from": "2026-12-30",
                        "needs": ["UPRO", "BIL", "SPY", "^VIX"],
                        "desc": "和“影子·没过门槛”同一条规则，但用前一个交易日收盘的信号（再晚一天成交），用来量晚一天差多少。"
                                "影子账户，不算进上真钱的候选。"},
}


# ---------- helpers ----------

def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_put(S, K, T, vol, r=0.04):
    if T <= 0:
        return max(K - S, 0.0)
    vol = max(vol, 0.05)
    d1 = (math.log(S / K) + (r + vol * vol / 2) * T) / (vol * math.sqrt(T))
    d2 = d1 - vol * math.sqrt(T)
    return K * math.exp(-r * T) * _ncdf(-d2) - S * _ncdf(-d1)


def bs_put_delta(S, K, T, vol, r=0.04):
    vol = max(vol, 0.05)
    d1 = (math.log(S / K) + (r + vol * vol / 2) * T) / (vol * math.sqrt(T))
    return _ncdf(d1) - 1


def _fri_after(d: date, days: int) -> date:
    x = d + timedelta(days=days)
    return x + timedelta(days=(4 - x.weekday()) % 7)


class Ind:
    """Indicators on the full panel, computed once."""

    def __init__(self, p):
        c, h, l = p.close, p.high, p.low
        self.p = p
        self.ma = {n: c.rolling(n).mean() for n in (10, 20, 50, 150, 200)}
        tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()]).groupby(level=0).max()
        self.atr = tr.rolling(14).mean()


# ---------- book state ----------

def _path(k):
    return os.path.join(STATE, f"{k}.json")


def load_book(k):
    if os.path.exists(_path(k)):
        with open(_path(k), encoding="utf-8") as fh:
            return json.load(fh)
    b = BOOKS[k]
    return {"key": k, "name": b["name"], "desc": b["desc"], "start_cash": b["cash"], "cash": float(b["cash"]),
            "pos": {}, "opt": None, "opt_pnl": 0.0, "orders": [], "hist": [], "trades": [], "last": None,
            "live_from": b.get("live_from", LIVE_FROM)}


def save_book(bk):
    os.makedirs(STATE, exist_ok=True)
    bk["trades"] = bk["trades"][-2000:]
    with open(_path(bk["key"]), "w", encoding="utf-8") as fh:
        json.dump(bk, fh, ensure_ascii=False, indent=1, default=float)


def _trade(bk, d, t, side, qty, px, tag, pnl=None, note=""):
    bk["trades"].append({"date": str(d.date()), "ticker": t, "side": side, "qty": round(qty, 4), "px": round(px, 4),
                         "tag": tag, "pnl": None if pnl is None else round(pnl, 2), "note": note,
                         "live": str(d.date()) >= bk.get("live_from", LIVE_FROM)})


def _move(bk, d, t, dq, px, tag, note=""):
    """Change a stock position by dq shares at px (already slipped). Records realised P&L on reductions."""
    pos = bk["pos"].get(t, {"qty": 0.0, "avg": 0.0})
    q0 = pos["qty"]
    fee = abs(dq) * px * FEE
    bk["cash"] -= dq * px + fee
    pnl = None
    if q0 != 0 and np.sign(dq) != np.sign(q0):          # reducing / closing
        closed = min(abs(dq), abs(q0))
        pnl = closed * (px - pos["avg"]) * np.sign(q0) - fee
    q1 = q0 + dq
    if abs(q1) < 1e-9:
        bk["pos"].pop(t, None)
    else:
        if q0 == 0 or np.sign(q1) != np.sign(q0):
            pos = {"qty": q1, "avg": px, "opened": str(d.date())}
        elif np.sign(dq) == np.sign(q0):
            pos["avg"] = (pos["avg"] * q0 + px * dq) / q1
            pos["qty"] = q1
        else:
            pos["qty"] = q1
        bk["pos"][t] = {**bk["pos"].get(t, {}), **pos}
    _trade(bk, d, t, "BUY" if dq > 0 else ("SELL" if q0 > 0 or q1 >= 0 else "SHORT"), abs(dq), px, tag, pnl, note)
    return pnl


def _equity(bk, p, d):
    last = p.close.loc[:d].ffill().iloc[-1]
    e = bk["cash"] + sum(v["qty"] * last[t] for t, v in bk["pos"].items())
    if bk.get("opt"):
        e -= bk["opt"]["value"] * 100 * bk["opt"]["n"]
    return e


# ---------- order execution ----------

def _fill_orders(bk, p, d):
    orders, bk["orders"] = bk["orders"], []
    orders.sort(key=lambda o: o["dq"] > 0)                 # sells / covers first
    for o in orders:
        t = o["ticker"]
        if o.get("kind") == "opt_open":
            _open_spread(bk, p, d, o)
            continue
        if o.get("kind") == "opt_close":
            _close_spread(bk, p, d, o.get("why", ""))
            continue
        op = p.open.at[d, t]
        if pd.isna(op):
            bk["orders"].append(o)
            continue
        dq = o["dq"]
        if o.get("full_exit"):
            dq = -bk["pos"].get(t, {}).get("qty", 0.0)
            if dq == 0:
                continue
        px = op * (1 + SLIP) if dq > 0 else op * (1 - SLIP)
        if dq > 0 and bk["pos"].get(t, {}).get("qty", 0) >= 0:  # buying long: never beyond cash (+ allowed borrowing)
            room = bk["cash"] + BOOKS[bk["key"]].get("borrow", 0) * _equity(bk, p, d)
            afford = room / (px * (1 + FEE))
            dq = min(dq, afford if o.get("frac") else math.floor(afford))
            if dq <= 0:
                continue
        _move(bk, d, t, dq, px, o["tag"], o.get("note", ""))
        if "stop" in o and t in bk["pos"]:
            r = abs(px - o["stop"])
            bk["pos"][t].update({"tag": o["tag"], "stop": o["stop"], "target": px + o["rmult"] * r * np.sign(dq), "r": r,
                                 "max_days": o.get("max_days")})


def _intraday_exits(bk, p, d):
    for t, v in list(bk["pos"].items()):
        if "stop" not in v:
            continue
        op, hi, lo = p.open.at[d, t], p.high.at[d, t], p.low.at[d, t]
        if pd.isna(op):
            continue
        long = v["qty"] > 0
        if long and lo <= v["stop"]:
            px, why = min(op, v["stop"]), "止损"
        elif not long and hi >= v["stop"]:
            px, why = max(op, v["stop"]), "止损"
        elif long and hi >= v["target"]:
            px, why = max(op, v["target"]), "止盈"
        elif not long and lo <= v["target"]:
            px, why = min(op, v["target"]), "止盈"
        else:
            continue
        px = px * (1 - SLIP) if long else px * (1 + SLIP)
        _move(bk, d, t, -v["qty"], px, v.get("tag", "exit"), why)


# ---------- options (small book) ----------

def _vix(p, d):
    v = p.close.at[d, "^VIX"] if "^VIX" in p.close else np.nan
    return float(v) / 100 if not pd.isna(v) else 0.2


def _slip(vol):
    """Cents per contract-share we give up vs model mid on a $5 SPY put spread.
    5 cents in calm markets (VIX 20 or lower); wider as VIX rises, the way quotes widen in a selloff."""
    return 0.05 * max(1.0, vol / 0.20)


def _spread_value(o, S, d, vol):
    T = max((pd.Timestamp(o["expiry"]) - d).days, 0) / 365
    # VIX ~ 30-day at-the-money vol; out-of-the-money puts trade at higher vol (skew)
    return bs_put(S, o["short"], T, vol + 0.02) - bs_put(S, o["long"], T, vol + 0.03)


OPT_DELTA, OPT_DTE = 0.20, 35
OPT_VIX_MIN = 0.0          # only open a spread when VIX >= this (backtest/books/OPT_VIX.md)
OPT_RESET_YEARLY = False   # stop-after-half-the-budget counted per calendar year (backtest/books/OPT_RESET.md)   # short-put target delta and days to expiry (backtest/books/OPT_PARAMS.md)


def _open_spread(bk, p, d, o):
    S, vol = float(p.open.at[d, "SPY"]), o["vol"]
    expiry = _fri_after(d.date(), OPT_DTE)
    T = (pd.Timestamp(expiry) - d).days / 365
    k = 5 * math.floor(S / 5)
    while k > 5 and bs_put_delta(S, k, T, vol) < -OPT_DELTA:
        k -= 5
    spread = {"short": float(k), "long": float(k - 5), "expiry": str(expiry), "opened": str(d.date()), "n": 1}
    credit = _spread_value(spread, S, d, vol) - _slip(vol)      # fill worse than model mid
    if credit < 0.30:
        return
    spread.update({"credit": credit, "value": credit + _slip(vol)})
    bk["cash"] += credit * 100 - 2 * OPT_FEE
    bk["opt"] = spread
    _trade(bk, d, f"SPY {expiry:%m/%d} {k:.0f}/{k-5:.0f}P", "SELL", 1, credit, "options", None,
           f"卖看跌价差，收 ${credit*100:.0f}，最大亏损 ${(5-credit)*100:.0f}")


def _close_spread(bk, p, d, why, settle=False):
    o = bk["opt"]
    if not o:
        return
    if settle:
        S = float(p.close.at[d, "SPY"])
        cost = min(max(o["short"] - S, 0), 5.0)
        fee = 0.0
    else:
        S = float(p.open.at[d, "SPY"])
        cost = max(_spread_value(o, S, d, _vix(p, d)) + _slip(_vix(p, d)), 0.0)
        fee = 2 * OPT_FEE
    bk["cash"] -= cost * 100 + fee
    pnl = (o["credit"] - cost) * 100 - 2 * OPT_FEE - fee
    bk["opt_pnl"] += pnl
    exp = pd.Timestamp(o["expiry"])
    _trade(bk, d, f"SPY {exp:%m/%d} {o['short']:.0f}/{o['long']:.0f}P", "BUY", 1, cost, "options", pnl, why)
    bk["opt"] = None


# ---------- strategies: read today's close, queue orders for tomorrow ----------

def _target_orders(bk, p, d, weights, tag, frac=False, band=0.01):
    """Orders that move the book to target weights (sells first)."""
    last = p.close.loc[d]
    eq = _equity(bk, p, d)
    for t in set(weights) | set(bk["pos"]):
        px = last[t]
        want = weights.get(t, 0) * eq / px
        want = round(want, 4) if frac else math.floor(want)
        dq = want - bk["pos"].get(t, {}).get("qty", 0.0)
        if abs(dq * px) < max(25, band * eq):            # don't churn small differences
            continue
        bk["orders"].append({"ticker": t, "dq": dq, "tag": tag, "frac": frac})


def strat_trend(bk, p, ind, d):
    on = ind.ma[10].at[d, "SPY"] > ind.ma[200].at[d, "SPY"]
    _target_orders(bk, p, d, {"SPY": 0.995} if on else {"BIL": 0.995}, "trend")


def _opt_loss(bk, d):
    """Options P&L that counts toward the stop: all of it, or this calendar year's."""
    if not OPT_RESET_YEARLY:
        return bk["opt_pnl"]
    y = str(d.date())[:4]
    return sum(t["pnl"] for t in bk["trades"] if t["tag"] == "options" and t["pnl"] is not None and t["date"][:4] == y)


def strat_small(bk, p, ind, d):
    spy, ma200 = p.close.at[d, "SPY"], ind.ma[200].at[d, "SPY"]
    vix = _vix(p, d) * 100
    tier = 1.0 if spy > ma200 else (0.7 if vix < 20 else 0.5)
    eq = _equity(bk, p, d)
    opt_cash = max(bk["start_cash"] * 0.10 + bk["opt_pnl"], 0)
    core = (eq - opt_cash) / eq
    w = {"SPY": core * tier, "BIL": core * (1 - tier) + opt_cash / eq * 0.995}
    _target_orders(bk, p, d, w, "core", frac=True)
    o = bk.get("opt")
    if o:
        exp = pd.Timestamp(o["expiry"])
        o["value"] = _spread_value(o, spy, d, _vix(p, d))
        dte = (exp - d).days
        if d >= exp:
            _close_spread(bk, p, d, "到期结算", settle=True)
        elif o["value"] <= o["credit"] * 0.5:
            bk["orders"].append({"kind": "opt_close", "why": "赚到一半，平仓", "ticker": "SPY", "dq": -1})
        elif o["value"] >= o["credit"] * 3:
            bk["orders"].append({"kind": "opt_close", "why": "亏到收入的 2 倍，止损", "ticker": "SPY", "dq": -1})
        elif dte <= 21:
            bk["orders"].append({"kind": "opt_close", "why": "剩 21 天，平仓", "ticker": "SPY", "dq": -1})
    elif spy > ma200 and OPT_VIX_MIN <= vix < 30 and _opt_loss(bk, d) > -0.5 * bk["start_cash"] * 0.10:
        opened = [t for t in bk["trades"] if t["tag"] == "options" and t["side"] == "SELL"]
        this_month = opened and opened[-1]["date"][:7] == str(d.date())[:7]
        if not this_month:
            bk["orders"].append({"kind": "opt_open", "vol": _vix(p, d), "ticker": "SPY", "dq": -1})


HALT_DD, RESUME_DD, COOL_DAYS = 0.10, 0.05, 20   # PRD guardrail: no new trader entries past a 10% drawdown


def _halted(bk, eq):
    """Stop new entries once equity is 10% below its peak. Resume under 5%, or after a
    20-trading-day pause (then the drawdown is measured from that day's equity).

    Before 2026-12-16 the only way out was recovering to within 5% of the peak, which a
    book that stopped trading can never do: the 2010-2026 backtest stayed halted from
    2019 onward (backtest/books/REPORT.md). Exits keep running while halted.
    """
    base = bk.get("peak_from")
    hist = [x["equity"] for x in bk["hist"] if base is None or x["date"] >= base]
    peak = max([eq] + hist + ([bk["start_cash"]] if base is None else []))
    dd = 1 - eq / peak
    if bk.get("halt"):
        bk["halt_days"] = bk.get("halt_days", 0) + 1
        if dd < RESUME_DD or bk["halt_days"] >= COOL_DAYS:
            bk["halt"], bk["halt_days"] = False, 0
            if dd >= RESUME_DD:
                bk["peak_from"] = bk["hist"][-1]["date"] if bk["hist"] else None
            return False
        return True
    if dd > HALT_DD:
        bk["halt"], bk["halt_days"] = True, 0
    return bk.get("halt", False)


AI = ["AVGO", "META", "ORCL", "MSFT"]   # MSFT added 2026-12-17 (backtest/books/AI_LONGS.md)
SHORTS = ["SPY", "IWM"]


def strat_trader(bk, p, ind, d):
    c, h, eq = p.close.loc[d], p.high.loc[d], _equity(bk, p, d)
    ma10, ma20, ma50, ma200, atr = (ind.ma[10].loc[d], ind.ma[20].loc[d], ind.ma[50].loc[d],
                                    ind.ma[200].loc[d], ind.atr.loc[d])
    i = p.close.index.get_loc(d)
    prev_h = p.high.iloc[i - 1]
    recent_c, recent_ma10 = p.close.iloc[i - 3:i], ind.ma[10].iloc[i - 3:i]

    # exits at the close (stops / targets are handled intraday)
    for t, v in list(bk["pos"].items()):
        held = (d - pd.Timestamp(v.get("opened", str(d.date())))).days
        if v["qty"] > 0 and c[t] < ma20[t]:
            bk["orders"].append({"ticker": t, "dq": -v["qty"], "full_exit": True, "tag": "ai_long", "note": "收盘跌破 20 日线"})
        elif v["qty"] < 0 and (c[t] > ma20[t] or held >= 14):
            why = "收盘站回 20 日线" if c[t] > ma20[t] else "持有满 10 个交易日"
            bk["orders"].append({"ticker": t, "dq": -v["qty"], "full_exit": True, "tag": "short_rally", "note": why})

    if _halted(bk, eq):
        return
    exiting = {o["ticker"] for o in bk["orders"]}
    ai_risk = sum(v["qty"] * v["r"] for t, v in bk["pos"].items() if t in AI and t not in exiting)
    for t in AI:
        if t in bk["pos"] or pd.isna(atr[t]):
            continue
        if c[t] > ma50[t] and (recent_c[t] < recent_ma10[t]).any() and c[t] > prev_h[t]:
            stop_d = 2 * atr[t]
            risk = min(0.005 * eq, 0.015 * eq - ai_risk)
            qty = math.floor(min(risk / stop_d, 0.20 * eq / c[t]))
            if qty > 0:
                ai_risk += qty * stop_d
                bk["orders"].append({"ticker": t, "dq": qty, "tag": "ai_long", "stop": c[t] - stop_d, "rmult": 3,
                                     "note": "回踩后收盘站上前高"})
    for t in (SHORTS if BOOKS[bk["key"]].get("shorts", True) else []):
        if t in bk["pos"] or pd.isna(atr[t]):
            continue
        if c[t] < ma200[t] and h[t] >= ma20[t] and c[t] < ma20[t] and c[t] < p.open.at[d, t]:
            stop = h[t] + 0.5 * atr[t]
            qty = math.floor(min(0.005 * eq / (stop - c[t]), 0.25 * eq / c[t]))
            if qty > 0:
                bk["orders"].append({"ticker": t, "dq": -qty, "tag": "short_rally", "stop": stop, "rmult": 2,
                                     "note": "200 日线下方，反弹到 20 日线失败"})


AGGR_MA150_FROM = pd.Timestamp("2026-12-18")  # backtest/leverage/VARIANTS.md; earlier days keep the 200-day rule


def strat_aggr(bk, p, ind, d):
    n = 150 if pd.Timestamp(d) >= AGGR_MA150_FROM else 200
    up = p.close.at[d, "QQQ"] > ind.ma[n].at[d, "QQQ"]
    _target_orders(bk, p, d, {"TQQQ": 0.995} if up else {"BIL": 0.995}, "lev3", frac=True)


def strat_aggr_vt(bk, p, ind, d):
    i = p.close.index.get_loc(d)
    r = p.close["QQQ"].iloc[i - 20:i + 1].pct_change().dropna()
    n = 150 if pd.Timestamp(d) >= AGGR_MA150_FROM else 200
    up = p.close.at[d, "QQQ"] > ind.ma[n].at[d, "QQQ"]
    lev = min(3.0, 0.45 / (r.std() * math.sqrt(252))) if up and r.std() > 0 else 0.0
    w3 = min(max((lev - 1) / 2, 0), 1)
    w1 = min(lev, 1) - w3
    w = {"TQQQ": w3 * 0.995, "QQQ": w1 * 0.995, "BIL": (1 - w3 - w1) * 0.995}
    _target_orders(bk, p, d, {k: v for k, v in w.items() if v > 0.001}, "lev_vt", frac=True, band=0.08)


LOWVOL_SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
_NYSE_ISH = pd.offsets.CustomBusinessDay(calendar=USFederalHolidayCalendar())


def strat_lowvol(bk, p, ind, d):
    """Monthly: the 3 lowest 252-day-vol sector SPDRs, equal weight, 1.5x gross (s_lowvol_sector top=3 L=1.5 n=252).
    Decides at the close of the last trading day of the month (known in advance from the holiday calendar),
    or on the first day if the book is empty."""
    month_end = (pd.Timestamp(d) + _NYSE_ISH).month != pd.Timestamp(d).month
    if not month_end and bk["pos"]:
        return
    i = p.close.index.get_loc(d)
    r = p.close[LOWVOL_SECTORS].iloc[max(0, i - 252):i + 1].pct_change().iloc[1:]
    if len(r) < 252 or r.isna().any().any():
        return
    pick = r.std().nsmallest(3).index
    gross = 1 + BOOKS["lowvol"]["borrow"]
    _target_orders(bk, p, d, {t: gross / 3 * 0.995 for t in pick}, "lowvol", frac=True, band=0.02)


def _vrp_up(p, d, lag=0):
    """vrp(t=SPY, iv_n=10, rv_n=10): 10-day mean of ^VIX above SPY's 10-day realised vol (std of daily log
    returns, ddof=1, x sqrt(252) x 100), using the close `lag` trading days before d. None if data is missing."""
    i = p.close.index.get_loc(d) - lag
    if i < 11:
        return None
    vix = p.close["^VIX"].iloc[i - 9:i + 1].dropna()
    lr = np.log(p.close["SPY"].iloc[i - 10:i + 1]).diff().dropna()
    if len(vix) < 8 or len(lr) < 10:
        return None
    return float(vix.mean()) > float(lr.std() * math.sqrt(252) * 100), float(vix.mean()), float(lr.std() * math.sqrt(252) * 100)


def _strat_vix(bk, p, d, lag, tag):
    r = _vrp_up(p, d, lag)
    if r is None:
        return
    up, vix, rv = r
    sig = str(p.close.index[p.close.index.get_loc(d) - lag].date())
    bk["signal"] = {"signal_close": sig, "vix10": round(vix, 2), "rv10": round(rv, 2), "hold": "UPRO" if up else "BIL"}
    _target_orders(bk, p, d, {"UPRO": 0.995} if up else {"BIL": 0.995}, tag, frac=True)
    for o in bk["orders"]:
        if o["tag"] == tag and not o.get("note"):
            o["note"] = f"信号 {sig} 收盘：VIX10 {vix:.1f} vs RV10 {rv:.1f}；下一开盘成交"


def strat_vix_switch(bk, p, ind, d):
    _strat_vix(bk, p, d, 0, "vrp")


def strat_vix_switch_late(bk, p, ind, d):
    _strat_vix(bk, p, d, 1, "vrp_late")


STRATS = {"vix_switch": strat_vix_switch, "vix_switch_late": strat_vix_switch_late, "trader": strat_trader, "small": strat_small, "trend": strat_trend,
          "aggr": strat_aggr, "aggr_vt": strat_aggr_vt, "lowvol": strat_lowvol}


# ---------- driver ----------

SWEEP_HAIRCUT = 0.005  # broker pays roughly T-bill yield minus ~0.5%/yr on idle cash


BORROW_SPREAD = 0.005  # borrowed cash costs roughly T-bill yield + ~0.5%/yr


def _sweep(bk, p, d):
    """Interest on idle cash (broker cash sweep), approximated by BIL's daily return minus a haircut;
    books allowed to borrow pay BIL's return plus a spread on negative cash."""
    cfg = BOOKS[bk["key"]]
    borrowing = cfg.get("borrow") and bk["cash"] < 0
    if not (borrowing or (cfg.get("sweep") and bk["cash"] > 0)) or "BIL" not in p.close:
        return
    i = p.close.index.get_loc(d)
    if i == 0:
        return
    r = p.close["BIL"].iloc[i] / p.close["BIL"].iloc[i - 1] - 1
    if np.isfinite(r):
        bk["cash"] *= 1 + r + (BORROW_SPREAD if borrowing else -SWEEP_HAIRCUT) / 252


def step(bk, p, ind, d):
    _sweep(bk, p, d)
    _fill_orders(bk, p, d)
    _intraday_exits(bk, p, d)
    STRATS[bk["key"]](bk, p, ind, d)
    eq = _equity(bk, p, d)
    bk["hist"].append({"date": str(d.date()), "equity": round(eq, 2), "spy": round(float(p.close.at[d, "SPY"]), 4)})
    bk["last"] = str(d.date())


def run(reset=False, verbose=True):
    p = load_panel()
    ind = Ind(p)
    days = p.close.index[p.close.index >= REPLAY_FROM]
    out = {}
    for k in BOOKS:
        miss = [t for t in BOOKS[k].get("needs", []) if t not in p.close.columns or p.close[t].loc[REPLAY_FROM:].isna().all()]
        if miss:   # wait for the data instead of replaying a year of cash
            if verbose:
                print(f"{k}: waiting for {miss} in data/prices.csv")
            continue
        bk = None if reset else load_book(k)
        if bk is None or reset:
            if os.path.exists(_path(k)):
                os.remove(_path(k))
            bk = load_book(k)
        new = [d for d in days if bk["last"] is None or d > pd.Timestamp(bk["last"])]
        for d in new:
            step(bk, p, ind, d)
        save_book(bk)
        h = bk["hist"]
        out[k] = {"days": len(new), "equity": h[-1]["equity"] if h else None,
                  "day_pnl": round(h[-1]["equity"] - h[-2]["equity"], 2) if len(h) > 1 else 0,
                  "asof": bk["last"], "ret": round(h[-1]["equity"] / bk["start_cash"] - 1, 4) if h else 0,
                  "trades_today": [t for t in bk["trades"] if t["date"] == bk["last"]],
                  "queued": bk["orders"]}
    with open(os.path.join(STATE, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, default=float)
    if verbose:
        print(json.dumps(out, ensure_ascii=False, indent=1, default=float))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    run(reset=a.reset)
