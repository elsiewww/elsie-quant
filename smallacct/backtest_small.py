"""小资金账户（$5k–$10k）方案回测：稳健核心仓 + 小比例期权卫星仓

数据: data/prices.csv.gz (Yahoo 复权日线, SPY / BIL / ^VIX)，2008-01 ~ 最新。
期权没有历史报价，用 Black-Scholes 近似定价：
  * 隐含波动率 = ATM_MULT × VIX（VIX 是 30 天方差互换报价，通常高于平值 IV），
    再加偏斜：IV(K) = ATM − SKEW × ln(K/S)，下限 0.6 × ATM（虚值看跌更贵、虚值看涨更便宜）。
  * 每月第一个交易日开仓，下个月第一个交易日到期（约 30 个日历日），每天按当天 VIX 重新定价，
    用于止盈止损和每日净值。到期按内在价值结算。
  * 成本：每张每腿 $0.04 监管费（Robinhood 2026 收费表）+ 每股每腿 SLIP 美元滑点，开、平各算一次。
合约大小按“今天”的比例缩放：起始时一张 SPY 合约名义 = 100 × 今天 SPY 价格 ($697)，之后随 SPY 涨跌。
这样 $6,000 账户“一张合约太大”的颗粒度问题和今天一样真实。

用法: python smallacct/backtest_small.py [--start-cash 6000] [--out smallacct/results]
"""
from __future__ import annotations

import argparse
import json
import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

FEE = 0.04          # $/张/腿
SLIP = 0.03         # $/股/腿, 开平各一次
COST_STOCK = 0.0005  # ETF 单边成本
SOFT = {"bull_calm": 1.0, "bull_volatile": 1.0, "bear_calm": 0.7, "bear_volatile": 0.5}
TIERS = {"bull_calm": 1.0, "bull_volatile": 0.8, "bear_calm": 0.6, "bear_volatile": 0.3}
PERIODS = {"全期 2008-10~2026": ("2008-10-01", "2026-12-31"),
           "2008-10~2012 (金融危机后)": ("2008-10-01", "2012-12-31"),
           "2020~2022 (疫情+加息熊市)": ("2020-01-01", "2022-12-31"),
           "2023~2026 (近期牛市)": ("2023-01-01", "2026-12-31")}


# ------------------------------------------------------------------ 数据
def load(path):
    raw = pd.read_csv(path, parse_dates=["date"])
    px = raw[raw.ticker.isin(["SPY", "BIL", "^VIX"])].pivot(index="date", columns="ticker", values="close")
    px = px.rename(columns={"^VIX": "VIX"}).dropna(subset=["SPY", "BIL"]).ffill()
    return px


def regime(px):
    ma = px.SPY.rolling(200).mean()
    bull = px.SPY > ma
    calm = px.VIX < 20
    r = np.where(bull & calm, "bull_calm", np.where(bull, "bull_volatile",
                 np.where(calm, "bear_calm", "bear_volatile")))
    return pd.Series(r, index=px.index).where(ma.notna())


# ------------------------------------------------------------------ 期权定价
def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(S, K, T, r, iv, call):
    if T <= 1e-6:
        return max(S - K, 0.0) if call else max(K - S, 0.0)
    v = iv * math.sqrt(T)
    d1 = (math.log(S / K) + (r + iv * iv / 2) * T) / v
    d2 = d1 - v
    if call:
        return S * ncdf(d1) - K * math.exp(-r * T) * ncdf(d2)
    return K * math.exp(-r * T) * ncdf(-d2) - S * ncdf(-d1)


def delta(S, K, T, r, iv, call):
    d1 = (math.log(S / K) + (r + iv * iv / 2) * T) / (iv * math.sqrt(T))
    return ncdf(d1) if call else ncdf(d1) - 1


class Vol:
    def __init__(self, atm_mult=0.9, skew=0.9):
        self.a, self.k = atm_mult, skew

    def __call__(self, vix, S, K):
        atm = self.a * vix / 100
        return max(atm - self.k * math.log(K / S), 0.6 * atm)


