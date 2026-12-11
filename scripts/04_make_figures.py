"""Figures for the README, drawn only from the saved tables in results/tables/.

Usage (from the project root): python scripts/04_make_figures.py
Run scripts 02, 03, 03 --controlled and 05 first.
"""
import re
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from contagion.config import load_config  # noqa: E402

TABLES = ROOT / "results" / "tables"
FIGURES = ROOT / "results" / "figures"
TOPOLOGIES = ["random", "hub", "community", "maxent"]
TOPOLOGY_COLOUR = dict(zip(TOPOLOGIES, ["#257de0", "#f47230", "#00b894", "#f2a600"]))
MEASURES = {"out_degree": "Out-degree", "out_strength": "Out-strength",
            "betweenness": "Betweenness", "pagerank_reversed": "PageRank (reversed)"}
MEASURE_COLOUR = dict(zip(MEASURES, ["#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]))

plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#888888", "axes.grid": True, "grid.color": "#e6e6e6",
                     "axes.axisbelow": True, "legend.frameon": False, "axes.titleweight": "bold",
                     "axes.titlesize": 11, "axes.titlelocation": "left"})


# Every figure carries the same data-status statement plus the parameters behind it, so it
# cannot be read as observed bank-to-bank data if it is copied out of the project.
def caption(cfg: dict, extra: str) -> str:
    m = cfg["model"]
    return ("Bank data observed (FDIC call reports, 31 Dec 2025), exposures synthetic, parameters assumed: "
            f"recovery R = {m['recovery_rate']}, interbank share theta = {m['theta']}, "
            f"leverage minimum = {m['leverage_minimum']:.0%}, main buffer = Tier 1 above that minimum, " + extra)


# The network settings shared by all figures.
def network_text(cfg: dict) -> str:
    n = cfg["network"]
    return (f"density = {n['density']}, {n['n_communities']} communities with in/out ratio "
            f"{n['community_in_out_ratio']}, external_base = {n['external_base']}, seed = {cfg['seed']}.")


# Add the wrapped caption under the axes and save.
def save(fig, name: str, text: str) -> None:
    width = int(fig.get_figwidth() * 15)
    fig.text(0.01, -0.01, textwrap.fill(text, width), ha="left", va="top", fontsize=8, color="#444444")
    fig.savefig(FIGURES / name, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"saved {FIGURES / name}")


# Figure 1: how far buffers must shrink before single failures spread.
def fig_buffer_sweep(cfg: dict) -> None:
    t = pd.read_csv(TABLES / "e2_buffer_sweep.csv")
    fig, ax = plt.subplots(figsize=(8, 4.6), layout="constrained")
    styles = {"random": ("o", "-", 7), "hub": ("s", "-", 6), "community": ("^", "--", 7), "maxent": ("D", ":", 5)}
    for top in TOPOLOGIES:
        d = t[t["topology"] == top].sort_values("buffer_scale", ascending=False)
        marker, line, size = styles[top]
        ax.plot(d["buffer_scale"], 100 * d["share_spread"], marker=marker, linestyle=line, markersize=size,
                linewidth=2, color=TOPOLOGY_COLOUR[top], label=top)
    ax.set_xlim(1.04, 0.06)   # reversed: buffers shrink from left to right
    ax.set_ylim(bottom=-0.4)
    ax.set_xticks(sorted(t["buffer_scale"].unique(), reverse=True))
    ax.set_xlabel("Buffer scale (1.0 = current buffers)")
    ax.set_ylabel("Single-bank shocks that spread (%)")
    ax.set_title("Share of shocks that topple at least one other bank")
    ax.legend()
    n = int(t.loc[t["topology"] == "random", "n_networks"].iloc[0])
    save(fig, "fig1_spread_vs_buffer.png", caption(cfg, network_text(cfg) +
         f" {n} networks per random topology, 1 for maxent (so it moves in steps of 4%)."))


# Figure 2: which simple network measure ranks banks the way the simulation does.
def fig_centrality(cfg: dict) -> None:
    t = pd.read_csv(TABLES / "e1_spearman.csv", index_col=0)
    fig, ax = plt.subplots(figsize=(9, 4.6), layout="constrained")
    width = 0.2
    for k, (key, label) in enumerate(MEASURES.items()):
        x = [i + (k - 1.5) * width for i in range(len(TOPOLOGIES))]
        bars = ax.bar(x, t.loc[key, TOPOLOGIES], width, color=MEASURE_COLOUR[key], label=label,
                      edgecolor="white", linewidth=1.5)
        ax.bar_label(bars, fmt="%.2f", fontsize=7.5, padding=2)
    ax.set_xticks(range(len(TOPOLOGIES)), TOPOLOGIES)
    ax.set_ylim(0, 1.1)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Median Spearman ρ with DI")
    ax.set_title("Rank agreement between centrality and damage index (DI)", pad=28)
    ax.legend(ncol=4, loc="lower left", bbox_to_anchor=(0, 1.0))
    save(fig, "fig2_centrality_vs_di.png", caption(cfg, network_text(cfg) +
         " Baseline run, 300 networks per random topology, 1 for maxent. Nothing cascades here, so DI is direct "
         "losses only. In maxent almost all banks tie on out-degree."))


# FDIC names are upper case; title-case them but keep abbreviations readable.
def display_name(name: str) -> str:
    text = name.title()
    for old, new in [("Jpmorgan", "JPMorgan"), ("Td ", "TD "), ("Pnc ", "PNC "), (" Of ", " of "),
                     (" Usa", " USA")]:
        text = text.replace(old, new)
    return re.sub(r"\bNa\b", "NA", text)   # whole word only, not "National"


# Figure 3: how much a bank's impact rank moves across network draws, hub against random.
def fig_rank_ranges(cfg: dict) -> None:
    t = pd.read_csv(TABLES / "e1_controlled_rank_percentiles.csv")
    growth = pd.read_csv(TABLES / "e1_controlled_per_network.csv")["growth_bn"].iloc[0]
    t = t[t["topology"].isin(["hub", "random"])]
    top = t.groupby("name")["p50"].mean().sort_values(kind="stable").head(10).index.tolist()
    fig, ax = plt.subplots(figsize=(8.5, 5.4), layout="constrained")
    for name_, offset, marker in [("hub", -0.17, "s"), ("random", 0.17, "o")]:
        d = t[t["topology"] == name_].set_index("name").loc[top]
        y = [i + offset for i in range(len(top))]
        ax.hlines(y, d["p05"], d["p95"], color=TOPOLOGY_COLOUR[name_], linewidth=3, alpha=0.6)
        ax.plot(d["p50"], y, marker, color=TOPOLOGY_COLOUR[name_], markersize=8,
                markeredgecolor="white", label=f"{name_}: median and 5th–95th percentile")
    ax.set_yticks(range(len(top)), [display_name(n) for n in top])
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, 25)
    ax.set_xticks([1, 5, 10, 15, 20, 25])
    ax.set_xlabel("Impact rank by DI (1 = most damaging of 25)")
    ax.set_title("How stable is each bank's rank across network draws?", pad=28)
    ax.legend(ncol=2, loc="lower left", bbox_to_anchor=(-0.3, 1.0))
    save(fig, "fig3_rank_ranges.png", caption(cfg, network_text(cfg) +
         f" Controlled run: external node growth fixed at {growth:.1f} bn, 300 networks each. Top 10 by mean of "
         "the two median ranks. The four largest banks are always linked to each other in hub networks, "
         "which partly builds in their stability."))


