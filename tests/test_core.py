"""Core engine tests on tiny networks that can be checked by hand.

E[i, j] = amount bank i is owed by bank j.
"""
import numpy as np
import pytest

from contagion.cascade import cascade, damage_index, systemic_importance
from contagion.centrality import centralities
from contagion.exposures import build_targets, fit_exposures
from contagion.networks import build_masks

A, B, C, D = 0, 1, 2, 3


# Chain C -> B -> A: B is owed 100 by C, and A is owed 100 by B.
def chain():
    E = np.zeros((3, 3))
    E[B, C] = 100
    E[A, B] = 100
    return E


# Each loss is 0.6 * 100 = 60 >= 50, so the failure travels down the whole chain.
def test_chain_topples_in_two_rounds():
    res = cascade(chain(), [50, 50, 50], shock=C, recovery_rate=0.4)
    assert res.distressed.tolist() == [True, True, True]
    assert res.rounds == 2
    assert res.losses.tolist() == pytest.approx([60, 60, 0])
    first = cascade(chain(), [50, 50, 1000], shock=C, recovery_rate=0.4)
    assert first.losses[B] == pytest.approx(60)


# B absorbs the 60 loss (< 70), so B survives and A is never touched.
def test_chain_stops_at_b():
    res = cascade(chain(), [50, 70, 50], shock=C, recovery_rate=0.4)
    assert res.distressed.tolist() == [False, False, True]
    assert res.rounds == 0
    assert res.losses.tolist() == pytest.approx([0, 60, 0])


# A is owed money and owes nothing, so its failure costs nobody anything.
def test_pure_creditor_hurts_nobody():
    res = cascade(chain(), [50, 50, 50], shock=A, recovery_rate=0.4)
    assert res.distressed.tolist() == [True, False, False]
    assert res.losses.tolist() == [0, 0, 0]
    assert systemic_importance(res, [10, 20, 30], shock=A) == 0
    assert damage_index(res, [10, 20, 30], [50, 50, 50], shock=A) == 0


# D survives round 1 (50 < 70) and falls in round 2 once C's 50 is added.
def test_losses_accumulate_across_rounds():
    E = np.zeros((4, 4))
    E[D, B] = 50
    E[D, C] = 50
    E[C, B] = 100
    buffers = [1, 1000, 50, 70]
    res = cascade(E, buffers, shock=B, recovery_rate=0.0)
    assert res.distressed.tolist() == [False, True, True, True]
    assert res.rounds == 2
    assert res.losses[C] == 100
    assert res.losses[D] == 100


# Everyone else fails, so SI = DI = 1 whatever the asset sizes.
def test_si_on_chain_is_one():
    res = cascade(chain(), [50, 50, 50], shock=C, recovery_rate=0.4)
    assert systemic_importance(res, [10, 20, 30], shock=C) == pytest.approx(1.0)
    assert damage_index(res, [10, 20, 30], [50, 50, 50], shock=C) == pytest.approx(1.0)


# Partial damage: B uses 60/120 = 0.5 of its buffer, A none, so DI = 0.5*20 / (10+20).
def test_di_partial_damage():
    buffers = [50, 120, 50]
    res = cascade(chain(), buffers, shock=C, recovery_rate=0.4)
    assert systemic_importance(res, [10, 20, 30], shock=C) == 0
    assert damage_index(res, [10, 20, 30], buffers, shock=C) == pytest.approx(1 / 3)


# The external node (extra last row and column) can lose money but never fails or spreads.
def test_external_node_never_fails():
    E = np.zeros((3, 3))
    E[2, 0] = 1000   # external node is owed by bank 0
    E[1, 2] = 1000   # bank 1 is owed by the external node
    res = cascade(E, [1, 1], shock=0, recovery_rate=0.0)
    assert res.distressed.tolist() == [True, False]
    assert len(res.losses) == 2


# Lending is 30 and borrowing 20 before theta; the external node borrows the extra 5 after it.
def test_targets_balance():
    rows, cols = build_targets([20, 10, 0], [0, 5, 15], theta=0.5, external_base=0.1)
    assert rows.tolist() == pytest.approx([10, 5, 0, 1.25])
    assert cols.tolist() == pytest.approx([0, 2.5, 7.5, 6.25])
    assert rows.sum() == pytest.approx(cols.sum())


# RAS must hit every sample bank's totals and leave non-links at exactly zero.
def test_ras_matches_totals_and_keeps_non_links_zero():
    mask = np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]])
    lending, borrowing = np.array([20.0, 10.0, 6.0]), np.array([8.0, 12.0, 4.0])
    fit = fit_exposures(mask, lending, borrowing, theta=0.5, external_base=0.5)
    E = fit.E
    assert E[:3].sum(axis=1) == pytest.approx(0.5 * lending, abs=1e-6)
    assert E[:, :3].sum(axis=0) == pytest.approx(0.5 * borrowing, abs=1e-6)
    assert E.sum(axis=1) == pytest.approx(fit.row_targets, abs=1e-6)
    assert E.sum(axis=0) == pytest.approx(fit.col_targets, abs=1e-6)
    assert (E[:3, :3][mask == 0] == 0).all()
    assert (E >= 0).all()


# No bank-to-bank links: bank 0's loan of 10 and bank 1's debt of 10 must both go through the
# external node, which starts at 4, so it has to grow by at least 6.
def test_ras_grows_external_node_when_stuck():
    fit = fit_exposures(np.zeros((2, 2)), [10, 0], [0, 10], theta=1.0, external_base=0.4)
    assert 6 - 1e-6 <= fit.growth <= 6 + 0.1 + 1e-6   # step = 1% of 10
    assert fit.E[0, 2] == pytest.approx(10)
    assert fit.E[2, 1] == pytest.approx(10)


# Masks have no self-links, maxent is complete, the same seed repeats, and the average link
# count over many seeds is near density * n * (n - 1) = 120.
def test_masks():
    assets = np.linspace(3000, 100, 25)
    counts = {"random": [], "hub": [], "community": []}
    for seed in range(200):
        masks = build_masks(assets, 0.2, 3, 8, seed)
        for name, m in masks.items():
            assert m.shape == (25, 25) and np.diag(m).sum() == 0
            assert set(np.unique(m)) <= {0, 1}
            if name in counts:
                counts[name].append(m.sum())
        assert masks["maxent"].sum() == 600
    for values in counts.values():
        assert np.mean(values) == pytest.approx(120, abs=3)
    again = build_masks(assets, 0.2, 3, 8, 199)
    assert all((again[k] == masks[k]).all() for k in masks)


# On the chain, risk edges are C -> B -> A: B sits on the only two-step path.
def test_centrality_on_chain():
    t = centralities(chain(), n=3)
    assert t["out_degree"].tolist() == [0, 1, 1]
    assert t["out_strength"].tolist() == [0, 100, 100]
    assert t["betweenness"].tolist() == pytest.approx([0, 0.5, 0])
    # Reversed graph points A -> B -> C, so rank piles up at the original debtor C.
    assert t["pagerank_reversed"][C] > t["pagerank_reversed"][B] > t["pagerank_reversed"][A]
