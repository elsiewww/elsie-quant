"""
均线交叉 & RSI 背离策略回测
样本内 (IS): 2020-01-01 ~ 2022-12-31   用于选参
验证期 (OOS): 2023-01-01 ~ 数据最新日   参数冻结后检验

用法:
    pip install yfinance pandas numpy
    python backtest.py                 # 下载数据并回测, 输出到 results/
    python backtest.py --offline       # 只用 data/ 下已缓存的 CSV

约定:
  * 只做多, 日线收盘信号, 次日收盘成交 (信号在 t 产生, 仓位从 t+1 的收益开始计)
  * 单边成本 5bp (手续费+滑点)
  * 指标用 2019 年数据预热, 避免样本内开头没有 200 日均线
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
OUT_DIR = os.path.join(HERE, "results")

TICKERS = ["SPY", "QQQ", "IWM", "AAPL", "MSFT", "NVDA", "AMZN", "JPM", "XOM", "JNJ"]
CASH = "BIL"  # 1-3 个月美国国债 ETF, 空仓部分的收益来源
START = "2019-01-01"
IS_START, IS_END = "2020-01-01", "2022-12-31"
OOS_START = "2023-01-01"
COST = 0.0005  # 单边


# ----------------------------------------------------------------- 数据
def load_prices(offline: bool = False, prices_csv: str | None = None) -> dict[str, pd.DataFrame]:
    """prices_csv: 长表 date,ticker,open,high,low,close,volume (与 quantlab 的 data/prices.csv 共用)."""
    if prices_csv:
        raw = pd.read_csv(prices_csv, parse_dates=["date"])
        out = {}
        for t in TICKERS + [CASH]:
            d = raw[raw["ticker"] == t].set_index("date").sort_index()
            if d.empty:
                print(f"[warn] {t} 不在 {prices_csv} 中, 跳过")
                continue
            d = d.rename(columns=str.capitalize)[["Open", "High", "Low", "Close", "Volume"]]
            out[t] = d.loc[START:].dropna()
        return out
    os.makedirs(DATA_DIR, exist_ok=True)
    out = {}
    for t in TICKERS + [CASH]:
        path = os.path.join(DATA_DIR, f"{t}.csv")
        if not offline:
            import yfinance as yf

            df = yf.download(t, start=START, auto_adjust=True, progress=False)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
            df.to_csv(path)
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        out[t] = df
    return out


# ----------------------------------------------------------------- 指标
def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def pivot_lows(low: pd.Series, k: int = 3) -> pd.Series:
    """k 日左右都更高的局部低点. 只在 k 日后才能确认 -> 返回 '确认日' 的布尔序列, 避免未来函数."""
    win = 2 * k + 1
    is_min = low == low.rolling(win, center=True).min()
    # 在第 i 天确认的是 i-k 天的低点
    return is_min.shift(k).fillna(False).astype(bool)


# ----------------------------------------------------------------- 信号 -> 仓位
# 每个策略返回 0/1 目标仓位序列 (按当天收盘决定, 回测里会 shift 一天)

def strat_ma_cross(df, fast=50, slow=200, **_):
    c = df["Close"]
    return (c.rolling(fast).mean() > c.rolling(slow).mean()).astype(float)


def strat_ma_cross_improved(df, fast=50, slow=200, atr_mult=3.0, **_):
    """改进 1: 均线交叉 + 价格在慢线上方确认 + ATR 吊灯止损 (Chandelier)."""
    c = df["Close"]
    f, s = c.rolling(fast).mean(), c.rolling(slow).mean()
    a = atr(df)
    pos = np.zeros(len(df))
    hold, peak = False, 0.0
    for i in range(len(df)):
        if np.isnan(s.iat[i]):
            continue
        if not hold:
            if f.iat[i] > s.iat[i] and c.iat[i] > s.iat[i]:
                hold, peak = True, c.iat[i]
        else:
            peak = max(peak, c.iat[i])
            if f.iat[i] < s.iat[i] or c.iat[i] < peak - atr_mult * a.iat[i]:
                hold = False
        pos[i] = 1.0 if hold else 0.0
    return pd.Series(pos, index=df.index)


def _rsi_div_entries(df, n=14, k=3, lookback=40, rsi_max=40):
    """看涨背离: 新确认的价格低点 < 前一个低点, 但对应 RSI 低点 > 前一个 RSI 低点, 且 RSI 处于弱势区."""
    low, r = df["Low"], rsi(df["Close"], n)
    conf = pivot_lows(low, k)
    ent = np.zeros(len(df), dtype=bool)
    piv = []  # (idx_of_low, price, rsi)
    for i in np.where(conf.values)[0]:
        j = i - k
        p, rv = low.iat[j], r.iat[j]
        if np.isnan(rv):
            continue
        prev = [q for q in piv if j - q[0] <= lookback]
        if prev:
            pj, pp, pr = prev[-1]
            if p < pp and rv > pr and pr < rsi_max:
                ent[i] = True
        piv.append((j, p, rv))
    return pd.Series(ent, index=df.index), r


def strat_rsi_div(df, n=14, k=3, lookback=40, rsi_max=40, exit_rsi=70, max_hold=20, atr_mult=2.0, trend_filter=False, **_):
    ent, r = _rsi_div_entries(df, n, k, lookback, rsi_max)
    c = df["Close"]
    a = atr(df)
    ma200 = c.rolling(200).mean()
    pos = np.zeros(len(df))
    hold, t_in, stop = False, 0, 0.0
    for i in range(len(df)):
        if not hold:
            ok = ent.iat[i] and (not trend_filter or (not np.isnan(ma200.iat[i]) and c.iat[i] > ma200.iat[i]))
            if ok:
                hold, t_in = True, i
                stop = df["Low"].iloc[max(0, i - 2 * k): i + 1].min() - atr_mult * 0.5 * a.iat[i]
        else:
            if r.iat[i] > exit_rsi or i - t_in >= max_hold or c.iat[i] < stop:
                hold = False
        pos[i] = 1.0 if hold else 0.0
    return pd.Series(pos, index=df.index)


def strat_rsi_div_improved(df, **kw):
    """改进 2: RSI 背离只在 200 日线上方(多头市场的回调)做."""
    kw = {**kw, "trend_filter": True}
    return strat_rsi_div(df, **kw)


def strat_combo(df, fast=50, slow=200, **kw):
    """改进 3: 趋势(均线多头)持仓为主仓, 背离信号在趋势内加回调买点; 仓位取 max."""
    a = strat_ma_cross_improved(df, fast, slow)
    b = strat_rsi_div_improved(df, **kw)
    return np.maximum(a, b)


SPY_CLOSE: pd.Series | None = None  # 由 main 设置


def _spy_bull(index) -> pd.Series:
    s = SPY_CLOSE
    return (s > s.rolling(200).mean()).astype(float).reindex(index).ffill().fillna(0)


def strat_buy_hold(df, **_):
    return pd.Series(1.0, index=df.index)


def strat_spy_switch(df, **_):
    """改进 B: 只看 SPY 是否在 200 日线上方, 作为所有标的的总开关."""
    return _spy_bull(df.index)


def strat_spy_and_own(df, fast=10, slow=200, **kw):
    """改进 C: SPY 总开关 且 个股自身均线多头."""
    return _spy_bull(df.index) * strat_ma_cross(df, fast, slow)


def strat_partial(df, fast=10, slow=200, floor=0.4, **_):
    """改进 D: 均线多头满仓, 空头保留 floor 仓位, 而不是清仓."""
    m = strat_ma_cross(df, fast, slow)
    return m + (1 - m) * floor


def strat_voltarget(df, target=0.15, **_):
    """改进 E: SPY 总开关 x 波动率目标 (20 日实现波动率, 年化目标 15%, 上限 100%)."""
    vol = df["Close"].pct_change().rolling(20).std() * np.sqrt(252)
    w = (target / vol).clip(upper=1.0).fillna(0)
    return _spy_bull(df.index) * w


# 名称 -> (函数, 空仓部分是否持有短债)
STRATS = {
    "买入持有": (strat_buy_hold, False),
    "MA交叉": (strat_ma_cross, False),
    "RSI背离": (strat_rsi_div, False),
    "MA交叉+ATR止损(改进)": (strat_ma_cross_improved, False),
    "RSI背离+200日线过滤(改进)": (strat_rsi_div_improved, False),
    "趋势+背离组合(改进)": (strat_combo, False),
    "A MA交叉+空仓持短债": (strat_ma_cross, True),
    "B SPY200总开关+短债": (strat_spy_switch, True),
    "C SPY开关且个股MA+短债": (strat_spy_and_own, True),
    "D MA部分仓位40%+短债": (strat_partial, True),
    "E SPY开关x波动率目标+短债": (strat_voltarget, True),
}


# ----------------------------------------------------------------- 回测与统计
@dataclass
class Result:
    trades: list = field(default_factory=list)
    equity: pd.Series | None = None
    exposure: float | None = None


CASH_RET: pd.Series | None = None  # 由 main 设置


def run(df: pd.DataFrame, pos: pd.Series, start: str, end: str | None, cash: bool = False) -> Result:
    """pos 是 0~1 的目标权重. cash=True 时未投资部分赚 BIL 收益.
    pos 在 start 之前已有的持仓视为在 start 当天开仓, 保证 IS/OOS 互不借用收益."""
    ret = df["Close"].pct_change().fillna(0)
    held = pos.reindex(df.index).shift(1).fillna(0).clip(0, 1)
    sl = slice(start, end)
    ret, held = ret.loc[sl], held.loc[sl].copy()
    trade_cost = held.diff().abs().fillna(held.iloc[0]) * COST
    strat_ret = held * ret - trade_cost
    if cash and CASH_RET is not None:
        strat_ret = strat_ret + (1 - held) * CASH_RET.reindex(ret.index).fillna(0)
    eq = (1 + strat_ret).cumprod()

    trades = []
    in_t, entry_eq, t0 = False, 1.0, None
    prev_eq = 1.0
    for d, h in held.items():
        if h > 0 and not in_t:
            in_t, entry_eq, t0 = True, prev_eq, d
        elif h == 0 and in_t:
            in_t = False
            trades.append({"entry": t0, "exit": d, "ret": eq.loc[d] / entry_eq - 1})
        prev_eq = eq.loc[d]
    if in_t:  # 期末强平计入
        trades.append({"entry": t0, "exit": held.index[-1], "ret": eq.iloc[-1] / entry_eq - 1, "open": True})
    return Result(trades, eq, float(held.mean()))


def stats(res: Result, df: pd.DataFrame, start, end) -> dict:
    eq = res.equity
    tr = np.array([t["ret"] for t in res.trades])
    wins, losses = tr[tr > 0], tr[tr <= 0]
    years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    dret = eq.pct_change().dropna()
    bh = df["Close"].loc[start:end]
    bh_eq = bh / bh.iloc[0]
    return {
        "交易次数": len(tr),
        "胜率": float(len(wins) / len(tr)) if len(tr) else np.nan,
        "盈利因子": float(wins.sum() / -losses.sum()) if len(losses) and losses.sum() < 0 else (np.inf if len(wins) else np.nan),
        "平均每笔": float(tr.mean()) if len(tr) else np.nan,
        "总收益": float(eq.iloc[-1] - 1),
        "年化": float(eq.iloc[-1] ** (1 / years) - 1),
        "最大回撤": float((eq / eq.cummax() - 1).min()),
        "夏普": float(dret.mean() / dret.std() * np.sqrt(252)) if dret.std() > 0 else np.nan,
        "持仓时间占比": float(res.exposure) if res.exposure is not None else np.nan,
        "买入持有总收益": float(bh_eq.iloc[-1] - 1),
        "买入持有最大回撤": float((bh_eq / bh_eq.cummax() - 1).min()),
    }


# ----------------------------------------------------------------- 选参 (只看样本内)
GRID = {
    "MA交叉": {"fast": [10, 20, 50], "slow": [50, 100, 200]},
    "RSI背离": {"rsi_max": [30, 40], "max_hold": [10, 20], "exit_rsi": [60, 70]},
}


def pick_params(prices, name, fn):
    """在全部标的的样本内上, 按平均夏普选参; 参数对所有标的统一, 减少过拟合."""
    grid = GRID.get(name)
    if not grid:
        return {}
    best, best_score, table = None, -np.inf, []
    keys = list(grid)
    for combo in itertools.product(*grid.values()):
        p = dict(zip(keys, combo))
        if "fast" in p and p["fast"] >= p["slow"]:
            continue
        sh = []
        for t, df in prices.items():
            r = run(df, fn(df, **p), IS_START, IS_END)
            sh.append(stats(r, df, IS_START, IS_END)["夏普"])
        score = float(np.nanmean(sh))
        table.append({**p, "样本内平均夏普": score})
        if score > best_score:
            best, best_score = p, score
    return best, pd.DataFrame(table).sort_values("样本内平均夏普", ascending=False)


# ----------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--prices-csv", default=None, help="长表价格文件, 如 ../data/prices.csv")
    args = ap.parse_args()
    os.makedirs(OUT_DIR, exist_ok=True)

    prices = load_prices(args.offline, args.prices_csv)
    global SPY_CLOSE, CASH_RET
    cash_df = prices.pop(CASH, None)
    if cash_df is not None:
        CASH_RET = cash_df["Close"].pct_change().fillna(0)
    else:
        print(f"[warn] 没有 {CASH} 数据, 空仓按 0 收益计")
    SPY_CLOSE = prices["SPY"]["Close"]
    last_day = max(df.index[-1] for df in prices.values()).date().isoformat()

    params = {}
    grids = {}
    for name in ["MA交叉", "RSI背离"]:
        params[name], grids[name] = pick_params(prices, name, STRATS[name][0])
        grids[name].to_csv(os.path.join(OUT_DIR, f"grid_{name}.csv"), index=False, encoding="utf-8-sig")
    ma_p, rsi_p = params["MA交叉"], params["RSI背离"]
    strat_params = {
        "MA交叉": ma_p,
        "RSI背离": rsi_p,
        "MA交叉+ATR止损(改进)": ma_p,
        "RSI背离+200日线过滤(改进)": rsi_p,
        "趋势+背离组合(改进)": {**ma_p, **rsi_p},
    }
    for k in STRATS:
        strat_params.setdefault(k, ma_p)

    rows = []
    for sname, (fn, use_cash) in STRATS.items():
        for t, df in prices.items():
            pos = fn(df, **strat_params[sname])
            for period, (s, e) in {"样本内2020-22": (IS_START, IS_END), "验证2023-26": (OOS_START, None)}.items():
                st = stats(run(df, pos, s, e, cash=use_cash), df, s, e)
                rows.append({"策略": sname, "标的": t, "区间": period, **st})
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(OUT_DIR, "results_by_ticker.csv"), index=False, encoding="utf-8-sig")

    agg = (
        res.replace([np.inf, -np.inf], np.nan)
        .groupby(["策略", "区间"])
        .agg(交易次数=("交易次数", "sum"), 胜率=("胜率", "mean"), 盈利因子=("盈利因子", "median"), 平均仓位=("持仓时间占比", "mean"),
             年化=("年化", "mean"), 最大回撤=("最大回撤", "mean"), 夏普=("夏普", "mean"),
             买入持有回撤=("买入持有最大回撤", "mean"))
        .reset_index()
    )
    agg["策略"] = pd.Categorical(agg["策略"], categories=list(STRATS), ordered=True)
    agg = agg.sort_values(["策略", "区间"]).reset_index(drop=True)
    agg["策略"] = agg["策略"].astype(str)
    agg.to_csv(os.path.join(OUT_DIR, "summary.csv"), index=False, encoding="utf-8-sig")
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"last_day": last_day, "params": strat_params, "tickers": TICKERS, "cost_one_way": COST}, f, ensure_ascii=False, indent=2)
    pd.set_option("display.width", 200)
    print(agg.round(3).to_string())
    print("参数:", strat_params, "数据截止:", last_day)
    write_report(agg, res, grids, strat_params, last_day)


def _pct(x):
    return "—" if pd.isna(x) else f"{x*100:.1f}%"


def _num(x):
    return "—" if pd.isna(x) else ("∞" if np.isinf(x) else f"{x:.2f}")


def write_report(agg, res, grids, strat_params, last_day):
    L = [f"# 均线交叉 / RSI 背离 回测结果（自动生成）", "",
         f"- 样本内 {IS_START} ~ {IS_END}（选参），验证期 {OOS_START} ~ {last_day}（参数冻结）",
         f"- 标的：{', '.join(TICKERS)}；只做多；收盘信号次日收盘成交；单边成本 {COST*1e4:.0f}bp",
         f"- 样本内选出的参数：{json.dumps(strat_params['MA交叉'], ensure_ascii=False)}（均线），"
         f"{json.dumps(strat_params['RSI背离'], ensure_ascii=False)}（RSI 背离）", "",
         "## 汇总（各标的平均；盈利因子取中位数）", "",
         "| 策略 | 区间 | 交易数 | 胜率 | 盈利因子 | 平均仓位 | 年化 | 最大回撤 | 夏普 | 买入持有回撤 |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in agg.iterrows():
        L.append(f"| {r['策略']} | {r['区间']} | {int(r['交易次数'])} | {_pct(r['胜率'])} | {_num(r['盈利因子'])} | {_pct(r['平均仓位'])} | "
                 f"{_pct(r['年化'])} | {_pct(r['最大回撤'])} | {_num(r['夏普'])} | {_pct(r['买入持有回撤'])} |")
    L += ["", "## 分标的明细", "",
          "| 策略 | 标的 | 区间 | 交易数 | 胜率 | 盈利因子 | 总收益 | 最大回撤 | 夏普 | 买入持有收益 |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in res.iterrows():
        L.append(f"| {r['策略']} | {r['标的']} | {r['区间']} | {r['交易次数']} | {_pct(r['胜率'])} | {_num(r['盈利因子'])} | "
                 f"{_pct(r['总收益'])} | {_pct(r['最大回撤'])} | {_num(r['夏普'])} | {_pct(r['买入持有总收益'])} |")
    for name, g in grids.items():
        L += ["", f"## 样本内参数网格：{name}", "", g.round(3).to_markdown(index=False)]
    with open(os.path.join(OUT_DIR, "RESULTS.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
