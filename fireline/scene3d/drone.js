// Drone view (3D) and satellite view (2D) of the same simulated moment. It only DRAWS; it decides nothing.
// DroneView = the land, the graphics card and the camera. Each run shown beside another is a "pane": an object that inherits
// everything from the DroneView (Object.create) and adds its own fire, units and signs. look_scene.js adds the buttons.
// textures.js: patterns made in code · units3d.js: vehicles and people · drone_shaders.js: colours and movement · this file: puts it together.
// Data: the same package as scene.js (realistic.scene_data) + `look` = the baked CC0 photos (scripts/bake_look.py).
const N = 64, HALF = 32, BURNED = 2, SUPPRESSED = 3, BREAK = 5, BURNING0 = 10;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), lerp = (a, b, t) => a + (b - a) * t, V3 = (...a) => new THREE.Vector3(...a);
const bytes = b64 => Uint8Array.from(atob(b64), c => c.charCodeAt(0));
async function inflate(b64) { return new Uint8Array(await new Response(new Blob([bytes(b64)]).stream().pipeThrough(new DecompressionStream("deflate"))).arrayBuffer()); }
async function picture(url) { const i = new Image(); i.src = url; await i.decode(); return i; }
function pixels(img) { const c = document.createElement("canvas"); c.width = img.width; c.height = img.height; const g = c.getContext("2d", { willReadFrequently: true }); g.drawImage(img, 0, 0); return g.getImageData(0, 0, c.width, c.height); }
function texture(img, more = {}) { const t = new THREE.Texture(img); t.flipY = false; t.anisotropy = 4; t.minFilter = THREE.LinearMipmapLinearFilter; Object.assign(t, more); t.needsUpdate = true; return t; }
function grid(data, n, format, more = {}) { const t = new THREE.DataTexture(data, n, n, format); t.magFilter = t.minFilter = THREE.LinearFilter; t.unpackAlignment = 1; Object.assign(t, more); t.needsUpdate = true; return t; }
async function stack(urls, colour) {                                    // several square photos in one texture
  const im = await Promise.all(urls.map(picture)), S = im[0].width, all = new Uint8Array(S * S * 4 * im.length); im.forEach((i, k) => all.set(pixels(i).data, k * S * S * 4));
  const t = new THREE.DataArrayTexture(all, S, S, im.length); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.anisotropy = 2;
  if (colour) t.colorSpace = THREE.SRGBColorSpace; t.needsUpdate = true; return t;
}
function billows(S = 48) {                                              // 3D pattern for the smoke: round billows that repeat at the edges
  const out = new Uint8Array(S * S * S), sum = new Float32Array(S * S * S);
  [[4, .6], [8, .28], [16, .12]].forEach(([C, w], o) => { const p = Float32Array.from({ length: C * C * C * 3 }, (_, i) => rnd(i + 1, 50 + o)); let k = 0;
    for (let z = 0; z < S; z++) for (let y = 0; y < S; y++) for (let x = 0; x < S; x++, k++) { const X = x / S * C, Y = y / S * C, Z = z / S * C, a = Math.floor(X), b = Math.floor(Y), c = Math.floor(Z); let d = 9;
      for (let i = -1; i < 2; i++) for (let j = -1; j < 2; j++) for (let l = -1; l < 2; l++) { const q = 3 * ((((c + l + C) % C) * C + (b + j + C) % C) * C + (a + i + C) % C), dx = a + i + p[q] - X, dy = b + j + p[q + 1] - Y, dz = c + l + p[q + 2] - Z, e = dx * dx + dy * dy + dz * dz; if (e < d) d = e; }
      sum[k] += w * Math.max(0, 1 - Math.sqrt(d) * 1.05); } });
  let lo = 9, hi = 0; for (const v of sum) { lo = Math.min(lo, v); hi = Math.max(hi, v); } for (let i = 0; i < sum.length; i++) out[i] = 255 * (sum[i] - lo) / (hi - lo);
  const t = new THREE.Data3DTexture(out, S, S, S); t.format = THREE.RedFormat; t.unpackAlignment = 1; t.wrapS = t.wrapT = t.wrapR = THREE.RepeatWrapping; t.magFilter = t.minFilter = THREE.LinearFilter; t.needsUpdate = true; return t;
}
const spline = f => { const g = 1 - f; return [g * g * g / 6, (4 - 6 * f * f + 3 * f * f * f) / 6, (4 - 6 * g * g + 3 * g * g * g) / 6, f * f * f / 6]; };
function smooth(a, n, x, y) {                                           // soft reading of an n x n table at a position in cells (centre of cell 0 = .5)
  x -= .5; y -= .5; const i = Math.floor(x), j = Math.floor(y), u = spline(x - i), v = spline(y - j); let s = 0;
  for (let q = 0; q < 4; q++) for (let p = 0; p < 4; p++) s += a[clamp(j + q - 1, 0, n - 1) * n + clamp(i + p - 1, 0, n - 1)] * u[p] * v[q]; return s;
}

