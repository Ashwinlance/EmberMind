// Realistic 3D view (three.js, offline). It only DRAWS what the simulation computed; it decides nothing.
// textures.js paints the patterns, trees and shadows; shaders.js holds the colours and movement; this file puts it together.
//
// Python (fireline/realistic.py) sends: ground = heights + satellite photo, panes = one run each (one byte per
// cell per step + units), and this file turns the bytes into burnt ground, flames, smoke, trees and vehicles.
// World units: 1 = one 100 m cell. x = east, z = south, y = up. The box is 64 x 64 and centred on (0, 0).
// Every flame, smoke puff and tree looks up its own cell in the "state" texture on the graphics card, so a new
// time step only uploads 64 x 64 pixels.
const N = 64, HALF = 32;
const BURNED = 2, SUPPRESSED = 3, BREAK = 5, BURNING0 = 10;             // cell codes, see realistic.cell_bytes
const SUN = new THREE.Vector3(0.62, 0.62, 0.48).normalize();            // from the south-east, like in the photo
const RING = [[1, 0], [-1, 0], [0, 1], [0, -1], [2, 2], [-2, -2], [2, -2], [-2, 2]];
const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), lerp = (a, b, t) => a + (b - a) * t;

// ---------------------------------------------------------------- decoding what Python sent
const bytes = b64 => Uint8Array.from(atob(b64), c => c.charCodeAt(0));
async function inflate(b64) {
  const s = new Blob([bytes(b64)]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new Uint8Array(await new Response(s).arrayBuffer());
}
async function photo(url) {
  const img = new Image(); img.src = url; await img.decode();
  const c = document.createElement("canvas"); c.width = img.width; c.height = img.height;
  const g = c.getContext("2d", { willReadFrequently: true }); g.drawImage(img, 0, 0);
  const tex = new THREE.CanvasTexture(c); tex.flipY = false; tex.anisotropy = 8;       // row 0 = north
  return { tex, px: g.getImageData(0, 0, c.width, c.height).data, size: c.width };
}

// ---------------------------------------------------------------- small builders
function label(text, bg, fg = "#fff") {                                 // text plate with a constant size on screen
  const c = document.createElement("canvas"), g = c.getContext("2d"), F = "600 40px system-ui, sans-serif";
  g.font = F; const w = Math.ceil(g.measureText(text).width) + 36; c.width = w; c.height = 60;
  g.font = F; g.fillStyle = bg; g.beginPath(); g.roundRect(0, 0, w, 60, 16); g.fill();
  g.fillStyle = fg; g.textBaseline = "middle"; g.fillText(text, 18, 32);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, sizeAttenuation: false, depthTest: false, transparent: true }));
  s.scale.set(0.034 * w / 60, 0.034, 1); s.center.set(0.5, 0); s.renderOrder = 10; return s;
}
const lambert = c => new THREE.MeshLambertMaterial({ color: c });
function part(geo, color, x, y, z) { const m = new THREE.Mesh(geo, lambert(color)); m.position.set(x, y, z); return m; }
function unitModel(kind) {                                              // simple vehicles and people, not to scale
  const g = new THREE.Group(), B = (a, b, c) => new THREE.BoxGeometry(a, b, c), C = (r, h, n = 12) => new THREE.CylinderGeometry(r, r, h, n);
  if (kind === "engine" || kind === "team") {
    g.add(part(B(1.22, .10, .56), 0x1c1e21, 0, .24, 0), part(B(.80, .46, .62), 0xb3141a, -.30, .52, 0), part(B(.42, .56, .60), 0xc81a20, .52, .56, 0),       // chassis, body, cab
      part(B(.30, .24, .62), 0x16242e, .56, .68, 0), part(B(.02, .26, .50), 0x20333f, .735, .68, 0), part(B(.44, .05, .56), 0xe9e9e6, .52, .865, 0),        // windows, windscreen, roof
      part(B(1.24, .07, .635), 0xf1ede0, -.02, .40, 0), part(B(.10, .10, .60), 0xd8dadc, .76, .24, 0), part(B(.05, .30, .50), 0x8d9399, -.715, .50, 0),     // stripe, bumper, rear shutter
      part(B(.26, .26, .635), 0x7d848b, -.42, .56, 0), part(B(.80, .05, .44), 0x9aa0a6, -.30, .77, 0));                                                    // side lockers, roof deck
    for (const z of [-.10, .10]) g.add(part(B(1.0, .03, .03), 0xd9dde0, -.18, .86, z)); for (let k = 0; k < 7; k++) g.add(part(B(.02, .025, .20), 0xd9dde0, -.62 + k * .15, .86, 0));   // ladder
    const reel = part(C(.10, .20), 0xe0b020, -.56, .86, 0); reel.rotation.x = Math.PI / 2; g.add(reel);
    for (const x of [-.46, .50]) for (const z of [-.29, .29]) { const w = part(C(.155, .10, 14), 0x101113, x, .155, z), h = part(C(.075, .11, 10), 0xb9bdc1, x, .155, z); w.rotation.x = h.rotation.x = Math.PI / 2; g.add(w, h); }
    g.userData.flash = [-.16, .16].map((z, i) => { const l = part(B(.12, .07, .14), i ? 0xff3020 : 0x2f7dff, .52, .925, z); l.material.emissive = new THREE.Color(i ? 0xff2010 : 0x2060ff); g.add(l); return l.material; });
  } else if (kind === "crew") {
    [[-.32, .1, .4], [.05, -.25, 1.9], [.36, .18, -.6]].forEach(([x, z, a]) => {
      const m = new THREE.Group(); m.position.set(x, 0, z); m.rotation.y = a;                                                  // legs, jacket with reflective band, arms, helmet, tool
      m.add(part(B(.09, .26, .10), 0x20262e, 0, .13, -.06), part(B(.09, .26, .10), 0x20262e, .03, .13, .06), part(B(.16, .27, .26), 0xe07a12, .01, .39, 0), part(B(.165, .04, .265), 0xf2f0c0, .01, .36, 0),
        part(new THREE.SphereGeometry(.075, 10, 8), 0xa8754f, .02, .59, 0), part(new THREE.SphereGeometry(.095, 10, 6, 0, 7, 0, 1.6), 0xffd21f, .01, .61, 0));
      for (const s of [-1, 1]) { const arm = part(B(.24, .07, .07), 0xe07a12, .12, .42, .15 * s); arm.rotation.z = -.5; m.add(arm); }
      const tool = part(C(.012, .56, 6), 0x8a6a42, .24, .30, 0); tool.rotation.z = -.55; m.add(tool, part(B(.10, .03, .12), 0x9aa0a6, .39, .07, 0)); g.add(m);
    });
  } else {
    g.add(part(B(.34, .12, .22), 0x22262c, 0, 0, 0), part(B(.20, .05, .14), 0x3a4048, 0, .08, 0), part(new THREE.SphereGeometry(.07, 10, 8), 0x0c0d10, .10, -.10, 0), part(new THREE.SphereGeometry(.03, 8, 6), 0xc03cff, -.17, 0, 0));
    for (const [x, z] of [[-.38, -.38], [.38, -.38], [-.38, .38], [.38, .38]]) {
      const arm = part(B(.54, .035, .045), 0x2b3036, x / 2, .03, z / 2); arm.rotation.y = -Math.atan2(z, x);
      const rotor = part(C(.24, .012, 18), 0xdfe7ee, x, .10, z); rotor.material.transparent = true; rotor.material.opacity = .38; g.add(arm, part(C(.035, .09, 8), 0x15171a, x, .05, z), rotor);
    }
    for (const z of [-.13, .13]) g.add(part(B(.36, .02, .02), 0x15171a, 0, -.20, z));
  }
  return g;
}
const SOFT = (() => { let t; return () => { if (t) return t; const c = document.createElement("canvas"); c.width = c.height = 64; const g = c.getContext("2d"), r = g.createRadialGradient(32, 32, 4, 32, 32, 32); r.addColorStop(0, "rgba(0,0,0,.55)"); r.addColorStop(1, "rgba(0,0,0,0)"); g.fillStyle = r; g.fillRect(0, 0, 64, 64); return t = new THREE.CanvasTexture(c); }; })();
function groundShadow() { const m = new THREE.Mesh(new THREE.PlaneGeometry(1.9, 1.3), new THREE.MeshBasicMaterial({ map: SOFT(), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 })); m.rotation.x = -Math.PI / 2; m.position.y = .05; return m; }
function spray(u) {                                                     // drops from a unit to the cell it treats in this step; brown = digging
  const n = 220, g = new THREE.BufferGeometry(), s = new Float32Array(n * 3); for (let k = 0; k < n; k++) s.set([rnd(k, 31), rnd(k, 32), rnd(k, 33)], k * 3);
  g.setAttribute("position", new THREE.BufferAttribute(s, 3));
  const own = { a: { value: new THREE.Vector3() }, b: { value: new THREE.Vector3() }, dig: { value: 0 } };
  const o = new THREE.Points(g, new THREE.ShaderMaterial({ uniforms: { ...u, ...own }, vertexShader: SPRAY_V, fragmentShader: SPRAY_F, transparent: true, depthWrite: false })); o.frustumCulled = false; o.renderOrder = 4; o.userData = own; return o;
}
const FLAME_BLEND = { blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor };
function sprites(vs, perCell, ground, whole) {                          // up to `perCell` small pictures on every BURNING cell
  const g = new THREE.InstancedBufferGeometry(), y0 = whole ? -1 : 0, n = N * N * perCell, at = new Float32Array(n * 3), seed = new Float32Array(n * 3);
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-1, y0, 0, 1, y0, 0, 1, 1, 0, -1, 1, 0]), 3)); g.setIndex([0, 1, 2, 0, 2, 3]);
  g.setAttribute("at", new THREE.InstancedBufferAttribute(at, 3)); g.setAttribute("seed", new THREE.InstancedBufferAttribute(seed, 3)); g.instanceCount = 0;
  g.userData.fill = (cells, copies) => {                                // called when the set of burning cells changes
    let k = 0; for (let c = 0; c < Math.min(copies, perCell); c++) for (const i of cells) {
      const x = i % N + .5 - HALF, z = Math.floor(i / N) + .5 - HALF, id = i + c * N * N;
      at[k] = x; at[k + 1] = ground.height(x, z); at[k + 2] = z; seed[k] = rnd(id, 1); seed[k + 1] = rnd(id, 2); seed[k + 2] = rnd(id, 3); k += 3;
    }
    g.instanceCount = k / 3; for (const a of [g.attributes.at, g.attributes.seed]) { a.clearUpdateRanges(); a.addUpdateRange(0, k); a.needsUpdate = k > 0; }
  };
  return g;
}

