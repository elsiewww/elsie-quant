"""Load the long-format price file into wide panels (date x ticker)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ETFS = {
    "SPY", "QQQ", "IWM", "DIA", "BIL", "TLT", "IEF", "GLD", "HYG", "XLK", "XLF", "XLE", "XLV",
    "XLY", "XLP", "XLI", "XLB", "XLU", "XLRE", "XLC", "SMH", "MTUM", "VLUE", "QUAL",
    "USMV", "SIZE", "IWF", "BIL", "^VIX",
    "TQQQ", "UPRO", "SPXL", "QLD", "SSO", "SOXL", "TMF",   # leveraged ETFs for the aggressive books
}

# GICS sector per stock. config/universe.csv = S&P 500 constituents (source:
# github.com/datasets/s-and-p-500-companies). Today's members back-filled, so
# every backtest carries survivorship bias.
SECTOR = dict(pd.read_csv(os.path.join(ROOT, "config", "universe.csv"))[["ticker", "sector"]].values)


def load_settings(path: str | None = None) -> dict:
    path = path or os.path.join(ROOT, "config", "settings.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@dataclass
class Panel:
    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    volume: pd.DataFrame

    @property
    def stocks(self) -> list[str]:
        return [t for t in self.close.columns if t not in ETFS]

    def slice(self, start=None, end=None) -> "Panel":
        f = lambda d: d.loc[start:end]
        return Panel(f(self.open), f(self.high), f(self.low), f(self.close), f(self.volume))


def load_panel(path: str | None = None) -> Panel:
    if path is None:
        path = os.path.join(ROOT, load_settings()["data_file"])
        if not os.path.exists(path) and os.path.exists(path + ".gz"):
            path = path + ".gz"
    df = pd.read_csv(path, parse_dates=["date"])
    # data/etf_prices.csv.gz is refreshed daily (small); add tickers the big file doesn't have yet
    etf = os.path.join(ROOT, "data", "etf_prices.csv.gz")
    if os.path.exists(etf) and os.path.abspath(path) != os.path.abspath(etf):
        e = pd.read_csv(etf, parse_dates=["date"])
        e = e[~e["ticker"].isin(set(df["ticker"]))]
        if len(e):
            df = pd.concat([df, e], ignore_index=True)
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
    df = df.drop_duplicates(["date", "ticker"], keep="last")
    wide = {c: df.pivot(index="date", columns="ticker", values=c).sort_index()
            for c in ["open", "high", "low", "close", "volume"]}
    # 去掉美股休市日 (如 2026-05-25 阵亡将士纪念日): 有的代码(^VIX 等)那天有报价, 会造出一整行 NaN,
    # 让 200 日均线在之后 200 天全是 NaN, regime 停在休市前一天.
    if "SPY" in wide["close"]:
        keep = wide["close"]["SPY"].notna()
        wide = {k: v.loc[keep] for k, v in wide.items()}
    return Panel(**wide)


def membership(panel: "Panel") -> pd.DataFrame:
    """True where the stock was already in the S&P 500 on that date (from date_added).

    Cuts the worst look-ahead of a back-filled universe: a stock can't be picked
    before it joined the index. Stocks that LEFT the index are still missing, so
    some survivorship bias remains.
    """
    u = pd.read_csv(os.path.join(ROOT, "config", "universe.csv"))
    added = dict(zip(u["ticker"], pd.to_datetime(u["date_added"], errors="coerce")))
    idx = panel.close.index
    cols = panel.stocks
    m = pd.DataFrame(True, index=idx, columns=cols)
    for t in cols:
        d = added.get(t)
        if d is not None and not pd.isna(d):
            m.loc[idx < d, t] = False
    return m
