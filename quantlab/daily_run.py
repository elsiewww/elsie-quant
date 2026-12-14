"""Daily orchestration: data -> (weekly) miner -> screener -> trader -> report.

Run after the US close (e.g. 05:30 Beijing time / 16:30 New York):
    python -m quantlab.daily_run            # paper mode only
Options:
    --skip-download   use the price file as is
    --force-mine      rerun the miner even if the library is fresh
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

import pandas as pd

from . import miner, trader
from .data import ROOT, load_panel, load_settings
from .screener import Screener


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-download", action="store_true")
    ap.add_argument("--force-mine", action="store_true")
    a = ap.parse_args()
    log = []
    stamp = lambda msg: log.append(f"[{datetime.now():%Y-%m-%d %H:%M}] {msg}")

    dl = os.path.join(ROOT, "data", "download_prices.py")
    if not a.skip_download and os.path.exists(dl):
        r = subprocess.run([sys.executable, dl], cwd=os.path.dirname(dl), capture_output=True, text=True)
        stamp(f"data refresh exit={r.returncode}")
    panel = load_panel()
    asof = panel.close.index[-1]
    stamp(f"data through {asof.date()}")

    lib_path = os.path.join(ROOT, "state", "factor_library.json")
    stale = (not os.path.exists(lib_path)) or (datetime.now().timestamp() - os.path.getmtime(lib_path) > 7 * 86400)
    if a.force_mine or stale:
        res = miner.run(combos=True, verbose=False)
        stamp(f"miner: {len(res['library'])} factors in library")

    sc = Screener(panel)
    t = sc.targets(asof)
    with open(os.path.join(ROOT, "state", f"targets_{t['asof']}.json"), "w", encoding="utf-8") as fh:
        json.dump(t, fh, indent=2, ensure_ascii=False)
    stamp(f"screener: regime={t['regime']} factors={[f['name'] for f in t['factors']]} exposure={t['exposure']}")

    # rebalance on the first trading day of the month (horizon >= 21d) or week; other days only hold
    prev = panel.close.index[-2]
    if load_settings()["horizon_days"] >= 21:
        rebalance = asof.month != prev.month
    else:
        rebalance = asof.isocalendar().week != prev.isocalendar().week
    summ = trader.run(os.path.join(ROOT, "state", f"targets_{t['asof']}.json"), verbose=False, rebalance=rebalance)
    stamp(f"trader: rebalance={rebalance} filled={summ['filled']} queued={summ['queued']} blocked={summ['blocked']} "
          f"equity={summ['equity']:.0f} dd={summ['drawdown']:.1%}")

    rep = [f"# Daily run {asof.date()}", "", "## Log", *[f"- {x}" for x in log], "",
           f"## Regime: {t['regime']}", "",
           "## Selected factors", *[f"- {f['name']} (t={f['score_t']}, {f['status']})" for f in t["factors"]], "",
           "## Dropped (dedup / weak)", *[f"- {d['factor']}: {d['reason']}" for d in t["dropped"]], "",
           "## Target weights", *[f"- {k}: {v:.1%}" for k, v in sorted(t["weights"].items(), key=lambda x: -x[1])], "",
           "## Blocked orders", *([f"- {b['side']} {b['qty']} {b['ticker']}: {b['reasons']}" for b in summ["blocked_detail"]] or ["- none"]), ""]
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
    out = os.path.join(ROOT, "reports", f"daily_{asof.date()}.md")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(rep))
    print("\n".join(rep))
    print("->", out)


if __name__ == "__main__":
    main()