// ---------------------------------------------------------------- the ground: same for every pane
class Ground {
  static async load(d) {
    const g = new Ground(); g.d = d; g.n = d.n; g.exag = d.exaggeration;
    const raw = new Uint16Array((await inflate(d.heights)).buffer);
    g.y = Float32Array.from(raw, v => v / 10 / 100 * d.exaggeration);     // decimetres above the lowest point -> cells
    const w = await inflate(d.water), m = Math.sqrt(w.length); g.water = new THREE.DataTexture(w, m, m, THREE.RedFormat);
    g.water.magFilter = g.water.minFilter = THREE.LinearFilter; g.water.unpackAlignment = 1; g.water.needsUpdate = true; g.veg = bytes(d.veg); g.fuel = bytes(d.density); g.photo = await photo(d.photo);
    g.near = g.mesh(g.y, g.n, N, true);
    if (d.around) {
      const a = new Uint16Array((await inflate(d.around.heights)).buffer);
      g.farPhoto = await photo(d.around.photo);
      g.far = g.mesh(Float32Array.from(a, v => (v / 10 - d.around.offset) / 100 * d.exaggeration - .12), d.around.n, 3 * N, false);
    }
    const noise = noiseTextures(); g.pattern = noise.pattern; g.bump = noise.bump; g.cover = g.coverMap();
    g.trees = g.plant(); g.shadow = shadowTexture(g.trees.filter(t => t.kind < 3), HALF, SUN); g.leaves = treeTexture(); return g;
  }
  height(x, z) {                                                        // bilinear height at a world position
    const m = this.n - 1, u = clamp((x + HALF) / N * m, 0, m - 1e-4), v = clamp((z + HALF) / N * m, 0, m - 1e-4);
    const i = Math.floor(u), j = Math.floor(v), a = u - i, b = v - j, y = this.y, n = this.n;
    return lerp(lerp(y[j * n + i], y[j * n + i + 1], a), lerp(y[(j + 1) * n + i], y[(j + 1) * n + i + 1], a), b);
  }
  mesh(y, n, size, skirt) {
    const pos = [], uv = [], idx = [], step = size / (n - 1);
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { pos.push(i * step - size / 2, y[j * n + i], j * step - size / 2); uv.push(i / (n - 1), j / (n - 1)); }
    for (let j = 0; j < n - 1; j++) for (let i = 0; i < n - 1; i++) { const a = j * n + i; idx.push(a, a + n, a + 1, a + 1, a + n, a + n + 1); }
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx); g.computeVertexNormals();
    const sh = new Float32Array(n * n);                                 // soft shadow: walk towards the sun over the terrain
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      let s = 1; const y0 = y[j * n + i];
      for (let k = 1; k < 34; k++) {
        const a = Math.round(i + SUN.x / .78 * k), b = Math.round(j + SUN.z / .78 * k); if (a >= n || b >= n || a < 0 || b < 0) break;
        s = Math.min(s, 1 - clamp((y[b * n + a] - y0 - k * step * SUN.y / .78 * .72) / 1.2, 0, .55));
      } sh[j * n + i] = s;
    }
    g.setAttribute("shade", new THREE.BufferAttribute(sh, 1)); return g;
  }
  coverMap() {                                                          // land cover as four weights: grass, forest, scrub, rock
    const S = 512, o = new Uint8Array(S * S * 4), where = { 1: 0, 2: 1, 3: 1, 4: 2, 0: 3 };
    for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) o[(j * S + i) * 4 + where[this.veg[Math.floor(j * N / S) * N + Math.floor(i * N / S)]]] = 255;
    const t = new THREE.DataTexture(o, S, S, THREE.RGBAFormat); t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.needsUpdate = true; return t;
  }
  plant() {                                                             // plants by land cover, more where there is more fuel, coloured from the photo
    const out = []; const { px, size } = this.photo, real = this.d.real;
    for (let i = 0; i < N * N; i++) {
      const v = this.veg[i], wood = v === 2 || v === 3, f = this.fuel[i] / 255, n = wood ? 9 + Math.round(7 * f) : v === 4 ? 9 : v === 1 ? 7 : 0;
      for (let k = 0; k < n; k++) {
        const s = i * 17 + k, x = i % N + rnd(s, 4) - HALF, z = Math.floor(i / N) + rnd(s, 5) - HALF, r1 = rnd(s, 6), r2 = rnd(s, 7);
        const p = 4 * (Math.min(size - 1, Math.floor((z + HALF) / N * size)) * size + Math.min(size - 1, Math.floor((x + HALF) / N * size)));
        const [r, g, b] = [px[p] / 255, px[p + 1] / 255, px[p + 2] / 255], bare = g < r * .98 || r + g + b > 1.25;
        if (real && bare && wood) continue;                              // the photo shows bare ground, road or roof here
        const kind = wood ? (v === 3 ? 1 : 0) : v === 4 ? (k < 6 ? 2 : 3) : k === 0 && r1 > .55 ? 2 : 3;               // 0 broadleaf, 1 pine, 2 shrub, 3 grass tuft
        const h = [.34 + .20 * r1, .44 + .26 * r1, .11 + .09 * r1, .07 + .06 * r1][kind], w = h * [.48, .27, .85, .62][kind];
        const m = (r + g + b) / 3, dry = kind === 3, c = dry ? [r * r * 1.15 + .02, g * g * 1.05 + .02, b * b * .7 + .006] : [r * r * .55 + m * m * .25 + .010, g * g * .70 + .017, b * b * .50 + .006];
        const tone = .60 + .75 * r2; out.push({ x, z, y: this.height(x, z), h, w, kind, seed: r2, c: c.map(q => q * tone), order: rnd(s, 8) });
      }
    }
    return out.sort((a, b) => a.order - b.order);                       // mixed order, so "Fast" can simply draw fewer
  }
}

