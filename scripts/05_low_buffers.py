"""E3: does centrality still track impact once buffers are low enough for cascades?

Usage (from the project root): python scripts/05_low_buffers.py
Repeats E1 (same seed, so the same networks) with every buffer scaled down.
Writes results/tables/e3_per_bank.csv, e3_per_network.csv and e3_summary.csv.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import rankdata  # noqa: E402

from contagion import montecarlo as mc  # noqa: E402
from contagion.config import DEFAULT_CONFIG, load_config  # noqa: E402

N_NETWORKS = 300
SCALES = (0.3, 0.2, 0.1)
OUT = ROOT / "results" / "tables"


# The Spearman rho of a perfect ranking WITHOUT ties against these scores. With many tied values
# (most banks have SI = 0) it is far below 1, so raw rho must be read against it. A centrality
# with ties of its own, such as betweenness, can exceed it.
def ceiling(scores) -> float:
    return mc.spearman(rankdata(scores, method="ordinal"), scores)


# Probability that a bank whose failure spreads has a higher centrality than one whose failure
# does not (ties count half). 0.5 is chance, 1 is perfect; unlike rho, ties in SI do not cap it.
def auc(centrality, spreads) -> float:
    spreads = np.asarray(spreads, dtype=bool)
    k, n = spreads.sum(), len(spreads)
    if k == 0 or k == n:
        return float("nan")
    return float((rankdata(centrality)[spreads].sum() - k * (k + 1) / 2) / (k * (n - k)))


# All rank-agreement measures for one network. SI measures are left empty if SI is constant.
def score_network(d: pd.DataFrame) -> dict:
    varies = d["SI"].nunique() > 1
    row = {"si_varies": varies, "n_spreading_banks": int((d["n_distressed"] > 1).sum()),
           "ceiling_SI": ceiling(d["SI"]) if varies else np.nan}
    for m in mc.MEASURES:
        row[f"spearman_DI_{m}"] = mc.spearman(d[m], d["DI"])
        row[f"top5_DI_{m}"] = mc.top_k_overlap(d[m], d["DI"])
        row[f"spearman_SI_{m}"] = mc.spearman(d[m], d["SI"]) if varies else np.nan
        row[f"top5_SI_{m}"] = mc.top_k_overlap(d[m], d["SI"]) if varies else np.nan
        row[f"auc_spread_{m}"] = auc(d[m], d["n_distressed"] > 1)
    return row


# One summary row per (scale, topology, centrality). DI is shown over all draws and again over
# only the draws with a cascade, so draws where nothing spreads cannot hide a breakdown.
def summarise(per_network: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (scale, topology), g in per_network.groupby(["buffer_scale", "topology"], sort=False):
        c = g[g["si_varies"]]
        for m in mc.MEASURES:
            rows.append({
                "buffer_scale": scale, "topology": topology, "centrality": m,
                "n_draws": len(g), "n_draws_SI_varies": len(c),
                "median_spreading_banks": c["n_spreading_banks"].median(),
                "rho_DI": g[f"spearman_DI_{m}"].median(),
                "rho_DI_cascade_draws": c[f"spearman_DI_{m}"].median(),
                "top5_DI": g[f"top5_DI_{m}"].mean(),
                "rho_SI": c[f"spearman_SI_{m}"].median(),
                "rho_SI_ceiling": c["ceiling_SI"].median(),
                "top5_SI": c[f"top5_SI_{m}"].mean(),
                "auc_spread": c[f"auc_spread_{m}"].median()})
    return pd.DataFrame(rows)


# Run E1 at each buffer scale, score every network, and save the three tables.
def main() -> None:
    cfg = load_config()
    banks = pd.read_csv(ROOT / "data" / "processed" / "banks.csv")
    column = mc.buffer_column(cfg)
    all_banks, all_networks = [], []
    for scale in SCALES:
        scaled = banks.assign(**{column: banks[column] * scale})
        _, per_bank = mc.baseline(scaled, cfg, N_NETWORKS)
        per_bank.insert(0, "buffer_scale", scale)
        all_banks.append(per_bank)
        for (topology, draw), d in per_bank.groupby(["topology", "draw"], sort=False):
            all_networks.append({"buffer_scale": scale, "topology": topology, "draw": draw, **score_network(d)})
    per_network = pd.DataFrame(all_networks)
    summary = summarise(per_network)

    OUT.mkdir(parents=True, exist_ok=True)
    pd.concat(all_banks, ignore_index=True).to_csv(OUT / "e3_per_bank.csv", index=False)
    per_network.to_csv(OUT / "e3_per_network.csv", index=False)
    summary.to_csv(OUT / "e3_summary.csv", index=False)
    shutil.copy(DEFAULT_CONFIG, OUT / "e3_run_config.yaml")
    print(summary.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
