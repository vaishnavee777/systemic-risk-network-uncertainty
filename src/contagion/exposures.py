"""Build the SYNTHETIC bilateral exposure matrix E from observed interbank totals.

Convention: E[i, j] = amount bank i is OWED BY bank j (i creditor, j debtor).
Index n (the last row and column) is the "rest of system" node, which never fails.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_flow


class ExposureFit(NamedTuple):
    E: np.ndarray             # (n+1) x (n+1) exposure matrix
    growth: float             # amount added to BOTH external totals so the fit could succeed
    row_targets: np.ndarray   # final amounts owed TO each node (growth included)
    col_targets: np.ndarray   # final amounts owed BY each node (growth included)


# Turn observed lending and borrowing into balanced row and column totals. RAS needs the two
# sums to agree, and the sample is not closed, so an external node takes up the difference.
def build_targets(lending, borrowing, theta: float, external_base: float):
    rows = theta * np.asarray(lending, dtype=float)
    cols = theta * np.asarray(borrowing, dtype=float)
    if (rows < 0).any() or (cols < 0).any():
        raise ValueError("lending and borrowing must be non-negative")
    base = external_base * (rows.sum() + cols.sum()) / 2.0   # share of average system volume
    gap = rows.sum() - cols.sum()
    # The external node borrows the surplus if banks lend more, and lends it if they borrow more.
    ext_row = base + max(-gap, 0.0)
    ext_col = base + max(gap, 0.0)
    return np.append(rows, ext_row), np.append(cols, ext_col)


# Add the external node to a bank-only link mask: it links to every bank both ways and may
# lend to itself, while no bank may lend to itself.
def add_external_node(mask) -> np.ndarray:
    mask = np.asarray(mask)
    n = mask.shape[0]
    if mask.shape != (n, n):
        raise ValueError("mask must be square")
    full = np.ones((n + 1, n + 1))
    full[:n, :n] = mask != 0
    np.fill_diagonal(full[:n, :n], 0.0)
    return full


# Iterative proportional fitting: rescale rows then columns until both match their targets.
# It only rescales existing entries, so non-links stay exactly zero. Returns None if the
# targets are still not met after max_iter, which means the mask is (practically) too sparse.
def ras(mask, row_targets, col_targets, tol: float = 1e-9, max_iter: int = 5000):
    E = np.array(mask, dtype=float)
    limit = tol * max(row_targets.sum(), 1.0)
    for _ in range(max_iter):
        sums = E.sum(axis=1)
        E *= np.divide(row_targets, sums, out=np.zeros_like(sums), where=sums > 0)[:, None]
        sums = E.sum(axis=0)
        E *= np.divide(col_targets, sums, out=np.zeros_like(sums), where=sums > 0)[None, :]
        # Columns are exact after the second step, so only the rows can still be off.
        if np.abs(E.sum(axis=1) - row_targets).max() <= limit:
            if np.abs(E.sum(axis=0) - col_targets).max() <= limit:
                return E
    return None


# Can ANY non-negative matrix on this mask meet the totals? Answered exactly as a max-flow
# problem (source -> lenders -> borrowers -> sink), which is far cheaper than letting RAS run
# to max_iter and fail. A small slack means only clearly impossible cases are rejected.
def is_feasible(mask, row_targets, col_targets, slack: float = 1e-6) -> bool:
    m = len(row_targets)
    unit = 1e9 / max(row_targets.sum(), 1.0)          # integer capacities that fit in int32
    r = np.round(row_targets * unit).astype(np.int32)
    c = np.round(col_targets * unit).astype(np.int32)
    i, j = np.nonzero(mask)
    source, sink = 2 * m, 2 * m + 1
    tail = np.concatenate([np.full(m, source), i, m + np.arange(m)])
    head = np.concatenate([np.arange(m), m + j, np.full(m, sink)])
    cap = np.concatenate([r, np.full(len(i), 1_000_000_000, dtype=np.int32), c]).astype(np.int32)
    graph = csr_matrix((cap, (tail, head)), shape=(2 * m + 2, 2 * m + 2))
    flow = maximum_flow(graph, source, sink).flow_value
    return flow >= int(r.sum(dtype=np.int64)) * (1.0 - slack)


# Fit E on a given bank-to-bank link mask. If the mask cannot carry the totals, enlarge the
# external node's row and column by equal steps (keeping the sums balanced) and retry. The
# total growth is returned so it can be reported rather than hidden.
def fit_exposures(mask, lending, borrowing, theta: float, external_base: float,
                  step_share: float = 0.01, max_steps: int = 500,
                  fixed_growth: float | None = None) -> ExposureFit:
    full = add_external_node(mask)
    rows, cols = build_targets(lending, borrowing, theta, external_base)
    # Growth step: a small share of the larger side of the interbank market.
    step = step_share * max(rows[:-1].sum(), cols[:-1].sum())

    # Controlled comparisons: use exactly this external size, with no search.
    if fixed_growth is not None:
        r, c = rows.copy(), cols.copy()
        r[-1] += fixed_growth
        c[-1] += fixed_growth
        E = ras(full, r, c)
        if E is None:
            raise RuntimeError(f"RAS cannot fit this mask with growth fixed at {fixed_growth:.3f}")
        return ExposureFit(E, float(fixed_growth), r, c)

    def totals(k):
        r, c = rows.copy(), cols.copy()
        r[-1] += k * step
        c[-1] += k * step
        return r, c

    # Feasibility only improves as the external node grows, so bisect for the first step
    # worth trying instead of running RAS on every impossible one.
    low, high = 0, max_steps
    while low < high:
        mid = (low + high) // 2
        low, high = (low, mid) if is_feasible(full, *totals(mid)) else (mid + 1, high)

    # A feasible step can still be too slow to converge (some links must go to zero).
    for k in range(low, max_steps + 1):
        r, c = totals(k)
        E = ras(full, r, c)
        if E is not None:
            return ExposureFit(E, float(k * step), r, c)
    raise RuntimeError(f"RAS did not converge even after growing the external node by {max_steps * step:.3f}")