// ---------------------------------------------------------------- one run (one half of a side-by-side)
class Pane {
  constructor(ground, hud) {
    this.g = ground; this.hud = hud; this.scene = new THREE.Scene(); 
    this.scene.add(new THREE.HemisphereLight(0xcfe0f5, 0x5b4a36, 1.5)); const sun = new THREE.DirectionalLight(0xfff0d6, 2.6);
    sun.position.copy(SUN); this.scene.add(sun);
    const tex = (data, f) => { const t = new THREE.DataTexture(data, N, N, f); t.magFilter = t.minFilter = THREE.LinearFilter; t.needsUpdate = true; return t; };
    this.cur = new Uint8Array(N * N * 4); this.state = tex(this.cur, THREE.RGBAFormat); this.layer = tex(new Uint8Array(N * N), THREE.RedFormat);
    this.light = tex(new Uint8Array(N * N * 4), THREE.RGBAFormat); this.glow = new Float32Array(N * N); this.dark = new Float32Array(N * N); this.layer.unpackAlignment = 1; this.wind = new THREE.Vector2();
    const u = this.u = { stateT: { value: this.state }, lightT: { value: this.light }, layerT: { value: this.layer }, patternT: { value: ground.pattern }, layerOn: { value: 0 }, t: { value: 0 }, wind: { value: this.wind }, sun: { value: SUN } };
    const mat = (vertexShader, fragmentShader, more = {}, opt = {}) => new THREE.ShaderMaterial({ vertexShader, fragmentShader, uniforms: { ...u, ...more }, ...opt });
    const add = (geo, m, order = 0) => { const o = new THREE.Mesh(geo, m); o.frustumCulled = false; o.renderOrder = order; this.scene.add(o); return o; };
    const land = (geo, ph, inBox) => add(geo, mat(GROUND_V, GROUND_F, { photoT: { value: ph.tex }, waterT: { value: ground.water }, bumpT: { value: ground.bump }, coverT: { value: ground.cover }, shadowT: { value: ground.shadow }, inBox: { value: inBox } }));
    land(ground.near, ground.photo, 1); if (ground.far) land(ground.far, ground.farPhoto, 0);
    add(new THREE.SphereGeometry(50, 24, 16), mat(SKY_V, SKY_F, {}, { side: THREE.BackSide, depthWrite: false, depthFunc: THREE.LessEqualDepth }), 1);
    const T = ground.trees, g = new THREE.InstancedBufferGeometry(), put = (n, f) => { const a = new Float32Array(T.length * n); T.forEach((t, k) => a.set(f(t), k * n)); return new THREE.InstancedBufferAttribute(a, n); };
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-1, 0, 0, 1, 0, 0, 1, 1, 0, -1, 1, 0]), 3)); g.setIndex([0, 1, 2, 0, 2, 3]);
    g.setAttribute("at", put(3, t => [t.x, t.y - .015, t.z])); g.setAttribute("tint", put(3, t => t.c)); g.setAttribute("look", put(4, t => [t.h, t.w, t.kind, t.seed]));
    add(g, mat(TREE_V, TREE_F, { treeT: { value: ground.leaves }, bulk: this.bulk = { value: 1 } }, { alphaToCoverage: true, side: THREE.DoubleSide, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.ZeroFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor }), -1);   // trees first: the ground they hide is then skipped
    const many = [[SMOKE_V, SMOKE_F, 5, true, 3], [FLAME_V, FLAME_F, 9, false, 2], [GLOW_V, GLOW_F, 1, true, 2], [SPARK_V, SPARK_F, 4, true, 4]].map(([vs, fs, k, whole, order]) =>
      add(sprites(vs, k, ground, whole), mat(vs, fs, {}, { transparent: true, depthWrite: false, ...(vs === SMOKE_V ? {} : FLAME_BLEND) }), order).geometry);
    this.trees = share => { g.instanceCount = Math.round(T.length * share); this.bulk.value = Math.pow(share, -.42); };    // fewer trees, each a little larger
    this.detail = fast => { this.fast = fast; this.lit = ''; };
    this.sprites = cells => { const now = cells.join(); if (now === this.lit) return; this.lit = now; [[5, 3], [9, 5], [1, 1], [4, 2]].forEach(([all, few], i) => many[i].userData.fill(cells, this.fast ? few : all)); };
    this.detail(false);
    this.marks = new THREE.Group(); this.scene.add(this.marks); this.units = {}; this.tags = {}; this.sprays = {};
  }
  // code byte -> how burnt / hot / put out / cut the ground is (0-255 each)
  static rgba(code, out, k) {
    const hot = code >= BURNING0;
    out[k] = hot || code === BURNED || code === SUPPRESSED ? 255 : 0; out[k + 1] = hot ? [120, 165, 210, 255][code - BURNING0] : 0;
    out[k + 2] = code === SUPPRESSED ? 255 : 0; out[k + 3] = code === BREAK ? 255 : 0;
  }
  setRun(run, keep) {
    this.run = run; this.n = run.steps.length;
    this.full = new Uint8Array(this.n * N * N * 4); for (let i = 0; i < run.codes.length; i++) Pane.rgba(run.codes[i], this.full, i * 4);
    this.before = keep ? this.cur.slice() : null; this.fromUnits = keep ? this.lastUnits : null;    // live incident: glide from the old state
    this.shownLayer = -1; this.u.layerOn.value = run.layers ? 1 : 0;
  }
  at(step, intro = 1) {                                                 // draw the run at a fractional step
    const a = clamp(Math.floor(step), 0, this.n - 1), b = Math.min(a + 1, this.n - 1), f = clamp(step - a, 0, 1), M = N * N * 4;
    const A = this.before && intro < 1 ? this.before : this.full.subarray(a * M, a * M + M), B = this.before && intro < 1 ? this.full.subarray(a * M, a * M + M) : this.full.subarray(b * M, b * M + M);
    const w = this.before && intro < 1 ? intro : f; for (let i = 0; i < M; i++) this.cur[i] = A[i] + (B[i] - A[i]) * w;
    this.state.needsUpdate = true;
    const s = this.run.steps[a], s2 = this.run.steps[b];
    if (this.run.layers) { const k = Math.min(a, this.run.layers.length / (N * N) - 1); if (k !== this.shownLayer) { this.layer.image.data.set(this.run.layers.subarray(k * N * N, (k + 1) * N * N)); this.layer.needsUpdate = true; this.shownLayer = k; } }
    const [sp, from] = s.wind, r = from * Math.PI / 180, to = new THREE.Vector2(-Math.sin(r) * sp, Math.cos(r) * sp);     // blows TO from + 180; z = south
    if (this.windSet) this.wind.lerp(to, .08); else { this.wind.copy(to); this.windSet = true; }
    this.shine(); this.lastUnits = {};
    s.units.forEach((u, i) => {
      const [id, kind, r0, c0, down] = u, v = s2.units[i] || u, old = this.fromUnits && intro < 1 && this.fromUnits[id];
      const R = old ? lerp(old[0], r0, intro) : lerp(r0, v[2], f), C = old ? lerp(old[1], c0, intro) : lerp(c0, v[3], f);
      this.lastUnits[id] = [R, C]; this.unit(id, kind, R, C, down, v[3] - c0 || (old ? c0 - old[1] : 0), v[2] - r0 || (old ? r0 - old[0] : 0), (f > .02 ? v : u)[5]);
    });
    const seen = new Set(); s.labels.forEach(([r1, c1, name]) => { seen.add(name); this.tag(name, r1, c1, name === "A" ? "rgba(150,20,10,.88)" : "rgba(190,60,0,.92)", clamp((this.far || 60) * .1, 1.8, 6)); });
    if (this.run.star && s.star) { seen.add("★"); this.tag("★", ...this.run.star, "rgba(255,230,0,.95)", 1.6, "#222"); }
    for (const k in this.tags) this.tags[k].visible = seen.has(k);
    this.now = s; this.nowStep = a;
  }
  shine() {                                                             // once per cell, not per pixel: firelight on nearby cells, sunlight left under the smoke
    const c = this.cur, o = this.light.image.data, w = this.wind, glow = this.glow, dark = this.dark, hot = []; glow.fill(0); dark.fill(0);
    const add = (to, x, z, v) => { if (x >= 0 && z >= 0 && x < N && z < N) to[z * N + x] += v; };
    const back = [1, 2, 3, 4].map(i => { const l = i * .17, k = l * 1.35 + l * l * .9; return [w.x * k - SUN.x / SUN.y * l * 7.5, w.y * k - SUN.z / SUN.y * l * 7.5, 1 - l]; });
    for (let i = 0; i < N * N; i++) {
      const h = c[i * 4 + 1] / 255; if (!h) continue; hot.push(i); const x = i % N, z = (i - x) / N;                // only burning cells give light and smoke
      for (const [a, b] of RING) add(glow, x + a, z + b, h);
      for (const [dx, dz, share] of back) {                             // the shadow of the smoke column falls away from the sun
        const X = x + dx, Z = z + dz, a = Math.floor(X), b = Math.floor(Z), p = X - a, q = Z - b, v = h * share;
        add(dark, a, b, v * (1 - p) * (1 - q)); add(dark, a + 1, b, v * p * (1 - q)); add(dark, a, b + 1, v * (1 - p) * q); add(dark, a + 1, b + 1, v * p * q);
      }
    }
    for (let i = 0; i < N * N; i++) { o[i * 4] = 255 * glow[i] / 8; o[i * 4 + 1] = 255 * (1 - Math.min(.55, dark[i] * .30)); }
    this.light.needsUpdate = true; this.sprites(hot);
  }
  tag(name, r, c, bg, up, fg) {
    let o = this.tags[name]; if (!o) { o = this.tags[name] = new THREE.Group(); o.add(label(name, bg, fg));
      o.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, -1, 0)]), new THREE.LineBasicMaterial({ color: 0xffffff }))); this.marks.add(o); }
    o.children[1].scale.y = up;
    const x = c + .5 - HALF, z = r + .5 - HALF, p = new THREE.Vector3(x, this.g.height(x, z) + up, z); o.position.lerp(p, o.userData.on ? .15 : 1); o.userData.on = true;
  }
  unit(id, kind, r, c, down, dx, dz, act) {                              // act = [1 water or 2 digging, row, col] if it treats a cell now
    let o = this.units[id + down]; if (!o) {
      for (const k of [id + 0, id + 1]) if (this.units[k]) this.marks.remove(this.units[k]);
      o = this.units[id + down] = new THREE.Group(); o.userData.body = unitModel(kind); o.add(o.userData.body); if (kind !== "drone") o.userData.body.add(groundShadow());
      const l = label(down ? id + " ✕ DOWN" : id, down ? "rgba(70,70,70,.9)" : { engine: "#1f6fd1", team: "#1f6fd1", crew: "#f4f4f4", drone: "#8a22c4" }[kind], kind === "crew" && !down ? "#222" : "#fff"); l.scale.multiplyScalar(.82); o.userData.label = l; o.add(l);
      if (down) o.userData.body.traverse(m => m.material && m.material.color.setScalar(.22));
    }
    if (!o.parent) { for (const k of [id + 0, id + 1]) if (this.units[k]) this.marks.remove(this.units[k]); this.marks.add(o); }
    const x = c + .5 - HALF, z = r + .5 - HALF; o.position.set(x, this.g.height(x, z) + (kind === "drone" ? 3.2 : 0), z);
    if (Math.abs(dx) + Math.abs(dz) > .05) o.userData.body.rotation.y = -Math.atan2(dz, dx);
    let s = this.sprays[id]; if (act && !s) { s = this.sprays[id] = spray(this.u); this.marks.add(s); }
    if (s) { s.visible = !!act && !down; if (s.visible) { const [kindOf, tr, tc] = act, tx = tc + .5 - HALF, tz = tr + .5 - HALF, k = o.userData.body.scale.x || 1;
      s.userData.dig.value = kindOf === 2 ? 1 : 0; s.userData.a.value.set(x, o.position.y + .85 * k, z); s.userData.b.value.set(tx, this.g.height(tx, tz) + .1, tz); } }
  }
  draw(renderer, cam, t) {
    this.u.t.value = t; this.trees(clamp(1.3 - cam.position.distanceTo(this.marks.position) / 110, .45, 1) * (this.fast ? .6 : 1)); this.far = cam.position.distanceTo(this.marks.position); const boxes = [], T = Math.tan(cam.fov * Math.PI / 360);
    for (const k in this.tags) if (this.tags[k].visible) { const o = this.tags[k], p = o.position.clone().project(cam), s = o.children[0].scale; boxes.push({ x: p.x, y: p.y, w: s.x / T / cam.aspect }); }
    for (const o of this.marks.children) if (o.userData.body) {         // models keep a readable size when zoomed out
      const far = cam.position.distanceTo(o.position), k = clamp(far * .02, .5, 2.2), l = o.userData.label; o.userData.body.scale.setScalar(k);
      const fl = o.userData.body.userData.flash; if (fl) fl.forEach((m, i) => { m.emissiveIntensity = Math.sin(t * 9 + i * Math.PI) > .2 ? 1.6 : .1; });
      const w = l.scale.x / T / cam.aspect, h = l.scale.y / T; let y = k * 1.05 + .15;   // labels: move up until no other label is behind them
      for (let n = 0; n < 12; n++) {
        const p = new THREE.Vector3(o.position.x, o.position.y + y, o.position.z).project(cam), hit = boxes.some(b => Math.abs(b.x - p.x) < (b.w + w) / 2 * 1.04 && Math.abs(b.y - p.y) < h * 1.06);
        if (!hit || n === 11) { boxes.push({ x: p.x, y: p.y, w }); break; } y += l.scale.y * far * .55;
      }
      l.position.y = y;
    }
    renderer.render(this.scene, cam);
  }
}

