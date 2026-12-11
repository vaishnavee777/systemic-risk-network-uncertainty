"""SYNTHETIC bank-to-bank link masks (n x n, 0/1, no self-links).

mask[i, j] = 1 means bank i may be owed money by bank j.
"""
from __future__ import annotations

import numpy as np


# Rescale relative link weights into probabilities (capped at 1) whose sum, the expected link
# count, equals density * n * (n - 1). This keeps the three random networks comparable.
def _probabilities(weights: np.ndarray, density: float) -> np.ndarray:
    w = np.array(weights, dtype=float)
    np.fill_diagonal(w, 0.0)
    n = w.shape[0]
    target = density * n * (n - 1)
    if target > np.count_nonzero(w) + 1e-9:
        raise ValueError("density is too high for the number of possible links")
    lo, hi = 0.0, 1.0
    while np.minimum(hi * w, 1.0).sum() < target - 1e-9:
        hi *= 2.0
    for _ in range(100):   # bisection on the scale factor
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if np.minimum(mid * w, 1.0).sum() < target else (lo, mid)
    return np.minimum(hi * w, 1.0)


# Draw each directed link independently; the zero diagonal of p rules out self-links.
def _draw(p: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    return (rng.random(p.shape) < p).astype(int)


# Erdos-Renyi: every ordered pair is equally likely. The no-structure benchmark.
def random_mask(n: int, density: float, rng: np.random.Generator) -> np.ndarray:
    return _draw(_probabilities(np.ones((n, n)), density), rng)


# Chung-Lu: link probability proportional to the product of the two banks' total assets, so
# the largest banks become hubs.
def hub_mask(total_assets, density: float, rng: np.random.Generator) -> np.ndarray:
    a = np.asarray(total_assets, dtype=float)
    return _draw(_probabilities(np.outer(a, a), density), rng)


# Stochastic block model: banks are split at random into near-equal groups, and links inside
# a group are `ratio` times likelier than links across groups. Models a segmented market.
def community_mask(n: int, density: float, n_communities: int, ratio: float,
                   rng: np.random.Generator) -> np.ndarray:
    group = rng.permutation(np.arange(n) % n_communities)
    weights = np.where(group[:, None] == group[None, :], float(ratio), 1.0)
    return _draw(_probabilities(weights, density), rng)


# All links present. With RAS this gives the maximum-entropy (most evenly spread) matrix.
def maxent_mask(n: int) -> np.ndarray:
    return 1 - np.eye(n, dtype=int)


# Build the four masks from one seed. Each random network gets its own child stream, so
# changing one generator does not change the draws of the others.
def build_masks(total_assets, density: float, n_communities: int, ratio: float, seed: int) -> dict:
    n = len(total_assets)
    r_random, r_hub, r_comm = (np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(3))
    return {
        "random": random_mask(n, density, r_random),
        "hub": hub_mask(total_assets, density, r_hub),
        "community": community_mask(n, density, n_communities, ratio, r_comm),
        "maxent": maxent_mask(n),
    }
