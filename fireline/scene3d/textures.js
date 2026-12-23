// Pictures for the Realistic view, all painted here in code: nothing is downloaded and no picture file is needed.
//   noiseTextures()  repeating patterns: soft patches, fine grain, round clumps; and the same as small bumps
//   treeTexture()    8 tiles: broadleaf tree, pine, shrub, burnt trunk (from the side) / the first three from above, grass tuft
//   shadowTexture()  soft shadows of all trees on the ground, lying away from the sun
const THREE = globalThis.THREE;
const rnd = (k, s) => { const v = Math.sin(k * 12.9898 + s * 78.233) * 43758.5453; return v - Math.floor(v); };   // repeatable

function tiled(data, size) {
  const t = new THREE.DataTexture(data, size, size, THREE.RGBAFormat);
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true; t.anisotropy = 8; t.needsUpdate = true; return t;
}
function noiseTextures(S = 256) {
  const layer = (cells, seed) => {                                      // smooth random hills that repeat at the edges
    const v = Float32Array.from({ length: cells * cells }, (_, i) => rnd(i + 1, seed)), out = new Float32Array(S * S);
    for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) {
      const x = i / S * cells, y = j / S * cells, a = Math.floor(x), b = Math.floor(y), a1 = (a + 1) % cells, b1 = (b + 1) % cells;
      let u = x - a, w = y - b; u = u * u * (3 - 2 * u); w = w * w * (3 - 2 * w);
      out[j * S + i] = (v[b * cells + a] * (1 - u) + v[b * cells + a1] * u) * (1 - w) + (v[b1 * cells + a] * (1 - u) + v[b1 * cells + a1] * u) * w;
    } return out;
  };
  const sum = (list, seed) => { const o = new Float32Array(S * S); let W = 0;
    list.forEach(([c, w], k) => { const l = layer(c, seed + k); W += w; for (let i = 0; i < o.length; i++) o[i] += l[i] * w; });
    return o.map(v => Math.min(1, Math.max(0, .5 + (v / W - .5) * 1.5))); };
  const soft = sum([[8, .5], [16, .28], [32, .15], [64, .07]], 1), fine = sum([[32, .4], [64, .35], [128, .25]], 9);
  const C = 16, clump = new Float32Array(S * S);                        // distance to the nearest of 16 x 16 scattered points
  for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) {
    const x = i / S * C, y = j / S * C, a = Math.floor(x), b = Math.floor(y); let d = 9;
    for (let q = -1; q < 2; q++) for (let p = -1; p < 2; p++) {
      const k = ((b + q + C) % C) * C + (a + p + C) % C, dx = a + p + rnd(k, 21) - x, dy = b + q + rnd(k, 22) - y; d = Math.min(d, dx * dx + dy * dy); }
    clump[j * S + i] = Math.max(0, 1 - 1.15 * Math.sqrt(d)) * (.65 + .35 * fine[j * S + i]);
  }
  const pat = new Uint8Array(S * S * 4), bump = new Uint8Array(S * S * 4), at = (h, i, j) => h[((j + S) % S) * S + (i + S) % S];
  for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) {
    const k = (j * S + i) * 4, put = (v, m) => Math.min(255, Math.max(0, 127.5 - v * m));
    pat[k] = soft[k / 4] * 255; pat[k + 1] = fine[k / 4] * 255; pat[k + 2] = clump[k / 4] * 255; pat[k + 3] = 255;
    bump[k] = put(at(fine, i + 1, j) - at(fine, i - 1, j), 420); bump[k + 1] = put(at(fine, i, j + 1) - at(fine, i, j - 1), 420);
    bump[k + 2] = put(at(clump, i + 1, j) - at(clump, i - 1, j), 520); bump[k + 3] = put(at(clump, i, j + 1) - at(clump, i, j - 1), 520);
  }
  return { pattern: tiled(pat, S), bump: tiled(bump, S) };
}

