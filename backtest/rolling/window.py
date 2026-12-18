"""Screener IC history: expanding window vs rolling N-year lookback.
Usage: python -m backtest.rolling.window  (needs data/prices.csv)"""
import copy, json
from quantlab.screener import backtest
from quantlab.data import load_panel, load_settings
from quantlab.metrics import perf_summary

def main():
    panel, s = load_panel(), load_settings()
    out = {}
    for lb in [None, 3, 5, 8]:
        sv = copy.deepcopy(s); sv["screener"]["ic_lookback_years"] = lb
        row = {}
        for per in ("train", "validate"):
            r, _ = backtest(panel, *s[per], settings=sv)
            row[per] = perf_summary(r)
        out[str(lb or "expanding")] = row
        print(lb, row, flush=True)
    json.dump(out, open("backtest/rolling/window.json", "w"), indent=1, default=str)

if __name__ == "__main__":
    main()
