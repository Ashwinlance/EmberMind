// Vehicles and people for the drone view, built here from simple shapes, in metres (+x = forwards). Generic: no real brand or service.
// Each unit is one mesh per moving part, so the whole fleet costs almost nothing to draw.
const UNIT_SCALE = .01 * 1.6;                                           // 1 cell = 100 m; drawn 1.6 x real size so they stay visible
function meshOf(parts) {                                                // [geometry, colour, gloss (0 matt .. 1 lacquer, 2 = lamp), x, y, z, rotX, rotY, rotZ]
  const P = [], M = [], C = []; for (const [geo, colour, gloss, x = 0, y = 0, z = 0, a = 0, b = 0, c = 0] of parts) { const g = (geo.index ? geo.toNonIndexed() : geo.clone()); g.applyMatrix4(new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), new THREE.Quaternion().setFromEuler(new THREE.Euler(a, b, c)), new THREE.Vector3(1, 1, 1)));
    const k = new THREE.Color(); k.setRGB((colour >> 16 & 255) / 255, (colour >> 8 & 255) / 255, (colour & 255) / 255); P.push(...g.attributes.position.array); M.push(...g.attributes.normal.array); for (let i = 0; i < g.attributes.position.count; i++) C.push(k.r, k.g, k.b, gloss); }
  const o = new THREE.BufferGeometry(); o.setAttribute("position", new THREE.Float32BufferAttribute(P, 3)); o.setAttribute("normal", new THREE.Float32BufferAttribute(M, 3)); o.setAttribute("paint", new THREE.Float32BufferAttribute(C, 4)); return o;
}
const box3 = (a, b, c) => new THREE.BoxGeometry(a, b, c), tube = (r, h, n = 14, r2 = r) => new THREE.CylinderGeometry(r2, r, h, n), ball3 = (r, n = 12) => new THREE.SphereGeometry(r, n, Math.ceil(n * .7));
function solid(points, width, round = .09) {                            // side view -> body with soft edges
  const s = new THREE.Shape(); points.forEach(([x, y], i) => i ? s.lineTo(x, y) : s.moveTo(x, y)); s.closePath(); const g = new THREE.ExtrudeGeometry(s, { depth: width - 2 * round, bevelThickness: round, bevelSize: round, bevelOffset: -round, bevelSegments: 3 }); g.translate(0, 0, -width / 2 + round); return g;
}
function truck() {
  const RED = 0xb01217, GLASS = 0x0b1216, DARK = 0x17191c, STEEL = 0xa9afb4, WHITE = 0xe9e7e0, p = [[box3(7.9, .30, 1.05), DARK, .2, 0, .82, 0],
    [solid([[1.75, .72], [4.05, .72], [4.08, 1.62], [3.72, 2.92], [1.75, 2.98]], 2.38, .13), RED, .9], [solid([[-3.95, .98], [1.55, .98], [1.55, 3.02], [-3.95, 3.02]], 2.42, .08), RED, .8],
    [box3(.06, 1.02, 2.02), GLASS, 1, 3.93, 2.27, 0, 0, 0, .27], [box3(.90, .80, 2.42), GLASS, 1, 2.98, 2.32, 0], [box3(.62, .72, 2.42), GLASS, 1, 2.12, 2.36, 0], [box3(5.9, .17, 2.47), WHITE, .5, -.85, 1.42, 0], [box3(2.25, .17, 2.42), WHITE, .5, 2.85, 1.42, 0],
    [box3(.28, .36, 2.42), STEEL, .7, 4.12, .82, 0], [box3(.06, .34, 1.30), DARK, .3, 4.10, 1.24, 0], [box3(5.3, .06, 2.18), 0x6d7276, .2, -1.2, 3.04, 0], [box3(.42, .10, 1.75), DARK, .4, 2.65, 3.02, 0], [box3(.30, .17, .72), 0x3f78ff, 2, 2.65, 3.13, -.48], [box3(.30, .17, .72), 0xff3a28, 2, 2.65, 3.13, .48]];
  for (const s of [-1, 1]) { p.push([box3(.05, .24, .34), 0xfff3cf, 1, 4.13, 1.10, .86 * s], [box3(.05, .15, .2), 0xff9a20, .8, 4.13, 1.36, .95 * s], [box3(.10, .34, .20), DARK, .6, 3.86, 2.3, 1.36 * s]);
    for (const x of [-3.05, -1.55, -.05]) { p.push([box3(1.28, 1.24, .05), STEEL, .55, x + .3, 2.22, 1.215 * s]); for (let k = 0; k < 7; k++) p.push([box3(1.26, .035, .03), 0x6f757a, .4, x + .3, 1.72 + k * .165, 1.245 * s]); }
    for (const x of [2.98, -1.95, -3.05]) p.push([tube(.53, .34, 20), 0x0d0e0f, .12, x, .53, 1.03 * s, Math.PI / 2], [tube(.29, .36, 16), 0xb9b4a6, .5, x, .53, 1.03 * s, Math.PI / 2], [tube(.10, .42, 8), 0x8e1a1c, .5, x, .53, 1.03 * s, Math.PI / 2]);
    p.push([box3(1.45, .08, .42), DARK, .2, 2.98, 1.12, 1.03 * s], [box3(2.45, .08, .42), DARK, .2, -2.5, 1.10, 1.03 * s], [box3(4.6, .07, .06), STEEL, .7, -1.3, 3.34, .62 * s], [tube(.10, 3.4, 8), 0xc9a637, .3, -1.6, 3.16, 1.0 * s, 0, 0, Math.PI / 2]); }
  for (let k = 0; k < 15; k++) p.push([box3(.045, .045, 1.20), STEEL, .7, -3.5 + k * .315, 3.34, 0]);
  p.push([box3(.06, 1.5, 1.7), 0x3b4046, .4, -3.98, 2.0, 0], [tube(.36, 1.1, 16), 0xc03a24, .3, -3.62, 3.35, 0, Math.PI / 2], [tube(.09, .55, 8), DARK, .6, .9, 3.3, 0], [tube(.085, 1.3, 10, .055), STEEL, .8, 1.35, 3.62, 0, 0, 0, -1.25]);
  return meshOf(p);
}
function person(k) {                                                    // yellow-orange jacket with bright bands, helmet, air bottle; each a little different
  const coat = [0xc9761c, 0xb8641a, 0xcf8a2a][k % 3], dark = 0x23262a, skin = [0x7a5038, 0x93644a, 0x5f3c2a][k % 3], s = .22 + .08 * (k % 3), p = [];
  for (const q of [-1, 1]) p.push([tube(.075, .46, 8, .10), dark, .05, .10 * q * s, .62, .11 * q, 0, 0, .35 * q * s], [tube(.065, .44, 8), dark, .05, .02 * q, .24, .12 * q], [box3(.27, .10, .11), 0x0f1011, .2, .05 + .02 * q, .05, .12 * q], [tube(.05, .36, 8, .068), coat, .05, .13, 1.28, .24 * q, .3 * q, 0, -.8], [tube(.045, .30, 8), coat, .05, .36, 1.13, .19 * q, 0, .35 * q, -1.45], [ball3(.05, 8), dark, .1, .50, 1.12, .14 * q], [tube(.071, .05, 8), 0xe8e4b0, .4, .02 * q, .30, .12 * q]);
  p.push([tube(.17, .60, 12, .205), coat, .05, 0, 1.14, 0, 0, 0, -.06], [tube(.178, .055, 12), 0xe8e4b0, .4, .01, 1.0, 0], [tube(.202, .055, 12), 0xe8e4b0, .4, .015, 1.27, 0], [tube(.06, .1, 8), skin, .1, .02, 1.48, 0], [ball3(.105, 12), skin, .15, .04, 1.60, 0], [ball3(.145, 14), [0xe3b51d, 0xe3b51d, 0xd23a22][k % 3], .7, .02, 1.655, 0], [tube(.185, .03, 14), [0xe3b51d, 0xe3b51d, 0xd23a22][k % 3], .7, .01, 1.63, 0], [tube(.075, .46, 10), 0x6a7075, .5, -.20, 1.20, 0]); return meshOf(p);
}
function buildUnit(kind, mat) {
  const group = new THREE.Group(), o = { group, mat }, add = (geo, to = group) => { const m = new THREE.Mesh(geo, mat); m.renderOrder = 0; to.add(m); return m; };
  if (kind === "drone") { const p = [[solid([[-.28, -.06], [.28, -.06], [.24, .08], [-.24, .08]], .22, .03), 0x24282d, .6], [ball3(.07), 0x060708, 1, .20, -.11, 0], [box3(.05, .03, .05), 0x30ff60, 2, -.29, 0, 0]]; o.rotors = [];
    for (const x of [-.36, .36]) for (const z of [-.36, .36]) { p.push([box3(.50, .035, .045), 0x2b3036, .3, x / 2, .03, z / 2, 0, -Math.atan2(z, x)], [tube(.035, .09, 8), 0x15171a, .4, x, .05, z]); const r = add(meshOf([[box3(.44, .008, .035), 0x50565c, .4]])); r.position.set(x, .11, z); o.rotors.push(r); } add(meshOf(p)); return o; }
  if (kind !== "crew") add(truck()); o.people = Array.from({ length: kind === "crew" ? 6 : 4 }, (_, k) => add(person(k)));
  if (kind !== "crew") { const pts = []; for (let k = 0; k <= 26; k++) { const a = k / 26; pts.push(new THREE.Vector3(4.2 + a * 9.6, .06 + 1.02 * Math.pow(a, 9), Math.sin(a * 8.2) * 1.15 * (1 - a) * (.3 + a) * 2.2 - 1.1 * a)); } o.hose = add(meshOf([[new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 60, .055, 6), 0xb98f2e, .2], [tube(.05, .5, 8, .03), 0x9aa0a4, .8, 13.95, 1.12, -1.1, 0, 0, -1.4]])); }
  return o;
}
