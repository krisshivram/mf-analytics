"""
data_ingestion.py
-----------------
Day 1 — Load the 10 provided CSV datasets, profile them, explore the fund
master, validate AMFI codes against NAV history, and write a data quality
summary.

Put the provided CSVs in data/raw/ (the live_nav/ subfolder is ignored here).

Usage:
    python data_ingestion.py

Outputs:
    console                         shape / dtypes / head / anomalies per file
    reports/data_quality_summary.md short written summary
    reports/anomalies.csv           every anomaly found, one row each
    data/processed/missing_amfi_codes.csv  (only if codes are missing)
"""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
REPORTS_DIR = ROOT / "reports"
EXPECTED_FILES = 10

pd.set_option("display.width", 160)
pd.set_option("display.max_columns", 30)

# Column-name candidates so the script works whatever the exact headers are
CODE_COLS = ["amfi_code", "scheme_code", "amfi_scheme_code", "code", "schemecode"]
HOUSE_COLS = ["fund_house", "amc", "amc_name", "fund_house_name", "mutual_fund"]
CAT_COLS = ["category", "scheme_category", "fund_category", "asset_class"]
SUBCAT_COLS = ["sub_category", "subcategory", "scheme_sub_category", "fund_sub_category"]
RISK_COLS = ["risk_grade", "risk", "riskometer", "risk_level", "risk_category"]


# ---------------------------------------------------------------- helpers
def banner(text):
    print("\n" + "=" * 90 + f"\n{text}\n" + "=" * 90)


def find_col(df, candidates):
    """Return the first column in df matching a candidate (case/space-insensitive)."""
    norm = {c.lower().strip().replace(" ", "_"): c for c in df.columns}
    for cand in candidates:
        if cand in norm:
            return norm[cand]
    # fallback: partial match, e.g. 'sub_category_name'
    for cand in candidates:
        for key, orig in norm.items():
            if cand in key:
                return orig
    return None


def find_file(datasets, keyword):
    for name in datasets:
        if keyword in name.lower():
            return name
    return None


def detect_anomalies(name, df):
    """Return a list of (check, detail) tuples for one DataFrame."""
    issues = []
    n = len(df)
    if n == 0:
        return [("empty_file", "0 rows")]

    # column-name hygiene
    bad_cols = [c for c in df.columns if c != c.strip() or c.startswith("Unnamed")]
    if bad_cols:
        issues.append(("bad_column_names", f"{bad_cols}"))

    # duplicates
    dup = df.duplicated().sum()
    if dup:
        issues.append(("duplicate_rows", f"{dup:,} fully duplicated rows"))

    for col in df.columns:
        s = df[col]
        nulls = s.isna().sum()
        if nulls == n:
            issues.append(("all_null_column", col))
            continue
        if nulls:
            issues.append(("missing_values", f"{col}: {nulls:,} ({nulls / n:.1%})"))
        if s.nunique(dropna=True) == 1 and n > 1:
            issues.append(("constant_column", f"{col} = {s.dropna().iloc[0]!r}"))

        if pd.api.types.is_numeric_dtype(s):
            neg = (s < 0).sum()
            lower = col.lower()
            if neg and any(k in lower for k in ["nav", "aum", "price", "expense", "ratio", "amount"]):
                issues.append(("negative_values", f"{col}: {neg:,} negative"))
            if np.isinf(s).sum():
                issues.append(("infinite_values", col))
            # crude outlier flag: beyond 5 IQR
            q1, q3 = s.quantile([0.25, 0.75])
            iqr = q3 - q1
            if iqr > 0:
                out = ((s < q1 - 5 * iqr) | (s > q3 + 5 * iqr)).sum()
                if out:
                    issues.append(("extreme_outliers", f"{col}: {out:,} beyond 5×IQR"))
        else:
            # text column: whitespace, numbers-as-text, dates-as-text
            str_s = s.dropna().astype(str)
            ws = (str_s != str_s.str.strip()).sum()
            if ws:
                issues.append(("leading_trailing_spaces", f"{col}: {ws:,}"))
            sample = str_s.head(500)
            if len(sample) and pd.to_numeric(sample.str.replace(",", ""), errors="coerce").notna().mean() > 0.95:
                issues.append(("numeric_stored_as_text", col))
            elif "date" in col.lower():
                parsed = pd.to_datetime(sample, errors="coerce", dayfirst=True)
                issues.append(("date_stored_as_text",
                               f"{col} ({parsed.notna().mean():.0%} of sample parse as dates)"))
    return issues


