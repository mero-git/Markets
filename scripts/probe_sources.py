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

def _get(url: str, **kw):
    """One request on a fresh connection, patient, with a single retry.

    FRED's series pages are heavy and a shared pool made every probe time
    out on the first pass, which looked like ten missing series when none of
    them had actually been tested.
    """
    for attempt in (1, 2):
        try:
            with requests.Session() as sess:
                return sess.get(url, headers=UA, timeout=45, **kw)
        except Exception:
            if attempt == 2:
                raise
    raise RuntimeError("unreachable")


def probe_fred(series: str) -> None:
    """Report what FRED says the series IS, plus its latest observation.

    The title comes from the metadata API when a key is available, because a
    series that resolves while measuring something other than what you
    assumed is the failure that matters.
    """
    api_key = os.environ.get("FRED_API_KEY", "").strip()
    title = "(no FRED_API_KEY, title unverified)"
    if api_key:
        try:
            meta = _get("https://api.stlouisfed.org/fred/series",
                        params={"series_id": series, "api_key": api_key,
                                "file_type": "json"})
            if meta.status_code == 400:
                print(f"FRED {series:26} DOES NOT EXIST (api 400)")
                return
            meta.raise_for_status()
            row = (meta.json().get("seriess") or [{}])[0]
            title = (f"{row.get('title','?')} | units={row.get('units_short','?')} "
                     f"| freq={row.get('frequency_short','?')}")
        except Exception as exc:
            title = f"(metadata failed: {type(exc).__name__})"

    latest = "no data"
    try:
        csv_resp = _get("https://fred.stlouisfed.org/graph/fredgraph.csv",
                        params={"id": series, "cosd": "2026-11-01"})
        csv_resp.raise_for_status()
        rows = list(csv.reader(io.StringIO(csv_resp.text)))[1:]
        obs = [(r[0], r[1]) for r in rows if len(r) > 1 and r[1] not in (".", "")]
        if obs:
            latest = f"latest {obs[-1][1]} on {obs[-1][0]} ({len(obs)} obs since Nov)"
        elif rows:
            latest = "series exists but no observations in window"
    except Exception as exc:
        latest = f"(csv failed: {type(exc).__name__})"

    print(f"FRED {series:26} {latest}")
    print(f"     {'':26} {title}")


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
