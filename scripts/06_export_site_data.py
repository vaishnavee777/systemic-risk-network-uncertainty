"""Export the data the website in site/ reads. It only reads data/, results/ and README.md.

Usage (from the project root): python scripts/06_export_site_data.py
Writes site/data/{banks,networks,findings}.json and copies results/figures into site/figures.
"""
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from contagion import montecarlo as mc  # noqa: E402
from contagion.cascade import cascade  # noqa: E402
from contagion.config import load_config  # noqa: E402

SITE = ROOT / "site"
TABLES = ROOT / "results" / "tables"
N_NETWORKS = 30
THETAS = (0.5, 1.0)
DECIMALS = 3

# Display-only short names, in the order of banks.csv (checked against the full names below).
SHORT = {
    "JPMORGAN CHASE BANK NA": "JPMorgan", "BANK OF AMERICA NA": "Bank of America",
    "CITIBANK NATIONAL ASSN": "Citibank", "WELLS FARGO BANK NA": "Wells Fargo",
    "U S BANK NATIONAL ASSN": "U.S. Bank", "CAPITAL ONE NATIONAL ASSN": "Capital One",
    "GOLDMAN SACHS BANK USA": "Goldman Sachs", "PNC BANK NATIONAL ASSN": "PNC",
    "TRUIST BANK": "Truist", "BANK OF NEW YORK MELLON": "BNY Mellon",
    "STATE STREET BANK&TRUST CO": "State Street", "TD BANK NATIONAL ASSN": "TD Bank",
    "MORGAN STANLEY PRIVATE BK NA": "Morgan Stanley", "CHARLES SCHWAB BANK SSB": "Schwab",
    "BMO BANK NATIONAL ASSN": "BMO", "FIRST-CITIZENS BANK&TRUST CO": "First Citizens",
    "CITIZENS BANK NATIONAL ASSN": "Citizens", "HUNTINGTON NATIONAL BANK": "Huntington",
    "FIFTH THIRD BANK NA": "Fifth Third", "MANUFACTURERS&TRADERS TR CO": "M&T",
    "AMERICAN EXPRESS NB": "American Express", "ALLY BANK": "Ally",
    "KEYBANK NATIONAL ASSN": "KeyBank", "NORTHERN TRUST CO": "Northern Trust",
    "HSBC BANK USA NATIONAL ASSN": "HSBC USA",
}


# Write compact JSON.
def dump(name: str, obj) -> None:
    path = SITE / "data" / name
    path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1e3:.0f} kB)")


# Observed figures per bank, plus the impact-rank percentiles already saved by the controlled run
# (the one README finding 4 and figure 3 use).
def export_banks(banks: pd.DataFrame) -> list:
    ranks = pd.read_csv(TABLES / "e1_controlled_rank_percentiles.csv").set_index(["topology", "name"])
    out = []
    for _, b in banks.iterrows():
        out.append({
            "name": b["name"], "short": SHORT[b["name"]],
            **{k: round(float(b[k]), DECIMALS) for k in (
                "total_assets_bn", "buffer_tier1_excess_bn", "buffer_equity_bn",
                "ff_repo_sold_bn", "ff_repo_purchased_bn")},
            "impact_rank": {t: [round(float(v), 2) for v in ranks.loc[(t, b["name"]), ["p05", "p50", "p95"]]]
                            for t in mc.TOPOLOGIES},
        })
    return out


# The same draws the experiments used (same seed, draws 0..29), fitted by the project code.
def build_networks(banks: pd.DataFrame, cfg: dict) -> tuple[dict, dict]:
    assets = banks["total_assets_bn"].to_numpy()
    exact = {str(theta): {t: [mc.fit(mc.make_mask(t, assets, cfg, d), banks, theta, cfg).E
                              for d in range(mc.n_draws(t, N_NETWORKS))]
                          for t in mc.TOPOLOGIES} for theta in THETAS}
    rounded = {th: {t: [np.round(E, DECIMALS) for E in v] for t, v in by_t.items()}
               for th, by_t in exact.items()}
    return exact, rounded


# Rounding must not change who fails; count any case where it does.
def check_rounding(banks: pd.DataFrame, cfg: dict, exact: dict, rounded: dict) -> None:
    cases = changed = 0
    for column in ("buffer_tier1_excess_bn", "buffer_equity_bn"):
        for scale in (1.0, 0.5, 0.2, 0.1):
            buffers = banks[column].to_numpy() * scale
            for theta, by_t in exact.items():
                for t, matrices in by_t.items():
                    for E, Er in zip(matrices, rounded[theta][t]):
                        for R in (0.0, 0.4, 0.8):
                            for s in range(len(banks)):
                                a = cascade(E, buffers, s, R).distressed
                                b = cascade(Er, buffers, s, R).distressed
                                cases += 1
                                changed += int(not np.array_equal(a, b))
    print(f"rounding to {DECIMALS} decimals changed the failed banks in {changed} of {cases} cases")


