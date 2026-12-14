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
    "USMV", "SIZE", "IWF", "^VIX",
}

# GICS sector for the S&P 100 stock universe (used by trader sector limits).
SECTOR = {
    **dict.fromkeys("AAPL ACN ADBE AMD AVGO CRM CSCO IBM INTC INTU MSFT NVDA ORCL QCOM TXN PLTR".split(), "Tech"),
    **dict.fromkeys("GOOG GOOGL META NFLX DIS CMCSA CHTR T VZ TMUS".split(), "Comm"),
    **dict.fromkeys("AMZN TSLA HD LOW MCD NKE SBUX TGT BKNG GM F".split(), "ConsDisc"),
    **dict.fromkeys("COST WMT KO PEP PG PM MO CL MDLZ KHC".split(), "ConsStap"),
    **dict.fromkeys("JPM BAC WFC C GS MS BLK SCHW AXP COF USB BK MET AIG BRK-B V MA PYPL".split(), "Fin"),
    **dict.fromkeys("UNH JNJ LLY ABBV MRK PFE TMO ABT DHR AMGN GILD BMY CVS MDT ISRG".split(), "Health"),
    **dict.fromkeys("CAT DE BA GE HON LMT RTX UNP UPS FDX MMM GD EMR".split(), "Indust"),
    **dict.fromkeys("XOM CVX COP".split(), "Energy"),
    **dict.fromkeys("NEE DUK SO".split(), "Util"),
    **dict.fromkeys("AMT SPG".split(), "RealEst"),
    **dict.fromkeys("LIN".split(), "Material"),
}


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
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
    df = df.drop_duplicates(["date", "ticker"], keep="last")
    wide = {c: df.pivot(index="date", columns="ticker", values=c).sort_index()
            for c in ["open", "high", "low", "close", "volume"]}
    return Panel(**wide)