# Figure 4: the DI gap between topologies, before and after dividing by the share of lending
# that stays among the 25 banks. Two panels, because the two measures have different scales.
def fig_controlled(cfg: dict) -> None:
    t = pd.read_csv(TABLES / "e1_controlled_per_network.csv")
    t["per_share"] = t["mean_DI"] / t["bank_bank_share"]
    g = t.groupby("topology")[["mean_DI", "per_share", "bank_bank_share"]].mean().loc[TOPOLOGIES]
    fig, axes = plt.subplots(1, 2, figsize=(9, 4), layout="constrained")
    for ax, column, title in [(axes[0], "mean_DI", "Mean DI"),
                              (axes[1], "per_share", "Mean DI ÷ in-sample lending share")]:
        bars = ax.bar(TOPOLOGIES, g[column], 0.6, color=[TOPOLOGY_COLOUR[x] for x in TOPOLOGIES])
        ax.bar_label(bars, fmt="%.4f", fontsize=8.5, padding=2)
        ax.set_ylim(0, g[column].max() * 1.18)
        ax.grid(axis="x", visible=False)
        ax.set_title(title)
    axes[0].set_xticks(range(4), [f"{x}\n(share {s:.0%})" for x, s in zip(TOPOLOGIES, g["bank_bank_share"])])
    save(fig, "fig4_controlled_di.png", caption(cfg, network_text(cfg) +
         f" Controlled run: external node growth fixed at {t['growth_bn'].iloc[0]:.1f} bn in all topologies, "
         "300 networks per random topology, 1 for maxent. No shock spreads at these buffers."))