function treeTexture(T = 256) {                                         // red = brightness, green = leaf (1) or wood (0)
  const c = document.createElement("canvas"); c.width = 4 * T; c.height = 2 * T; const g = c.getContext("2d"); let n = 0;
  const R = () => rnd(++n, 5), col = (b, leaf) => `rgb(${Math.round(255 * Math.min(1, Math.max(0, b)))},${leaf ? 255 : 0},0)`;
  const tile = (i, j, f) => { g.save(); g.translate(i * T, j * T); g.scale(T / 256, T / 256); g.beginPath(); g.rect(4, 4, 248, 248); g.clip(); f(); g.restore(); };
  const blob = (x, y, r, b) => { g.fillStyle = col(b, true); g.beginPath(); g.ellipse(x, y, r, r * (.6 + .4 * R()), R() * 3, 0, 7); g.fill(); };
  const line = (x0, y0, x1, y1, w, b, leaf) => { g.strokeStyle = col(b, leaf); g.lineWidth = w; g.lineCap = "round"; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke(); };
  const crown = (cx, cy, rx, ry, count, size, base, gain) => {          // leaf clumps, dark ones first, light ones on top
    for (let k = 0; k < count; k++) { const a = R() * 6.283, r = Math.sqrt(R()), f = k / count, x = cx + Math.cos(a) * r * rx * (1 - .16 * f), y = cy + Math.sin(a) * r * ry * (1 - .16 * f);
      blob(x, y, size * (1.25 - .75 * f) * (.7 + .6 * R()), base + gain * f * (.55 + .45 * (1 - (y - cy + ry) / (2 * ry))) + .26 * (R() - .5)); } };
  tile(0, 0, () => { line(128, 256, 126, 150, 13, .5, false); line(127, 190, 80, 130, 7, .45, false); line(127, 180, 176, 120, 7, .45, false);
    crown(80, 124, 62, 40, 520, 8, .10, .62); crown(180, 116, 60, 44, 520, 8, .10, .62); crown(128, 72, 82, 56, 1100, 8, .10, .84); });
  tile(1, 0, () => { line(128, 256, 128, 20, 8, .45, false);
    for (let k = 0; k < 330; k++) { const f = k / 330, y = 236 - 226 * f, w = (1 - f) * 80 * (.55 + .45 * Math.abs(Math.sin(f * 40))) + 4, s = R() < .5 ? -1 : 1, q = (.35 + .65 * R()) * w;
      line(128 + s * q * .1, y - 5, 128 + s * q, y + 8 + 9 * R(), 7 * (1 - .55 * f), .16 + .5 * R() * (.5 + .5 * f) + .16 * f, true); } });
  tile(2, 0, () => { crown(70, 190, 60, 62, 460, 8, .10, .55); crown(188, 196, 58, 56, 460, 8, .10, .55); crown(130, 150, 78, 92, 900, 8, .10, .74); });
  tile(3, 0, () => { line(128, 256, 126, 40, 13, .5, false); [[200, -52, 60], [176, 58, 62], [140, -44, 52], [116, 40, 50], [84, -26, 40], [66, 22, 34]].forEach(([y, dx, up]) => { line(127, y, 127 + dx, y - up, 5, .5, false); line(127 + dx * .6, y - up * .6, 127 + dx * .75, y - up * 1.15, 3, .5, false); }); });
  tile(0, 1, () => { crown(128, 128, 112, 112, 1500, 9, .10, .82); });
  tile(1, 1, () => { for (let k = 0; k < 420; k++) { const a = R() * 6.283, f = k / 420, r = 112 * (1 - f) * (.72 + .28 * Math.abs(Math.sin(a * 4.5))) + 4; line(128, 128, 128 + Math.cos(a) * r, 128 + Math.sin(a) * r, 5, .14 + .62 * f + .14 * (R() - .5), true); } });
  tile(2, 1, () => { crown(128, 128, 104, 104, 800, 10, .12, .70); });
  tile(3, 1, () => { for (let k = 0; k < 90; k++) { const x = 128 + (R() - .5) * 90, a = (x - 128) / 60 + (R() - .5) * .9, h = 110 + 120 * R(); g.strokeStyle = col(.45 + .5 * R(), true); g.lineWidth = 3.4; g.beginPath(); g.moveTo(x, 252); g.quadraticCurveTo(x + a * h * .25, 252 - h * .7, x + a * h * .75, 252 - h); g.stroke(); } });
  const t = new THREE.CanvasTexture(c); t.flipY = false; t.premultiplyAlpha = true; t.anisotropy = 4; return t;
}

function shadowTexture(trees, half, sun, size = 2048) {
  const c = document.createElement("canvas"), dot = document.createElement("canvas"), k = size / (2 * half); c.width = c.height = size; dot.width = dot.height = 32;
  const d = dot.getContext("2d"), r = d.createRadialGradient(16, 16, 2, 16, 16, 16); r.addColorStop(0, "rgba(0,0,0,.62)"); r.addColorStop(.55, "rgba(0,0,0,.42)"); r.addColorStop(1, "rgba(0,0,0,0)"); d.fillStyle = r; d.fillRect(0, 0, 32, 32);
  const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, size, size); const turn = Math.atan2(-sun.z, -sun.x), flat = 1 / sun.y;
  for (const t of trees) {
    const long = t.h * .5 * flat * Math.hypot(sun.x, sun.z); g.save(); g.translate((t.x + half) * k, (t.z + half) * k); g.rotate(turn);
    g.drawImage(dot, (long * .85 - t.w - long * .55) * k, -t.w * 1.05 * k, (2 * t.w + long * 1.1) * k, t.w * 2.1 * k); g.restore();
  }
  const t = new THREE.CanvasTexture(c); t.flipY = false; t.anisotropy = 4; return t;
}
