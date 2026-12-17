"""Is the freshly downloaded price file behind what the books already used?

2026-12-17: a backup run at 20:51 ET got Yahoo's 12-16 bar half empty, so the download
stopped at 12-15 (the 95% rule), while the 22:15 UTC run had already traded 12-16. The
re-run then rewrote the 12-15 report, set the dashboard back to 12-15 and mined again.
This prints behind=true / same=true to $GITHUB_OUTPUT so the workflow skips those steps.
"""
import json
import os

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def recorded() -> str:
    dates = []
    acct = os.path.join(ROOT, "state", "paper_account.json")
    if os.path.exists(acct):
        dates += [h["date"] for h in json.load(open(acct)).get("history", [])]
    sc = os.path.join(ROOT, "state", "selfcheck.json")
    if os.path.exists(sc):
        dates.append(json.load(open(sc)).get("asof", ""))
    return max(dates) if dates else ""


def downloaded() -> str:
    p = os.path.join(ROOT, "data", "prices.csv")
    if not os.path.exists(p):
        p += ".gz"
    d = pd.read_csv(p, usecols=["date"])["date"]
    return str(pd.to_datetime(d).max().date())


def main():
    have, got = recorded(), downloaded()
    behind, same = got < have, got == have
    print(f"downloaded through {got}, books already at {have}: behind={behind} same={same}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"behind={'true' if behind else 'false'}\nsame={'true' if same else 'false'}\n")


if __name__ == "__main__":
    main()