// ---------------------------------------------------------------- the land: heights, soft land cover, plants
class Land {
  static async load(d, look) {
    const g = new Land(), raw = new Uint16Array((await inflate(d.heights)).buffer), n = d.n, S = g.S = 256; g.real = d.real; g.info = look.info;
    let src = Float32Array.from(raw, v => v / 1000); if (!d.real) for (let r = 0; r < 3; r++) src = src.map((_, i) => { const x = i % n, y = i / n | 0, q = (a, b) => src[clamp(y + b, 0, n - 1) * n + clamp(x + a, 0, n - 1)]; return (4 * q(0, 0) + 2 * (q(1, 0) + q(-1, 0) + q(0, 1) + q(0, -1)) + q(1, 1) + q(-1, 1) + q(1, -1) + q(-1, -1)) / 16; });      // heights given per cell: rounded a little, look only
    const H = g.H = new Float32Array(S * S);                                 // decimetres -> cells, true height (not exaggerated)
    for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) H[j * S + i] = smooth(src, n, (i + .5) / S * (n - 1) + .5, (j + .5) / S * (n - 1) + .5);
    g.top = H.reduce((a, b) => Math.max(a, b)); g.noise = noiseTextures(); const pat = g.noise.pattern.image.data, noise = (x, y, c) => pat[(((Math.floor(y * 256) & 255) * 256) + (Math.floor(x * 256) & 255)) * 4 + c] / 255 - .5;
    const veg = bytes(d.veg), where = { 1: 0, 2: 1, 3: 1, 4: 2, 0: 3 }, one = [0, 1, 2, 3].map(k => Float32Array.from(veg, v => where[v] === k ? 1 : 0)), wide = m => m.map((_, i) => { let s = 0; for (let q = -1; q < 2; q++) for (let p = -1; p < 2; p++) s += m[clamp((i / N | 0) + q, 0, 63) * N + clamp(i % N + p, 0, 63)]; return s / 9; }), M = d.real ? one : one.map(wide), C = g.C = 512, cov = g.cover = new Uint8Array(C * C * 4);
    for (let j = 0; j < C; j++) for (let i = 0; i < C; i++) {             // land cover without cell borders: soft, slightly moved, then sharpened again
      const x = i / C, y = j / C, X = (i + .5) / 8 + noise(x * 5, y * 5, 0) * 1.5 + noise(x * 17, y * 17 + .3, 1) * .6, Y = (j + .5) / 8 + noise(x * 5 + .5, y * 5 + .2, 0) * 1.5 + noise(x * 17 + .7, y * 17, 1) * .6;
      const big = noise(x * 2.3 + .2, y * 2.3 + .6, 0) * 1.1 + noise(x * 6 + .1, y * 6, 0) * .7, part = noise(x * 3.1 + .7, y * 3.1 + .1, 0), more = d.real ? [1, 1, 1, .9] : [1.35 - big, .92 + big, 1.05 + part - big * .3, 1.2];      // cells drawn at random have no woods or meadows: group them (look only)
      const w = M.map((m, k) => Math.pow(Math.max(0, smooth(m, N, X, Y) * more[k]), d.real ? 3.2 : 6)), s = w[0] + w[1] + w[2] + w[3] + 1e-6; for (let k = 0; k < 4; k++) cov[(j * C + i) * 4 + k] = 255 * w[k] / s;
    }
    const mirror = { wrapS: THREE.MirroredRepeatWrapping, wrapT: THREE.MirroredRepeatWrapping };
    const F = new Float32Array(S * S * 4); for (let i = 0; i < S * S; i++) F[i * 4] = H[i]; g.heightT = grid(F, S, THREE.RGBAFormat, { ...mirror, type: THREE.FloatType, minFilter: THREE.LinearMipmapLinearFilter, generateMipmaps: true });
    g.coverT = grid(cov, C, THREE.RGBAFormat, { ...mirror, minFilter: THREE.LinearMipmapLinearFilter, generateMipmaps: true });
    const w = await inflate(d.water); g.waterT = grid(w, Math.sqrt(w.length), THREE.RedFormat, mirror); g.photoT = d.real ? texture(await picture(d.photo), { ...mirror, anisotropy: 8 }) : grid(new Uint8Array(4), 1, THREE.RGBAFormat);
    [g.groundT, g.reliefT, g.colourT, g.shapeT, g.sideT, g.flameT, g.skyT] = await Promise.all([stack(look.info.grounds.map((_, k) => look[`ground${k}.jpg`]), true), stack(look.info.grounds.map((_, k) => look[`relief${k}.jpg`])),
      ...["trees_colour.webp", "trees_shape.webp", "trees_side.webp"].map(async f => texture(await picture(look[f]))), picture(look["flames.jpg"]).then(i => texture(i, { generateMipmaps: false, minFilter: THREE.LinearFilter })), picture(look["sky.jpg"]).then(i => texture(i, { wrapS: THREE.RepeatWrapping, generateMipmaps: false, minFilter: THREE.LinearFilter }))]);
    g.noiseT = billows(); g.plant(veg, bytes(d.density)); return g;
  }
  height(x, z) { const S = this.S, u = clamp((x + HALF) / N * S - .5, 0, S - 1.001), v = clamp((z + HALF) / N * S - .5, 0, S - 1.001), i = Math.floor(u), j = Math.floor(v), a = u - i, b = v - j, H = this.H; return lerp(lerp(H[j * S + i], H[j * S + i + 1], a), lerp(H[(j + 1) * S + i], H[(j + 1) * S + i + 1], a), b); }
  plant(veg, fuel) {                                                    // 8 x 8 blocks; each block's plants are in random order, so far blocks can draw fewer
    this.blocks = []; const pat = this.noise.pattern.image.data, noise = (x, y, c) => pat[(((Math.floor(y * 256) & 255) * 256) + (Math.floor(x * 256) & 255)) * 4 + c] / 255 - .5, C = this.C, cov = this.cover, TRY = 74; let total = 0;
    for (let bj = 0; bj < 8; bj++) for (let bi = 0; bi < 8; bi++) { const out = [];
      for (let j = bj * 8; j < bj * 8 + 8; j++) for (let i = bi * 8; i < bi * 8 + 8; i++) for (let k = 0; k < TRY; k++) {
        const s = (j * N + i) * TRY + k, x = i + rnd(s, 4), z = j + rnd(s, 5), p = 4 * (Math.floor(z / N * C) * C + Math.floor(x / N * C)), [gr, wo, sc] = [cov[p] / 255, cov[p + 1] / 255, cov[p + 2] / 255], r = rnd(s, 6), q = rnd(s, 7), big = rnd(s, 8), f = .7 + .3 * fuel[j * N + i] / 255;
        let kind = -1, h = 0; if (r < wo * wo * f) { kind = Math.floor(q * 3.6); h = lerp(.12, .235, Math.pow(big, .8)); if (k % 7 === 0) h *= 1.25; }
        else if (r < wo * wo * f + sc * .5) { kind = this.info.trees + (q > .5 ? 1 : 0); h = lerp(.022, .062, big); if (q > .93) { kind = 1; h = .09 + .06 * big; } }
        else if (r > 1 - gr * .16 * clamp(noise(x / 21, z / 21, 1) * 5 + .25, .04, 1)) { kind = this.info.trees + (q > .5 ? 1 : 0); h = lerp(.014, .045, big * big); if (q > .955) { kind = 1; h = .09 + .06 * big; } }
        if (kind >= 0) out.push([rnd(s, 9), x - HALF, z - HALF, h, rnd(s, 10), kind, rnd(s, 11)]);
      }
      out.sort((a, b) => a[0] - b[0]); total += out.length; const g = new THREE.InstancedBufferGeometry(), at = new Float32Array(out.length * 4), lk = new Float32Array(out.length * 2); out.forEach((t, k) => { at.set(t.slice(1, 5), k * 4); lk.set(t.slice(5), k * 2); });
      g.setAttribute("position", QUAD); g.setIndex([0, 1, 2, 0, 2, 3]); g.setAttribute("at", new THREE.InstancedBufferAttribute(at, 4)); g.setAttribute("look", new THREE.InstancedBufferAttribute(lk, 2)); g.instanceCount = out.length; this.blocks.push({ g, n: out.length, x: bi * 8 - 28, z: bj * 8 - 28 });
    } this.plants = total;
  }
}
const DOTS = 5200, QUAD = new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0]), 3), FLAG = new THREE.BufferAttribute(new Float32Array([-1, 0, 0, 1, 0, 0, 1, 1, 0, -1, 1, 0]), 3);