// ---------------------------------------------------------------- the view: panes + camera + play bar
const CSS = `
.fl{position:relative;width:100%;overflow:hidden;border-radius:8px;background:#c9ccc8;font:13px/1.35 system-ui,sans-serif;color:#fff;user-select:none}
.fl canvas{display:block;width:100%;height:100%;touch-action:none;cursor:grab}.fl canvas:active{cursor:grabbing}
.fl .p{position:absolute;top:0;pointer-events:none;height:100%;border-left:2px solid rgba(255,255,255,.85);box-sizing:border-box}.fl .p:first-of-type{border-left:0}
.fl .t{position:absolute;left:10px;top:8px;padding:6px 10px;border-radius:6px;background:rgba(12,16,22,.68);max-width:72%}.fl .t b{font-size:14px}
.fl .w{position:absolute;right:10px;top:8px;padding:6px 10px;border-radius:6px;background:rgba(12,16,22,.68);text-align:center}.fl .w svg{display:block;margin:0 auto 2px}
.fl .s{position:absolute;left:0;right:0;bottom:0;background:rgba(12,16,22,.74);padding:6px 10px}
.fl .r{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.fl button{background:rgba(255,255,255,.14);color:#fff;border:1px solid rgba(255,255,255,.35);border-radius:6px;padding:4px 10px;font:inherit;cursor:pointer}
.fl button:hover,.fl button[aria-pressed=true]{background:#ff7a1a;border-color:#ff7a1a;color:#111}.fl button:focus-visible,.fl input:focus-visible{outline:2px solid #fff;outline-offset:1px}
.fl input{flex:1;min-width:120px;accent-color:#ff7a1a}.fl .n{font-size:11.5px;opacity:.92;margin-top:4px}.fl .n b{color:#ff9a4d}
.fl .m{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:#20262d;padding:20px;text-align:center}`;
const QUALITY = ["Auto", "High", "Fast"];
const CAMS = { oblique: [5, -4, 1.0, 61, -0.45], top: [0, 0, 0.02, 92, 0], fire: null };
const compass = d => ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(d / 45) % 8];