# ------------------------------------------------------------------ 期权卫星策略
class Spread:
    """legs: list of (sign, call, K); sign +1 买入, -1 卖出。单位: 每股。"""

    def __init__(self, legs, expiry, n, kind, entry_val, maxloss, scale):
        self.legs, self.expiry, self.n, self.kind = legs, expiry, n, kind
        self.entry_val, self.maxloss, self.scale = entry_val, maxloss, scale

    def value(self, S, T, r, vol, vix):
        return sum(s * bs(S, K, T, r, vol(vix, S, K), c) for s, c, K in self.legs)


def strike_for_delta(S, T, r, vol, vix, target, call, step):
    """在 step 网格上找最接近目标 delta 的执行价。"""
    best, bd = None, 9
    for i in range(-250, 251):
        K = S * (1 + i * step)
        if K <= 0:
            continue
        d = abs(delta(S, K, T, r, vol(vix, S, K), call) - target)
        if d < bd:
            best, bd = K, d
    return best


def open_trade(kind, S, T, r, vol, vix, wfrac, step):
    """返回 (legs, 开仓价值 每股, 最大亏损 每股)。开仓价值>0 表示付出权利金。"""
    if kind == "put_credit":     # 卖 20 delta 看跌, 买低 width 美元的看跌
        ks = strike_for_delta(S, T, r, vol, vix, -0.20, False, step)
        kl = ks - wfrac * S
        legs = [(-1, False, ks), (1, False, kl)]
    elif kind == "call_debit":   # 买平值看涨, 卖高 width 美元的看涨
        k1 = S
        legs = [(1, True, k1), (-1, True, k1 + wfrac * S)]
    elif kind == "long_call":    # 买 30 delta 看涨
        k = strike_for_delta(S, T, r, vol, vix, 0.30, True, step)
        legs = [(1, True, k)]
    elif kind == "put_hedge":    # 买 10% 虚值看跌（保险）
        legs = [(1, False, S * 0.90)]
    else:
        raise ValueError(kind)
    val = sum(s * bs(S, K, T, r, vol(vix, S, K), c) for s, c, K in legs)
    if kind == "put_credit":
        width = legs[0][2] - legs[1][2]
        maxloss = width + val        # val 为负 (收到权利金)
    else:
        maxloss = val
    return legs, val, maxloss


