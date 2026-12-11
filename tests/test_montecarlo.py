"""Checks for the experiment helpers, on inputs small enough to verify by hand."""
import numpy as np
import pytest

from contagion.config import load_config
from contagion.exposures import add_external_node, build_targets, fit_exposures, is_feasible
from contagion.montecarlo import TOPOLOGIES, make_mask, shock_all, spearman, top_k_overlap


# Chain C -> B -> A: shocking C fails all three, shocking B fails two, shocking A only itself.
def test_shock_all_on_chain():
    E = np.zeros((3, 3))
    E[1, 2] = E[0, 1] = 100
    res = shock_all(E, [50, 50, 50], [10, 20, 30], recovery_rate=0.4)
    assert res["n_distressed"].tolist() == [1, 2, 3]
    assert res["SI"].tolist() == pytest.approx([0, 10 / 40, 1])


# Tied banks share the remaining places: with all six scores equal each has weight 5/6.
def test_top_k_overlap_handles_ties():
    a = [6, 5, 4, 3, 2, 1]
    assert top_k_overlap(a, a) == 1.0
    assert top_k_overlap(a, [1] * 6) == pytest.approx(5 / 6)
    assert np.isnan(spearman(a, [1] * 6))


# No bank-to-bank links: the loan of 10 fits only once the external node reaches 10.
def test_feasibility_check():
    mask = add_external_node(np.zeros((2, 2)))
    rows, cols = build_targets([10, 0], [0, 10], theta=1.0, external_base=0.4)
    assert not is_feasible(mask, rows, cols)
    rows[-1] += 6
    cols[-1] += 6
    assert is_feasible(mask, rows, cols)


# A draw is reproducible, and different draws differ.
def test_make_mask_is_reproducible():
    cfg = load_config()
    assets = np.linspace(3000, 100, 25)
    for t in TOPOLOGIES[:3]:
        assert (make_mask(t, assets, cfg, 3) == make_mask(t, assets, cfg, 3)).all()
        assert (make_mask(t, assets, cfg, 3) != make_mask(t, assets, cfg, 4)).any()


# A fixed external size is used as given, and the bank totals are still met.
def test_fixed_growth():
    fit = fit_exposures(np.zeros((2, 2)), [10, 0], [0, 10], theta=1.0, external_base=0.4, fixed_growth=20)
    assert fit.growth == 20
    assert fit.row_targets[-1] == fit.col_targets[-1] == 24
    assert fit.E[0, 2] == pytest.approx(10) and fit.E[2, 1] == pytest.approx(10)


# The shocked bank is never listed among its own casualties.
def test_shock_all_records_failed_banks():
    E = np.zeros((3, 3))
    E[1, 2] = E[0, 1] = 100
    res = shock_all(E, [50, 50, 50], [10, 20, 30], recovery_rate=0.4, names=["A", "B", "C"])
    assert res["failed_banks"].tolist() == ["", "A", "A;B"]
