"""Download free end-of-day option chains and keep only the rows the backtests need.

Source: https://github.com/philippdubach/options-data (2008-01 to 2025-12, educational/research use).
Runs on GitHub Actions (the cloud sandbox cannot reach the host).
Keeps, per quote date: expiries 1-4 calendar days out within 6% of spot, and the two strikes on each
side of spot for expiries 5-9 and 24-38 days out.
"""
import json
import os
import urllib.request

import duckdb

BASE = "https://static.philippdubach.com/data/options"
TICKERS = ["spy", "qqq", "iwm", "aapl", "msft", "nvda", "tsla", "amzn", "meta", "googl", "amd"]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
TMP = os.environ.get("RUNNER_TEMP", "/tmp")


def fetch(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": "quant-research"})
    with urllib.request.urlopen(req, timeout=300) as r, open(path, "wb") as f:
        while chunk := r.read(1 << 22):
            f.write(chunk)


def main():
    os.makedirs(OUT, exist_ok=True)
    con = duckdb.connect()
    con.execute("create table chains(ticker varchar, date date, expiration date, strike float, type varchar, "
                "bid float, ask float, iv float, delta float, volume int, oi int)")
    con.execute("create table px(ticker varchar, date date, open float, high float, low float, close float, "
                "dividend float, split float)")
    info = {}
    for t in TICKERS:
        o, u = f"{TMP}/{t}_o.parquet", f"{TMP}/{t}_u.parquet"
        try:
            fetch(f"{BASE}/{t}/options.parquet", o)
            fetch(f"{BASE}/{t}/underlying.parquet", u)
        except Exception as e:  # recorded in info.json so a missing ticker is visible
            info[t] = {"error": str(e)}
            print(t, e)
            continue
        cols = con.execute(f"describe select * from '{o}'").fetchall()
        ucols = con.execute(f"describe select * from '{u}'").fetchall()
        if t == TICKERS[0]:
            info["schema"] = {"options": [c[:2] for c in cols], "underlying": [c[:2] for c in ucols]}
            print(info["schema"])
        T = t.upper()
        con.execute(f"insert into px select '{T}', date::date, open, high, low, close, dividend_amount, "
                    f"split_coefficient from '{u}'")
        con.execute(f"""
            insert into chains
            with q as (
              select o.date::date d, o.expiration::date e, o.strike::double k, lower(o.type) ty, o.bid::double bid,
                     o.ask::double ask, o.implied_volatility iv, o.delta, o.volume, o.open_interest oi, p.close s,
                     o.expiration::date - o.date::date dte
              from '{o}' o join px p on p.ticker = '{T}' and p.date = o.date::date
              where o.expiration::date - o.date::date between 1 and 38
            ), r as (
              select *, dense_rank() over (partition by d, e, k >= s order by abs(k - s)) rk from q
              where dte <= 9 or dte >= 24
            )
            select '{T}', d, e, k, ty, bid, ask, iv, delta, volume, oi from r
            where (dte <= 4 and abs(k / s - 1) <= 0.06) or rk <= 2""")
        info[t] = dict(zip(["rows", "first", "last"], map(str, con.execute(
            f"select count(*), min(date), max(date) from chains where ticker='{T}'").fetchone())))
        print(t, info[t], flush=True)
        os.remove(o)
    for name in ("chains", "px"):
        con.execute(f"copy (select * from {name} order by all) to '{OUT}/{name}.parquet' "
                    "(format parquet, compression zstd, compression_level 19)")
        info[f"{name}_mb"] = round(os.path.getsize(f"{OUT}/{name}.parquet") / 1e6, 2)
    json.dump(info, open(f"{OUT}/info.json", "w"), indent=1)
    print(info)


if __name__ == "__main__":
    main()
