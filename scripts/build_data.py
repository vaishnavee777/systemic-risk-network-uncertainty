"""Build the institution table: download (or reuse) raw FDIC data, select banks, clean, save.

Usage (from the project root):
    python scripts/build_data.py            # reuse data/raw if present, else download
    python scripts/build_data.py --refresh  # force a fresh download
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from contagion.config import load_config  # noqa: E402
from contagion import data_loader as dl  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="download again even if raw files exist")
    args = ap.parse_args()

    cfg = load_config()
    rd = cfg["data"]["report_date"]
    raw_dir, out_dir = ROOT / "data" / "raw", ROOT / "data" / "processed"

    if args.refresh or not list(raw_dir.glob(f"fdic_financials_{rd}_page*.json")):
        pages = dl.fetch_raw(rd)
        dl.save_raw(pages, raw_dir, rd)
        print(f"Downloaded {len(pages)} page(s) to {raw_dir}")

    raw = dl.load_raw(raw_dir, rd)
    print(f"Raw charters for {rd}: {len(raw)}")

    selected, log = dl.select_banks(raw, cfg["data"]["n_banks"], rd)
    table = dl.build_clean_table(selected, cfg["data"]["units_divisor"], cfg["model"]["leverage_minimum"])

    out_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(out_dir / "banks.csv", index=False, float_format="%.4f")
    log.to_csv(out_dir / "selection_log.csv", index=False)
    pd.DataFrame(
        [(c, *dl.COLUMN_LABELS[c]) for c in table.columns], columns=["column", "label", "meaning"]
    ).to_csv(out_dir / "banks_columns.csv", index=False)
    print(log["reason"].value_counts().to_string())
    print(f"Saved {len(table)} banks to {out_dir / 'banks.csv'}")


if __name__ == "__main__":
    main()
