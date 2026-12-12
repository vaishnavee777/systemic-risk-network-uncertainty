// Flat view for no-WebGL and reduced-motion: banks on a circle, nothing moves by itself.
const NS = "http://www.w3.org/2000/svg";

function s(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.append(e);
  return e;
}

export function createGraph(el, banks, { labels = false, onClick } = {}) {
  const svg = s("svg", { class: "flat", viewBox: "-520 -440 1040 880", preserveAspectRatio: "xMidYMid meet" });
  el.append(svg);
  const edges = s("g", {}, svg), layer = s("g", {}, svg);
  const nodes = banks.map((b, i) => {
    const a = (2 * Math.PI * i) / banks.length - Math.PI / 2;
    const n = { x: 330 * Math.cos(a), y: 330 * Math.sin(a), r: 2.6 * Math.cbrt(b.total_assets_bn), a };
    n.g = s("g", { class: "node" }, layer);
    s("title", {}, n.g).textContent = `${b.short}: $${b.total_assets_bn.toFixed(0)} bn total assets`;
    s("circle", { cx: n.x, cy: n.y, r: n.r, class: "shell" }, n.g);
    const clip = s("clipPath", { id: `${el.id}-clip-${i}` }, n.g);
    n.level = s("rect", { x: n.x - n.r, y: n.y + n.r, width: 2 * n.r, height: 0 }, clip);
    s("circle", { cx: n.x, cy: n.y, r: n.r - 2, class: "fill", "clip-path": `url(#${el.id}-clip-${i})` }, n.g);
    if (labels) {
      const right = Math.cos(a) >= -0.01;
      s("text", { x: (355 + n.r / 2) * Math.cos(a), y: (365 + n.r / 2) * Math.sin(a) + 5,
        "text-anchor": Math.abs(Math.cos(a)) < 0.15 ? "middle" : right ? "start" : "end" }, n.g).textContent = b.short;
    }
    if (onClick) n.g.addEventListener("click", () => onClick(i));
    return n;
  });
  let links = [];

  return {
    setNetwork(E) {
      edges.replaceChildren();
      links = [];
      for (let i = 0; i < banks.length; i++)
        for (let j = 0; j < banks.length; j++)
          if (E[i][j] > 0)
            links.push({ from: j, line: s("line", { x1: nodes[j].x, y1: nodes[j].y, x2: nodes[i].x, y2: nodes[i].y,
              "stroke-width": 0.4 + 0.7 * Math.sqrt(E[i][j]) }, edges) });
    },
    setState(used, distressed) {
      nodes.forEach((n, i) => {
        const u = distressed[i] ? 1 : Math.min(1, used[i]);
        const h = u > 0.001 ? Math.max(u * 2 * n.r, 3) : 0;
        n.level.setAttribute("y", n.y + n.r - h);
        n.level.setAttribute("height", h);
        n.g.classList.toggle("failed", distressed[i]);
      });
      if (!distressed.some(Boolean)) links.forEach((l) => l.line.classList.remove("hot"));
    },
    emit(from) {
      links.forEach((l) => l.line.classList.toggle("hot", from.includes(l.from)));
    },
    resize() {}, pause() {}, resume() {},
  };
}
