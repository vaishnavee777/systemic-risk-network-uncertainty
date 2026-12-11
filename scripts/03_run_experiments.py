"""E1 (baseline) and E2 (buffer sweep).

Usage (from the project root):
    python scripts/03_run_experiments.py                # E1 and E2: writes e1_*.csv and e2_*.csv
    python scripts/03_run_experiments.py --controlled   # E1 with one external size: e1_controlled_*.csv
The controlled run reads e1_per_network.csv, so run the plain command first.
"""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
from scipy.stats import kruskal  # noqa: E402

from contagion import montecarlo as mc  # noqa: E402
from contagion.config import DEFAULT_CONFIG, load_config  # noqa: E402

E1_NETWORKS = 300
E2_NETWORKS = 100
SCALES = (1.0, 0.8, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1)
OUT = ROOT / "results" / "tables"
ORDER = list(mc.TOPOLOGIES)


# Print a table under a heading and save it.
def report(table: pd.DataFrame, name: str, title: str, index: bool = True) -> None:
    table.to_csv(OUT / f"{name}.csv", index=index)
    print(f"\n{title}\n{table.round(3).to_string(index=index)}")


# E1: baseline parameters, many networks; summarise impact, centrality and ranking stability.
def run_e1(banks: pd.DataFrame, cfg: dict, prefix: str = "e1", fixed_growth: float | None = None) -> None:
    per_network, per_bank = mc.baseline(banks, cfg, E1_NETWORKS, fixed_growth)
    per_network.to_csv(OUT / f"{prefix}_per_network.csv", index=False)
    per_bank.to_csv(OUT / f"{prefix}_per_bank.csv", index=False)
    by_top = per_network.groupby("topology", sort=False)

    summary = by_top[["mean_DI", "max_DI", "mean_SI", "share_spread", "bank_bank_share"]].mean()
    summary["median_growth_bn"] = by_top["growth_bn"].median()
    report(summary.loc[ORDER], f"{prefix}_summary", "E1 by topology")

    # The test uses one value per network, because banks within a network are not independent.
    # maxent is a single deterministic network, so it cannot enter the test.
    groups = [per_network.loc[per_network["topology"] == t, "mean_DI"] for t in ORDER[:3]]
    h, p = kruskal(*groups)
    n = sum(len(g) for g in groups)
    kw = pd.DataFrame([{"H": h, "p": p, "epsilon_squared": h / (n - 1), "n_networks": n}])
    kw.to_csv(OUT / f"{prefix}_kruskal.csv", index=False)
    print(f"\nKruskal-Wallis on mean DI (random/hub/community): H = {h:.1f}, p = {p:.3g}, "
          f"epsilon^2 = {h / (n - 1):.3f}")

    for kind, title in [("spearman", "Median Spearman rho with DI"),
                          ("top5", "Mean top-5 overlap with DI")]:
        cols = [f"{kind}_{m}" for m in mc.MEASURES]
        table = by_top[cols].median() if kind == "spearman" else by_top[cols].mean()
        table.columns = list(mc.MEASURES)
        report(table.loc[ORDER].T, f"{prefix}_{kind}", title)

    ranks = (per_bank.groupby(["topology", "name"], sort=False)["impact_rank"]
             .quantile([0.05, 0.5, 0.95]).unstack())
    ranks.columns = ["p05", "p50", "p95"]
    ranks.to_csv(OUT / f"{prefix}_rank_percentiles.csv")
    wide = ranks.apply(lambda r: f"{r.p50:g} [{r.p05:g}-{r.p95:g}]", axis=1).unstack("topology")[ORDER]
    wide = wide.loc[banks["name"]]
    print(f"\nImpact rank by DI, median [5th-95th percentile], 1 = most damaging\n{wide.to_string()}")


# E2: shrink every buffer by the same factor and see when failures start to spread.
def run_e2(banks: pd.DataFrame, cfg: dict) -> None:
    base = banks[mc.buffer_column(cfg)].to_numpy()
    detail = []
    grid = mc.spread_grid(banks, cfg, E2_NETWORKS, [cfg["model"]["theta"]],
                          [cfg["model"]["recovery_rate"]], {s: base * s for s in SCALES}, detail)
    # One row per shock: `name` is the shocked bank, `failed_banks` the others it brought down.
    per_bank = pd.concat(detail, ignore_index=True).rename(columns={"scenario": "buffer_scale"})
    per_bank.to_csv(OUT / "e2_per_bank.csv", index=False)
    grid = grid.rename(columns={"scenario": "buffer_scale"})
    grid.to_csv(OUT / "e2_buffer_sweep.csv", index=False)
    for value, title in [("share_spread", "E2 share of shocks that spread"), ("worst_SI", "E2 worst SI")]:
        pivot = grid.pivot_table(index="buffer_scale", columns="topology", values=value)[ORDER]
        print(f"\n{title}\n{pivot.sort_index(ascending=False).round(4).to_string()}")


# E1 again with the external node the same size everywhere: the largest growth that any random
# or community network needed in the plain E1 run, so topology is the only thing that differs.
def run_e1_controlled(banks: pd.DataFrame, cfg: dict) -> None:
    previous = pd.read_csv(OUT / "e1_per_network.csv")
    growth = float(previous.loc[previous["topology"].isin(["random", "community"]), "growth_bn"].max())
    print(f"External node growth fixed at {growth:.3f} bn in all four topologies")
    shutil.copy(DEFAULT_CONFIG, OUT / "e1_controlled_run_config.yaml")
    run_e1(banks, cfg, prefix="e1_controlled", fixed_growth=growth)


# Run the experiments from one config and record that config next to the results.
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--controlled", action="store_true", help="run only the equal-external-node E1")
    args = ap.parse_args()
    cfg = load_config()
    banks = pd.read_csv(ROOT / "data" / "processed" / "banks.csv")
    OUT.mkdir(parents=True, exist_ok=True)
    if args.controlled:
        run_e1_controlled(banks, cfg)
        return
    shutil.copy(DEFAULT_CONFIG, OUT / "run_config.yaml")
    run_e1(banks, cfg)
    run_e2(banks, cfg)


if __name__ == "__main__":
    main()