# Figure 5: does centrality keep tracking impact as buffers shrink and cascades appear?
def fig_low_buffers(cfg: dict) -> None:
    t = pd.read_csv(TABLES / "e3_summary.csv")
    base = pd.read_csv(TABLES / "e1_spearman.csv", index_col=0)   # buffer scale 1.0, DI only
    scales = [1.0, 0.3, 0.2, 0.1]
    fig, axes = plt.subplots(2, 4, figsize=(11, 6), layout="constrained", sharex=True, sharey=True)
    styles = dict(zip(MEASURES, [("o", "-"), ("s", "--"), ("^", "-."), ("D", ":")]))
    for col, top in enumerate(TOPOLOGIES):
        for key, label in MEASURES.items():
            d = t[(t["topology"] == top) & (t["centrality"] == key)].set_index("buffer_scale")
            marker, line = styles[key]
            style = dict(color=MEASURE_COLOUR[key], marker=marker, linestyle=line, linewidth=2, label=label)
            axes[0, col].plot(range(4), [base.loc[key, top]] + list(d.loc[scales[1:], "rho_DI"]), **style)
            axes[1, col].plot(range(1, 4), d.loc[scales[1:], "rho_SI"], **style)
        cap = t[(t["topology"] == top) & (t["centrality"] == "out_degree")].set_index("buffer_scale")
        axes[1, col].plot(range(1, 4), cap.loc[scales[1:], "rho_SI_ceiling"], color="#777777",
                          linewidth=1.2, label="Perfect ranking without ties")
        axes[0, col].set_title(top)
        axes[1, col].set_xticks(range(4), [str(x) for x in scales])
        axes[1, col].set_xlabel("Buffer scale")
    axes[0, 0].set_ylabel("Median ρ with DI")
    axes[1, 0].set_ylabel("Median ρ with SI")
    axes[0, 0].set_ylim(-0.25, 1.05)
    handles, labels = axes[1, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside upper center", ncol=5)
    save(fig, "fig5_centrality_low_buffers.png", caption(cfg, network_text(cfg) +
         " 300 networks per random topology, 1 for maxent, same draws at every scale. SI only over networks "
         "where SI differs between banks. Nothing spreads at scale 1.0, so SI has no value there. Most banks have SI = 0, "
         "which caps ρ: the grey line is what a perfect ranking without ties scores. Betweenness has many ties and can exceed it."))


# Draw all the figures.
def main() -> None:
    cfg = load_config()
    FIGURES.mkdir(parents=True, exist_ok=True)
    for draw in (fig_buffer_sweep, fig_centrality, fig_rank_ranges, fig_controlled, fig_low_buffers):
        draw(cfg)


if __name__ == "__main__":
    main()
