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
import os

import requests

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) marketbrief-probe/1.0"}

FRED_CANDIDATES = [
    # UNVERIFIED. These were candidate IDs for an emerging-market sovereign
    # option-adjusted spread, which would have given the Africa section a real
    # spread in basis points rather than a total-return proxy. None was ever
    # confirmed: FRED's series pages, metadata API and plain-text files all
    # hung from CI across three attempts. They are kept here as a record of
    # what to retry, NOT as vetted series. Nothing here is in config.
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

def _get(url: str, **kw):
    """One request on a fresh connection, with a single retry."""
    for attempt in (1, 2):
        try:
            with requests.Session() as sess:
                return sess.get(url, headers=UA, timeout=20, **kw)
        except Exception:
            if attempt == 2:
                raise
    raise RuntimeError("unreachable")


def probe_fred(series: str) -> None:
    """Report what FRED says the series IS, plus its latest observation.

    Uses the plain-text data file rather than the series page or the
    metadata API: it carries Title, Units and Frequency in a short header
    and needs no key, where the HTML page is heavy enough to time out.
    A series that resolves while measuring something other than what you
    assumed is the failure that matters, so the title is never skipped.
    """
    try:
        resp = _get(f"https://fred.stlouisfed.org/data/{series}.txt")
        if resp.status_code == 404:
            print(f"FRED {series:26} DOES NOT EXIST (404)")
            return
        resp.raise_for_status()
    except Exception as exc:
        print(f"FRED {series:26} UNREACHABLE ({type(exc).__name__})")
        return

    header: dict[str, str] = {}
    observations: list[tuple[str, str]] = []
    for line in resp.text.splitlines():
        if ":" in line and not line[:4].isdigit():
            key, _, val = line.partition(":")
            header[key.strip().lower()] = val.strip()
        parts = line.split()
        if len(parts) == 2 and parts[0][:4].isdigit() and parts[1] != ".":
            observations.append((parts[0], parts[1]))

    latest = (f"latest {observations[-1][1]} on {observations[-1][0]} "
              f"({len(observations)} obs)") if observations else "no observations"
    print(f"FRED {series:26} {latest}")
    print(f"     {'':26} TITLE: {header.get('title', '?')}")
    print(f"     {'':26} units={header.get('units','?')} "
          f"freq={header.get('frequency','?')}")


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