class FireScene {
  constructor(host) {
    this.host = host; this.box = document.createElement("div"); this.box.className = "fl";
    this.box.innerHTML = `<style>${CSS}</style><canvas tabindex="0" aria-label="3D view of the simulated fire"></canvas><div class="s"><div class="r">
<span class="play"><button data-a="play" aria-label="Play or pause">⏸</button> <button data-a="speed" aria-label="Playback speed">1×</button></span><input type="range" min="0" step="0.01" aria-label="Time step">
<button data-c="oblique">Overview</button><button data-c="fire">Follow fire</button><button data-c="top">Top</button><button data-a="orbit">Orbit</button><button data-a="quality" title="Auto lowers the sharpness only while this computer is too slow, and raises it again. The simulation is the same in every setting.">Quality: Auto</button></div><div class="n"></div></div><div class="m">Loading the terrain…</div>`;
    host.appendChild(this.box); this.$ = s => this.box.querySelector(s); this.canvas = this.$("canvas"); this.panes = []; this.huds = [];
    this.step = 0; this.speed = 1; this.playing = !matchMedia("(prefers-reduced-motion: reduce)").matches; this.intro = 1; this.time = 0; this.visible = true; this.full = Math.min(devicePixelRatio || 1, 1.5); this.dpr = this.full; this.level = 0; this.wait = 4;
    try { this.quality = localStorage.getItem("fireline-quality"); } catch (e) { /* storage is blocked: start with Auto */ }
    if (!QUALITY.includes(this.quality)) this.quality = "Auto";
    this.cam = new THREE.PerspectiveCamera(38, 1, .5, 420); this.view = { x: 5, z: -4, tilt: 1.0, dist: 61, turn: -.45 }; this.goal = null; this.follow = false;
    try { this.gl = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true, preserveDrawingBuffer: true }); this.gl.setScissorTest(true); }
    catch (e) { this.message("This browser cannot show 3D graphics. Choose 2D or 3D above instead."); return; }
    this.canvas.addEventListener("webglcontextlost", e => { e.preventDefault(); this.message("The graphics card reset. Choose another view and come back, or use 2D."); });
    this.wire(); this.watch = new IntersectionObserver(e => { const now = e[e.length - 1]; this.visible = now.isIntersecting; this.seen = now.intersectionRatio >= .5; }, { threshold: [0, .5] });
    this.watch.observe(this.box);                                       // off screen: draw nothing; less than half on screen: wait with playing
    this.sizer = new ResizeObserver(() => this.resize()); this.sizer.observe(this.box);
    let last = performance.now(); const tick = now => { this.raf = requestAnimationFrame(tick); const dt = Math.min(.1, (now - last) / 1000); last = now; if (this.visible && this.ready && !this.manual) { this.advance(dt); this.adapt(dt); } };
    this.raf = requestAnimationFrame(tick);
  }
  message(t) { const m = this.$(".m"); m.textContent = t || ""; m.style.display = t ? "flex" : "none"; }
  wire() {
    const c = this.canvas, v = this.view; let drag = null;
    c.onpointerdown = e => { drag = [e.clientX, e.clientY, e.button || e.shiftKey]; c.setPointerCapture(e.pointerId); this.goal = null; this.moved = true; this.orbit(false); };
    c.onpointermove = e => { if (!drag) return; const dx = e.clientX - drag[0], dy = e.clientY - drag[1];
      if (drag[2]) { const k = v.dist * .0016, s = Math.sin(v.turn), o = Math.cos(v.turn); v.x -= (dx * o + dy * s) * k; v.z -= (-dx * s + dy * o) * k; this.setFollow(false); }
      else { v.turn -= dx * .006; v.tilt = clamp(v.tilt - dy * .005, .02, 1.42); } drag[0] = e.clientX; drag[1] = e.clientY; };
    c.onpointerup = c.onpointercancel = () => { drag = null; }; c.oncontextmenu = e => e.preventDefault();
    c.onpointerleave = () => { if (!drag) c.blur(); };                  // the wheel zooms only after a click, else it scrolls the page
    c.addEventListener("wheel", e => { if (c.getRootNode().activeElement !== c) return; e.preventDefault(); v.dist = clamp(v.dist * Math.exp(e.deltaY * .001), 9, 130); this.goal = null; }, { passive: false });
    c.onkeydown = e => { const k = { ArrowLeft: ["turn", .1], ArrowRight: ["turn", -.1], ArrowUp: ["tilt", -.06], ArrowDown: ["tilt", .06], "+": ["dist", -4], "-": ["dist", 4] }[e.key]; if (k) { e.preventDefault(); v[k[0]] += k[1]; v.tilt = clamp(v.tilt, .02, 1.42); v.dist = clamp(v.dist, 9, 130); this.goal = null; this.moved = true; } };
    this.box.querySelectorAll("button").forEach(b => { b.onclick = () => b.dataset.c ? this.camera(b.dataset.c) : b.dataset.a === "play" ? this.play(!this.playing) : b.dataset.a === "orbit" ? this.orbit(!this.orbiting) : b.dataset.a === "quality" ? this.setQuality(QUALITY[(QUALITY.indexOf(this.quality) + 1) % 3]) : this.setSpeed(this.speed >= 4 ? 1 : this.speed * 2); });
    this.$("input").oninput = e => { this.step = +e.target.value; this.play(false); };
  }
  play(on) { if (on && this.step >= this.last - .01) this.step = 0; this.playing = on; this.$("[data-a=play]").textContent = on ? "⏸" : "▶"; }
  setSpeed(k) { this.speed = k; this.$("[data-a=speed]").textContent = k + "×"; }
  orbit(on) { this.orbiting = on; this.$("[data-a=orbit]").setAttribute("aria-pressed", on); }
  setFollow(on) { this.follow = on; this.$("[data-c=fire]").setAttribute("aria-pressed", on); }
  setQuality(q) {                                                       // only how it is drawn: the simulated steps never change
    this.quality = q; this.$("[data-a=quality]").textContent = "Quality: " + q; try { localStorage.setItem("fireline-quality", q); } catch (e) { /* not remembered then */ }
    this.wait = 4; this.setLevel(q === "Fast" ? 3 : 0);
  }
  setLevel(n) {                                                         // 0 = full sharpness ... 3 = fewer pixels, plants, flames and smoke puffs
    this.level = n; this.dpr = Math.max(Math.min(.7, this.full), this.full * Math.pow(.8, n)); this.since = 0; this.slow = 0; this.panes.forEach(p => p.detail(n === 3)); this.resize();
  }
  camera(name) { this.moved = name !== "oblique"; this.setFollow(name === "fire"); if (name !== "fire") { const [x, z, tilt, dist, turn] = CAMS[name]; this.goal = { x, z, tilt, dist: dist * this.back, turn }; } else this.goal = { tilt: 1.08, dist: 30, turn: this.view.turn }; }
  fireCentre() { const p = this.panes[this.panes.length - 1], L = p && p.now && p.now.labels; if (!L || !L.length) return null; return { x: L.reduce((s, l) => s + l[1], 0) / L.length + .5 - HALF, z: L.reduce((s, l) => s + l[0], 0) / L.length + .5 - HALF }; }

  async update(d) {
    if (!this.gl) return; this.box.style.height = d.height + "px"; const turn = this.turn = (this.turn || 0) + 1;
    if (this.groundId !== d.ground.id) { this.message("Loading the terrain…"); this.ground = await Ground.load(d.ground); if (turn !== this.turn) return; this.groundId = d.ground.id; this.panes = []; this.huds.forEach(h => h.remove()); this.huds = []; }
    while (this.panes.length < d.runs.length) { const h = document.createElement("div"); h.className = "p"; h.innerHTML = `<div class="t"></div><div class="w"></div>`; this.box.insertBefore(h, this.$(".s")); this.huds.push(h); this.panes.push(new Pane(this.ground, h)); this.panes[this.panes.length - 1].detail(this.level === 3); }
    while (this.panes.length > d.runs.length) { this.panes.pop(); this.huds.pop().remove(); }
    const live = d.live && this.dataId && this.liveKey === d.live;
    if (this.dataId !== d.id) {
      const runs = await Promise.all(d.runs.map(async r => ({ ...r, codes: await inflate(r.codes), layers: r.layers ? await inflate(r.layers) : null }))); if (turn !== this.turn) return;
      const sameRun = this.runsId === d.runs_id;                        // only the colour layer changed: keep the time
      runs.forEach((r, i) => this.panes[i].setRun(r, live)); this.last = Math.max(...this.panes.map(p => p.n)) - 1;
      if (live) this.intro = 0; else if (!sameRun) { this.step = Math.min(d.start, this.last); this.play(this.last > 0 && this.playing); }
      this.dataId = d.id; this.runsId = d.runs_id; this.liveKey = d.live; if (!sameRun) this.start = d.start;
    }
    if (d.start !== this.start) { this.start = d.start; this.step = Math.min(d.start, this.last); this.play(false); }   // the page's own slider moved
    if (d.replay && d.replay !== this.replayed) { this.replayed = d.replay; this.step = 0; this.play(true); }          // the page's Play button
    this.label = d.minutes; this.$("input").max = this.last; this.$("input").style.display = this.$(".play").style.display = this.last > 0 ? "" : "none"; this.$(".n").innerHTML = "";
    const b = document.createElement("b"); b.textContent = "SIMULATED "; this.$(".n").append(b, d.note);
    this.message(""); if (!this.ready) { this.ready = true; this.setQuality(this.quality); } else this.resize(); if (!this.visible) this.render();
  }
  resize() { const w = this.box.clientWidth, h = this.box.clientHeight; if (!this.gl || !w || !h) return; this.w = w; this.h = h; this.gl.setPixelRatio(this.dpr); this.gl.setSize(w, h, false);
    const k = this.panes.length || 1; this.back = Math.max(1, 1.08 * h * k / w);       // narrow maps: step back so both fires stay in view
    if (!this.moved) this.view.dist = CAMS.oblique[3] * this.back;
    this.huds.forEach((e, i) => { e.style.left = 100 * i / k + "%"; e.style.width = 100 / k + "%"; }); }
  adapt(dt) {                                                           // "Auto": slow computer -> draw less, fast again -> draw more; never fewer steps
    this.since += dt; if (this.since < 1.5) return;                     // the first moments after loading or a change are always slow
    this.slow = lerp(this.slow || dt, dt, .05); this.fps = 1 / this.slow; if (this.quality !== "Auto" || this.since < 3) return;
    if (this.slow > .042 && this.level < 3) { if (this.raised) this.wait = Math.min(60, this.wait * 2); this.raised = false; this.setLevel(this.level + 1); }
    else if (this.slow < .024 && this.level > 0 && this.since > this.wait) { this.raised = true; this.setLevel(this.level - 1); }       // too slow again after this -> wait longer next time
  }
  advance(dt) {                                                         // at 1x a whole run plays in about 18 s
    this.time += dt; if (this.playing && this.seen && this.last > 0) { this.step = Math.min(this.last, this.step + dt * Math.max(2.5, this.last / 18) * this.speed); if (this.step >= this.last) this.play(false); }
    if (this.intro < 1) this.intro = Math.min(1, this.intro + dt / 1.6);
    const v = this.view; if (this.orbiting) v.turn += dt * .09;
    const both = !this.moved && this.panes.some(p => p.run && p.run.star);        // a new fire was started: keep all fires in the picture
    const c = (this.follow || both) && this.fireCentre(); if (c) { v.x = lerp(v.x, c.x, dt * 1.6); v.z = lerp(v.z, c.z, dt * 1.6); }
    if (this.goal) { let far = 0; for (const k in this.goal) { const d = this.goal[k] - v[k]; v[k] += d * Math.min(1, dt * 4); far = Math.max(far, Math.abs(d)); } if (far < .01) this.goal = null; }
    this.render();
  }
  render() {
    const v = this.view, k = this.panes.length, w = this.w / k; if (!w) return;
    const gy = this.ground.height(v.x, v.z); this.cam.aspect = w / this.h; this.cam.updateProjectionMatrix();
    this.cam.position.set(v.x + Math.sin(v.tilt) * Math.sin(v.turn) * v.dist, gy + Math.cos(v.tilt) * v.dist, v.z + Math.sin(v.tilt) * Math.cos(v.turn) * v.dist);
    this.cam.position.y = Math.max(this.cam.position.y, this.ground.height(this.cam.position.x, this.cam.position.z) + 1.2); this.cam.lookAt(v.x, gy, v.z);
    this.panes.forEach((p, i) => { p.at(this.step, this.intro); this.gl.setViewport(i * w, 0, w, this.h); this.gl.setScissor(i * w, 0, w, this.h); p.draw(this.gl, this.cam, this.time); this.head(p, i); });
    if (document.activeElement !== this.$("input")) this.$("input").value = this.step;
  }
  head(p, i) {                                                          // title, burned area and wind for one pane
    const s = p.now, key = [p.nowStep, s.burned, Math.round(this.view.turn * 20), p.run.title, this.label].join(); if (this.huds[i].dataset.k === key) return; this.huds[i].dataset.k = key;
    const [sp, from] = s.wind, a = from + 180 + this.view.turn * 180 / Math.PI, t = this.huds[i].firstChild, x = this.huds[i].lastChild; t.textContent = "";
    const b = document.createElement("b"); b.textContent = p.run.title; t.append(b, document.createElement("br"), `${this.label.replace("{t}", s.t)} · ${s.burned} ha burned` + (s.contained ? " · contained" : ""));
    x.innerHTML = `<svg width="34" height="34" viewBox="-17 -17 34 34" aria-hidden="true"><g transform="rotate(${a.toFixed(0)})"><path d="M0-15 8 6 0 1-8 6Z" fill="#4fc3f7"/></g></svg>${sp.toFixed(0)} m/s<br>from ${compass(from)}`;
  }
  still(o) {                                                            // scripts/make_video.py: draw one exact moment
    if (!this.manual) { this.manual = true; this.setLevel(0); } Object.assign(this.view, o.view || {}); if (o.step !== undefined) this.step = o.step; this.time = o.time; this.panes.forEach(p => { p.windSet = o.gentle; }); this.render(); return true;
  }
  dispose() { cancelAnimationFrame(this.raf); this.watch && this.watch.disconnect(); this.sizer && this.sizer.disconnect(); this.panes.forEach(p => p.scene.traverse(o => { o.geometry && o.geometry.dispose(); o.material && o.material.dispose(); })); this.gl && (this.gl.dispose(), this.gl.forceContextLoss()); this.box.remove(); }
}

// ---------------------------------------------------------------- Streamlit calls this on every rerun
const VIEWS = new WeakMap(); globalThis.FireScene = FireScene;
export default function ({ data, parentElement }) {
  let v = VIEWS.get(parentElement); if (!v) { v = new FireScene(parentElement); VIEWS.set(parentElement, v); }
  globalThis.fireScenes = (globalThis.fireScenes || new Set()).add(v);
  v.update(data).catch(e => v.message("The 3D view failed: " + e.message));
  return () => { v.dispose(); globalThis.fireScenes.delete(v); VIEWS.delete(parentElement); };
}
