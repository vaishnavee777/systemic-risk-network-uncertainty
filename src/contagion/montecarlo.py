"""Monte Carlo over SYNTHETIC networks: draw a mask, fit E, shock every bank in turn."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from .cascade import cascade, damage_index, systemic_importance
from .centrality import centralities
from .exposures import fit_exposures
from .networks import community_mask, hub_mask, maxent_mask, random_mask

TOPOLOGIES = ("random", "hub", "community", "maxent")
MEASURES = ("out_degree", "out_strength", "betweenness", "pagerank_reversed")


# Draw number `draw` of one topology. The stream depends only on (seed, topology, draw), so
# every experiment sees the same networks and differences come from the parameters alone.
def make_mask(topology: str, total_assets, cfg: dict, draw: int) -> np.ndarray:
    net = cfg["network"]
    n = len(total_assets)
    if topology == "maxent":
        return maxent_mask(n)
    rng = np.random.default_rng([cfg["seed"], TOPOLOGIES.index(topology), draw])
    if topology == "random":
        return random_mask(n, net["density"], rng)
    if topology == "hub":
        return hub_mask(total_assets, net["density"], rng)
    if topology == "community":
        return community_mask(n, net["density"], net["n_communities"], net["community_in_out_ratio"], rng)
    raise ValueError(f"unknown topology {topology!r}")


# maxent has no randomness, so repeating it would only duplicate rows.
def n_draws(topology: str, n_networks: int) -> int:
    return 1 if topology == "maxent" else n_networks


# Fit the exposures for one mask with the configured external node size.
def fit(mask, banks: pd.DataFrame, theta: float, cfg: dict, fixed_growth: float | None = None):
    return fit_exposures(mask, banks["ff_repo_sold_bn"], banks["ff_repo_purchased_bn"],
                         theta, cfg["network"]["external_base"], fixed_growth=fixed_growth)


# Shock each bank in turn and record what happens to the others.
def shock_all(E, buffers, total_assets, recovery_rate: float, names=None) -> pd.DataFrame:
    rows = []
    for s in range(len(buffers)):
        res = cascade(E, buffers, s, recovery_rate)
        rows.append({"bank": s,
                     "SI": systemic_importance(res, total_assets, s),
                     "DI": damage_index(res, total_assets, buffers, s),
                     "n_distressed": int(res.distressed.sum())})   # includes the shocked bank
        if names is not None:   # which OTHER banks failed, empty if the shock did not spread
            rows[-1]["failed_banks"] = ";".join(names[i] for i in np.flatnonzero(res.distressed) if i != s)
    return pd.DataFrame(rows)


# Weight of each bank's membership in the top k. Banks tied at the cut-off share the remaining
# places equally, so the answer does not depend on the order of the rows.
def top_k_weights(scores, k: int = 5) -> np.ndarray:
    x = np.asarray(scores, dtype=float)
    cut = np.sort(x)[-k]
    above, tied = x > cut, x == cut
    w = above.astype(float)
    w[tied] = (k - above.sum()) / tied.sum()
    return w


# Share of the top k by one score that is also in the top k by another (expected value under
# random tie-breaking).
def top_k_overlap(a, b, k: int = 5) -> float:
    return float((top_k_weights(a, k) * top_k_weights(b, k)).sum() / k)


# Spearman rank correlation; NaN if either score is constant (no ranking to compare).
def spearman(a, b) -> float:
    ra, rb = rankdata(a), rankdata(b)
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


# Calibration and buffer sweep: how often does a single failure spread, and how bad can it get,
# for every (scenario, theta, R) combination on the same set of networks. E depends only on
# the mask and theta, so it is fitted once and reused.
def spread_grid(banks: pd.DataFrame, cfg: dict, n_networks: int, thetas, recoveries,
                buffer_scenarios: dict, detail: list | None = None) -> pd.DataFrame:
    assets = banks["total_assets_bn"].to_numpy()
    # If a list is passed as `detail`, one table per cell with a row per shock is appended to it.
    names = banks["name"].to_numpy() if detail is not None else None
    out = []
    for topology in TOPOLOGIES:
        for theta in thetas:
            fits = [fit(make_mask(topology, assets, cfg, d), banks, theta, cfg)
                    for d in range(n_draws(topology, n_networks))]
            for label, buffers in buffer_scenarios.items():
                for R in recoveries:
                    shocks = [shock_all(f.E, buffers, assets, R, names) for f in fits]
                    res = pd.concat(shocks)
                    if detail is not None:
                        for draw, one in enumerate(shocks):
                            one = one.assign(name=names)
                            one.insert(0, "draw", draw)
                            one.insert(0, "topology", topology)
                            one.insert(0, "scenario", label)
                            detail.append(one)
                    out.append({"scenario": label, "theta": theta, "recovery_rate": R,
                                "topology": topology, "n_networks": len(fits), "n_shocks": len(res),
                                "share_spread": float((res["n_distressed"] > 1).mean()),
                                "worst_SI": float(res["SI"].max()),
                                "max_other_distressed": int(res["n_distressed"].max() - 1),
                                "median_growth_bn": float(np.median([f.growth for f in fits]))})
    return pd.DataFrame(out)


# Baseline experiment: one row per network and one row per (network, bank).
def baseline(banks: pd.DataFrame, cfg: dict, n_networks: int, fixed_growth: float | None = None):
    assets = banks["total_assets_bn"].to_numpy()
    buffers = banks[buffer_column(cfg)].to_numpy()
    theta, R = cfg["model"]["theta"], cfg["model"]["recovery_rate"]
    n = len(banks)
    per_network, per_bank = [], []
    for topology in TOPOLOGIES:
        for draw in range(n_draws(topology, n_networks)):
            mask = make_mask(topology, assets, cfg, draw)
            f = fit(mask, banks, theta, cfg, fixed_growth)
            res = shock_all(f.E, buffers, assets, R)
            cent = centralities(f.E, n)
            row = {"topology": topology, "draw": draw, "links": int(mask.sum()),
                   "growth_bn": f.growth,
                   # Share of interbank lending that stays inside the 25-bank sample.
                   "bank_bank_share": float(f.E[:n, :n].sum() / f.row_targets[:n].sum()),
                   "mean_DI": res["DI"].mean(), "max_DI": res["DI"].max(),
                   "mean_SI": res["SI"].mean(), "max_SI": res["SI"].max(),
                   "share_spread": (res["n_distressed"] > 1).mean()}
            for m in MEASURES:
                row[f"spearman_{m}"] = spearman(cent[m], res["DI"])
                row[f"top5_{m}"] = top_k_overlap(cent[m], res["DI"])
            per_network.append(row)

            detail = pd.concat([res, cent], axis=1)
            detail["impact_rank"] = rankdata(-res["DI"])   # 1 = most damaging, ties averaged
            detail.insert(0, "name", banks["name"].to_numpy())
            detail.insert(0, "draw", draw)
            detail.insert(0, "topology", topology)
            per_bank.append(detail)
    return pd.DataFrame(per_network), pd.concat(per_bank, ignore_index=True)


# Name of the banks.csv column holding the configured buffer.
def buffer_column(cfg: dict) -> str:
    return {"tier1_excess": "buffer_tier1_excess_bn", "equity": "buffer_equity_bn"}[
        cfg["model"]["buffer_definition"]]
