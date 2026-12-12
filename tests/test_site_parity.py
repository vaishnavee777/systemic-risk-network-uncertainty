"""The website's JavaScript cascade must agree with cascade.py on the matrices it ships.

Uses node if it is installed; otherwise a plain-Python mirror of cascade.js reads the same JSON.
"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from contagion.cascade import cascade, damage_index, systemic_importance

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "site" / "data"
NODE = shutil.which("node")

RUNNER = """
import { readFileSync } from "node:fs";
const { cascade, systemicImportance, damageIndex } = await import(process.argv[1]);
const { matrices, cases } = JSON.parse(readFileSync(0, "utf8"));
console.log(JSON.stringify(cases.map((c) => {
  const r = cascade(matrices[c.m], c.buffers, c.shock, c.R);
  return {
    failed: r.distressed.flatMap((d, i) => (d ? [i] : [])),
    rounds: r.rounds,
    SI: systemicImportance(r.distressed, c.assets, c.shock),
    DI: damageIndex(r.distressed, r.losses, c.assets, c.buffers, c.shock),
  };
})));
"""


# Mirror of site/js/cascade.js with plain lists, used only when node is not installed.
def mirror(E, buffers, assets, shock, R):
    n = len(buffers)
    failed, losses, wave, rounds = {shock}, [0.0] * n, [shock], -1
    while wave:
        losses = [losses[i] + (1 - R) * sum(E[i][j] for j in wave) for i in range(n)]
        wave = [i for i in range(n) if i not in failed and losses[i] >= buffers[i] * (1 - 1e-12)]
        failed.update(wave)
        rounds += 1
    others = [i for i in range(n) if i != shock]
    total = sum(assets[i] for i in others)
    return {"failed": sorted(failed), "rounds": rounds,
            "SI": sum(assets[i] for i in others if i in failed) / total,
            "DI": sum(assets[i] * (1 if i in failed else min(1, losses[i] / buffers[i])) for i in others) / total}


# Every shock on a spread of exported networks, over a spread of settings.
def build_cases():
    banks = json.loads((DATA / "banks.json").read_text(encoding="utf-8"))
    thetas = json.loads((DATA / "networks.json").read_text(encoding="utf-8"))["thetas"]
    assets = [b["total_assets_bn"] for b in banks]
    picks = [(t, d) for t in ("random", "hub", "community") for d in (0, 1, 7, 13, 16, 22, 29)] + [("maxent", 0)]
    matrices = [thetas[theta][t][d] for theta in thetas for t, d in picks]
    settings = [("buffer_tier1_excess_bn", 1.0, 0.4), ("buffer_tier1_excess_bn", 0.5, 0.4),
                ("buffer_tier1_excess_bn", 0.1, 0.0), ("buffer_tier1_excess_bn", 0.15, 0.8),
                ("buffer_equity_bn", 0.1, 0.0)]
    cases = [{"m": m, "buffers": [b[col] * scale for b in banks], "assets": assets, "shock": s, "R": R}
             for m in range(len(matrices)) for col, scale, R in settings for s in range(len(banks))]
    return matrices, cases


def test_javascript_matches_python():
    matrices, cases = build_cases()
    assert len(matrices) >= 20
    if NODE:
        run = subprocess.run(
            [NODE, "--input-type=module", "-e", RUNNER, (ROOT / "site" / "js" / "cascade.js").as_uri()],
            input=json.dumps({"matrices": matrices, "cases": cases}), capture_output=True, text=True)
        assert run.returncode == 0, run.stderr
        got = json.loads(run.stdout)
    else:
        got = [mirror(matrices[c["m"]], c["buffers"], c["assets"], c["shock"], c["R"]) for c in cases]

    assert len(got) == len(cases)
    most_rounds = 0
    for c, js in zip(cases, got):
        res = cascade(matrices[c["m"]], c["buffers"], c["shock"], c["R"])
        assert js["failed"] == np.flatnonzero(res.distressed).tolist()
        assert js["rounds"] == res.rounds
        assert js["SI"] == pytest.approx(systemic_importance(res, c["assets"], c["shock"]), abs=1e-12)
        assert js["DI"] == pytest.approx(damage_index(res, c["assets"], c["buffers"], c["shock"]), abs=1e-12)
        most_rounds = max(most_rounds, res.rounds)
    # The comparison means little unless it includes real multi-round cascades.
    assert most_rounds >= 3
