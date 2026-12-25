import * as T from "three";
export const data = JSON.parse(
  document.getElementById("design-data").textContent,
);

export function assemble(scene, draw) {
  const { parts, fp } = data,
    groups = {},
    probes = [],
    batches = new Map(),
    ready = [];
  const [width, height, thick] = data.size;
  const [ox, oy, bottom] = data.offset || [0, 0, 0],
    top = bottom + thick;
  const components = data.components || {};
  const screws = [];
  const axis = new T.Vector3(0, 0, 1);
  for (const key of [
    "cover",
    "panel",
    "base",
    "saddle",
    "rail",
    "pcb",
    "hardware",
    "lights",
  ]) {
    const g = new T.Group();
    g.name = key;
    groups[key] = g;
    scene.add(g);
  }
  const { base, cover, panel, pcb, hardware, lights } = groups;
  function material(color, extra = {}) {
    return new T.MeshStandardMaterial({ color, roughness: 0.65, ...extra });
  }
  function attach(group, geometry, mat) {
    const mesh = new T.Mesh(geometry, mat);
    mesh.castShadow = mesh.receiveShadow = true;
    group.add(mesh);
    return mesh;
  }
  function texture(uri) {
    const map = new T.TextureLoader().load(uri, draw);
    map.colorSpace = T.SRGBColorSpace;
    map.anisotropy = 4;
    ready.push(map);
    return map;
  }
  const colors = {
    base: 0x334453,
    cover: 0x394857,
    panel: 0x1d2430,
    rail: 0xb3bfc9,
    saddle: 0x263542,
    pcb: 0x889296,
    ...data.colors,
  };
  function geometry([verts, idx]) {
    const geom = new T.BufferGeometry();
    geom.setAttribute("position", new T.Float32BufferAttribute(verts, 3));
    geom.setIndex(idx);
    geom.computeVertexNormals();
    return geom;
  }
  for (const part of parts) {
    const metal = part.fastener || ["rail", "panel"].includes(part.role);
    const mesh = attach(
      groups[part.role],
      geometry(part.mesh),
      material(part.color || colors[part.role], {
        metalness: metal ? 0.3 : 0.06,
        roughness: metal ? 0.39 : 0.64,
      }),
    );
    mesh.name = part.name;
    if (part.fastener) {
      screws.push(mesh);
      mesh.userData.part = part;
    }
  }
  for (const art of data.decals) {
    const marks = attach(
      groups[art.role],
      new T.PlaneGeometry(...art.size),
      new T.MeshBasicMaterial({
        map: texture(art.file),
        alphaTest: 0.3,
        transparent: true,
        depthWrite: false,
      }),
    );
    marks.position.set(...art.center);
    marks.rotation.set(...(art.rotation || [0, 0, 0]));
    marks.castShadow = false;
    marks.userData.decal = true;
  }
  const cube = new T.BoxGeometry(),
    cylinder = new T.CylinderGeometry(0.5, 0.5, 1, 24).rotateX(Math.PI / 2);
  const steel = 0xc6ced2,
    black = 0x1d232b,
    jet = 0x0c1116,
    brass = 0xecc56d,
    green = 0x18896b;
  let current = null;
  function piece(g, x, y, z, w, d, h, col, a = 0, kind = "box") {
    const k = [g.name, kind, col].join("_");
    if (!batches.has(k)) batches.set(k, { g, kind, col, items: [] });
    const q = new T.Quaternion().setFromAxisAngle(axis, a);
    if (kind === "front")
      q.multiply(
        new T.Quaternion().setFromAxisAngle(
          new T.Vector3(1, 0, 0),
          Math.PI / 2,
        ),
      );
    batches
      .get(k)
      .items.push([
        new T.Matrix4().compose(
          new T.Vector3(x, y, z),
          q,
          new T.Vector3(w, d, h),
        ),
        current,
      ]);
  }
  const disc = (g, x, y, z, d, h, c, front = false) =>
    piece(g, x, y, z, d, d, h, c, 0, front ? "front" : "round");
  // The exported mesh carries the real outline, routed slots and drills.
  const laminate = geometry(data.mesh).toNonIndexed(),
    pos = laminate.attributes.position;
  const uv = [],
    idx = [[], [], []];
  for (let i = 0; i < pos.count; i++) {
    uv.push(pos.getX(i) / width, pos.getY(i) / height);
    if (i % 3 === 2) {
      const Z = [pos.getZ(i - 2), pos.getZ(i - 1), pos.getZ(i)];
      const side = Z.every((z) => Math.abs(z) < 0.001)
        ? 0
        : Z.every((z) => Math.abs(z - thick) < 0.001)
          ? 1
          : 2;
      idx[side].push(i - 2, i - 1, i);
    }
  }
  laminate.setIndex(idx.flat());
  laminate.setAttribute("uv", new T.Float32BufferAttribute(uv, 2));
  let first = 0;
  idx.forEach((v, i) => {
    laminate.addGroup(first, v.length, i);
    first += v.length;
  });
  laminate.computeVertexNormals();
  const board = attach(pcb, laminate, [
    material(0xffffff, { map: texture(data.B) }),
    material(0xffffff, { map: texture(data.F) }),
    material(0xc8ab69),
  ]);
  board.position.set(ox, oy, bottom);
  function terminal(x, y, n, angle, z, face) {
    const w = n * 3.5 + 1.6;
    const box = (u, v, t, l, d, h, c) =>
      piece(
        pcb,
        x + u * Math.cos(angle) - v * Math.sin(angle),
        y + u * Math.sin(angle) + v * Math.cos(angle),
        z + face * t,
        l,
        d,
        h,
        c,
        angle,
      );
    box(0, 9, 5, w, 3.3, 10, green);
    box(0, 7.25, 5, w - 1.6, 0.25, 8, 0x0d423b);
    for (const i of [-1, 1]) {
      box(0, 4.2, 5 + i * 4.48, w, 8.25, 1.04, green);
      box(i * (w / 2 - 0.49), 4.2, 5, 0.98, 8.25, 8.7, green);
    }
    for (let j = 0; j < n; j++) {
      let u = (j - (n - 1) / 2) * 3.5;
      box(u, 4.4, 4.85, 0.78, 6.1, 0.78, brass);
      box(u, 0.4, 1.05, 2.85, 0.66, 0.72, green);
      box(u, 5.35, 10.05, 1, 7, 0.2, 0x17755e);
    }
  }
  const lenses = Object.fromEntries(
    Object.entries(components)
      .filter(([, v]) => v.type === "led")
      .map(([r, v]) => [r, v.color]),
  );
  for (const [r, value, f, bx, by, angle, front, localPads] of fp) {
    const spec = components[r] || {};
    const x = ox + bx,
      y = oy + by;
    const pads = localPads.map(([i, u, v, ...more]) => [
      i,
      u + ox,
      v + oy,
      ...more,
    ]);
    const a = (angle * Math.PI) / 180,
      s = front ? 1 : -1,
      z = front ? top : bottom;
    current = { r, value, x: bx, y: by, front, f };
    const box = (u, v, t, l, d, h, c) =>
      piece(
        pcb,
        x + u * Math.cos(a) - v * Math.sin(a),
        y + u * Math.sin(a) + v * Math.cos(a),
        z + s * t,
        l,
        d,
        h,
        c,
        a,
      );
    if (Object.hasOwn(data.probes, r)) {
      const [net, X, Y, isF] = data.probes[r];
      current = { r, value: net, x: X, y: Y, front: isF, f };
      probes.push(current);
      disc(
        pcb,
        ox + X,
        oy + Y,
        z + s * 0.02,
        Math.min(pads[0][3], pads[0][4]),
        0.04,
        brass,
      );
      continue;
    }
    if (
      /jumper|fiducial|non_plated|mountinghole|logo/i.test(f) ||
      spec.type === "skip"
    )
      continue;
    for (const [pin, X, Y, w, h, A, drill] of pads) {
      if (drill > 0 && pin)
        disc(
          pcb,
          X,
          Y,
          front ? bottom - 0.42 : top + 0.42,
          Math.min(drill * 0.85, 1.15),
          1,
          steel,
        );
    }
    if (spec.type === "led") {
      box(0, 0, 0.52, 2, 0.9, 1, 0xf0f0d9);
      piece(pcb, x, y - 0.49, z + s * 0.73, 1.82, 0.35, 1.06, lenses[r]);
      if (spec.lens) disc(lights, ...spec.lens, lenses[r], true);
    } else if (spec.type === "terminal") {
      const side = spec.edge === "left";
      const first = pads[0],
        last = pads[pads.length - 1];
      terminal(
        side ? ox : (first[1] + last[1]) / 2,
        side ? (first[2] + last[2]) / 2 : oy,
        pads.length,
        side ? -Math.PI / 2 : 0,
        z,
        s,
      );
    } else if (spec.type === "jack") {
      const jack = (X, Y, Z, ...rest) =>
        piece(pcb, x + X, y + Y, bottom + Z, ...rest);
      jack(-9.35, 0, -7.2, 12.25, 16.75, 14.4, steel);
      jack(-3.17, 0, -7, 0.23, 13.25, 10, jet);
      for (const i of [-1, 1]) {
        jack(-1.55, i * 7.37, -7.2, 3.5, 2, 14.4, steel);
        jack(-1.55, 0, -7.2 + i * 6.28, 3.5, 12.9, 1.86, steel);
        jack(
          0.26,
          i * 5.25,
          -12.95,
          0.2,
          2.45,
          1.45,
          i === 1 ? 0x49b66e : 0xf5c03a,
        );
      }
      for (let j = 0; j < 8; j++)
        jack(-1.85, -3.55 + j * 1.013, -3.58, 2.5, 0.4, 1.45, brass);
    } else if (spec.type === "power") {
      piece(pcb, x - 3.38, y, bottom - 6, 9.3, 8.35, 12, green);
      for (let i of [-1, 1]) {
        piece(pcb, x - 8.07, y + 1.75 * i, bottom - 6, 0.18, 2.65, 5, jet);
        piece(pcb, x - 8.18, y + 1.75 * i, bottom - 6, 0.25, 0.78, 0.78, brass);
      }
    } else if (spec.type === "usb") {
      piece(pcb, x + 0.32, y, top + 1.4, 6.1, 7.9, 2.8, steel);
      piece(pcb, x - 2.75, y, top + 1.4, 0.24, 6.95, 2, jet);
      piece(pcb, x - 2.82, y, top + 1.12, 0.34, 4.85, 0.58, steel);
    } else if (spec.type === "switch") {
      box(0, 0, 0.84, 4.5, 3.1, 1.68, steel);
      disc(pcb, x, y, z + s * 2.25, 2.35, 1.25, 0xcc4a2d);
    } else if (spec.type === "body") {
      const [dx, dy] = spec.offset || [0, 0];
      piece(
        pcb,
        x + dx,
        y + dy,
        z + (s * spec.size[2]) / 2,
        ...spec.size,
        spec.color || black,
      );
    } else if (spec.type === "can") {
      const [dx, dy] = spec.offset || [0, 0];
      disc(pcb, x + dx, y + dy, bottom - 5.5, 6.5, 11, 0x233349);
      disc(pcb, x + dx, y + dy, bottom - 11.04, 5.9, 0.1, steel);
    } else if (/0603|0805|1206|SMA|32x25|Crystal/.test(f)) {
      const [w, d, h] = f.includes("1206")
        ? [3.2, 1.6, 0.95]
        : f.includes("0805")
          ? [2, 1.25, 0.95]
          : f.includes("SMA")
            ? [4.4, 2.56, 2]
            : f.includes("32x25")
              ? [3.2, 2.5, 1.5]
              : f.includes("Crystal")
                ? [5, 3.2, 1.22]
                : [1.6, 0.8, r[0] === "C" ? 0.74 : 0.46];
      const col =
        r[0] === "C"
          ? 0xc8945e
          : f.includes("Crystal")
            ? steel
            : f.includes("32x25")
              ? 0x555d64
              : black;
      box(0, 0, h * 0.5, w * 0.72, d, h, col);
      for (let i of [-1, 1])
        box(i * w * 0.42, 0, h * 0.5, w * 0.16, d, h + 0.06, steel);
      if (f.includes("SMA")) box(-1.12, 0, h + 0.02, 0.42, d, 0.04, 0xc0caca);
    } else if (/SOIC|SSOP|SOT|LQFP/.test(f)) {
      const [w, d, h] = f.includes("LQFP-100")
        ? [14, 14, 1.48]
        : f.includes("LQFP")
          ? [10, 10, 1.48]
          : f.includes("SOIC-20")
            ? [7.5, 12.8, 2.25]
            : f.includes("SOIC-16")
              ? [7.5, 10.3, 2.25]
              : f.includes("SOIC")
                ? [3.9, 4.9, 1.55]
                : f.includes("TSSOP")
                  ? [4.4, 5, 1.12]
                  : f.includes("VSSOP")
                    ? [2.3, 2, 1]
                    : f.includes("223")
                      ? [6.5, 3.5, 1.7]
                      : [1.55, 2.95, 1.06];
      box(0, 0, h * 0.5 + 0.14, w, d, h, black);
      box(0, 0, h + 0.17, w * 0.95, d * 0.95, 0.08, 0x282e34);
      const W = Math.abs(angle) % 180 ? d : w,
        D = Math.abs(angle) % 180 ? w : d;
      for (const [pin, X, Y, pw, ph, A] of pads) {
        const horizontal = Math.abs(X - x) > W / 2,
          dx = horizontal ? Math.sign(X - x) : 0,
          dy = horizontal ? 0 : Math.sign(Y - y);
        const len = horizontal
            ? Math.abs(X - x) - W / 2
            : Math.abs(Y - y) - D / 2,
          th = Math.max(0.16, Math.min(pw, ph) * 0.74);
        if (len <= 0) continue;
        piece(
          pcb,
          X - dx * len * 0.38,
          Y - dy * len * 0.38,
          z + s * 0.18,
          horizontal ? len + 0.5 : th,
          horizontal ? th : len + 0.5,
          0.23,
          steel,
        );
        piece(
          pcb,
          X - dx * len,
          Y - dy * len,
          z + s * h * 0.24,
          horizontal ? 0.3 : th,
          horizontal ? th : 0.3,
          h * 0.47,
          steel,
        );
        if (pin === "1")
          disc(
            pcb,
            x + (X - x) * 0.67,
            y + (Y - y) * 0.67,
            z + s * (h + 0.225),
            Math.min(w * 0.14, 0.83),
            0.06,
            0x777f82,
          );
      }
    } else if (pads.length) {
      // Unknown packages get only a low, neutral pad-span proxy.
      const xs = pads.map((p) => p[1]),
        ys = pads.map((p) => p[2]);
      const dx = Math.max(...xs) - Math.min(...xs),
        dy = Math.max(...ys) - Math.min(...ys);
      piece(
        pcb,
        Math.min(...xs) + dx / 2,
        Math.min(...ys) + dy / 2,
        z + s * 0.4,
        Math.max(0.5, dx * 0.85),
        Math.max(0.5, dy * 0.85),
        0.8,
        0x586776,
      );
    }
  }
  for (const { g, kind, col, items } of batches.values()) {
    const lit = Object.values(lenses).includes(col),
      mat = material(col, {
        metalness: col === steel || col === brass ? 0.4 : 0.02,
        roughness: 0.52,
      });
    if (lit) {
      mat.emissive.setHex(col);
      mat.emissiveIntensity = 0.9;
    }
    const mesh = new T.InstancedMesh(
      kind === "box" ? cube : cylinder,
      mat,
      items.length,
    );
    mesh.castShadow = mesh.receiveShadow = !lit;
    mesh.userData.targets = items.map(([m, t], i) => {
      mesh.setMatrixAt(i, m);
      return t;
    });
    g.add(mesh);
  }
  return { groups, probes, ready, screws };
}