# ---------------------------------------------------------------- steps
def load_all():
    files = sorted(RAW_DIR.glob("*.csv"))
    banner(f"STEP 1 — LOADING CSVs from {RAW_DIR}")
    if not files:
        raise SystemExit(f"No CSVs found in {RAW_DIR}. Copy the 10 provided datasets there.")
    if len(files) != EXPECTED_FILES:
        print(f"NOTE: expected {EXPECTED_FILES} files, found {len(files)}.")

    datasets = {}
    for f in files:
        try:
            datasets[f.stem] = pd.read_csv(f, low_memory=False)
        except UnicodeDecodeError:
            datasets[f.stem] = pd.read_csv(f, low_memory=False, encoding="latin-1")
        print(f"  loaded {f.name}")
    return datasets


def profile(datasets):
    all_issues = []
    for name, df in datasets.items():
        banner(f"DATASET: {name}")
        print(f"Shape: {df.shape[0]:,} rows × {df.shape[1]} columns\n")
        print("Dtypes:")
        print(df.dtypes.to_string())
        print("\nHead:")
        print(df.head().to_string())

        issues = detect_anomalies(name, df)
        print("\nAnomalies:")
        if issues:
            for check, detail in issues:
                print(f"  - [{check}] {detail}")
        else:
            print("  none detected")
        all_issues += [{"dataset": name, "check": c, "detail": d} for c, d in issues]
    return pd.DataFrame(all_issues, columns=["dataset", "check", "detail"])


def explore_fund_master(datasets):
    banner("STEP 2 — FUND MASTER EXPLORATION")
    fm_name = find_file(datasets, "fund_master") or find_file(datasets, "master")
    if not fm_name:
        print("No fund master file found (looked for 'fund_master' in file names).")
        return None, None, {}
    fm = datasets[fm_name]
    print(f"Using: {fm_name}.csv")

    found = {}
    for label, cands in [("Fund houses", HOUSE_COLS), ("Categories", CAT_COLS),
                         ("Sub-categories", SUBCAT_COLS), ("Risk grades", RISK_COLS)]:
        col = find_col(fm, cands)
        if col is None:
            print(f"\n{label}: column not found")
            continue
        vc = fm[col].value_counts(dropna=False)
        found[label] = (col, vc)
        print(f"\n{label} — column '{col}', {fm[col].nunique()} unique:")
        print(vc.to_string())

    code_col = find_col(fm, CODE_COLS)
    if code_col:
        codes = pd.to_numeric(fm[code_col], errors="coerce")
        lengths = codes.dropna().astype("int64").astype(str).str.len().value_counts().sort_index()
        print(f"\nAMFI code structure — column '{code_col}':")
        print(f"  count {codes.notna().sum():,} | unique {codes.nunique():,} | "
              f"range {codes.min():.0f} – {codes.max():.0f}")
        print(f"  digit lengths: {lengths.to_dict()}")
        print(f"  non-numeric codes: {codes.isna().sum() - fm[code_col].isna().sum()}")
        print(f"  duplicate codes:   {fm[code_col].duplicated().sum()}")
        print("  AMFI codes are sequential numeric IDs assigned by AMFI when a plan/option is")
        print("  registered. Digits carry no meaning (no AMC or category encoded). Each")
        print("  plan × option (Direct/Regular × Growth/IDCW) gets its own code, so one fund")
        print("  usually maps to 2–4 codes. Codes 1xxxxx starting ~118000+ are post-2013")
        print("  Direct plans (SEBI introduced Direct plans in Jan 2013).")
    else:
        print("\nAMFI code column not found in fund master.")
    return fm_name, code_col, found


