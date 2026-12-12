import { cascade, systemicImportance, damageIndex } from "./cascade.js";

const $ = (id) => document.getElementById(id);
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

// Build DOM nodes with text content only.
function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...children.filter((c) => c !== null && c !== undefined));
  return e;
}

// **bold**, *italic* and `code`, the only inline markup the README text uses.
function inline(text) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/).filter(Boolean).map((part) =>
    part.startsWith("**") ? h("strong", {}, part.slice(2, -2))
      : part.startsWith("`") ? h("code", {}, part.slice(1, -1))
      : part.startsWith("*") ? h("em", {}, part.slice(1, -1))
      : part);
}

function block(b) {
  if (b.type === "p") return h("p", {}, ...inline(b.text));
  if (b.type === "list") return h("ul", {}, ...b.items.map((t) => h("li", {}, ...inline(t))));
  if (b.type === "img") return h("figure", {}, h("img", { src: b.src, alt: b.alt, loading: "lazy" }));
  const row = (cells, tag) => h("tr", {}, ...cells.map((c) => h(tag, {}, ...inline(c))));
  return h("div", { class: "scroll" }, h("table", {}, h("thead", {}, row(b.head, "th")),
    h("tbody", {}, ...b.rows.map((r) => row(r, "td")))));
}

function hasWebGL() {
  try { return !!document.createElement("canvas").getContext("webgl2"); } catch { return false; }
}

async function pickView() {
  const flat = reduced || !hasWebGL() || new URLSearchParams(location.search).has("2d");
  if (!flat) {
    try { return { make: (await import("./graph3d.js")).createGraph, flat }; } catch (err) { console.warn("3D view unavailable", err); }
  }
  return { make: (await import("./graph2d.js")).createGraph, flat: true };
}