# ------------------------------------------------------------------ 组合回测
def simulate(px, reg, cfg, vol, start_cash, monthly_add=0.0, p_now=None):
    """cfg: core ('spy'|'regime'), opt_kind/None, opt_reserve (卫星仓现金比例), risk (每笔最大亏损占总资产),
    regime_filter (只在 SPY>200 日线时开期权), tp/sl 止盈止损 (以开仓权利金倍数)。"""
    idx = px.index[px.index >= "2008-10-01"]
    S0 = px.SPY.loc[idx[0]]
    p_now = p_now or px.SPY.iloc[-1]
    ratio = p_now / S0                      # 合约名义缩放: 起始时和今天一样大
    bil_r = px.BIL.pct_change().fillna(0)
    rf = (px.BIL.pct_change(63) * 4).clip(lower=0).fillna(0)
    spy_r = px.SPY.pct_change().fillna(0)

    reserve = cfg.get("opt_reserve", 0.0) if cfg.get("opt_kind") else 0.0
    core_val = start_cash * (1 - reserve)
    opt_cash = start_cash * reserve
    w_spy = 1.0                            # 核心仓中 SPY 比例
    pos = None
    trades, skipped = [], 0
    eq, contrib = [], 0.0
    months = pd.Series(idx).dt.to_period("M")
    first_of_month = set(idx[(months != months.shift()).values])
    prev_tier = None

    for i, d in enumerate(idx):
        S, vix = px.SPY.loc[d], px.VIX.loc[d]
        # 1) 当天收益
        if i > 0:
            core_val *= 1 + w_spy * spy_r.loc[d] + (1 - w_spy) * bil_r.loc[d]
            opt_cash *= 1 + bil_r.loc[d]
        # 2) 期权持仓每日盯市 / 止盈止损 / 到期
        pos_mtm = 0.0
        if pos is not None:
            T = max((pos.expiry - d).days, 0) / 365
            v = pos.value(S, T, rf.loc[d], vol, vix)
            pnl_per = v - pos.entry_val    # 每股盈亏
            close = T <= 0
            if not close and pos.kind == "put_credit" and cfg.get("tp", 0.5):
                credit = -pos.entry_val
                if -v <= credit * (1 - cfg.get("tp", 0.5)):      # 剩余价值 <= 50% 权利金
                    close = True
                elif -v >= credit * (1 + cfg.get("sl", 1.0)):   # 亏损达到 1 倍权利金
                    close = True
            if not close and pos.kind == "call_debit":
                width = pos.legs[1][2] - pos.legs[0][2]
                if v >= cfg.get("tp_cd", 0.8) * width:
                    close = True
            if close:
                # 到期时虚值的腿自动作废, 不用平仓; 实值的腿要在到期前平掉 (SPY 是实物交割)
                legs_to_close = len(pos.legs) if T > 0 else sum(
                    1 for _, c, K in pos.legs if (S > K if c else S < K))
                cost = pos.n * legs_to_close * (FEE + SLIP * 100)
                opt_cash += pnl_per * 100 * pos.n * pos.scale - cost
                trades.append({"exit": str(d.date()), "kind": pos.kind, "n": pos.n,
                               "pnl": pnl_per * 100 * pos.n * pos.scale - cost - pos.open_cost,
                               "gross": pnl_per * 100 * pos.n * pos.scale,
                               "risk": pos.maxloss * 100 * pos.n * pos.scale})
                pos = None
            else:
                pos_mtm = pnl_per * 100 * pos.n * pos.scale
        # 3) 每月第一天: 追加资金、再平衡两仓、开新期权仓
        if d in first_of_month and i > 0:
            if monthly_add:
                contrib += monthly_add
                core_val += monthly_add * (1 - reserve)
                opt_cash += monthly_add * reserve
            if reserve and pos is None:
                tot = core_val + opt_cash
                tgt = tot * reserve
                if cfg.get("no_refill"):           # 固定预算: 只把超出的盈利划回核心仓, 亏了不补
                    tgt = min(tgt, opt_cash)
                core_val -= (tgt - opt_cash) * (1 + COST_STOCK)
                opt_cash = tgt
        if cfg.get("opt_kind") and d in first_of_month and pos is None and i < len(idx) - 1:
            ok = (not cfg.get("regime_filter", True)) or (reg.loc[d] in ("bull_calm", "bull_volatile"))
            if ok and vix == vix:
                nxt = [x for x in first_of_month if x > d]
                expiry = min(nxt) if nxt else idx[-1]
                T = (expiry - d).days / 365
                nominal = S * ratio                # 换算到今天的名义价格
                legs, val, ml = open_trade(cfg["opt_kind"], S, T, rf.loc[d], vol, vix,
                                           cfg.get("width", 2) / nominal, 1 / nominal)
                scale = (S * ratio) / S           # 每股 → 今天比例的美元
                tot = core_val + opt_cash
                per_contract = ml * 100 * scale
                n = int(min(cfg["risk"] * tot, opt_cash) // per_contract) if per_contract > 0 else 0
                if n >= 1:
                    open_cost = n * len(legs) * (FEE + SLIP * 100)
                    opt_cash -= open_cost
                    pos = Spread(legs, expiry, n, cfg["opt_kind"], val, ml, scale)
                    pos.open_cost = open_cost
                else:
                    skipped += 1
        # 4) 核心仓调仓 (信号次日执行: 用前一天的 regime)
        if cfg["core"] in ("regime", "regime_soft") and i > 0:
            t = reg.loc[idx[i - 1]]
            tgt = cfg.get("tiers", TIERS).get(t, 1.0) if isinstance(t, str) else 1.0
            if tgt != w_spy:
                core_val *= 1 - abs(tgt - w_spy) * COST_STOCK
                w_spy = tgt
        eq.append(core_val + opt_cash + pos_mtm)
    return pd.Series(eq, index=idx), trades, skipped, contrib


# ------------------------------------------------------------------ 指标
def stats(eq, bil, a, b):
    e = eq.loc[a:b]
    if len(e) < 50:
        return {}
    r = e.pct_change().dropna()
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    cagr = (e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1
    rb = bil.loc[e.index].pct_change().dropna()
    ex = r - rb.reindex(r.index).fillna(0)
    sharpe = ex.mean() / r.std() * math.sqrt(252) if r.std() > 0 else 0
    dd = (e / e.cummax() - 1).min()
    yr = e.resample("YE").last().pct_change()
    yr.iloc[0] = e.resample("YE").last().iloc[0] / e.iloc[0] - 1
    return {"年化": cagr, "波动": r.std() * math.sqrt(252), "夏普": sharpe, "最大回撤": dd, "最差年份": yr.min()}


def trade_stats(trades):
    if not trades:
        return {}
    t = pd.DataFrame(trades)
    t["R"] = t.pnl / t.risk
    return {"笔数": len(t), "胜率": (t.pnl > 0).mean(), "平均R": t.R.mean(), "毛平均R": (t.gross / t.risk).mean(),
            "最差R": t.R.min(), "累计盈亏$": t.pnl.sum()}


STRATS = {
    "A 100% SPY 买入持有": {"core": "spy"},
    "B 100% 按 regime 调仓 (SPY+BIL)": {"core": "regime"},
    "B2 温和版 regime (档位 100/100/70/50%)": {"core": "regime_soft", "tiers": SOFT},
    "P1 B2 + 10% 卫星 卖 $5 宽看跌价差, 持有到期, 每月从核心仓补足卫星": {"core": "regime_soft", "tiers": SOFT, "opt_kind": "put_credit", "width": 5, "opt_reserve": 0.10, "risk": 0.08, "tp": 0},
    "P2 推荐: B2 + 10% 卫星 卖 $5 宽看跌价差, 持有到期, 卫星亏了不补 (固定预算)": {"core": "regime_soft", "tiers": SOFT, "opt_kind": "put_credit", "width": 5, "opt_reserve": 0.10, "risk": 0.08, "tp": 0, "no_refill": True},
    "P3 B2 + 10% 卫星 买 $5 宽平值看涨价差, 卫星亏了不补": {"core": "regime_soft", "tiers": SOFT, "opt_kind": "call_debit", "width": 5, "opt_reserve": 0.10, "risk": 0.08, "no_refill": True},
    "C0 B + 10% 卫星: 卖 SPY 看跌价差 $10 宽, 每笔风险 2%": {"core": "regime", "opt_kind": "put_credit", "width": 10, "opt_reserve": 0.10, "risk": 0.02},
    "C1 B + 10% 卫星: 卖 SPY 看跌价差 $1 宽, 每笔风险 2%": {"core": "regime", "opt_kind": "put_credit", "width": 1, "opt_reserve": 0.10, "risk": 0.02},
    "C2 B + 10% 卫星: 卖 SPY 看跌价差 $2 宽, 每笔风险 4%": {"core": "regime", "opt_kind": "put_credit", "width": 2, "opt_reserve": 0.10, "risk": 0.04},
    "C4 同 C2 但持有到期 (不止盈止损)": {"core": "regime", "opt_kind": "put_credit", "width": 2, "opt_reserve": 0.10, "risk": 0.04, "tp": 0},
    "C5 B + 10% 卫星: 卖 SPY 看跌价差 $5 宽, 持有到期, 每笔风险 8%": {"core": "regime", "opt_kind": "put_credit", "width": 5, "opt_reserve": 0.10, "risk": 0.08, "tp": 0},
    "C3 同 C2 但不看 200 日线 (每月都卖)": {"core": "regime", "opt_kind": "put_credit", "width": 2, "opt_reserve": 0.10, "risk": 0.04, "regime_filter": False},
    "D1 B + 10% 卫星: 买 SPY 平值看涨价差 $2 宽, 每笔风险 2%": {"core": "regime", "opt_kind": "call_debit", "width": 2, "opt_reserve": 0.10, "risk": 0.02},
    "D2 B + 10% 卫星: 买 SPY 平值看涨价差 $5 宽, 每笔风险 5%": {"core": "regime", "opt_kind": "call_debit", "width": 5, "opt_reserve": 0.10, "risk": 0.05},
    "E B + 15% 卫星: 买 30delta 看涨, 每笔风险 15%": {"core": "regime", "opt_kind": "long_call", "opt_reserve": 0.15, "risk": 0.15},
    "F A + 10% 卫星: 卖看跌价差 $2 宽, 每笔风险 4%": {"core": "spy", "opt_kind": "put_credit", "width": 2, "opt_reserve": 0.10, "risk": 0.04},
}


def fmt(x, pct=True):
    return "—" if x is None or (isinstance(x, float) and math.isnan(x)) else (f"{x*100:.1f}%" if pct else f"{x:.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prices", default=os.path.join(ROOT, "data", "prices.csv.gz"))
    ap.add_argument("--start-cash", type=float, default=6000)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    px = load(a.prices)
    reg = regime(px)
    lines = [f"# 小资金方案回测结果（起始 ${a.start_cash:,.0f}）\n",
             "自动生成，见 smallacct/backtest_small.py。期权为 Black-Scholes + VIX 近似定价。\n"]
    summary = {}
    for vname, vol, slip in [("基准假设 (IV=0.9×VIX, 滑点$0.03)", Vol(0.9), 0.03),
                             ("保守假设 (IV=1.0×VIX, 滑点$0.08)", Vol(1.0), 0.08),
                             ("低 IV 假设 (IV=0.8×VIX, 滑点$0.02)", Vol(0.8), 0.02)]:
        global SLIP
        SLIP = slip
        lines.append(f"\n## {vname}\n")
        rows, trows = [], []
        for name, cfg in STRATS.items():
            if vname.startswith("保守") or vname.startswith("低"):
                if not cfg.get("opt_kind"):
                    continue
            eq, tr, sk, _ = simulate(px, reg, cfg, vol, a.start_cash)
            eq300, _, _, c = simulate(px, reg, cfg, vol, a.start_cash, monthly_add=300)
            for pname, (p0, p1) in PERIODS.items():
                s = stats(eq, px.BIL, p0, p1)
                rows.append([name, pname, fmt(s["年化"]), fmt(s["夏普"], False), fmt(s["最大回撤"]), fmt(s["最差年份"])])
            ts = trade_stats(tr)
            if ts:
                trows.append([name, ts["笔数"], sk, fmt(ts["胜率"]), fmt(ts["平均R"], False), fmt(ts["毛平均R"], False), fmt(ts["最差R"], False),
                              f"${ts['累计盈亏$']:,.0f}"])
            summary.setdefault(vname, {})[name] = {"final": eq.iloc[-1], "final_dca300": eq300.iloc[-1],
                                                   "contrib": c, **{k: stats(eq, px.BIL, *PERIODS['全期 2008-10~2026'])[k] for k in ['年化', '最大回撤', '夏普']}}
            eq.to_frame("equity").to_csv(os.path.join(a.out, f"eq_{list(STRATS).index(name)}_{vname[:2]}.csv"))
        lines.append("| 方案 | 区间 | 年化 | 夏普 | 最大回撤 | 最差年份 |\n|---|---|---|---|---|---|")
        lines += ["| " + " | ".join(map(str, r)) + " |" for r in rows]
        lines.append("\n**期权卫星单笔统计**（R = 盈亏 ÷ 该笔最大可能亏损；“跳过”= 资金不够开 1 张）\n")
        lines.append("| 方案 | 笔数 | 跳过 | 胜率 | 平均R | 未扣成本平均R | 最差R | 累计盈亏 |\n|---|---|---|---|---|---|---|---|")
        lines += ["| " + " | ".join(map(str, r)) + " |" for r in trows]
        lines.append("\n**终值**（全期，起始资金不变 vs 每月追加 $300）\n")
        lines.append("| 方案 | 终值 | 每月+$300 终值 | 投入合计 |\n|---|---|---|---|")
        for n, v in summary[vname].items():
            lines.append(f"| {n} | ${v['final']:,.0f} | ${v['final_dca300']:,.0f} | ${a.start_cash + v['contrib']:,.0f} |")
    with open(os.path.join(a.out, "RESULTS.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    with open(os.path.join(a.out, "summary.json"), "w") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1, default=float)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
