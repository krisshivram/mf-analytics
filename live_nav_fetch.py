"""
live_nav_fetch.py
-----------------
Day 1 — Fetch live NAV history from mfapi.in and save each scheme as a raw CSV.

API:  GET https://api.mfapi.in/mf/<scheme_code>
JSON: {"meta": {fund_house, scheme_type, scheme_category, scheme_code,
                scheme_name, isin_growth, isin_div_reinvestment},
       "data": [{"date": "DD-MM-YYYY", "nav": "123.45670"}, ...],
       "status": "SUCCESS"}

Output (data/raw/live_nav/):
    nav_<code>.csv          one file per scheme (full history)
    live_nav_combined.csv   all schemes stacked
    fetch_log.csv           what was fetched, row counts, name check

Usage:
    python live_nav_fetch.py               # all 6 schemes
    python live_nav_fetch.py 125497 119551 # specific codes
"""

import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://api.mfapi.in/mf/{code}"
OUT_DIR = Path(__file__).resolve().parent / "data" / "raw" / "live_nav"

# code -> (label from the task brief, keyword expected in the API's scheme_name)
SCHEMES = {
    125497: ("HDFC Top 100 Direct", "HDFC"),
    119551: ("SBI Bluechip", "SBI"),
    120503: ("ICICI Bluechip", "ICICI"),
    118632: ("Nippon Large Cap", "NIPPON"),
    119092: ("Axis Bluechip", "AXIS"),
    120841: ("Kotak Bluechip", "KOTAK"),
}

TIMEOUT = 20
RETRIES = 3


def fetch_json(code: int) -> dict:
    """GET one scheme with simple retry + backoff."""
    url = BASE_URL.format(code=code)
    last_err = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = requests.get(url, timeout=TIMEOUT)
            r.raise_for_status()
            payload = r.json()
            if not payload.get("data"):
                raise ValueError(f"Empty 'data' for code {code} (invalid code?)")
            return payload
        except (requests.RequestException, ValueError) as e:
            last_err = e
            print(f"  attempt {attempt}/{RETRIES} failed: {e}")
            time.sleep(2 * attempt)
    raise RuntimeError(f"Could not fetch {code}: {last_err}")


def parse_payload(payload: dict) -> pd.DataFrame:
    """Turn the mfapi JSON into a tidy DataFrame sorted oldest -> newest."""
    meta = payload.get("meta", {})
    df = pd.DataFrame(payload["data"])
    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y", errors="coerce")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    df["scheme_code"] = meta.get("scheme_code")
    df["scheme_name"] = meta.get("scheme_name")
    df["fund_house"] = meta.get("fund_house")
    df["scheme_category"] = meta.get("scheme_category")
    df["isin_growth"] = meta.get("isin_growth")
    df = df.dropna(subset=["date", "nav"]).sort_values("date").reset_index(drop=True)
    return df[["scheme_code", "scheme_name", "fund_house", "scheme_category",
               "isin_growth", "date", "nav"]]


def main(codes):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames, log = [], []
    fetched_at = datetime.now().isoformat(timespec="seconds")

    for code in codes:
        label, keyword = SCHEMES.get(code, (f"code {code}", ""))
        print(f"\nFetching {code} ({label}) ...")
        try:
            df = parse_payload(fetch_json(code))
        except RuntimeError as e:
            print(f"  ERROR: {e}")
            log.append({"scheme_code": code, "expected": label, "status": "FAILED",
                        "error": str(e), "fetched_at": fetched_at})
            continue

        api_name = df["scheme_name"].iloc[0]
        name_ok = keyword.upper() in str(api_name).upper() if keyword else None
        if name_ok is False:
            print(f"  WARNING: code {code} is '{api_name}', not '{label}'. "
                  f"Check the scheme code.")

        out = OUT_DIR / f"nav_{code}.csv"
        df.to_csv(out, index=False)
        print(f"  {api_name}")
        print(f"  {len(df):,} rows | {df['date'].min().date()} -> {df['date'].max().date()} "
              f"| latest NAV {df['nav'].iloc[-1]:.4f} | saved {out.name}")

        frames.append(df)
        log.append({"scheme_code": code, "expected": label, "api_scheme_name": api_name,
                    "name_matches_expected": name_ok, "rows": len(df),
                    "first_date": df["date"].min().date(), "last_date": df["date"].max().date(),
                    "latest_nav": df["nav"].iloc[-1], "status": "OK", "fetched_at": fetched_at})
        time.sleep(0.5)  # be polite to the free API

    if frames:
        combined = pd.concat(frames, ignore_index=True)
        combined.to_csv(OUT_DIR / "live_nav_combined.csv", index=False)
        print(f"\nCombined: {len(combined):,} rows -> live_nav_combined.csv")

    log_df = pd.DataFrame(log)
    log_df.to_csv(OUT_DIR / "fetch_log.csv", index=False)
    print("\nFetch summary:")
    print(log_df.drop(columns=["fetched_at"], errors="ignore").to_string(index=False))


if __name__ == "__main__":
    codes = [int(c) for c in sys.argv[1:]] or list(SCHEMES)
    main(codes)
