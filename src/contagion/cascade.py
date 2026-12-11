"""Furfine default cascade and the two system-wide impact measures.

E[i, j] = amount bank i is owed by bank j. If j fails, i loses (1 - R) * E[i, j].
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np


class CascadeResult(NamedTuple):
    distressed: np.ndarray   # bool per bank, including the shocked bank
    rounds: int              # rounds after the shock in which at least one more bank failed
    losses: np.ndarray       # cumulative credit loss per bank


# Fail bank `shock`, then repeatedly pass losses to creditors until a round adds nobody.
# E may include extra nodes after the first len(buffers) (the external node); they never fail.
def cascade(E, buffers, shock: int, recovery_rate: float) -> CascadeResult:
    E = np.asarray(E, dtype=float)
    buffers = np.asarray(buffers, dtype=float)
    n = len(buffers)
    if E.shape[0] != E.shape[1] or E.shape[0] < n:
        raise ValueError("E must be square and at least as large as buffers")
    if not (buffers > 0).all():
        raise ValueError("all buffers must be positive")
    if not 0 <= shock < n:
        raise ValueError("shock must be a bank index")

    distressed = np.zeros(n, dtype=bool)
    distressed[shock] = True
    losses = np.zeros(n)
    new = distressed.copy()
    rounds = 0
    while True:
        # Only banks that failed in the last round cause new losses, so none is counted twice.
        losses += (1.0 - recovery_rate) * E[:n, :n][:, new].sum(axis=1)
        # The tiny relative slack stops floating-point rounding from missing "loss == buffer".
        new = ~distressed & (losses >= buffers * (1.0 - 1e-12))
        if not new.any():
            return CascadeResult(distressed, rounds, losses)
        distressed |= new
        rounds += 1


# SI: share of the OTHER banks' total assets that end up distressed. Excluding the shocked
# bank means a big bank does not score high merely for being big.
def systemic_importance(result: CascadeResult, total_assets, shock: int) -> float:
    a = np.asarray(total_assets, dtype=float)
    other = np.arange(len(a)) != shock
    return float(a[other & result.distressed].sum() / a[other].sum())


# DI: asset-weighted share of the other banks' buffers used up. Unlike SI it also registers
# damage that stops short of distress.
def damage_index(result: CascadeResult, total_assets, buffers, shock: int) -> float:
    a = np.asarray(total_assets, dtype=float)
    used = np.minimum(1.0, result.losses / np.asarray(buffers, dtype=float))
    used[result.distressed] = 1.0
    other = np.arange(len(a)) != shock
    return float((a[other] * used[other]).sum() / a[other].sum())
