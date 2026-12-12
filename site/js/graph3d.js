// 3D view. All CDN modules below pin the same three.js build, which the bloom pass relies on.
import ForceGraph3D from "https://cdn.jsdelivr.net/npm/3d-force-graph@1.80.3/+esm";
import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.187.0/+esm";
import { UnrealBloomPass } from "https://cdn.jsdelivr.net/npm/three@0.187.0/examples/jsm/postprocessing/UnrealBloomPass.js/+esm";

const CYAN = new THREE.Color("#22d3ee");
const BAD = new THREE.Color("#ff3355");
const coarse = matchMedia("(pointer: coarse)").matches;

export function createGraph(el, banks, { labels = false, onClick } = {}) {
  const nodes = banks.map((b, id) => ({ id, bank: b, r: 1.15 * Math.cbrt(b.total_assets_bn) }));
  const graph = new ForceGraph3D(el, { controlType: "orbit", rendererConfig: { antialias: true } })
    .backgroundColor("#000000")   // pure black, screen-blended over the page in CSS (bloom lifts any other colour)
    .showNavInfo(false)
    .width(el.clientWidth).height(el.clientHeight)
    .enableNodeDrag(false)
    .nodeLabel((n) => `<b>${n.bank.short}</b><br>$${n.bank.total_assets_bn.toFixed(0)} bn total assets`)
    .linkColor(() => "#3fb6ff")
    .linkOpacity(0.28)
    .linkWidth((l) => 0.25 + 0.55 * Math.sqrt(l.value))
    .linkDirectionalParticleWidth(4.5)
    .linkDirectionalParticleSpeed(0.016)
    .linkDirectionalParticleColor(() => "#ff3ec8")
    .warmupTicks(220)
    .cooldownTicks(0)
    .nodeThreeObject(makeNode);
  // Spread the banks out, and pull weakly linked ones back so they do not shrink the whole view.
  graph.d3Force("charge").strength(-420);
  graph.d3Force("link").distance(70).strength((l) => 0.6 / Math.max(4, Math.min(l.source.degree, l.target.degree)));
  let pulled = [];
  const gravity = (alpha) => pulled.forEach((n) => { for (const k of ["x", "y", "z"]) n["v" + k] -= n[k] * 0.09 * alpha; });
  gravity.initialize = (ns) => (pulled = ns);
  graph.d3Force("gravity", gravity);
  if (onClick) graph.onNodeClick((n) => onClick(n.id));

  // Assets span a factor of about 20, so radius follows the cube root (volume ∝ assets).
  function makeNode(n) {
    const group = new THREE.Group();
    const shell = new THREE.Mesh(
      new THREE.SphereGeometry(n.r, 24, 18),
      new THREE.MeshBasicMaterial({ color: CYAN.clone(), transparent: true, opacity: 0.22, depthWrite: false }));
    // The fill is a sphere cut by a horizontal plane that rises as the buffer is used.
    const plane = new THREE.Plane(new THREE.Vector3(0, -1, 0), -1e9);
    const fill = new THREE.Mesh(
      new THREE.SphereGeometry(n.r * 0.86, 24, 18),
      new THREE.MeshBasicMaterial({ color: "#ff3ec8", side: THREE.DoubleSide, clippingPlanes: [plane] }));
    fill.visible = false;
    const core = new THREE.Mesh(new THREE.SphereGeometry(n.r * 0.22, 12, 10),
      new THREE.MeshBasicMaterial({ color: "#5fdcee" }));
    group.add(shell, fill, core);
    if (labels) group.add(label(n));
    n.parts = { group, shell, fill, core, plane };
    return group;
  }

  function label(n) {
    const c = document.createElement("canvas"), g = c.getContext("2d"), font = "500 44px sans-serif";
    g.font = font;
    c.width = g.measureText(n.bank.short).width + 16; c.height = 60;
    g.font = font; g.fillStyle = "#c9d3f2"; g.textBaseline = "middle"; g.fillText(n.bank.short, 8, 30);
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false }));
    const k = el.clientWidth < 500 ? 1.5 : 1;
    sprite.scale.set((k * c.width) / 6, k * 10, 1);
    sprite.position.y = -n.r - 6;
    return sprite;
  }

  graph.renderer().localClippingEnabled = true;
  graph.renderer().setPixelRatio(Math.min(devicePixelRatio, 2));
  const bloom = new UnrealBloomPass(new THREE.Vector2(el.clientWidth, el.clientHeight), 0.55, 0.35, 0.2);
  graph.postProcessingComposer().addPass(bloom);

  const stars = new Float32Array(2400);
  for (let i = 0; i < stars.length; i++) stars[i] = (Math.random() - 0.5) * 3000;
  const sg = new THREE.BufferGeometry();
  sg.setAttribute("position", new THREE.BufferAttribute(stars, 3));
  graph.scene().add(new THREE.Points(sg, new THREE.PointsMaterial({ color: "#7f9cff", size: 1.6, transparent: true, opacity: 0.55 })));

  const controls = graph.controls();
  controls.autoRotate = true;
  controls.autoRotateSpeed = 0.5;
  controls.enableZoom = false;          // the wheel scrolls the page
  controls.enablePan = false;
  if (coarse) {                         // one-finger drags scroll the page too
    controls.enableRotate = false;
    graph.renderer().domElement.style.touchAction = "pan-y";
  }

  let links = [], laidOut = false, failed = new Set(), frame = 0;

  // Camera distance that fits the whole cloud, whatever the aspect ratio.
  function fit() {
    const radius = Math.max(...nodes.map((n) => Math.hypot(n.x || 0, n.y || 0, n.z || 0) + n.r));
    const half = (graph.camera().fov * Math.PI) / 360;
    const aspect = el.clientWidth / el.clientHeight;
    const dist = (radius / Math.sin(Math.min(half, Math.atan(Math.tan(half) * aspect)))) * 0.92;
    graph.cameraPosition({ x: 0, y: 0, z: dist }, { x: 0, y: 0, z: 0 });
  }

  function pulse(t) {
    for (const id of failed) {
      const p = nodes[id].parts;
      if (p) p.group.scale.setScalar(1 + 0.13 * Math.sin(t / 170));
    }
    frame = requestAnimationFrame(pulse);
  }
  frame = requestAnimationFrame(pulse);

  return {
    // links run debtor -> creditor, the direction losses travel
    setNetwork(E) {
      links = [];
      for (let i = 0; i < banks.length; i++)
        for (let j = 0; j < banks.length; j++)
          if (E[i][j] > 0) links.push({ source: j, target: i, value: E[i][j] });
      nodes.forEach((n) => (n.degree = links.filter((l) => l.source === n.id || l.target === n.id).length));
      graph.graphData({ nodes, links });
      if (!laidOut) {
        // Keep banks where the first layout put them, so a new network only changes the links.
        setTimeout(() => {
          const c = [0, 1, 2].map((k) => nodes.reduce((s, n) => s + [n.x, n.y, n.z][k], 0) / nodes.length);
          nodes.forEach((n) => { n.fx = n.x - c[0]; n.fy = n.y - c[1]; n.fz = n.z - c[2]; n.x = n.fx; n.y = n.fy; n.z = n.fz; });
          graph.graphData({ nodes, links });
          fit();
          laidOut = true;
        }, 60);
      }
    },
    setState(used, distressed) {
      failed = new Set(distressed.flatMap((d, i) => (d ? [i] : [])));
      nodes.forEach((n, i) => {
        const p = n.parts;
        if (!p) return;
        const bad = distressed[i], u = bad ? 1 : Math.min(1, used[i]);
        p.shell.material.color.copy(bad ? BAD : CYAN);
        p.shell.material.opacity = bad ? 0.65 : 0.22;
        p.fill.material.color.set(bad ? BAD : "#ff3ec8");
        p.core.material.color.set(bad ? "#ffd0d8" : "#5fdcee");
        p.fill.visible = u > 0.001;
        // keep a sliver visible for tiny losses
        p.plane.constant = (n.fy ?? n.y ?? 0) + n.r * 0.86 * (2 * Math.max(u, u > 0.001 ? 0.07 : 0) - 1);
        if (!bad) p.group.scale.setScalar(1);
      });
    },
    emit(from) {
      const set = new Set(from);
      for (const l of links) if (set.has(l.source.id ?? l.source)) graph.emitParticle(l);
    },
    resize() {
      graph.width(el.clientWidth).height(el.clientHeight);
      bloom.setSize(el.clientWidth, el.clientHeight);
      if (laidOut) fit();
    },
    pause() { graph.pauseAnimation(); cancelAnimationFrame(frame); frame = 0; },
    resume() { graph.resumeAnimation(); if (!frame) frame = requestAnimationFrame(pulse); },
  };
}
