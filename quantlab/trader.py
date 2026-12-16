"""TRADER harness: turn screener targets into orders, run every order through
pre-trade compliance, and execute ONLY the compliant ones on a paper account.

Flow (run once a day after the close):
  1. fill yesterday's pending orders at today's open (limit-checked)  -> blotter
  2. mark the account to today's close, update peak / drawdown
  3. diff today's targets vs holdings -> proposed orders (sells first)
  4. compliance: every rule is checked; a failing order is BLOCKED with reasons
  5. compliant orders are queued for tomorrow's open

There is no live-broker path. mode != "paper" raises, by design.

usage: python -m quantlab.trader [--targets state/targets_YYYY-MM-DD.json]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
from datetime import datetime

import pandas as pd

from .data import ETFS, ROOT, SECTOR, load_panel, load_settings

ACCT = os.path.join(ROOT, "state", "paper_account.json")
PENDING = os.path.join(ROOT, "state", "pending_orders.json")
BLOTTER = os.path.join(ROOT, "state", "blotter.csv")


def _load(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def _save(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, ensure_ascii=False, default=float)


def _append_blotter(rows):
    if not rows:
        return
    df = pd.DataFrame(rows)
    df.to_csv(BLOTTER, mode="a", header=not os.path.exists(BLOTTER), index=False)


class Compliance:
    """Pre-trade rules. check() returns a list of violated rules (empty = compliant)."""

    def __init__(self, cfg, panel, asof, equity, peak):
        self.c, self.p, self.asof = cfg, panel, asof
        self.equity, self.peak = equity, peak
        self.turnover_used = 0.0
        self.n_accepted = 0
        px = panel.close.loc[:asof]
        self.last = px.ffill().iloc[-1]
        self.last_date = px.apply(lambda s: s.last_valid_index())
        dv = (panel.close * panel.volume).loc[:asof].tail(20).mean()
        self.adv = dv
        self.initial_build = False

    def check(self, o, holdings_after: dict) -> list[str]:
        c, t, v = self.c, o["ticker"], []
        notional = abs(o["qty"]) * o["limit"]
        if t not in self.last.index or pd.isna(self.last.get(t)):
            return ["unknown ticker / no price"]
        if t in c["blacklist"]:
            v.append("blacklisted")
        if t not in SECTOR and t not in ETFS:
            v.append("not in approved universe")
        if (pd.Timestamp(self.asof) - self.last_date[t]).days > 4:
            v.append(f"stale price ({self.last_date[t].date()})")
        if c["long_only"] and holdings_after.get(t, 0) < 0:
            v.append("short sale not allowed (long_only)")
        ref = self.last[t]
        if abs(o["limit"] / ref - 1) > c["max_price_deviation"]:
            v.append(f"limit {o['limit']:.2f} deviates >{c['max_price_deviation']:.0%} from last {ref:.2f}")
        if notional < c["min_order_notional"]:
            v.append(f"notional {notional:.0f} < min {c['min_order_notional']}")
        if self.adv.get(t, 0) > 0 and notional > c["max_order_pct_adv"] * self.adv[t]:
            v.append(f"notional {notional:.0f} > {c['max_order_pct_adv']:.1%} of 20d ADV")
        if self.n_accepted >= c["max_orders_per_day"]:
            v.append("max orders per day reached")
        cap = 1.0 if self.initial_build else c["max_daily_turnover"]
        # 现金等价物 (BIL) 的买卖相当于现金调度, 不占换手额度
        if t not in set(c.get("cash_equivalents", [])) and (self.turnover_used + notional) / self.equity > cap:
            v.append(f"daily turnover cap {c['max_daily_turnover']:.0%} exceeded")
        dd = self.equity / self.peak - 1
        if o["side"] == "BUY" and dd < -c["kill_switch_drawdown"]:
            v.append(f"KILL SWITCH: drawdown {dd:.1%} beyond -{c['kill_switch_drawdown']:.0%}, buys halted")
        if o["side"] == "BUY":
            val = {k: q * self.last.get(k, 0) for k, q in holdings_after.items()}
            cash_eq = set(c.get("cash_equivalents", []))
            w_name = val.get(t, 0) / self.equity
            # 核心仓的宽基 ETF (如 SPY) 不受单票上限, 改用 max_weight_core 限制
            if t in set(c.get("core_tickers", [])):
                if w_name > c.get("max_weight_core", 1.0) + 0.005:
                    v.append(f"core weight {w_name:.1%} > {c.get('max_weight_core', 1.0):.0%}")
            elif t not in cash_eq and w_name > c["max_weight_per_name"] + 0.005:
                v.append(f"name weight {w_name:.1%} > {c['max_weight_per_name']:.0%}")
            sec = SECTOR.get(t)
            if sec:
                w_sec = sum(x for k, x in val.items() if SECTOR.get(k) == sec) / self.equity
                if w_sec > c["max_weight_per_sector"] + 0.005:
                    v.append(f"sector {sec} weight {w_sec:.1%} > {c['max_weight_per_sector']:.0%}")
            # 现金等价物 (如 BIL) 不计入风险敞口, 但总持仓仍不能超过 100% 净值
            gross = sum(abs(x) for k, x in val.items() if k not in cash_eq) / self.equity
            total = sum(abs(x) for x in val.values()) / self.equity
            if total > 1.0 + 0.005:
                v.append(f"total holdings {total:.1%} > 100% of equity (no leverage)")
            if gross > c["max_gross_exposure"] + 0.005:
                v.append(f"gross exposure {gross:.1%} > {c['max_gross_exposure']:.0%}")
        return v

    def accept(self, o):
        if o["ticker"] not in set(self.c.get("cash_equivalents", [])):
            self.turnover_used += abs(o["qty"]) * o["limit"]
        self.n_accepted += 1


def run(targets_path=None, verbose=True, rebalance=True):
    s = load_settings()
    cfg = s["trader"]
    if cfg["mode"] != "paper":
        raise SystemExit("Live trading is not wired up. Ask Elsie before connecting any broker.")
    panel = load_panel()
    asof = panel.close.index[-1]
    acct = _load(ACCT, {"cash": cfg["starting_cash"], "positions": {}, "peak": cfg["starting_cash"], "history": []})
    blot = []

    # 1. fill pending orders at the first open after they were created
    pending = _load(PENDING, [])
    still = []
    for o in pending:
        created = pd.Timestamp(o["created"])
        after = panel.open.index[panel.open.index > created]
        if len(after) == 0:
            still.append(o); continue
        d = after[0]
        op = panel.open.at[d, o["ticker"]]
        slip = cfg["slippage_bps"] / 1e4
        px = op * (1 + slip) if o["side"] == "BUY" else op * (1 - slip)
        ok = px <= o["limit"] if o["side"] == "BUY" else px >= o["limit"]
        if pd.isna(op) or not ok:
            blot.append({**o, "fill_date": str(d.date()), "fill_px": None, "status": "EXPIRED (limit not met)"}); continue
        sign = 1 if o["side"] == "BUY" else -1
        fee = abs(o["qty"]) * px * cfg["commission_bps"] / 1e4
        if sign > 0 and o["qty"] * px + fee > acct["cash"]:
            blot.append({**o, "fill_date": str(d.date()), "fill_px": None, "status": "REJECTED (insufficient cash at fill)"}); continue
        acct["cash"] -= sign * o["qty"] * px + fee
        acct["positions"][o["ticker"]] = acct["positions"].get(o["ticker"], 0) + sign * o["qty"]
        if acct["positions"][o["ticker"]] == 0:
            del acct["positions"][o["ticker"]]
        blot.append({**o, "fill_date": str(d.date()), "fill_px": round(px, 4), "status": "FILLED"})

    # 2. mark to market
    last = panel.close.loc[:asof].ffill().iloc[-1]
    mv = {t: q * last[t] for t, q in acct["positions"].items()}
    equity = acct["cash"] + sum(mv.values())
    acct["peak"] = max(acct["peak"], equity)
    # one row per day: a same-day re-run replaces the row instead of appending a duplicate
    acct["history"] = [h for h in acct["history"] if h["date"] != str(asof.date())]
    acct["history"].append({"date": str(asof.date()), "equity": round(equity, 2), "cash": round(acct["cash"], 2)})
    acct["history"].sort(key=lambda h: h["date"])  # a re-run of an earlier day must not land after later days

    # 3. targets -> proposed orders
    if targets_path is None:
        files = sorted(glob.glob(os.path.join(ROOT, "state", "targets_*.json")))
        targets_path = files[-1] if files else None
    tgt = _load(targets_path, {"weights": {}}) if targets_path else {"weights": {}}
    cash_eq = set(cfg.get("cash_equivalents", []))
    # 现金等价物留 0.5% 现金缓冲, 否则 100% 买入时手续费+滑点会让成交时现金不足
    want = {t: int(w * equity * (0.995 if t in cash_eq else 1.0) / last[t])
            for t, w in tgt["weights"].items() if t in last and last[t] > 0}
    if not rebalance:  # hold current book; only fills, marking and risk checks today
        want = dict(acct["positions"])
    tickers = set(want) | set(acct["positions"])
    proposed = []
    for t in sorted(tickers):
        dq = want.get(t, 0) - acct["positions"].get(t, 0)
        if dq == 0:
            continue
        side = "BUY" if dq > 0 else "SELL"
        lim = last[t] * (1.01 if side == "BUY" else 0.99)
        proposed.append({"created": str(asof.date()), "ticker": t, "side": side, "qty": abs(dq), "limit": round(float(lim), 2)})
    proposed.sort(key=lambda o: o["side"] != "SELL")  # sells first

    # 4. compliance
    comp = Compliance(cfg, panel, asof, equity, acct["peak"])
    comp.initial_build = not acct["positions"]  # first build from cash is exempt from the turnover cap
    hold = dict(acct["positions"])
    accepted, blocked = [], []
    for o in proposed:
        after = dict(hold)
        after[o["ticker"]] = after.get(o["ticker"], 0) + (o["qty"] if o["side"] == "BUY" else -o["qty"])
        v = comp.check(o, after)
        if v:
            blocked.append({**o, "status": "BLOCKED", "reasons": " | ".join(v)})
        else:
            comp.accept(o)
            hold = after
            accepted.append({**o, "status": "QUEUED"})

    # 再平衡日: 未成交的旧挂单作废, 由今天的新订单替代 (避免同一天重跑时重复下单)
    if rebalance and still:
        blot.extend({**o, "fill_date": None, "fill_px": None, "status": "CANCELLED (replaced by new rebalance)"} for o in still)
        still = []
    _save(PENDING, still + accepted)
    _save(ACCT, acct)
    _append_blotter(blot)
    orders_path = os.path.join(ROOT, "state", f"orders_{asof.date()}.csv")
    pd.DataFrame(accepted + blocked).to_csv(orders_path, index=False)
    summary = {"asof": str(asof.date()), "equity": round(equity, 2), "drawdown": round(equity / acct["peak"] - 1, 4),
               "filled": sum(b["status"] == "FILLED" for b in blot), "queued": len(accepted), "blocked": len(blocked),
               "blocked_detail": blocked, "targets": targets_path, "ran": datetime.now().isoformat(timespec="seconds")}
    if verbose:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default=None)
    ap.add_argument("--hold", action="store_true", help="no rebalance today")
    a = ap.parse_args()
    run(a.targets, rebalance=not a.hold)
