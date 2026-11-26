# Mutual Fund Analytics

End-to-end analysis of Indian mutual fund data: ingestion, cleaning, SQL, dashboard, reports.

## Structure

```
data/raw/            provided CSVs (10 datasets)
data/raw/live_nav/   live NAV pulled from mfapi.in
data/processed/      cleaned outputs
notebooks/           exploration notebooks
sql/                 schema + queries
dashboard/           dashboard code
reports/             data quality summary and findings
data_ingestion.py    Day 1: load, profile, explore fund master, validate AMFI codes
live_nav_fetch.py    Day 1: fetch live NAV from mfapi.in
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Day 1 — run

```bash
# 1. copy the 10 provided CSVs into data/raw/
python data_ingestion.py           # profile + AMFI validation -> reports/data_quality_summary.md
python live_nav_fetch.py           # 6 schemes -> data/raw/live_nav/
```

## Live NAV schemes

| Code | Brief label | Note |
|---|---|---|
| 125497 | HDFC Top 100 Direct | ⚠️ mfapi.in returns SBI Small Cap Fund – Direct – Growth for this code |
| 119551 | SBI Bluechip | |
| 120503 | ICICI Bluechip | |
| 118632 | Nippon Large Cap | |
| 119092 | Axis Bluechip | |
| 120841 | Kotak Bluechip | |

`live_nav_fetch.py` checks each returned scheme name and writes the result to `fetch_log.csv`.

Source: [mfapi.in](https://www.mfapi.in/) (free, no key required).
