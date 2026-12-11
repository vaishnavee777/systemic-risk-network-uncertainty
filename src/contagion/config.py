"""Load the project configuration (all ASSUMED parameters)."""
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "default.yaml"


# Read the YAML and reject out-of-range parameters early, so a typo cannot silently change results.
def load_config(path: Path | str = DEFAULT_CONFIG) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["data"]["units_divisor"] = float(cfg["data"]["units_divisor"])
    m = cfg["model"]
    if not 0.0 <= m["theta"] <= 1.0:
        raise ValueError("theta must be in [0, 1]")
    if not 0.0 <= m["recovery_rate"] <= 1.0:
        raise ValueError("recovery_rate must be in [0, 1]")
    if not 0.0 < m["leverage_minimum"] < 1.0:
        raise ValueError("leverage_minimum must be in (0, 1)")
    if m["buffer_definition"] not in {"tier1_excess", "equity"}:
        raise ValueError("buffer_definition must be 'tier1_excess' or 'equity'")
    net = cfg["network"]
    if not 0.0 < net["density"] <= 1.0:
        raise ValueError("density must be in (0, 1]")
    if net["n_communities"] < 1:
        raise ValueError("n_communities must be at least 1")
    if net["community_in_out_ratio"] <= 0:
        raise ValueError("community_in_out_ratio must be positive")
    if net["external_base"] < 0:
        raise ValueError("external_base must be non-negative")
    return cfg
