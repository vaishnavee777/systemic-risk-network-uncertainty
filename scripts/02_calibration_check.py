"""Calibration check: under which parameters does a single bank failure spread at all?

Usage (from the project root): python scripts/02_calibration_check.py
Writes results/tables/calibration_check.csv.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from contagion import montecarlo as mc  # noqa: E402
from contagion.config import DEFAULT_CONFIG, load_config  # noqa: E402

N_NETWORKS = 60
THETAS = (0.25, 0.5, 1.0)
RECOVERIES = (0.0, 0.4, 0.8)
BUFFERS = ("buffer_tier1_excess_bn", "buffer_equity_bn")


# Run the full grid, save it, and print the two headline numbers as pivot tables.
def main() -> None:
    cfg = load_config()
    banks = pd.read_csv(ROOT / "data" / "processed" / "banks.csv")
    grid = mc.spread_grid(banks, cfg, N_NETWORKS, THETAS, RECOVERIES,
                          {b: banks[b].to_numpy() for b in BUFFERS})
    grid = grid.rename(columns={"scenario": "buffer"})

    out = ROOT / "results" / "tables"
    out.mkdir(parents=True, exist_ok=True)
    grid.to_csv(out / "calibration_check.csv", index=False)
    shutil.copy(DEFAULT_CONFIG, out / "run_config.yaml")   # record the parameters used

    for value, title in [("share_spread", "Share of single-bank shocks that spread"),
                         ("worst_SI", "Worst SI")]:
        print(f"\n{title}")
        pivot = grid.pivot_table(index=["buffer", "theta", "recovery_rate"], columns="topology",
                                 values=value)[list(mc.TOPOLOGIES)]
        print(pivot.round(4).to_string())


if __name__ == "__main__":
    main()