// ---------------------------------------------------------------- the view
const VIEWS3 = { close: { d: 4.6, tilt: 1.22, off: .75 }, medium: { d: 13, tilt: 1.27, off: .8 }, wide: { d: 40, tilt: 1.2, off: .7 } };
class DroneView {
  constructor() {
    this.canvas = document.createElement("canvas"); this.canvas.tabIndex = 0; this.canvas.setAttribute("aria-label", "Picture of the simulated fire");
    const gl = this.gl = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: false, preserveDrawingBuffer: true, powerPreference: "high-performance" }); gl.autoClear = false; gl.outputColorSpace = THREE.LinearSRGBColorSpace; gl.getContext().getExtension("OES_texture_float_linear");
    this.view = { x: 0, z: 0, d: 13, tilt: 1.1, turn: 0 }; this.map = { x: 0, z: 0, half: 34 }; this.flat = false; this.exact = false; this.smoky = true; this.t = 0; this.step = 0; this.level = 0; this.panes = [];
  }
  target(w, h, more = {}) { const r = new THREE.WebGLRenderTarget(w, h, { depthBuffer: false, type: THREE.HalfFloatType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, ...more }); return r; }
  async open(ground, look) {                                             // everything the panes share
    const land = this.land = await Land.load(ground, look), I = look.info;
    const el = I.light.sun_height * Math.PI / 180, az = 284 * Math.PI / 180, SUN = this.sun = V3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));      // the sun stands where it stands in the sky photo, turned to the west-north-west
    this.sunCam = new THREE.OrthographicCamera(); this.sunAz = az; this.sunEl = [el, 32 * Math.PI / 180];
    const v = x => ({ value: x }), L = I.light, sizes = Array.from({ length: 6 }, (_, k) => { const s = I.size[I.models[k] || I.models[0]]; return V3(s.high, s.wide, s.half); });
    const u = this.u = { heightT: v(land.heightT), coverT: v(land.coverT), patT: v(land.noise.pattern), burnT: v(null), srcT: v(null), dimT: v(null), wetT: v(null), skyT: v(land.skyT), shadowT: v(null), shadowM: v(new THREE.Matrix4()),
      sun: v(SUN), sunC: v(V3(3.9, 3.15, 2.25)), skyC: v(V3(.50, .60, .78)), hazeC: v(V3(.60, .68, .78)), eye: v(V3()), wind: v(new THREE.Vector2()), skyAt: v(new THREE.Vector2(L.sun_turn / 360 - az / (2 * Math.PI), 0)), t: v(0), flat2D: v(0), shadowPx: v(1.1 / 4096), noiseT: v(land.noiseT), drift: v(new THREE.Vector2()), side: v(V3(1, 0, 0)), toEye: v(V3(0, 1, 0)), ortho: v(0), units: v(Array.from({ length: 12 }, () => new THREE.Vector4(99, 99, 0, 0))), grow: v(1), unproj: v(new THREE.Matrix4()) };
    const mat = this.mat = (vertexShader, fragmentShader, more = {}, opt = {}) => new THREE.ShaderMaterial({ vertexShader, fragmentShader, uniforms: { ...u, ...more }, ...opt }), pass = (f, more) => mat(FULL_V, f, more, { depthTest: false, depthWrite: false });
    this.full = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)); this.full.frustumCulled = false; this.fullS = new THREE.Scene(); this.fullS.add(this.full); this.flatCam = new THREE.Camera();
    this.P = { burn: pass(BURN_F, { oldT: v(null), newT: v(null), mixing: v(0) }), src: pass(SRC_F), dim: pass(DIM_F), vol: pass(SMOKE_VOL_F, { depthT: v(null), lo: v(V3()), hi: v(V3()), steps: v(40), thin: v(1), finer: v(1) }), pick: pass(PICK_F, { m: v(null), px: v(new THREE.Vector2()) }), blur: pass(BLUR_F, { m: v(null), px: v(new THREE.Vector2()) }), film: pass(FILM_F, { sceneT: v(null), volT: v(null), glowT: v(null), depthT: v(null), cellT: v(null), layerT: v(null), glowMapT: v(null), show: v(V3()), exact: v(0), smokeOn: v(1), size: v(new THREE.Vector2()) }) };
    const S = this.scene = new THREE.Scene(), add = (g, m, order) => { const o = new THREE.Mesh(g, m); o.frustumCulled = false; o.renderOrder = order; S.add(o); return o; };
    this.ground = add(this.sheet(), mat(LAND_V, LAND_F, { groundT: v(land.groundT), reliefT: v(land.reliefT), photoT: v(land.photoT), waterT: v(land.waterT), photoOn: v(ground.real ? 1 : 0), means: v(I.ground_mean.map(m => V3(...m))) }), 2);
    this.dome = add(new THREE.PlaneGeometry(2, 2), mat(FULL_V, DOME_F, {}, { depthWrite: false, depthFunc: THREE.LessEqualDepth }), 3);
    const wood = { colourT: v(land.colourT), shapeT: v(land.shapeT), sideT: v(land.sideT), sizes: v(sizes) }, place = () => ({ place: v(new THREE.Vector4()), grow: v(1) });
    this.wood = []; for (let tj = -1; tj < 2; tj++) for (let ti = -1; ti < 2; ti++) for (const b of land.blocks) {                 // the map's plants, and mirrored copies on the invented land around it
      const p = place(), m = mat(WOOD_V(false), WOOD_F(false), { ...wood, ...p }, { alphaToCoverage: true, side: THREE.DoubleSide }), o = new THREE.Mesh(b.g.clone(), m); o.geometry.instanceCount = b.n; o.frustumCulled = false; o.renderOrder = 1;
      p.place.value.set(ti * 64, tj * 64, ti ? -1 : 1, tj ? -1 : 1); o.userData = { b, x: ti * 64 + (ti ? -b.x : b.x), z: tj * 64 + (tj ? -b.z : b.z), p, own: !ti && !tj }; S.add(o); this.wood.push(o); }
    this.shadeS = new THREE.Scene(); this.casters = land.blocks.map(b => { const p = place(); p.place.value.set(0, 0, 1, 1); const o = new THREE.Mesh(b.g, mat(WOOD_V(true), WOOD_F(true), { ...wood, ...p, toEye: u.sun, ortho: v(1), side: v(V3(-Math.cos(az), 0, -Math.sin(az))) }, { side: THREE.DoubleSide })); o.frustumCulled = false; this.shadeS.add(o); return o; });
    const gs = new THREE.Mesh(this.ground.geometry, mat(LAND_V, "void main(){ gl_FragColor = vec4(1.); }", {}, { side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1.5, polygonOffsetUnits: 4 })); gs.frustumCulled = false; this.shadeS.add(gs); this.unitShade = mat("void main(){ gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(position, 1.); }", "void main(){ gl_FragColor = vec4(1.); }");
    const inst = (quad, n) => { const g = new THREE.InstancedBufferGeometry(); g.setAttribute("position", quad); g.setIndex([0, 1, 2, 0, 2, 3]); g.setAttribute("at", new THREE.InstancedBufferAttribute(new Float32Array(n * 4), 4)); g.instanceCount = 0; return g; }, blend = { transparent: true, depthWrite: false, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, side: THREE.DoubleSide };
    this.quads = inst; this.fireM = mat(FIRE_V, FIRE_F, { flameT: v(land.flameT), fireSize: v(1) }, blend); this.dotM = mat(DOT_V, DOT_F, {}, blend); this.white = grid(new Uint8Array([255, 255, 255, 255]), 1, THREE.RGBAFormat);
    this.cam = new THREE.PerspectiveCamera(38, 1, .03, 400); this.top = new THREE.OrthographicCamera(-1, 1, 1, -1, 1, 60); return this;
  }
  pane(over, many) {                                                    // one run: its own burn map, shadows, flames, units and signs
    const p = Object.create(this), table = near => grid(new Uint8Array(N * N * 4), N, THREE.RGBAFormat, near ? { magFilter: THREE.NearestFilter, minFilter: THREE.NearestFilter } : {}), mesh = (g, m, order) => { const o = new THREE.Mesh(g, m); o.frustumCulled = false; o.renderOrder = order; p.mine.add(o); return o; };
    Object.assign(p, { over, pins: {}, units: {}, spots: [], hot: [], shown: -1, mixed: undefined, lit: undefined, shadeOld: true, maps: { old: table(), now: table(), cell: table(true), layer: table(), wet: table(), glow: table() }, mine: new THREE.Group() }); p.mine.visible = false; this.scene.add(p.mine);
    const B = many ? 768 : 1024; p.burn = this.target(B, B, { type: THREE.UnsignedByteType, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter }); p.src = this.target(192, 192, { generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter }); p.dim = this.target(144, 144, { type: THREE.UnsignedByteType });
    const SH = many ? 2048 : 4096, dt = new THREE.DepthTexture(SH, SH, THREE.UnsignedIntType); dt.compareFunction = THREE.LessEqualCompare; dt.minFilter = dt.magFilter = THREE.LinearFilter; p.shade = this.target(SH, SH, { depthBuffer: true, depthTexture: dt, type: THREE.UnsignedByteType, format: THREE.RedFormat }); p.SH = SH;
    p.fires = mesh(this.quads(FLAG, 24000), this.fireM, 5); const g = this.quads(QUAD, DOTS); g.setAttribute("col", new THREE.InstancedBufferAttribute(new Float32Array(DOTS * 4), 4)); p.dots = mesh(g, this.dotM, 6); return p;
  }
  setPanes(overs) { this.panes.forEach(p => p.drop()); this.panes = overs.map(o => this.pane(o, overs.length > 1)); }
  drop() { this.scene.remove(this.mine); this.mine.traverse(o => { if (o.geometry) o.geometry.dispose(); }); for (const id in this.units) this.units[id].mat.dispose(); [this.burn, this.src, this.dim, this.shade].forEach(t => { if (t.depthTexture) t.depthTexture.dispose(); t.dispose(); }); for (const k in this.maps) this.maps[k].dispose(); this.over.replaceChildren(); }
  setRun(run) { this.run = run; this.last = run.steps.length - 1; this.shown = -1; this.layerAt = -1; const G = this.maps.glow.image.data; for (let i = 0; i < N * N; i++) for (let k = 0; k < 3; k++) G[i * 4 + k] = run.glow ? run.glow[k * N * N + i] : 0; this.maps.glow.needsUpdate = true; }
  light() {                                                             // drone view: the low sun of the sky photo; satellite view: a higher sun, as satellites pass around midday
    const el = this.sunEl[this.flat ? 1 : 0], SUN = this.sun, u = this.u, sc = this.sunCam, top = this.land.top, up = 46 * Math.sin(el) + 9; SUN.set(Math.sin(this.sunAz) * Math.cos(el), Math.sin(el), -Math.cos(this.sunAz) * Math.cos(el));
    if (this.flat) { u.sunC.value.set(2.75, 2.6, 2.3); u.skyC.value.set(.40, .48, .60); } else { u.sunC.value.set(3.9, 3.15, 2.25); u.skyC.value.set(.50, .60, .78); }
    Object.assign(sc, { left: -46, right: 46, top: up, bottom: -up, near: 1, far: 160 }); sc.position.copy(SUN).multiplyScalar(80); sc.position.y += top / 2; sc.lookAt(0, top / 2, 0); sc.updateMatrixWorld(); sc.updateProjectionMatrix(); u.shadowM.value.multiplyMatrices(sc.projectionMatrix, sc.matrixWorldInverse); this.lit = this.flat; this.shadeOld = true;
  }
  sheet() {                                                             // one net for the whole land: fine over the map, coarse towards the horizon
    const line = []; for (let i = -170; i <= 170; i++) line.push(i * .2); for (let k = 1, x = 34; x < 190; k++) { x += .25 * Math.pow(1.105, k); line.push(x); line.unshift(-x); }
    const n = line.length, p = new Float32Array(n * n * 3), idx = new Uint32Array((n - 1) * (n - 1) * 6); let k = 0; for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { p[k++] = line[i]; k++; p[k++] = line[j]; }
    k = 0; for (let j = 0; j < n - 1; j++) for (let i = 0; i < n - 1; i++) { const a = j * n + i; idx.set([a, a + n, a + 1, a + 1, a + n, a + n + 1], k); k += 6; } const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(p, 3)); g.setIndex(new THREE.BufferAttribute(idx, 1)); return g;
  }
  resize(w = this.fullW, h = this.h) {                                  // all panes are equally wide and share the same quality level
    const k = Math.max(1, this.panes.length), L = this.level; if (!w || !h || !this.P) return; this.fullW = w; this.w = w / k; this.h = h; const r = this.dpr = Math.min(devicePixelRatio || 1, 1.5) * [1, 1, .82, .66, .5, .35][L]; this.gl.setPixelRatio(r); this.gl.setSize(w, h, false); const W = Math.max(8, Math.round(this.w * r)), H = Math.max(8, Math.round(h * r)), low = Math.max(2, Math.sqrt(W * H * k / [130000, 100000, 70000, 40000, 26000, 20000][L]));
    [this.main, this.vol, this.g1, this.g2].forEach(t => { if (t) { if (t.depthTexture) t.depthTexture.dispose(); t.dispose(); } }); const d = new THREE.DepthTexture(W, H, THREE.UnsignedIntType); this.main = this.target(W, H, { depthBuffer: true, depthTexture: d, samples: L ? 2 : 4 }); this.vol = this.target(Math.ceil(W / low), Math.ceil(H / low)); this.g1 = this.target(W >> 2, H >> 2); this.g2 = this.target(W >> 2, H >> 2); this.P.vol.uniforms.steps.value = [64, 52, 42, 32, 26, 22][L]; this.P.vol.uniforms.finer.value = [1.15, 1.4, 1.7, 2.2, 2.6, 2.8][L];
  }
  put(m, to) { this.full.material = m; this.gl.setRenderTarget(to); this.gl.render(this.fullS, this.flatCam); }

  // ---- what the simulation says at this moment -> small tables for the graphics card
  codes(step) { return this.run.codes.subarray(step * N * N, (step + 1) * N * N); }
  table(step, to) { const c = this.codes(step), o = to.image.data; for (let i = 0; i < N * N; i++) { const k = c[i], hot = k >= BURNING0; o[i * 4] = hot || k === BURNED || k === SUPPRESSED ? 255 : 0; o[i * 4 + 1] = hot ? [140, 180, 215, 255][k - BURNING0] : 0; o[i * 4 + 2] = o[i * 4] && k !== SUPPRESSED ? 255 * Math.exp(-Math.max(0, this.run.steps[step].t / 10 - this.since[i]) / 9) : 0; o[i * 4 + 3] = k === BREAK ? 255 : 0; } to.needsUpdate = true; }
  wet(a) {                                                              // cells the units have put out: wet, dark ground (information, so it never fades), steaming most at first
    const c = this.codes(a), next = this.codes(Math.min(a + 1, this.last)), o = this.maps.wet.image.data, now = this.run.steps[a].t / 10; this.steam = [];
    for (let i = 0; i < N * N; i++) { const on = c[i] === SUPPRESSED; o[i * 4] = on || next[i] === SUPPRESSED ? 255 : 0; if (on) this.steam.push([i, Math.max(.35, Math.exp(-(now - this.out[i]) / 8))]); } this.maps.wet.needsUpdate = true;
  }
  tint(a) {                                                             // colour layer (risk, predicted arrival ...): one map, or one per step
    const L = this.run.layers; if (!L) return; const k = Math.min(a, L.length / (N * N) - 1); if (k === this.layerAt) return; this.layerAt = k; const o = this.maps.layer.image.data; for (let i = 0; i < N * N; i++) o[i * 4] = L[k * N * N + i]; this.maps.layer.needsUpdate = true;
  }
  moment(step) {
    const a = clamp(Math.floor(step), 0, this.last), b = Math.min(a + 1, this.last), f = clamp(step - a, 0, 1), s = this.run.steps[a], s2 = this.run.steps[b];
    if (a !== this.shown) { this.shown = a; this.burnKey = null; const T = this.run.steps, now = T[a].t / 10; this.since = new Float32Array(N * N).fill(now); this.out = new Float32Array(N * N).fill(now); for (let k = a; k >= 0; k--) { const c = this.codes(k), at = T[k].t / 10; for (let i = 0; i < N * N; i++) { if (c[i] === BURNED || c[i] === SUPPRESSED || c[i] >= BURNING0) this.since[i] = at; if (c[i] === SUPPRESSED) this.out[i] = at; } } this.table(a, this.maps.old); this.table(b, this.maps.now); this.wet(a);
      const c = this.codes(a), next = this.codes(b), o = this.maps.cell.image.data, C = { [BURNED]: [40, 30, 30], [SUPPRESSED]: [60, 215, 200], [BREAK]: [230, 230, 230], 10: [140, 35, 0], 11: [220, 75, 0], 12: [255, 145, 20], 13: [255, 230, 90] }; for (let i = 0; i < N * N; i++) o.set(C[c[i]] ? [...C[c[i]], 255] : [0, 0, 0, 0], i * 4); this.maps.cell.needsUpdate = true;
      const at = this.fires.geometry.attributes.at, hot = []; for (let i = 0; i < N * N; i++) if (c[i] >= BURNING0 || next[i] >= BURNING0) hot.push(i); const per = Math.min(this.level > 2 ? 50 : 110, Math.floor(24000 / Math.max(hot.length, 1))); let k = 0; this.hot = hot; const J = Array.from({ length: hot.length * per }, (_, q) => q);
      for (const q of J) { const i = hot[q % hot.length], e = Math.floor(q / hot.length), id = i * 97 + e; at.array.set([i % N + rnd(id, 61) * 1.5 - .25 - HALF, Math.floor(i / N) + rnd(id, 62) * 1.5 - .25 - HALF, rnd(id, 63), rnd(id, 64)], k); k += 4; } at.clearUpdateRanges(); at.addUpdateRange(0, k); at.needsUpdate = k > 0; this.fires.geometry.instanceCount = k / 4; this.box(); this.shadeOld = true; }
    this.P.burn.uniforms.mixing.value = f; if (this.mixed === undefined || Math.abs(f - this.mixed) > (this.level > 3 ? .9 : this.level || this.panes.length > 1 ? .45 : .2)) { this.mixed = f; this.shadeOld = true; }
    const [sp, from] = s.wind, q = from * Math.PI / 180, [sp2, from2] = s2.wind, q2 = from2 * Math.PI / 180; this.u.wind.value.set(lerp(-Math.sin(q) * sp, -Math.sin(q2) * sp2, f), lerp(Math.cos(q) * sp, Math.cos(q2) * sp2, f)); this.u.drift.value.copy(this.u.wind.value).multiplyScalar(this.t * .035); this.now = s; this.nowStep = a; this.tint(a); this.place(s, s2, f);
  }
  box() {                                                               // where smoke can be: the burning cells and the land downwind of them
    const lo = V3(99, 0, 99), hi = V3(-99, 0, -99); for (const i of this.hot) { const x = i % N + .5 - HALF, z = Math.floor(i / N) + .5 - HALF; lo.x = Math.min(lo.x, x); hi.x = Math.max(hi.x, x); lo.z = Math.min(lo.z, z); hi.z = Math.max(hi.z, z); }
    const w = this.run.steps[this.shown].wind, q = w[1] * Math.PI / 180, D = .20 * Math.sqrt(w[0]) * Math.pow(9, 1.45), dx = -Math.sin(q) * D, dz = Math.cos(q) * D; this.lo = V3(Math.max(-90, Math.min(lo.x, lo.x + dx) - 3), 0, Math.max(-90, Math.min(lo.z, lo.z + dz) - 3)); this.hi = V3(Math.min(90, Math.max(hi.x, hi.x + dx) + 3), this.land.top + 9, Math.min(90, Math.max(hi.z, hi.z + dz) + 3)); if (!this.hot.length) this.hi.set(-99, -99, -99);
  }

  // ---- vehicles, crews, water, dust, sparks
  place(s, s2, f) {
    const L = this.land, D = []; this.t0 = this.t; const slot = this.u.units.value; slot.forEach(v => v.set(99, 99, 0, 0)); this.dotsNow = D; this.spots = [];
    s.units.forEach((q, i) => {
      const [id, kind, r0, c0, down] = q, n = s2.units[i] || q, r = lerp(r0, n[2], f), c = lerp(c0, n[3], f), x = c + .5 - HALF, z = r + .5 - HALF, y = L.height(x, z), dx = n[3] - c0, dz = n[2] - r0, act = (f > .02 ? n : q)[5], moving = Math.hypot(dx, dz) > .05 && !down && !act;
      let o = this.units[id]; if (!o) { o = this.units[id] = buildUnit(kind, this.mat(UNIT_V, UNIT_F, { down: { value: 0 } })); this.mine.add(o.group); }
      o.mat.uniforms.down.value = down ? 1 : 0; let to = o.turn || 0; if (moving) to = Math.atan2(-dz, dx); else if (act) to = Math.atan2(-(act[1] - r), act[2] - c); o.turn = to; const g = o.group; g.position.set(x, y + (kind === "drone" ? 1.1 : 0), z);
      const n0 = V3(L.height(x - .1, z) - L.height(x + .1, z), .2, L.height(x, z - .1) - L.height(x, z + .1)).normalize(); g.quaternion.setFromUnitVectors(V3(0, 1, 0), kind === "drone" ? V3(0, 1, 0) : n0).multiply(new THREE.Quaternion().setFromAxisAngle(V3(0, 1, 0), to)); g.scale.setScalar(UNIT_SCALE * (kind === "drone" ? 5 : 1)); if (o.rotors) o.rotors.forEach(p => { p.rotation.y = this.t * 40; });
      if (i < 12) slot[i].set(x, z, kind === "drone" ? 0 : act ? .30 : .17, 0); this.spots.push({ id, kind, down, p: V3(x, y + (kind === "drone" ? 1.2 : .10), z), act });
      const crew = o.people; if (crew) { const aim = act && !down; crew.forEach((m, k) => { const a = k / crew.length * 6.28 + i, R = aim ? 13 + 2.2 * k : 5.2 + (k % 3); m.position.set(aim ? R : Math.cos(a) * R * .9 - 2, 0, aim ? (k % 2 ? 1.1 : -1.1) * (1 + .3 * k) : Math.sin(a) * R * .75); m.rotation.y = aim ? 0 : a * 2.3; m.visible = !moving; }); if (o.hose) o.hose.visible = aim && act[0] === 1; }
      if (moving && kind !== "drone" && !this.flat) for (let k = 0; k < 26; k++) { const a = (k / 26 + this.t * .22) % 1, e = rnd(k, 71) - .5; D.push([x - Math.cos(to) * (.07 + a * .55) + e * .10 * a, y + .012 + a * .06, z + Math.sin(to) * (.07 + a * .55) + (rnd(k, 72) - .5) * .12 * a, .016 + a * .085, .50, .40, .30, .20 * (1 - a) * Math.min(1, a * 6)]); }
      if (act && !down && !this.flat) { const tx = act[2] + .5 - HALF, tz = act[1] + .5 - HALF, d = Math.hypot(tx - x, tz - z) || .01, ux = (tx - x) / d, uz = (tz - z) / d, sx = x + ux * .30, sz = z + uz * .30, sy = L.height(sx, sz) + .028, reach = clamp(d - .3, .28, .62), ey = L.height(sx + ux * reach, sz + uz * reach) + .02;
        if (act[0] === 1) for (let k = 0; k < 520; k++) { const a = Math.pow(((k + rnd(k, 73)) / 520 + this.t * .72) % 1, 1.25), w = .0012 + a * a * .058, e = [rnd(k, 74) - .5, rnd(k, 75) - .5, rnd(k, 76) - .5]; D.push([sx + ux * reach * a + e[0] * w * 2, lerp(sy, ey, a) + .30 * a * (1 - a) + e[1] * w * 2, sz + uz * reach * a + e[2] * w * 2, (.0036 + a * a * .024) * (.75 + .5 * rnd(k, 80)), .74, .80, .88, lerp(.42, .055, Math.sqrt(a))]); }
        const steam = act[0] === 1 ? [.80, .80, .80, .13] : [.50, .38, .26, .30]; for (let k = 0; k < 34; k++) { const a = (k / 34 + this.t * .16) % 1, X = sx + ux * reach + (rnd(k, 77) - .5) * .2, Z = sz + uz * reach + (rnd(k, 78) - .5) * .2; D.push([X + this.u.wind.value.x * a * .05, ey + a * (act[0] === 1 ? .42 : .12), Z + this.u.wind.value.y * a * .05, .025 + a * .13, steam[0], steam[1], steam[2], steam[3] * (1 - a) * Math.min(1, a * 5)]); } }
    });
    for (const id in this.units) this.units[id].group.visible = !this.flat && s.units.some(q => q[0] === id);
    for (const [r, c, name, kind] of s.labels) { const x = c + .5 - HALF, z = r + .5 - HALF; this.spots.push({ id: "sign " + name, name, kind: kind || (name === "A" ? "fireA" : "fireB"), p: V3(x, L.height(x, z) + .25, z) }); }
    if (this.run.star && s.star) { const x = this.run.star[1] + .5 - HALF, z = this.run.star[0] + .5 - HALF; this.spots.push({ id: "star", name: "★", kind: "star", p: V3(x, L.height(x, z) + .1, z) }); }
    const S = this.steam, each = S.length ? Math.max(1, Math.min(5, Math.floor(1100 / S.length))) : 0; if (!this.exact) for (let q = 0; q < Math.min(S.length, 1100); q++) { const [i, much] = S[q]; for (let k = 0; k < each; k++) { const e = i * 7 + k, a = (this.t * (.05 + .04 * rnd(e, 91)) + rnd(e, 92)) % 1, x = i % N + rnd(e, 93) - HALF, z = Math.floor(i / N) + rnd(e, 94) - HALF, W0 = this.u.wind.value; D.push([x + W0.x * a * .05, L.height(x, z) + .03 + a * .55, z + W0.y * a * .05, .06 + a * .34, .95, .97, 1., .11 * much * (1 - a) * Math.min(1, a * 6)]); } }
    this.fires.visible = !this.exact; const H = this.hot, W = this.u.wind.value; if (H.length && !this.flat) for (let k = 0; k < 130; k++) { const life = 2.2 + 2 * rnd(k, 81), n = Math.floor(this.t / life + rnd(k, 82) * 9), a = (this.t / life + rnd(k, 82) * 9) % 1, i = H[Math.floor(rnd(k * 7 + n, 83) * H.length)], x = i % N + rnd(k + n, 84) - HALF, z = Math.floor(i / N) + rnd(k + n, 85) - HALF, b = 1.8 * (1 - a) * (.5 + .5 * Math.sin(this.t * 20 + k)); D.push([x + W.x * a * .10 + Math.sin(a * 9 + k) * .03, L.height(x, z) + .05 + a * .55, z + W.y * a * .10 + Math.cos(a * 8 + k) * .03, .0042, 4 * b, 1.4 * b, .25 * b, -1]); }
    const g = this.dots.geometry, A = g.attributes.at, C = g.attributes.col, m = Math.min(D.length, DOTS); for (let k = 0; k < m; k++) { const d = D[k]; for (let q = 0; q < 4; q++) { A.array[k * 4 + q] = d[q]; C.array[k * 4 + q] = d[q + 4]; } } A.needsUpdate = C.needsUpdate = true; g.instanceCount = m;
  }

  // ---- camera
  fireAt() { const H = this.hot && this.hot.length ? this.hot : [N * HALF + HALF]; const x = H.reduce((s, i) => s + i % N, 0) / H.length, z = H.reduce((s, i) => s + Math.floor(i / N), 0) / H.length; return [x + .5 - HALF, z + .5 - HALF]; }
  front() {                                                             // a place on the burning edge: for the close camera
    const [cx, cz] = this.fireAt(), c = this.codes(Math.max(this.shown, 0)); let best = [cx, cz], s = -1e9; for (const i of this.hot || []) { const x = i % N, z = Math.floor(i / N); if (c[i] < BURNING0 || x < 5 || z < 5 || x > 58 || z > 58) continue; let hot = 0; for (let q = -2; q < 3; q++) for (let p = -2; p < 3; p++) hot += c[i + q * N + p] >= BURNING0 ? 1 : 0; const v = hot + (z - cz - HALF) * .12; if (v > s) { s = v; best = [x + .5 - HALF, z + .5 - HALF]; } } return best;
  }
  inPicture(v, o) {                                                     // a place for the camera: how well are the units and the fire seen from there?
    const y = this.land.height(v.x, v.z) + .1, c = this.trial = this.trial || new THREE.PerspectiveCamera(38, 1, .03, 400); c.aspect = this.w / this.h; c.position.set(v.x + Math.sin(v.tilt) * Math.sin(v.turn) * v.d, y + Math.cos(v.tilt) * v.d, v.z + Math.sin(v.tilt) * Math.cos(v.turn) * v.d); c.position.y = Math.max(c.position.y, this.land.height(c.position.x, c.position.z) + .35); c.lookAt(v.x, y, v.z); c.updateMatrixWorld(); c.updateProjectionMatrix();
    const q = o.clone().project(c); if (Math.abs(q.x) > .86 || q.y > .72 || q.y < -.55 || q.z > 1) return 0; for (let k = 1; k < 14; k++) { const m = c.position.clone().lerp(o, k / 14); if (this.land.height(m.x, m.z) > m.y + .02) return 0; } return 1;
  }
  edge(i) { const c = this.codes(Math.max(this.shown, 0)), x = i % N, z = Math.floor(i / N); return x > 0 && z > 0 && x < 63 && z < 63 && [i - 1, i + 1, i - N, i + N].some(k => c[k] === 0); }
  frame(name) {                                                         // the camera for a preset: it stands upwind, a little to the side, never in the smoke
    if (this.shown < 0) this.moment(this.step); const v = VIEWS3[name] || VIEWS3.close, w = this.u.wind.value, narrow = Math.max(1, 1.5 * this.h / this.w), up = Math.atan2(-w.x, -w.y), crew = this.spots.filter(s => "act" in s && s.kind !== "drone" && !s.down);
    if (name === "unit" && this.spots.some(s => "act" in s)) { const s = crew.find(s => s.act) || crew[0] || this.spots[0], a = s.act ? Math.atan2(s.act[2] + .5 - HALF - s.p.x, s.act[1] + .5 - HALF - s.p.z) : 0; return { x: s.p.x + Math.sin(a) * .3, z: s.p.z + Math.cos(a) * .3, d: 1.05 * narrow, tilt: 1.3, turn: a + 2.3 }; }
    if (name === "wide") {                                               // the whole fire: near for a small one, far for a big one
      let a = 64, b = 0, e = 64, f = 0; for (const p of this.panes) { const c = p.codes(Math.max(p.shown, 0)); for (let i = 0; i < N * N; i++) if (c[i] === BURNED || c[i] === SUPPRESSED || c[i] >= BURNING0) { const X = i % N, Z = Math.floor(i / N); a = Math.min(a, X); b = Math.max(b, X + 1); e = Math.min(e, Z); f = Math.max(f, Z + 1); } }
      if (a > b) return { x: 0, z: 0, turn: up + v.off, d: v.d, tilt: v.tilt }; const big = Math.max(b - a, f - e), far = clamp((big + 5) * 1.75, 13, 44), mid = clamp(big / 40, 0, .5); return { x: ((a + b) / 2 - HALF) * (1 - mid), z: ((e + f) / 2 - HALF) * (1 - mid), turn: up + v.off, d: far * narrow, tilt: v.tilt }; }
    const [x, z] = name === "medium" ? this.fireAt() : this.front(), all = name === "medium" ? this.panes.map(p => p.targets()).filter(t => t.crew.length) : []; if (!all.some(t => t.rim.length)) return { x, z, turn: up + v.off, d: v.d * (name === "close" ? 1 : narrow), tilt: v.tilt };
    let best = null, top = -1e9; for (const { crew, rim } of all) if (rim.length) for (const s of crew) { let near = rim[0]; for (const p of rim) if (p.distanceTo(s.p) < near.distanceTo(s.p)) near = p; const k = 1 - Math.min(.5, 3.5 / (near.distanceTo(s.p) + .01)), X = lerp(s.p.x, near.x, k), Z = lerp(s.p.z, near.z, k);      // look between a unit and its nearest flames, never far from the flames
      for (const off of [.8, -.8, .35, -.35, 1.25, -1.25]) for (const d of [8, 11.5, 15, 20]) { const t = { x: X, z: Z, turn: up + off, d: d * Math.sqrt(narrow), tilt: 1.2 }; let score = (s.act ? .3 : 0) - d * .10 - (1 - Math.cos(t.turn - this.view.turn)) * .25;
        for (const g of all) { const units = g.crew.reduce((n, q) => n + this.inPicture(t, q.p), 0), fire = g.rim.reduce((n, q) => n + this.inPicture(t, q), 0) / Math.max(1, g.rim.length); score += ((units ? 3 : 0) + units * .35 + (fire ? 4 : 0) + fire * 2.2) / all.length; }      // side by side: a unit and flames in every map, if one camera can do it
        if (score > top) { top = score; best = t; } } }
    return best;
  }
  targets() {                                                           // what a medium shot should show: the working units and points along the fire front
    const rim = this.hot.filter(i => this.edge(i)), few = this.panes.length > 1 ? 12 : 24; return { crew: this.spots.filter(s => "act" in s && s.kind !== "drone" && !s.down), rim: rim.filter((_, k) => k % Math.ceil(rim.length / few) === 0).map(i => { const X = i % N + .5 - HALF, Z = Math.floor(i / N) + .5 - HALF; return V3(X, this.land.height(X, Z) + .1, Z); }) };
  }
  lookAtFire(name) { Object.assign(this.view, this.frame(name)); }
  fit() { const a = this.w / this.h, bar = clamp(this.bar || 0, 0, this.h / 3); return { half: 33.2 * Math.max(1 / (1 - bar / this.h), 1 / a), x: 0, z: 33.2 * bar / this.h }; }      // the whole map above the buttons
  aim() {
    const u = this.u, v = this.view, L = this.land; let cam; if (this.flat) { const m = this.map, a = this.w / this.h; cam = this.top; Object.assign(cam, { left: -m.half * a, right: m.half * a, top: m.half, bottom: -m.half }); cam.position.set(m.x, 40, m.z); cam.up.set(0, 0, -1); cam.lookAt(m.x, 0, m.z); u.toEye.value.set(0, 1, 0); }
    else { cam = this.cam; cam.aspect = this.w / this.h; const y = L.height(v.x, v.z) + .1; cam.position.set(v.x + Math.sin(v.tilt) * Math.sin(v.turn) * v.d, y + Math.cos(v.tilt) * v.d, v.z + Math.sin(v.tilt) * Math.cos(v.turn) * v.d); cam.position.y = Math.max(cam.position.y, L.height(cam.position.x, cam.position.z) + .35); cam.lookAt(v.x, y, v.z); u.toEye.value.copy(cam.position).sub(V3(v.x, y, v.z)).normalize(); }
    cam.updateMatrixWorld(); cam.updateProjectionMatrix(); u.eye.value.copy(cam.position); u.side.value.setFromMatrixColumn(cam.matrixWorld, 0); u.ortho.value = u.flat2D.value = this.flat ? 1 : 0; u.unproj.value.multiplyMatrices(cam.matrixWorld, cam.projectionMatrixInverse);
    const fr = new THREE.Frustum().setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse)), ball = new THREE.Sphere(V3(), 7.2), much = [1, .72, .6, .42, .3, .25][this.level]; let n = 0;
    for (const o of this.wood) { const d = o.userData; ball.center.set(d.x, L.height(d.own ? d.x : -(d.x - Math.sign(d.x) * 64 * (Math.abs(d.x) > HALF ? 1 : 0)), d.z), d.z); const far = this.flat ? Math.min(this.map.half * 1.15, 40) : Math.max(0, ball.center.distanceTo(cam.position) - 6), share = clamp(17 / (far + 1), .16, 1) * much; o.visible = fr.intersectsSphere(ball) && far < 62 && (!this.flat || d.own || this.map.half > 25);
      if (o.visible) { o.geometry.instanceCount = Math.round(d.b.n * share); d.p.grow.value = Math.pow(share, -.36); n += o.geometry.instanceCount; } } this.drawn = n; return cam;
  }

  // ---- quality: "Auto" draws less when this computer is too slow and more when there is time left; the simulated steps never change
  setLevel(n) { this.level = n; this.calm = 0; this.panes.forEach(p => { p.shown = -1; }); this.resize(); }
  adapt(dt) { this.calm = (this.calm || 0) + dt; if (this.calm < 1.2) { this.slow = 0; return; } this.slow = this.slow ? lerp(this.slow, dt, .06) : dt; this.fps = 1 / this.slow; if (!this.auto || this.calm < 2.5) return;
    if (this.slow > .036 && this.level < 5) { this.tooSlow = this.level; this.setLevel(this.level + 1); } else if (this.slow < .0185 && this.level > 0 && this.level - 1 !== this.tooSlow) this.setLevel(this.level - 1); }

  // ---- one picture
  render() { if (this.main) this.panes.forEach((p, i) => p.draw(i)); }
  draw(i) {
    const gl = this.gl, P = this.P, u = this.u, M = this.maps, set = (m, o) => { for (const k in o) m.uniforms[k].value = o[k]; return m; }, smoke = () => this.hot.length > 0 && !this.exact && this.smoky;
    this.panes.forEach(p => { p.mine.visible = p === this; }); u.t.value = this.t; u.burnT.value = this.burn.texture; u.srcT.value = this.src.texture; u.wetT.value = M.wet; u.shadowT.value = this.shade.depthTexture; u.shadowPx.value = 1.1 / this.SH; set(P.burn, { oldT: M.old, newT: M.now });
    if (this.lit !== this.flat) this.light(); this.moment(this.step); const cam = this.aim(), fine = this.level > 3 ? 5 : this.level ? 12 : 60, key = Math.round(P.burn.uniforms.mixing.value * fine); this.odd = !this.odd;
    if (key !== this.burnKey) { this.burnKey = key; this.put(P.burn, this.burn); this.put(P.src, this.src); }      // only when the fire has moved
    if (this.shadeOld) { this.shadeOld = false; gl.setRenderTarget(this.shade); gl.clear(); gl.render(this.shadeS, this.sunCam); } if (smoke()) { if (this.odd || !this.level || !this.dimmed) { u.dimT.value = null; this.put(P.dim, this.dim); this.dimmed = true; } u.dimT.value = this.dim.texture; } else u.dimT.value = this.white;
    this.fireM.uniforms.fireSize.value = this.flat ? 1.9 : 1 + clamp((this.view.d - 12) / 40, 0, .6);
    gl.setRenderTarget(this.main); gl.clear(); gl.render(this.scene, cam); P.vol.uniforms.lo.value.copy(this.lo); P.vol.uniforms.hi.value.copy(this.hi);
    if (smoke()) this.put(set(P.vol, { depthT: this.main.depthTexture, thin: this.flat ? .42 : lerp(.28, .85, clamp((this.view.d - 12) / 26, 0, 1)) }), this.vol);      // thinner when close, so the fire front stays visible
    const w = this.g1.width, h = this.g1.height; P.pick.uniforms.px.value.set(1 / this.main.width, 1 / this.main.height); this.put(set(P.pick, { m: this.main.texture }), this.g1); P.blur.uniforms.px.value.set(1 / w, 0); this.put(set(P.blur, { m: this.g1.texture }), this.g2); P.blur.uniforms.px.value.set(0, 1 / h); this.put(set(P.blur, { m: this.g2.texture }), this.g1);
    P.film.uniforms.size.value.set(this.vol.width, this.vol.height); P.film.uniforms.show.value.set(this.run.layers ? 1 : 0, this.run.glow ? 1 : 0, this.realFire ? 1 : 0); gl.setViewport(i * this.w, 0, this.w, this.h); this.put(set(P.film, { sceneT: this.main.texture, volT: this.vol.texture, glowT: this.g1.texture, depthT: this.main.depthTexture, cellT: M.cell, layerT: M.layer, glowMapT: M.glow, exact: this.exact ? 1 : 0, smokeOn: smoke() ? 1 : 0 }), null); this.pin(cam);
  }
  pin(cam) {                                                            // small clean signs, always sharp because they are normal page text
    const seen = new Set(), taken = []; for (const s of this.spots) { const p = s.p.clone().project(cam); if (Math.abs(p.x) > 1 || Math.abs(p.y) > 1 || p.z > 1) continue; seen.add(s.id); let e = this.pins[s.id]; if (!e) { e = this.pins[s.id] = document.createElement("div"); this.over.append(e); }
      const key = [s.kind, s.down, this.flat, !!s.act].join(); if (e.dataset.k !== key) { e.dataset.k = key; const c = s.down ? "#8a8f96" : { engine: "#1f6fd1", team: "#1f6fd1", crew: "#d98200", drone: "#8a22c4", fireA: "#96140a", fireB: "#be3c00", star: "#c79a00", tower: "#8a6d00" }[s.kind]; e.className = this.flat ? "pin2" : "pin3"; e.style.setProperty("--c", c); e.innerHTML = `<i>${ICONS[s.kind]}</i><b></b>`; e.lastChild.textContent = (s.name || s.id) + (s.down ? " ✕ DOWN" : ""); }
      let x = (p.x * .5 + .5) * this.w, y = (.5 - p.y * .5) * this.h; if (!this.flat) { for (let k = 0; k < 8 && taken.some(q => Math.abs(q[0] - x) < 58 && Math.abs(q[1] - y) < 21); k++) y -= 22; taken.push([x, y]); } e.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; e.style.display = ""; }
    for (const id in this.pins) if (!seen.has(id)) this.pins[id].style.display = "none";
  }
}
const ICONS = { team: `<svg viewBox="0 0 20 20"><path fill="#fff" d="M2 6h9v7H2zM12 8h3.6L18 10.6V13h-6z"/><circle cx="5.5" cy="14" r="1.9" fill="#fff"/><circle cx="14.4" cy="14" r="1.9" fill="#fff"/></svg>`, crew: `<svg viewBox="0 0 20 20"><circle cx="10" cy="6" r="3.2" fill="#fff"/><path fill="#fff" d="M4 17c0-4 2.500-6.500 6-6.500s6 2.500 6 6.500z"/></svg>`, drone: `<svg viewBox="0 0 20 20" stroke="#fff" stroke-width="1.8" fill="none"><path d="m5 5 10 10M15 5 5 15"/><circle cx="4.500" cy="4.500" r="2.200"/><circle cx="15.500" cy="4.500" r="2.200"/><circle cx="4.500" cy="15.500" r="2.200"/><circle cx="15.500" cy="15.500" r="2.200"/></svg>` }; ICONS.engine = ICONS.team;
ICONS.fireA = ICONS.fireB = `<svg viewBox="0 0 20 20"><path fill="#fff" d="M10 1.500c.6 3.500 5 5.500 5 10.500a5 5 0 0 1-10 0c0-2 1-3.200 2-4.200.3 1.500 1 2.200 1.800 2.200C9.500 8 8.500 5 10 1.500z"/></svg>`; ICONS.star = `<svg viewBox="0 0 20 20"><path fill="#fff" d="m10 2 2.400 5.200 5.600.6-4.200 3.800 1.200 5.600-5-2.900-5 2.900 1.200-5.600L2 7.800l5.600-.6z"/></svg>`; ICONS.tower = `<svg viewBox="0 0 20 20"><path fill="#fff" d="M6 3h8v5h-1l2 9h-2.200l-.5-2.500H7.700L7.200 17H5l2-9H6z"/></svg>`;
const PIN_CSS = `.pin2,.pin3{position:absolute;left:0;top:0;font:600 11px/1 system-ui,sans-serif;color:#fff;white-space:nowrap}.pin2 i,.pin3 i{display:inline-block;background:var(--c);vertical-align:middle}.pin2 svg,.pin3 svg{display:block;width:100%;height:100%}
.pin2 i{width:20px;height:20px;border-radius:50%;margin:-10px 0 0 -10px;border:1.5px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,.6);padding:1.5px;box-sizing:border-box;transform:translateY(-1px)}.pin2 b{margin-left:4px;text-shadow:0 0 3px #000,0 0 3px #000;position:relative;top:-5px}
.pin3{padding:0}.pin3::after{content:"";position:absolute;left:0;top:-14px;height:14px;width:1px;background:rgba(255,255,255,.85)}.pin3 i{width:15px;height:15px;border-radius:4px 0 0 4px;padding:1.5px;box-sizing:content-box;position:absolute;left:-1px;top:-32px}.pin3 b{position:absolute;left:17px;top:-32px;background:rgba(14,18,24,.72);padding:3.500px 6px;border-radius:0 4px 4px 0}`;

