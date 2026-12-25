import * as T from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { assemble, data } from "./model.js";
const $ = (id) => document.getElementById(id);
const wrapper = $("model"),
  stage = $("stage"),
  readout = $("readout"),
  ring = $("selectRing");
function fallback() {
  document.body.classList.remove("expanded");
  wrapper.classList.remove("wide");
  wrapper.innerHTML =
    '<div id="fail">3D needs WebGL 2. Try opening this page in Safari or Chrome. Use the review files below.</div>';
}
function start() {
  const [width, height, thickness] = data.size,
    [ox, oy, bottom] = data.offset || [0, 0, 0];
  const span = Math.max(width, height),
    roles = new Set(data.parts.map((p) => p.role));
  const hasCase = data.parts.some((p) => p.role !== "pcb"),
    travel = data.travel || [0.9 * span, 0.55 * span, 0.27 * span, 0.19 * span];
  const distance = Math.max(span * 5, 470);
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, distance * 3);
  camera.up.set(0, 0, 1);
  camera.position.set(200, -350, 180);
  const renderer = new T.WebGLRenderer({
    antialias: true,
    alpha: true,
    powerPreference: "low-power",
  });
  const canvas = renderer.domElement;
  canvas.setAttribute(
    "aria-label",
    "PCB assembly. Drag to rotate and pinch to zoom.",
  );
  canvas.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    fallback();
  });
  stage.prepend(canvas);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  renderer.shadowMap.autoUpdate = false;
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = false;
  controls.zoomSpeed = 1.2;
  controls.rotateSpeed = 0.75;
  controls.minZoom = 0.42;
  controls.maxZoom = 16;
  controls.zoomToCursor = true;
  const sky = new T.HemisphereLight(0xfffaff, 0xb6d2e6, 1.8);
  sky.position.set(0, -0.2, 1);
  scene.add(sky);
  const key = new T.DirectionalLight(0xfff5e4, 2.1);

  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);

  key.shadow.normalBias = 0.14;
  key.shadow.bias = -0.00015;
  key.shadow.camera.updateProjectionMatrix();
  scene.add(key, key.target);
  const rim = new T.DirectionalLight(0xc9deff, 1.5);
  rim.position.set(2, 2, 1.4);
  scene.add(rim);
  const head = new T.DirectionalLight(0xffffff, 1);
  scene.add(head, head.target);
  let requested = false,
    anim = null,
    mode = "case",
    back = false,
    highlight = false,
    flipped = false,
    sel = null;
  let W = 1,
    H = 1;
  const V = (...a) => new T.Vector3(...a);
  function draw() {
    if (requested) return;
    requested = true;
    requestAnimationFrame((now) => {
      requested = false;
      if (anim) animate(now);
      head.position.copy(camera.position);
      head.target.position.copy(controls.target);
      renderer.render(scene, camera);
      if (sel) {
        const p = sel.clone().add(g.pcb.position).project(camera);
        ring.style.left = ((p.x + 1) * W) / 2 + "px";
        ring.style.top = ((1 - p.y) * H) / 2 + "px";
        ring.hidden = Math.abs(p.x) > 1 || Math.abs(p.y) > 1;
      }
    });
  }
  const { groups: g, probes, screws } = assemble(scene, draw);
  const center = V(ox + width / 2, oy + height / 2, bottom + thickness / 2);
  key.target.position.copy(center);
  key.position.copy(center).add(V(-1.5, -1.95, 2.6).multiplyScalar(span));
  Object.assign(key.shadow.camera, {
    left: -span * 1.6,
    right: span * 1.6,
    top: span * 1.6,
    bottom: -span * 1.6,
    near: 1,
    far: span * 7,
  });
  key.shadow.camera.updateProjectionMatrix();
  let fasteners = true;
  const fast = $("fasteners");
  fast.hidden = !screws.length;
  function showHardware() {
    for (const mesh of screws) mesh.visible = fasteners && mode !== "board";
    fast.setAttribute("aria-pressed", String(fasteners));
    renderer.shadowMap.needsUpdate = true;
    draw();
  }
  fast.onclick = () => {
    fasteners = !fasteners;
    showHardware();
    hint();
  };
  wrapper.querySelector(".tabs").hidden = !hasCase;
  const faces = new Set(probes.map((p) => p.front));
  $("pads").hidden = !probes.length;
  $("pads").textContent =
    probes.length + " probe" + (probes.length === 1 ? "" : "s");
  const halos = new T.Group();
  g.pcb.add(halos);
  const halo = new T.RingGeometry(0.65, 1.04, 32);
  for (const p of probes) {
    const color = /GND/.test(p.value)
      ? 0xfafafa
      : /SWD|SWCLK|NRST|RESET/.test(p.value)
        ? 0xd0afff
        : /^[+-]/.test(p.value)
          ? 0xffc143
          : 0x63ffe4;
    const circle = new T.Mesh(
      halo,
      new T.MeshBasicMaterial({ color, side: T.DoubleSide }),
    );
    circle.position.set(
      ox + p.x,
      oy + p.y,
      bottom + (p.front ? thickness + 0.069 : -0.069),
    );
    circle.userData.target = p;
    halos.add(circle);
  }
  const layers = [...document.querySelectorAll("[data-part]")];
  const buttons = [...document.querySelectorAll("[data-mode]")];
  for (const el of layers) el.hidden = !roles.has(el.dataset.part);
  const set = (el, state) => el.setAttribute("aria-pressed", String(state));
  function sync() {
    const board = mode === "board";
    showHardware();
    $("stamp").hidden = highlight;
    $("locator").hidden = !highlight;
    $("spread").hidden = mode !== "explode";
    $("layers").hidden = board || mode === "explode";
    $("boardTools").hidden = !board;
    set($("topSide"), !back);
    set($("backSide"), back);
    set($("pads"), highlight);
    const active = mode;
    buttons.forEach((el) => set(el, el.dataset.mode === active));
    layers.forEach((el) => set(el, g[el.dataset.part].visible));
    $("stamp").textContent =
      "3D   /   " +
      (board
        ? back
          ? "PCB · B.Cu"
          : "PCB · F.Cu"
        : mode === "explode"
          ? "Exploded"
          : !g.cover.visible
            ? "Interior"
            : flipped
              ? "Rear view"
              : "Assembly");
  }
  function hint() {
    sel = null;
    ring.hidden = true;
    $("finder").value = "";
    readout.textContent = highlight
      ? "Tap a highlighted pad for its net and coordinates. Pinch to zoom in."
      : mode === "board"
        ? "Tap a part to identify it. Use two fingers to zoom or pan."
        : mode === "explode"
          ? "Move the slider to separate the panel, lid, PCB and base. Drag to rotate."
          : !g.cover.visible
            ? "Tap a component to identify it. Select PCB to inspect both sides."
            : "Drag to rotate. Pinch to zoom." +
              (screws.length
                ? " Tap a screw for its size."
                : " Use two fingers to pan.");
  }
  function spread(n) {
    g.cover.position.z = travel[0] * n;
    g.panel.position.y = -travel[1] * n;
    g.pcb.position.z = g.hardware.position.z = travel[2] * n;
    g.lights.visible = g.panel.visible && n < 0.04;
    g.saddle.position.y = travel[3] * n;
    for (const mesh of screws) {
      const offset = mesh.userData.part.explode || [0, 0, 0];
      mesh.position.fromArray(offset).multiplyScalar(n);
    }
    renderer.shadowMap.needsUpdate = true;
  }
  function layersChanged() {
    g.saddle.visible = g.base.visible;
    g.hardware.visible = g.base.visible;
    halos.visible = highlight;
    g.lights.visible = g.panel.visible;
    renderer.shadowMap.needsUpdate = true;
    hint();
    sync();
  }
  function fit() {
    // Fit the projected assembly outline. Keep the viewport scale stable on drag.
    const ratio = W / H,
      board = mode === "board",
      extents = new T.Box3();
    extents.expandByPoint(V(ox, oy, bottom));
    extents.expandByPoint(V(ox + width, oy + height, bottom + thickness));
    for (const part of data.parts) {
      if (!board && g[part.role].visible && !part.fastener)
        for (const xyz of part.bounds) extents.expandByPoint(V(...xyz));
    }
    const size3 = extents.getSize(V()),
      u = size3.x,
      v = size3.y,
      z = size3.z;
    let size = Math.max(
      ((u + 0.52 * v) * 1.02) / ratio,
      (v * 0.63 + z + u * 0.16) * 1.14,
    );
    if (mode === "explode")
      size = Math.max(
        (u + 0.52 * (v + travel[1])) / ratio,
        (v * 0.55 + z + travel[0] + span * 0.52) * 1.06,
      );
    else if (board) size = Math.max((width * 1.21) / ratio, height * 1.5);
    else if (!g.cover.visible)
      size = Math.max((u + v * 0.32) / ratio, v + z + 0.25 * u);
    camera.top = size * 0.5;
    camera.bottom = -size * 0.5;
    camera.left = -size * ratio * 0.5;
    camera.right = size * ratio * 0.5;
    camera.updateProjectionMatrix();
    draw();
  }
  function resize() {
    W = Math.max(1, stage.clientWidth);
    H = Math.max(1, stage.clientHeight);
    renderer.setSize(W, H, false);
    fit();
  }
  new ResizeObserver(resize).observe(stage);
  function animate(time) {
    const { at, from, to, start, end, zoom, a, b } = anim;
    const f = Math.min(1, Math.max(0, (time - at) / 360)),
      k = f * f * (3 - 2 * f);
    const sph = new T.Spherical(
      distance,
      from.phi + (to.phi - from.phi) * k,
      from.theta + (to.theta - from.theta) * k,
    );
    const delta = V().setFromSpherical(sph).applyQuaternion(toWorld);
    controls.target.copy(start).lerp(end, k);
    camera.position.copy(controls.target).add(delta);
    camera.zoom = zoom + (1 - zoom) * k;
    camera.updateProjectionMatrix();
    controls.update();
    if (a !== b) spread(a + (b - a) * k);
    if (f < 1) draw();
    else {
      anim = null;
      spread(b);
    }
  }
  const toY = new T.Quaternion().setFromUnitVectors(camera.up, V(0, 1, 0)),
    toWorld = toY.clone().invert();
  function view(immediate = false) {
    const board = mode === "board",
      exploded = mode === "explode",
      inside = !g.cover.visible;
    let dir = board
      ? back
        ? V(0, 0.0001, -1)
        : V(0, -0.0001, 1)
      : exploded
        ? V(0.59, -1, 0.57)
        : flipped
          ? V(0.63, 1, 0.48)
          : inside
            ? V(0.27, -1, 1.42)
            : V(0.53, -1, 0.49);
    const bb = new T.Box3();
    for (const p of data.parts)
      if (g[p.role].visible && !p.fastener)
        for (const v of p.bounds) bb.expandByPoint(V(...v));
    const end = board || bb.isEmpty() ? center.clone() : bb.getCenter(V());
    if (exploded) end.add(V(0, -travel[1] * 0.32, travel[0] * 0.45));
    const from = new T.Spherical().setFromVector3(
      camera.position.clone().sub(controls.target).applyQuaternion(toY),
    );
    const to = new T.Spherical().setFromVector3(dir.applyQuaternion(toY));
    while (to.theta - from.theta > Math.PI) to.theta -= Math.PI * 2;
    while (from.theta - to.theta > Math.PI) to.theta += Math.PI * 2;
    const b = exploded ? Number($("separate").value) / 100 : 0;
    anim = {
      at: performance.now(),
      from,
      to,
      start: controls.target.clone(),
      end,
      zoom: camera.zoom,
      a: g.cover.position.z / travel[0],
      b,
    };
    if (immediate || matchMedia("(prefers-reduced-motion: reduce)").matches)
      anim.at -= 500;
    hint();
    sync();
    fit();
  }
  function finishAnimation() {
    if (anim) animate(anim.at + 500);
  }
  function choose(m, immediate = false) {
    finishAnimation();
    mode = m;
    back = false;
    highlight = false;
    flipped = false;
    g.cover.visible = roles.has("cover") && (m === "case" || m === "explode");
    g.panel.visible = roles.has("panel") && (m === "case" || m === "explode");
    g.base.visible = m !== "board";
    g.rail.visible = false;
    if (m === "explode") $("separate").value = 82;
    layersChanged();
    view(immediate);
  }
  buttons.forEach((el) => (el.onclick = () => choose(el.dataset.mode)));
  layers.forEach(
    (el) =>
      (el.onclick = () => {
        finishAnimation();
        const part = el.dataset.part;
        g[part].visible = !g[part].visible;
        if (part === "base" && !g.base.visible) g.rail.visible = false;
        if (part === "rail" && g.rail.visible) g.base.visible = true;
        if (part === "rail") flipped = g.rail.visible;
        if (part === "cover") flipped = false;
        mode = !g.cover.visible && !g.panel.visible ? "open" : "case";
        layersChanged();
        if (part === "rail" || part === "cover") view();
        else {
          fit();
          draw();
        }
      }),
  );
  $("separate").oninput = (e) => {
    finishAnimation();
    spread(+e.target.value / 100);
    draw();
  };
  function face(isBack, pins = false) {
    finishAnimation();
    back = isBack;
    highlight = pins;
    halos.visible = highlight;
    view();
  }
  $("topSide").onclick = () => face(false);
  $("backSide").onclick = () => face(true);
  $("pads").onclick = () =>
    face(!faces.has(true) || (faces.size > 1 && back), !highlight);
  $("turn").onclick = () => {
    if (mode === "board") {
      face(!back);
      return;
    }
    finishAnimation();
    flipped = !flipped;
    if (mode === "explode") {
      const d = camera.position.clone().sub(controls.target);
      d.x *= -1;
      d.y *= -1;
      camera.position.copy(controls.target).add(d);
      controls.update();
      hint();
      draw();
      return;
    }
    view();
  };
  $("reset").onclick = () => {
    finishAnimation();
    flipped = false;
    view();
  };
  for (const [id, factor] of [
    ["plus", 1.33],
    ["minus", 1 / 1.33],
  ]) {
    $(id).onclick = () => {
      finishAnimation();
      camera.zoom = T.MathUtils.clamp(
        camera.zoom * factor,
        controls.minZoom,
        controls.maxZoom,
      );
      camera.updateProjectionMatrix();
      draw();
    };
  }
  function expand() {
    const full = wrapper.classList.toggle("wide");
    document.body.classList.toggle("expanded", full);
    $("expand").setAttribute(
      "aria-label",
      full ? "Exit expanded viewer" : "Expand viewer",
    );
    $("expand").title = $("expand").getAttribute("aria-label");
    $("expand")
      .querySelector("path")
      .setAttribute(
        "d",
        full
          ? "M10 4v6H4m10-6v6h6m-6 10v-6h6m-10 6v-6H4"
          : "M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6",
      );
    resize();
  }
  $("expand").onclick = expand;
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && wrapper.classList.contains("wide")) expand();
  });
  controls.addEventListener("change", draw);
  controls.addEventListener("start", () => {
    finishAnimation();
    if (sel) hint();
  });
  const ray = new T.Raycaster();
  let touch = null;
  canvas.addEventListener("pointerdown", (e) => {
    touch = e.isPrimary ? [e.clientX, e.clientY] : null;
  });
  canvas.addEventListener("pointercancel", () => (touch = null));
  canvas.addEventListener("pointerup", (e) => {
    if (!touch || Math.hypot(e.clientX - touch[0], e.clientY - touch[1]) > 5)
      return;
    const rect = canvas.getBoundingClientRect(),
      x = e.clientX - rect.left,
      y = e.clientY - rect.top;
    touch = null;
    ray.setFromCamera(new T.Vector2((2 * x) / W - 1, 1 - (2 * y) / H), camera);
    const targets = Object.values(g).filter((gr) => gr.visible);
    let obj, point;
    if (highlight) {
      let min = 19;
      for (const p of probes) {
        if (p.front !== camera.position.z > controls.target.z) continue;
        const hit = V(
          ox + p.x,
          oy + p.y,
          bottom + (p.front ? thickness + 0.05 : -0.05),
        ).project(camera);
        const d = Math.hypot(
          ((hit.x + 1) * W) / 2 - x,
          ((1 - hit.y) * H) / 2 - y,
        );
        if (d < min) {
          obj = p;
          min = d;
          point = V(
            ox + p.x,
            oy + p.y,
            bottom + (p.front ? thickness + 0.05 : -0.05),
          );
        }
      }
    }
    if (!obj) {
      const hit = ray
        .intersectObjects(targets, true)
        .find(
          (h) =>
            h.object.visible &&
            !h.object.userData.decal &&
            (h.object.parent !== halos || halos.visible),
        );
      if (hit) {
        if (hit.object.userData.part) {
          hint();
          readout.textContent = hit.object.userData.part.name;
          return;
        }
        obj =
          hit.object.userData.targets?.[hit.instanceId] ||
          hit.object.userData.target;
        point = hit.point.clone().sub(g.pcb.position);
      }
    }
    if (!obj) {
      hint();
      draw();
      return;
    }
    identify(obj, point);
  });
  function identify(obj, point) {
    sel = point;
    $("finder").value =
      highlight && Object.hasOwn(data.probes, obj.r) ? obj.r : "";
    const label = document.createElement("strong");
    label.textContent = obj.r + " · " + obj.value;
    readout.replaceChildren(
      label,
      document.createElement("br"),
      document.createTextNode(
        (obj.front ? "F.Cu" : "B.Cu") +
          "   ·   X " +
          obj.x.toFixed(2) +
          "   Y " +
          (height - obj.y).toFixed(2) +
          " mm   ·   front datum",
      ),
    );
    draw();
  }
  const finder = $("finder");
  probes.sort((a, b) => a.r.localeCompare(b.r, "en", { numeric: true }));
  for (const p of probes) finder.add(new Option(p.r + " · " + p.value, p.r));
  finder.onchange = () => {
    const p = probes.find((p) => p.r === finder.value);
    finishAnimation();
    if (!p) {
      view();
      return;
    }
    // Centre each pad with its own face towards the operator.
    back = !p.front;
    sync();
    controls.target.set(
      ox + p.x,
      oy + T.MathUtils.clamp(p.y, height * 0.11, height * 0.89),
      bottom,
    );
    camera.position
      .copy(controls.target)
      .add(V(0, p.front ? -0.01 : 0.01, p.front ? distance : -distance));
    camera.zoom = 3.35;
    camera.updateProjectionMatrix();
    controls.update();
    identify(
      p,
      V(ox + p.x, oy + p.y, bottom + (p.front ? thickness + 0.05 : -0.05)),
    );
  };
  $("init").hidden = true;
  choose(hasCase ? "case" : "board", true);
  resize();
}
try {
  start();
} catch (err) {
  console.error(err);
  fallback();
}
