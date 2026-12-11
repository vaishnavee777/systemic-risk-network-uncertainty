"""Download, select and clean institution-level data from the FDIC BankFind API.

Every value produced here is OBSERVED (straight from the FDIC) or DERIVED from
observed values with a formula stated below. The only ASSUMED input used here is
the leverage minimum (from config/default.yaml), and only in the buffer column.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

FDIC_FINANCIALS_URL = "https://api.fdic.gov/banks/financials"
FDIC_DEFINITIONS_URL = "https://api.fdic.gov/banks/docs/risview_properties.yaml"

# FDIC field code -> column name in our tables
FIELDS = {
    "CERT": "cert",
    "NAME": "name",
    "REPDTE": "report_date",
    "BKCLASS": "charter_class",
    "STALP": "state",
    "RSSDHCR": "holding_co_rssd",
    "NAMEHCR": "holding_co_name",
    "ASSET": "total_assets",
    "LIAB": "total_liabilities",
    "EQ": "equity",
    "DEP": "deposits",
    "RBCT1J": "tier1_capital",
    "RBC1AAJ": "tier1_leverage_ratio_pct",
    "RBCRWAJ": "total_rbc_ratio_pct",
    "RWAJ": "risk_weighted_assets",
    "FREPO": "ff_repo_sold",
    "FREPP": "ff_repo_purchased",
}
DOLLAR_FIELDS = ["ASSET", "LIAB", "EQ", "DEP", "RBCT1J", "RWAJ", "FREPO", "FREPP"]
PAGE_LIMIT = 10000


# ---------------------------------------------------------------- download
def fetch_raw(report_date: str, session=None) -> list[dict]:
    """Return a list of pages; each page holds the exact response text and request metadata."""
    import requests

    s = session or requests.Session()
    pages, offset = [], 0
    while True:
        params = {
            "filters": f"REPDTE:{report_date}",
            "fields": ",".join(FIELDS),
            "sort_by": "CERT",
            "sort_order": "ASC",
            "limit": PAGE_LIMIT,
            "offset": offset,
            "format": "json",
        }
        r = s.get(FDIC_FINANCIALS_URL, params=params, timeout=60)
        r.raise_for_status()
        accessed = datetime.now(timezone.utc).isoformat(timespec="seconds")
        body = r.json()
        pages.append({"url": r.url, "accessed_utc": accessed, "text": r.text})
        total = body["meta"]["total"]
        offset += len(body["data"])
        if offset >= total or not body["data"]:
            break
    return pages


def save_raw(pages: list[dict], raw_dir: Path, report_date: str) -> list[Path]:
    """Write each response byte-for-byte, plus a manifest with URLs and access times."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths, manifest = [], []
    for k, p in enumerate(pages):
        path = raw_dir / f"fdic_financials_{report_date}_page{k + 1}.json"
        path.write_text(p["text"], encoding="utf-8")
        paths.append(path)
        manifest.append({"file": path.name, "url": p["url"], "accessed_utc": p["accessed_utc"]})
    (raw_dir / f"fdic_financials_{report_date}_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return paths


def load_raw(raw_dir: Path, report_date: str) -> pd.DataFrame:
    """Read the saved raw pages back into one DataFrame with FDIC field codes as columns."""
    files = sorted(raw_dir.glob(f"fdic_financials_{report_date}_page*.json"))
    if not files:
        raise FileNotFoundError(f"No raw FDIC files for {report_date} in {raw_dir}")
    rows = []
    for f in files:
        body = json.loads(f.read_text(encoding="utf-8"))
        rows.extend(item["data"] for item in body["data"])
    df = pd.DataFrame(rows)
    for col in FIELDS:
        if col not in df.columns:
            df[col] = np.nan
    return df[list(FIELDS)]


# ---------------------------------------------------------------- selection
def holding_group_key(df: pd.DataFrame) -> pd.Series:
    """Group charters by top regulatory holder; a charter with no holder is its own group."""
    hc = df["RSSDHCR"].astype("string").str.strip()
    no_hc = hc.isna() | hc.isin(["", "0"])
    return hc.where(~no_hc, "CERT_" + df["CERT"].astype("Int64").astype("string"))


def select_banks(df: pd.DataFrame, n: int, report_date: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply the selection rule. Returns (selected rows, full log with a reason for every charter).

    Rule: (1) report date matches; (2) equity reported; (3) largest charter per holding
    company by total assets; (4) rank by total assets and keep the top n.
    """
    log = df.copy()
    log["group_key"] = holding_group_key(log)
    log["reason"] = pd.NA

    log.loc[log["REPDTE"].astype("string") != report_date, "reason"] = "wrong report date"
    log.loc[log["reason"].isna() & log["ASSET"].isna(), "reason"] = "no total assets reported"
    log.loc[log["reason"].isna() & log["EQ"].isna(), "reason"] = "no equity reported"

    eligible = log[log["reason"].isna()].sort_values(["ASSET", "CERT"], ascending=[False, True])
    dup = eligible.duplicated("group_key", keep="first")
    log.loc[dup[dup].index, "reason"] = "smaller charter of same holding company"

    ranked = log[log["reason"].isna()].sort_values(["ASSET", "CERT"], ascending=[False, True])
    log["rank_after_dedup"] = pd.NA
    log.loc[ranked.index, "rank_after_dedup"] = range(1, len(ranked) + 1)
    keep = ranked.index[:n]
    log.loc[ranked.index[n:], "reason"] = f"outside top {n} by total assets"
    log.loc[keep, "reason"] = "selected"

    log = log.sort_values("ASSET", ascending=False, na_position="last")
    selected = log.loc[log["reason"] == "selected"].sort_values("rank_after_dedup")
    return selected, log


# ---------------------------------------------------------------- cleaning
def build_clean_table(selected: pd.DataFrame, units_divisor: float, leverage_minimum: float) -> pd.DataFrame:
    """Rename, convert USD thousands -> USD billions, and add derived columns."""
    t = selected.copy()
    for col in DOLLAR_FIELDS:
        t[col] = pd.to_numeric(t[col], errors="coerce").astype("float64") / units_divisor
    t = t.rename(columns=FIELDS)
    dollar_cols = [FIELDS[c] for c in DOLLAR_FIELDS]
    t = t.rename(columns={c: f"{c}_bn" for c in dollar_cols})

    t.insert(0, "rank", t.pop("rank_after_dedup").astype(int))
    t["cert"] = t["cert"].astype(int)

    # DERIVED: leverage exposure = Tier 1 / (leverage ratio / 100).
    # The leverage ratio's denominator is average total assets for leverage purposes.
    t["leverage_exposure_bn"] = t["tier1_capital_bn"] / (t["tier1_leverage_ratio_pct"] / 100.0)
    # DERIVED + ASSUMED: buffer before breaching the leverage minimum.
    t["buffer_tier1_excess_bn"] = t["tier1_capital_bn"] - leverage_minimum * t["leverage_exposure_bn"]
    # DERIVED: alternative buffer = total equity.
    t["buffer_equity_bn"] = t["equity_bn"]
    # CHECK: balance-sheet identity gap as a share of assets.
    t["balance_gap_pct"] = 100 * (t["total_assets_bn"] - t["total_liabilities_bn"] - t["equity_bn"]) / t["total_assets_bn"]
    t["data_label"] = "OBSERVED"

    cols = [
        "rank", "cert", "name", "holding_co_rssd", "holding_co_name", "charter_class", "state", "report_date",
        "total_assets_bn", "total_liabilities_bn", "equity_bn", "deposits_bn",
        "tier1_capital_bn", "tier1_leverage_ratio_pct", "total_rbc_ratio_pct", "risk_weighted_assets_bn",
        "ff_repo_sold_bn", "ff_repo_purchased_bn",
        "leverage_exposure_bn", "buffer_tier1_excess_bn", "buffer_equity_bn",
        "balance_gap_pct", "data_label",
    ]
    return t[cols].reset_index(drop=True)


# Label for every column of banks.csv (written to data/processed/banks_columns.csv).
COLUMN_LABELS = {
    "rank": ("DERIVED", "Rank by total assets after one-per-holding-company"),
    "cert": ("OBSERVED", "FDIC certificate number (CERT)"),
    "name": ("OBSERVED", "Institution name (NAME)"),
    "holding_co_rssd": ("OBSERVED", "RSSD ID of top regulatory holder (RSSDHCR)"),
    "holding_co_name": ("OBSERVED", "Name of top regulatory holder (NAMEHCR)"),
    "charter_class": ("OBSERVED", "FDIC institution class (BKCLASS)"),
    "state": ("OBSERVED", "State (STALP)"),
    "report_date": ("OBSERVED", "Report date (REPDTE)"),
    "total_assets_bn": ("OBSERVED", "Total assets (ASSET), USD bn"),
    "total_liabilities_bn": ("OBSERVED", "Total liabilities (LIAB), USD bn"),
    "equity_bn": ("OBSERVED", "Total equity capital (EQ), USD bn"),
    "deposits_bn": ("OBSERVED", "Total deposits (DEP), USD bn"),
    "tier1_capital_bn": ("OBSERVED", "Tier 1 capital, PCA (RBCT1J), USD bn"),
    "tier1_leverage_ratio_pct": ("OBSERVED", "Tier 1 leverage ratio, PCA (RBC1AAJ), percent"),
    "total_rbc_ratio_pct": ("OBSERVED", "Total risk-based capital ratio, PCA (RBCRWAJ), percent"),
    "risk_weighted_assets_bn": ("OBSERVED", "Risk-weighted assets (RWAJ), USD bn"),
    "ff_repo_sold_bn": ("OBSERVED", "Fed funds sold and reverse repos (FREPO), USD bn; interbank asset proxy"),
    "ff_repo_purchased_bn": ("OBSERVED", "Fed funds purchased and repos (FREPP), USD bn; interbank liability proxy"),
    "leverage_exposure_bn": ("DERIVED", "Tier 1 / (leverage ratio / 100), USD bn"),
    "buffer_tier1_excess_bn": ("DERIVED+ASSUMED", "Tier 1 - leverage_minimum x leverage exposure, USD bn (main buffer)"),
    "buffer_equity_bn": ("DERIVED", "Total equity, USD bn (alternative buffer)"),
    "balance_gap_pct": ("CHECK", "(assets - liabilities - equity) / assets, percent"),
    "data_label": ("META", "OBSERVED for real data, SYNTHETIC for scaffold rows"),
}
