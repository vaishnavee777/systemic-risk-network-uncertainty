"""Tests for selection and cleaning. Toy tests use made-up rows that never leave this file."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contagion import data_loader as dl  # noqa: E402
from contagion.config import load_config  # noqa: E402


def toy_raw() -> pd.DataFrame:
    """Five toy charters (USD thousands). B and C share a holding company; E has no equity."""
    rows = [
        # CERT, NAME, HC,   ASSET, LIAB, EQ,   T1,  LEV%
        (1, "A", "100", 9_000_000, 8_000_000, 1_000_000, 800_000, 10.0),
        (2, "B", "200", 7_000_000, 6_300_000, 700_000, 600_000, 8.0),
        (3, "C", "200", 6_000_000, 5_400_000, 600_000, 500_000, 8.0),
        (4, "D", "0", 5_000_000, 4_500_000, 500_000, 400_000, 8.0),
        (5, "E", "300", 8_000_000, 8_000_000, np.nan, np.nan, np.nan),
    ]
    df = pd.DataFrame(rows, columns=["CERT", "NAME", "RSSDHCR", "ASSET", "LIAB", "EQ", "RBCT1J", "RBC1AAJ"])
    df["REPDTE"] = "20251231"
    for c in dl.FIELDS:
        if c not in df.columns:
            df[c] = 0.0
    return df[list(dl.FIELDS)]


def test_selection_rules():
    sel, log = dl.select_banks(toy_raw(), n=2, report_date="20251231")
    assert list(sel["NAME"]) == ["A", "B"]                     # largest first, one per holding co
    reasons = dict(zip(log["NAME"], log["reason"]))
    assert reasons["C"] == "smaller charter of same holding company"
    assert reasons["E"] == "no equity reported"
    assert reasons["D"] == "outside top 2 by total assets"
    assert log["reason"].notna().all()                         # every charter has a reason


def test_no_holding_company_is_its_own_group():
    keys = dl.holding_group_key(toy_raw())
    assert keys.iloc[3] == "CERT_4"


def test_clean_table_units_and_buffers():
    sel, _ = dl.select_banks(toy_raw(), n=3, report_date="20251231")
    t = dl.build_clean_table(sel, units_divisor=1e6, leverage_minimum=0.04)
    a = t.iloc[0]
    assert a["total_assets_bn"] == pytest.approx(9.0)
    assert a["leverage_exposure_bn"] == pytest.approx(0.8 / 0.10)          # 8.0
    assert a["buffer_tier1_excess_bn"] == pytest.approx(0.8 - 0.04 * 8.0)  # 0.48
    assert a["buffer_equity_bn"] == pytest.approx(1.0)
    assert set(t["data_label"]) == {"OBSERVED"}
    assert list(t.columns) == list(dl.COLUMN_LABELS)


def test_config_loads():
    cfg = load_config()
    assert cfg["model"]["theta"] == 0.5
    assert cfg["model"]["recovery_rate"] == 0.4
    assert cfg["model"]["leverage_minimum"] == 0.04


# ---- checks on the real processed table (skipped until build_data.py has run)
BANKS = ROOT / "data" / "processed" / "banks.csv"


@pytest.mark.skipif(not BANKS.exists(), reason="run scripts/build_data.py first")
def test_processed_table():
    t = pd.read_csv(BANKS)
    cfg = load_config()
    assert len(t) == cfg["data"]["n_banks"]
    assert t["holding_co_rssd"].is_unique
    assert (t["report_date"].astype(str) == cfg["data"]["report_date"]).all()
    assert t["total_assets_bn"].is_monotonic_decreasing
    assert (t["balance_gap_pct"].abs() < 1.0).all()           # assets = liabilities + equity within 1%
    assert (t["buffer_tier1_excess_bn"] > 0).all()            # every bank above the 4% minimum
    assert not t.drop(columns=["holding_co_rssd"]).isna().any().any()
    assert set(t["data_label"]) == {"OBSERVED"}
