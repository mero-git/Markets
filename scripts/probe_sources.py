"""Probe candidate data sources before adding them to config.

For each candidate this prints what the source actually says the series IS,
not just whether it responds. A series ID that resolves but measures
something other than what you assumed is the dangerous failure, so the
official title is fetched and printed for every FRED candidate.

Run from CI, where the market data hosts are reachable:
    python scripts/probe_sources.py
"""

from __future__ import annotations

import csv
import io
import re
import sys

import requests

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) marketbrief-probe/1.0"}

FRED_CANDIDATES = [
    # ICE BofA emerging-market index OAS, candidate IDs to verify
    "BAMLEMPUPUBSLCRPIUSOAS",
    "BAMLEMRECRPIEMEAUSOAS",
    "BAMLEMHBHYCRPIOAS",
    "BAMLEMUBCRPIUSOAS",
    "BAMLEMCBPIOAS",
    "BAMLEMPTPRVICRPIUSOAS",
    "BAMLEMRACRPIASIAUSOAS",
    "BAMLEMRLCRPILAUSOAS",
    # Oil benchmarks published through FRED
    "DCOILBRENTEU",
    "DCOILWTICO",
]

YAHOO_CANDIDATES = [
    "NGN=X", "ZAR=X", "EGP=X", "KES=X", "GHS=X",   # African FX
    "EMB", "EMHY",                                   # EM USD debt ETFs
    "AFK",                                           # Africa equity ETF
    "^NGSEINDX", "NGSEINDX.NG",                      # Nigeria All-Share attempts
    "^JN0U.JO",                                      # JSE Top 40 attempt
]

TITLE_RE = re.compile(r"<title>(.*?)</title>", re.DOTALL | re.IGNORECASE)


def probe_fred(series: str) -> None:
    title = "?"
    try:
        page = requests.get(f"https://fred.stlouisfed.org/series/{series}",
                            headers=UA, timeout=25)
        if page.status_code == 404:
            print(f"FRED {series:26} MISSING (404)")
            return
        m = TITLE_RE.search(page.text)
        if m:
            title = " ".join(m.group(1).split())
    except Exception as exc:
        title = f"(title fetch failed: {type(exc).__name__})"

    latest = "no data"
    try:
        csv_resp = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv",
                                params={"id": series, "cosd": "2026-10-01"},
                                headers=UA, timeout=25)
        csv_resp.raise_for_status()
        rows = [r for r in csv.reader(io.StringIO(csv_resp.text))][1:]
        obs = [(r[0], r[1]) for r in rows if len(r) > 1 and r[1] not in (".", "")]
        if obs:
            latest = f"{obs[-1][1]} on {obs[-1][0]} ({len(obs)} obs since Oct)"
    except Exception as exc:
        latest = f"(csv failed: {type(exc).__name__})"

    print(f"FRED {series:26} {latest}")
    print(f"     {'':26} title: {title}")


def probe_yahoo(symbol: str) -> None:
    try:
        r = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
            params={"range": "1mo", "interval": "1d"}, headers=UA, timeout=25)
        payload = r.json()
        chart = payload.get("chart") or {}
        if chart.get("error"):
            print(f"YAHOO {symbol:14} ERROR {chart['error'].get('code')}")
            return
        meta = ((chart.get("result") or [{}])[0] or {}).get("meta") or {}
        price = meta.get("regularMarketPrice")
        if price is None:
            print(f"YAHOO {symbol:14} no price in meta")
            return
        print(f"YAHOO {symbol:14} {price} {meta.get('currency','?'):4} "
              f"name={meta.get('shortName') or meta.get('longName') or '?'} "
              f"exch={meta.get('fullExchangeName','?')}")
    except Exception as exc:
        print(f"YAHOO {symbol:14} FAILED {type(exc).__name__}: {str(exc)[:70]}")


if __name__ == "__main__":
    print("=== FRED candidates ===", flush=True)
    for s in FRED_CANDIDATES:
        probe_fred(s)
    print("\n=== Yahoo candidates ===", flush=True)
    for s in YAHOO_CANDIDATES:
        probe_yahoo(s)
