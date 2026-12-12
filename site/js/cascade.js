// Port of src/contagion/cascade.py. tests/test_site_parity.py checks that the two agree.
// E[i][j] = amount bank i is owed by bank j. If j fails, i loses (1 - R) * E[i][j].

// Fail bank `shock`, then pass losses to creditors until a wave adds nobody.
// E may have extra nodes after the first buffers.length (the rest-of-system node); they never fail.
// history[k] = banks that failed in wave k (k = 0 is the shock) and every bank's loss once
// that wave's losses have been passed on.
export function cascade(E, buffers, shock, R) {
  const n = buffers.length;
  if (E.length < n || E.some((row) => row.length !== E.length)) throw new Error("E must be square and at least as large as buffers");
  if (!buffers.every((b) => b > 0)) throw new Error("all buffers must be positive");
  if (!Number.isInteger(shock) || shock < 0 || shock >= n) throw new Error("shock must be a bank index");

  const distressed = new Array(n).fill(false);
  distressed[shock] = true;
  const losses = new Array(n).fill(0);
  const history = [];
  let wave = [shock];
  while (wave.length) {
    // Only banks that failed in the last wave cause new losses, so none is counted twice.
    for (let i = 0; i < n; i++) {
      let owed = 0;
      for (const j of wave) owed += E[i][j];
      losses[i] += (1 - R) * owed;
    }
    history.push({ failed: wave, losses: losses.slice() });
    const next = [];
    // The tiny relative slack stops floating-point rounding from missing "loss == buffer".
    for (let i = 0; i < n; i++) {
      if (!distressed[i] && losses[i] >= buffers[i] * (1 - 1e-12)) next.push(i);
    }
    for (const i of next) distressed[i] = true;
    wave = next;
  }
  return { distressed, rounds: history.length - 1, losses, history };
}

// SI: share of the OTHER banks' total assets that end up distressed.
export function systemicImportance(distressed, assets, shock) {
  let hit = 0, all = 0;
  assets.forEach((a, i) => {
    if (i === shock) return;
    all += a;
    if (distressed[i]) hit += a;
  });
  return hit / all;
}

// DI: asset-weighted share of the other banks' buffers used up.
export function damageIndex(distressed, losses, assets, buffers, shock) {
  let used = 0, all = 0;
  assets.forEach((a, i) => {
    if (i === shock) return;
    all += a;
    used += a * (distressed[i] ? 1 : Math.min(1, losses[i] / buffers[i]));
  });
  return used / all;
}