# Settings for the "show me a cascade" buttons, found by running cascade.py on the exports.
def find_examples(banks: pd.DataFrame, rounded: dict) -> list:
    names = banks["name"].tolist()
    base = banks["buffer_tier1_excess_bn"].to_numpy()
    R = 0.4

    def failed(topology, draw, scale, shock):
        return cascade(rounded["0.5"][topology][draw], base * scale, shock, R)

    jpm, bny = names.index("JPMORGAN CHASE BANK NA"), names.index("BANK OF NEW YORK MELLON")
    draw = next(d for d in range(N_NETWORKS) if failed("random", d, 0.5, jpm).distressed[bny])
    # The longest cascade at 10% buffers among the exported hub and random networks.
    best = max(((t, d, s) for t in ("hub", "random") for d in range(N_NETWORKS) for s in range(len(names))),
               key=lambda c: (failed(c[0], c[1], 0.1, c[2]).rounds, failed(c[0], c[1], 0.1, c[2]).distressed.sum()))
    return [
        {"label": "Half buffers: JPMorgan fails", "topology": "random", "draw": draw, "scale": 0.5, "shock": jpm},
        {"label": "10% buffers: longest chain", "topology": best[0], "draw": best[1], "scale": 0.1,
         "shock": best[2]},
    ]


# Split a README section into simple blocks the page can render without a markdown library.
def blocks(text: str) -> list:
    out = []
    for chunk in re.split(r"\n\s*\n", text.strip()):
        lines = chunk.strip().split("\n")
        image = re.fullmatch(r"!\[(.*)\]\((.*)\)", lines[0])
        if image:
            out.append({"type": "img", "alt": image[1], "src": "figures/" + Path(image[2]).name})
        elif lines[0].startswith("|"):
            rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
            out.append({"type": "table", "head": rows[0], "rows": rows[2:]})
        elif re.match(r"(-|\d+\.) ", lines[0]):
            out.append({"type": "list", "items": [re.sub(r"^(-|\d+\.) ", "", ln) for ln in lines]})
        else:
            out.append({"type": "p", "text": " ".join(lines)})
    return out


# Headline numbers, hypotheses, findings and method text, all taken from README.md.
def export_findings(banks: pd.DataFrame, examples: list) -> dict:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    sections = {m[1]: m[2] for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", readme, re.S | re.M)}
    intro, *parts = re.split(r"^### ", sections["Findings"], flags=re.M)
    findings = []
    for part in parts:
        title, body = part.split("\n", 1)
        findings.append({"title": re.sub(r"^\d+\.\s*", "", title), "blocks": blocks(body)})

    baseline = pd.read_csv(TABLES / "e1_summary.csv")
    if (baseline["share_spread"] != 0).any():
        raise SystemExit("e1_summary.csv no longer shows zero spread at baseline; fix the headline stat")

    return {
        "stats": {"banks": len(banks), "assets_trillion": round(float(banks["total_assets_bn"].sum()) / 1000, 1),
                  "single_bank_cascades": 0},
        "intro": blocks(intro),
        "findings": findings,
        "hypotheses": blocks(sections["Hypotheses and verdicts"])[0],
        "data_labels": blocks(sections["What is real and what is not"]),
        "method": blocks(sections["Method in brief"]),
        "limitations": blocks(sections["Limitations"]),
        "examples": examples,
    }


def main() -> None:
    cfg = load_config()
    banks = pd.read_csv(ROOT / "data" / "processed" / "banks.csv")
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    (SITE / "figures").mkdir(parents=True, exist_ok=True)

    dump("banks.json", export_banks(banks))
    exact, rounded = build_networks(banks, cfg)
    check_rounding(banks, cfg, exact, rounded)
    dump("networks.json", {
        "convention": cfg["matrix_convention"], "seed": cfg["seed"], "n_banks": len(banks),
        "note": "SYNTHETIC exposures in USD bn; the last row and column are the rest-of-system node",
        "thetas": {th: {t: [E.tolist() for E in v] for t, v in by_t.items()} for th, by_t in rounded.items()},
    })
    dump("findings.json", export_findings(banks, find_examples(banks, rounded)))
    for figure in sorted((ROOT / "results" / "figures").glob("*.png")):
        shutil.copy(figure, SITE / "figures" / figure.name)


if __name__ == "__main__":
    main()