def validate_codes(datasets, fm_name, fm_code_col):
    banner("STEP 3 — AMFI CODE VALIDATION (fund_master vs nav_history)")
    nav_name = find_file(datasets, "nav_history") or find_file(datasets, "nav")
    result = {"nav_file": nav_name}
    if not (fm_name and fm_code_col and nav_name):
        print("Skipped — need both a fund master (with code column) and a nav_history file.")
        return result

    nav = datasets[nav_name]
    nav_code_col = find_col(nav, CODE_COLS)
    if not nav_code_col:
        print(f"No AMFI code column found in {nav_name}.")
        return result

    fm_codes = set(pd.to_numeric(datasets[fm_name][fm_code_col], errors="coerce").dropna().astype("int64"))
    nav_codes = set(pd.to_numeric(nav[nav_code_col], errors="coerce").dropna().astype("int64"))
    missing = sorted(fm_codes - nav_codes)
    orphans = sorted(nav_codes - fm_codes)

    result.update(fm_codes=len(fm_codes), nav_codes=len(nav_codes),
                  missing=missing, orphans=orphans, nav_code_col=nav_code_col)
    print(f"Fund master codes : {len(fm_codes):,}")
    print(f"NAV history codes : {len(nav_codes):,}")
    print(f"In master but NOT in NAV history : {len(missing):,}")
    print(f"In NAV history but NOT in master : {len(orphans):,}")

    if missing:
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        fm = datasets[fm_name]
        miss_df = fm[pd.to_numeric(fm[fm_code_col], errors="coerce").isin(missing)]
        miss_df.to_csv(PROCESSED_DIR / "missing_amfi_codes.csv", index=False)
        print(f"  first few missing: {missing[:10]}")
        print("  full list -> data/processed/missing_amfi_codes.csv")
    else:
        print("PASS — every fund master code has NAV history.")

    # NAV coverage per code (helps spot thin histories)
    date_col = find_col(nav, ["date", "nav_date"])
    if date_col:
        d = pd.to_datetime(nav[date_col], errors="coerce", dayfirst=True)
        cov = nav.assign(_d=d).groupby(nav_code_col)["_d"].agg(["min", "max", "count"])
        result["coverage"] = cov
        print(f"\nNAV dates: {d.min().date() if d.notna().any() else 'n/a'} -> "
              f"{d.max().date() if d.notna().any() else 'n/a'} | unparseable dates: {d.isna().sum():,}")
        print(f"Rows per scheme: min {cov['count'].min():,}, median {cov['count'].median():,.0f}, "
              f"max {cov['count'].max():,}")
    return result


def write_summary(datasets, issues, fm_info, validation):
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    issues.to_csv(REPORTS_DIR / "anomalies.csv", index=False)
    fm_name, _, found = fm_info

    lines = ["# Day 1 — Data Quality Summary", "",
             "## Datasets loaded", "",
             "| Dataset | Rows | Cols | Missing cells | Duplicate rows |",
             "|---|---:|---:|---:|---:|"]
    for name, df in datasets.items():
        lines.append(f"| {name} | {len(df):,} | {df.shape[1]} | "
                     f"{int(df.isna().sum().sum()):,} | {int(df.duplicated().sum()):,} |")

    lines += ["", "## Fund master", ""]
    if fm_name:
        for label, (col, vc) in found.items():
            lines.append(f"- **{label}** (`{col}`): {len(vc)} unique")
    else:
        lines.append("- Fund master not found.")

    lines += ["", "## AMFI code validation", ""]
    if "missing" in validation:
        m, o = validation["missing"], validation["orphans"]
        lines += [f"- Codes in fund master: {validation['fm_codes']:,}",
                  f"- Codes in NAV history: {validation['nav_codes']:,}",
                  f"- In master but missing from NAV history: **{len(m):,}**"
                  + (" ✅" if not m else " (see data/processed/missing_amfi_codes.csv)"),
                  f"- In NAV history but not in master: {len(o):,}"]
    else:
        lines.append("- Validation skipped (fund master or NAV history not found).")

    lines += ["", "## Anomalies by type", ""]
    if len(issues):
        for check, grp in issues.groupby("check"):
            lines.append(f"- **{check}** — {len(grp)} occurrence(s) in "
                         f"{', '.join(sorted(grp['dataset'].unique()))}")
        lines.append("\nFull detail: `reports/anomalies.csv`")
    else:
        lines.append("- None detected.")

    lines += ["", "## Notes", "",
              "- Live NAV code check: mfapi.in returns **SBI Small Cap Fund – Direct – Growth** "
              "for code 125497, not HDFC Top 100 Direct. Confirm the intended code before "
              "using it in analysis (see data/raw/live_nav/fetch_log.csv).",
              "- Next (Day 2): fix types (dates, numerics), trim strings, de-duplicate, "
              "handle missing values, write cleaned files to data/processed/."]

    out = REPORTS_DIR / "data_quality_summary.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    banner(f"Summary written -> {out.relative_to(ROOT)}")


def main():
    datasets = load_all()
    issues = profile(datasets)
    fm_info = explore_fund_master(datasets)
    validation = validate_codes(datasets, fm_info[0], fm_info[1])
    write_summary(datasets, issues, fm_info, validation)


if __name__ == "__main__":
    main()
