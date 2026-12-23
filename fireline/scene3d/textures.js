// Patterns painted here in code: noiseTextures() = soft patches, fine grain and round clumps that repeat without a seam.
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
  const pat = new Uint8Array(S * S * 4);
  for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) {
    const k = (j * S + i) * 4;
    pat[k] = soft[k / 4] * 255; pat[k + 1] = fine[k / 4] * 255; pat[k + 2] = clump[k / 4] * 255; pat[k + 3] = 255;
  }
  return { pattern: tiled(pat, S) };
}