function countUp(stats) {
  const start = performance.now();
  const items = [...document.querySelectorAll("[data-stat]")];
  const draw = (t) => items.forEach((e) => {
    const { stat, decimals, prefix = "", suffix = "" } = e.dataset;
    e.textContent = prefix + (stats[stat] * t).toFixed(+decimals) + suffix;
  });
  if (reduced) return draw(1);
  const step = (now) => {
    const t = Math.min(1, (now - start) / 1600);
    draw(1 - (1 - t) ** 3);
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function renderText(findings) {
  $("findings-intro").append(...findings.intro.map(block));
  findings.findings.forEach((f, i) => $("finding-cards").append(
    h("article", { class: "panel" }, h("h3", {}, h("b", {}, String(i + 1)), f.title), ...f.blocks.map(block))));
  $("hypotheses").append(block(findings.hypotheses));
  $("method-body").append(...findings.method.map(block));
  $("labels").append(...findings.data_labels.map(block));
  $("limitations").append(...findings.limitations.map(block));
}

async function main() {
  const load = (name) => fetch(`data/${name}.json`).then((r) => {
    if (!r.ok) throw new Error(`${name}.json: ${r.status}`);
    return r.json();
  });
  const [banks, networks, findings] = await Promise.all(["banks", "networks", "findings"].map(load));
  renderText(findings);
  countUp(findings.stats);

  const assets = banks.map((b) => b.total_assets_bn);
  const state = { shock: 0, topology: "random", draw: 0, scale: 1, R: 0.4, buffer: "buffer_tier1_excess_bn", theta: "0.5" };
  const matrix = () => networks.thetas[state.theta][state.topology][state.draw];
  const buffers = () => banks.map((b) => b[state.buffer] * state.scale);

  const view = await pickView();
  const hero = view.make($("hero-graph"), banks, { onClick: (i) => explore(i) });
  const sim = view.make($("sim-graph"), banks, { labels: true, onClick: (i) => { select(i); explore(i); } });
  if (view.flat) $("view-note").textContent = "Flat view (no automatic motion). Click a node for its figures";
  hero.setNetwork(networks.thetas["0.5"].hub[0]);

  // Only draw what is on screen.
  const watch = new IntersectionObserver((entries) => entries.forEach((e) =>
    (e.target.id === "hero-graph" ? hero : sim)[e.isIntersecting ? "resume" : "pause"]()));
  watch.observe($("hero-graph"));
  watch.observe($("sim-graph"));
  let width = innerWidth;
  addEventListener("resize", () => {
    if (innerWidth === width && matchMedia("(pointer: coarse)").matches) return;  // phone address bar
    width = innerWidth;
    hero.resize(); sim.resize();
  });

  // ---- simulator ----
  let timers = [];
  const pct = (v) => (100 * v).toFixed(1) + "%";

  function stop() {
    timers.forEach(clearTimeout);
    timers = [];
  }

  function clear() {
    stop();
    sim.setState(banks.map(() => 0), banks.map(() => false));
    sim.emit([]);
    for (const id of ["r-rounds", "r-count", "r-si", "r-di"]) $(id).textContent = "–";
    $("failed").replaceChildren();
    $("status").textContent = `Ready. Press Shock to fail ${banks[state.shock].short}.`;
  }

  // Redraw the controls from the state; any change resets the cascade.
  function sync() {
    $("bank").value = state.shock;
    document.querySelectorAll("fieldset[data-name] button").forEach((b) => {
      const key = b.closest("fieldset").dataset.name;
      b.setAttribute("aria-pressed", String(b.dataset.value === String(state[key]) || (key === "R" && +b.dataset.value === state.R)));
    });
    const count = networks.thetas[state.theta][state.topology].length;
    $("draw-label").textContent = count === 1 ? "1 / 1 (fixed)" : `${state.draw + 1} / ${count}`;
    $("shuffle").disabled = count === 1;
    $("scale").value = Math.round(state.scale * 100);
    $("scale-label").textContent = Math.round(state.scale * 100) + "%";
    sim.setNetwork(matrix());
    clear();
  }

  function select(i) { state.shock = i; clear(); $("bank").value = i; }

  // Show the state after each wave: first the failed bank, then the losses reaching creditors.
  function run() {
    clear();
    const stage = $("sim-graph").getBoundingClientRect();
    const fits = stage.height <= innerHeight - 110;   // leave room for the nav and the disclaimer
    const top = scrollY + stage.top - (fits ? (innerHeight - stage.height) / 2 : 56);
    scrollTo({ top: Math.max(0, top), behavior: reduced ? "auto" : "smooth" });
    const E = matrix(), buf = buffers(), shock = state.shock;
    const result = cascade(E, buf, shock, state.R);
    const wait = view.flat ? 900 : 1500;
    const distressed = banks.map(() => false);
    let losses = banks.map(() => 0);
    const used = () => losses.map((l, i) => l / buf[i]);

    function show(round) {
      const others = distressed.map((d, i) => d && i !== shock);
      $("r-rounds").textContent = round;
      $("r-count").textContent = others.filter(Boolean).length;   // the shocked bank is not counted
      $("r-si").textContent = pct(systemicImportance(others, assets, shock));
      $("r-di").textContent = pct(damageIndex(others, losses, assets, buf, shock));
    }

    result.history.forEach((wave, k) => {
      timers.push(setTimeout(() => {
        wave.failed.forEach((i) => {
          distressed[i] = true;
          $("failed").append(h("li", {}, banks[i].short + " ", h("span", {}, k ? `round ${k}` : "shocked")));
        });
        sim.setState(used(), distressed);
        sim.emit(wave.failed);
        $("status").textContent = k
          ? `Round ${k}: ${wave.failed.map((i) => banks[i].short).join(", ")} distressed; losses pass to creditors.`
          : `${banks[shock].short} fails. Losses travel to its creditors.`;
        show(k);
      }, k * wait));
      timers.push(setTimeout(() => {
        losses = wave.losses;
        sim.setState(used(), distressed);
        show(k);
        if (k === result.history.length - 1) {
          const n = result.distressed.filter(Boolean).length - 1;
          $("status").textContent = n
            ? `Done: ${n} other bank${n > 1 ? "s" : ""} distressed in ${result.rounds} round${result.rounds > 1 ? "s" : ""}.`
            : `Done: no other bank fails. DI shows how much of the others' buffers was used.`;
        }
      }, k * wait + wait * 0.7));
    });
  }

  banks.forEach((b, i) => $("bank").append(h("option", { value: i }, b.short)));
  $("bank").addEventListener("change", (e) => select(+e.target.value));
  document.querySelectorAll("fieldset[data-name] button").forEach((b) => b.addEventListener("click", () => {
    const key = b.closest("fieldset").dataset.name;
    state[key] = key === "R" ? +b.dataset.value : b.dataset.value;
    if (state.topology === "maxent") state.draw = 0;
    sync();
  }));
  $("shuffle").addEventListener("click", () => {
    const count = networks.thetas[state.theta][state.topology].length;
    state.draw = (state.draw + 1 + Math.floor(Math.random() * (count - 1))) % count;
    sync();
  });
  $("scale").addEventListener("input", (e) => {
    state.scale = e.target.value / 100;
    $("scale-label").textContent = e.target.value + "%";
    clear();
  });
  $("shock").addEventListener("click", () => {
    run();
  });
  $("reset").addEventListener("click", clear);
  findings.examples.forEach((x) => {
    const button = h("button", { type: "button" }, x.label);
    button.addEventListener("click", () => {
      Object.assign(state, { topology: x.topology, draw: x.draw, scale: x.scale, shock: x.shock, R: 0.4, theta: "0.5", buffer: "buffer_tier1_excess_bn" });
      sync();
      run();
    });
    $("examples").append(button);
  });
  sync();

  // ---- bank explorer ----
  function explore(i) {
    const b = banks[i];
    const money = (v) => `$${v.toLocaleString("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 })} bn`;
    const fact = (k, v) => h("div", {}, h("dt", {}, k), h("dd", {}, v));
    const ranks = Object.entries(b.impact_rank).map(([topology, [lo, mid, hi]]) => {
      const at = (r) => ((r - 1) / (banks.length - 1)) * 100;
      const f = (r) => String(Math.round(r * 10) / 10);
      return h("div", { class: "rank", title: `${topology}: median ${f(mid)}, 5th to 95th percentile ${f(lo)} to ${f(hi)}` },
        h("span", {}, topology),
        h("span", { class: "track" }, h("i", { style: `left:${at(lo)}%;width:${at(hi) - at(lo)}%` }), h("b", { style: `left:${at(mid)}%` })),
        h("span", { class: "num" }, topology === "maxent" ? f(mid) : `${f(lo)}–${f(hi)}`));
    });
    const shockIt = h("button", { type: "button", class: "primary" }, "Shock this bank");
    shockIt.addEventListener("click", () => {
      $("explorer").hidden = true;
      select(i);
      run();
    });
    $("explorer-body").replaceChildren(
      h("h3", {}, b.short),
      h("p", { class: "small" }, "Observed: FDIC call report, 31 December 2025 (bank charter level)."),
      h("dl", {},
        fact("Total assets", money(b.total_assets_bn)),
        fact("Buffer: Tier 1 above 4% leverage", money(b.buffer_tier1_excess_bn)),
        fact("Buffer: total equity", money(b.buffer_equity_bn)),
        fact("Lending: fed funds + repo sold", money(b.ff_repo_sold_bn)),
        fact("Borrowing: fed funds + repo purchased", money(b.ff_repo_purchased_bn))),
      h("p", { class: "small" }, "Lending and borrowing include repo with non-banks; theta scales them to interbank."),
      h("h4", {}, "Simulated impact rank (1 = most damaging of 25)"),
      ...ranks,
      h("p", { class: "small" }, "5th to 95th percentile and median across 300 synthetic networks (maxent is a single network). Controlled run: theta 0.5, R 0.4, full buffers."),
      shockIt);
    $("explorer").hidden = false;
  }
  $("close").addEventListener("click", () => ($("explorer").hidden = true));
  addEventListener("keydown", (e) => { if (e.key === "Escape") $("explorer").hidden = true; });
}

main().catch((err) => {
  console.error(err);
  $("status").textContent = "Could not load the data. Serve this folder over http (see the README), not as a file.";
});
