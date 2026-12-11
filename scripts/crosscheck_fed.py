"""Cross-check the selected banks against the Federal Reserve Large Commercial Banks release.

Source: https://www.federalreserve.gov/releases/lbr/20251231/default.htm (data as of 2025-12-31).
Matches each selected bank to the Fed list by consolidated assets rounded to USD millions.
Writes data/processed/crosscheck_fed_lbr.csv.
"""
import html
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "fed_lbr_20251231.htm"
URL = "https://www.federalreserve.gov/releases/lbr/20251231/default.htm"


def parse_lbr(path: Path) -> pd.DataFrame:
    s = path.read_text(encoding="utf-8", errors="ignore")
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", s, re.S):
        cells = [html.unescape(re.sub("<[^>]+>", "", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if len(cells) >= 6 and cells[1].isdigit() and cells[5].replace(",", "").isdigit():
            rows.append({"fed_name": cells[0], "fed_rank": int(cells[1]), "fed_rssd": cells[2],
                         "fed_charter": cells[4], "fed_assets_mil": int(cells[5].replace(",", ""))})
    return pd.DataFrame(rows)


def main() -> None:
    if not RAW.exists():
        import requests
        RAW.write_bytes(requests.get(URL, timeout=60).content)
    fed = parse_lbr(RAW)
    if fed.empty:
        raise SystemExit("Could not parse the Fed table; check the saved HTML")
    banks = pd.read_csv(ROOT / "data" / "processed" / "banks.csv")
    banks["assets_mil"] = (banks["total_assets_bn"] * 1000).round().astype(int)
    m = banks.merge(fed, left_on="assets_mil", right_on="fed_assets_mil", how="left")
    out = m[["rank", "cert", "name", "total_assets_bn", "fed_rank", "fed_name", "fed_charter", "fed_assets_mil"]]
    out.to_csv(ROOT / "data" / "processed" / "crosscheck_fed_lbr.csv", index=False)
    print(out.to_string(index=False))
    top = fed[fed["fed_rank"] <= 26]
    missing = top[~top["fed_assets_mil"].isin(banks["assets_mil"])]
    print("\nIn Fed top 26 but not selected:")
    print(missing[["fed_rank", "fed_name", "fed_assets_mil"]].to_string(index=False))


if __name__ == "__main__":
    main()
