// Drone and satellite view: the small programs that run on the graphics card. They only colour what the simulation computed.
// Order of one picture: burn map -> smoke source -> smoke shadow -> tree and hill shadows -> scene -> smoke -> glow -> film look.
// World units: 1 = one 100 m cell, x = east, z = south, y = up; the map is -32..32. EDGE = burn value at the fire's edge.

const FULL_V = `varying vec2 uv0; void main(){ uv0 = position.xy * .5 + .5; gl_Position = vec4(position.xy, 1., 1.); }`;

// ---------------------------------------------------------------- shared by everything that is drawn in the scene
const COMMON = `
#define EDGE .30
precision highp sampler2DShadow; precision highp sampler3D; precision highp sampler2DArray;
uniform sampler2D heightT, coverT, patT, burnT, srcT, dimT, skyT, wetT; uniform sampler2DShadow shadowT; uniform mat4 shadowM;
uniform vec3 sun, sunC, skyC, hazeC, eye; uniform vec2 wind, skyAt; uniform float t, flat2D, shadowPx;
float inMap(vec2 w){ vec2 a = step(abs(w), vec2(32.)); return a.x * a.y; }
float heightAt(vec2 w){                                       // the map's own hills; mirrored and mixed with invented hills outside it
  float out1 = smoothstep(0., 26., max(abs(w.x), abs(w.y)) - 32.);
  float h = textureLod(heightT, w / 64. + .5, 0.).r; if (out1 > 0.) h += out1 * (textureLod(patT, w / 210. + .13, 0.).r - .42) * 9.; return h; }
vec3 normalAt(vec2 w, float e){ return normalize(vec3(heightAt(w - vec2(e, 0.)) - heightAt(w + vec2(e, 0.)), 2. * e, heightAt(w - vec2(0., e)) - heightAt(w + vec2(0., e)))); }
vec4 burnAt(vec2 w){ return texture(burnT, w / 64. + .5) * inMap(w); }          // how far burnt, how hot, how fresh, firebreak
float wetAt(vec2 w){ vec2 a = texture(patT, w / 13.).rg - .5, b = texture(patT, w / 4.3 + .4).gr - .5; return smoothstep(.30, .62, texture(wetT, (w + a * 1.2 + b * .7) / 64. + .5).r) * inMap(w); }          // ground the units have put out
float dither(vec2 p){ return fract(52.9829189 * fract(dot(p, vec2(.06711056, .00583715)))); }
float sunlight(vec3 p, vec2 px){                               // soft shadows of hills and trees, and the light shade of the smoke
  vec3 s = (shadowM * vec4(p, 1.)).xyz * .5 + .5; float lit = 1.;
  if (all(greaterThan(s.xy, vec2(.002))) && all(lessThan(s.xy, vec2(.998)))) { float a = dither(px) * 6.283, c = cos(a), q = sin(a); lit = 0.;
    for (int i = 0; i < 4; i++) { vec2 o = vec2(i < 2 ? -.7 : .7, (i & 1) == 0 ? -.7 : .7) * (i == 0 || i == 3 ? 1. : .5); lit += texture(shadowT, vec3(s.xy + mat2(c, q, -q, c) * o * shadowPx * vec2(1., 1.6), s.z - .0006)); } lit *= .25; }
  return lit * mix(1., texture(dimT, p.xz / 96. + .5).r, .8); }
vec3 firelight(vec3 p){                                        // warm, flickering light close to the flames
  vec2 u = p.xz / 96. + .5; float a = textureLod(srcT, u, .6).r + .7 * textureLod(srcT, u, 2.2).r;
  float f = .7 + .6 * textureLod(patT, p.xz / 5. + vec2(t * .31, -t * .23), 0.).g; return vec3(1., .36, .09) * a * f * 2.1; }
vec3 skyColour(vec3 d){ float el = asin(clamp(d.y, 0., 1.)) / 1.5708, az = atan(d.x, -d.z) / 6.28318; return pow(texture(skyT, vec2(az + skyAt.x, 1. - max(el, .004))).rgb, vec3(2.2)) * 2.; }
vec3 haze(vec3 c, vec3 p){                                     // distance makes everything paler and bluer, warmer towards the sun
  if (flat2D > .5) return mix(c, vec3(.50, .60, .74), .05); vec3 d = p - eye; float l = length(d); d /= l;
  float a = 1. - exp(-l * .0062 * exp(-max(min(p.y, eye.y), 0.) * .05)); float g = pow(max(dot(d, sun), 0.), 6.);
  return mix(c, hazeC * (1. + 1.0 * g * vec3(1., .72, .42)), a); }
`;

// ---------------------------------------------------------------- maps that follow the simulation (drawn once per picture, small)
const SOFT = `vec4 soft(sampler2D m, vec2 p){                  // smooth reading of the 64 x 64 cells: no squares are left
  vec2 q = p - .5, f = fract(q), i = floor(q); vec2 a = (1. - f) * (1. - f) * (1. - f) / 6., b = (4. - 6. * f * f + 3. * f * f * f) / 6., d = f * f * f / 6., c = 1. - a - b - d;
  vec2 g0 = a + b, g1 = c + d, h0 = (i - .5 + b / g0) / 64., h1 = (i + 1.5 + d / g1) / 64.;
  return (texture2D(m, vec2(h0.x, h0.y)) * g0.x + texture2D(m, vec2(h1.x, h0.y)) * g1.x) * g0.y + (texture2D(m, vec2(h0.x, h1.y)) * g0.x + texture2D(m, vec2(h1.x, h1.y)) * g1.x) * g1.y; }`;
const BURN_F = `uniform sampler2D oldT, newT, patT; uniform float mixing; varying vec2 uv0; ${SOFT}
vec4 cells(vec2 p){ return mix(soft(oldT, p), soft(newT, p), mixing); }
void main(){ vec2 w = uv0 * 64.; vec2 a = texture2D(patT, w / 13.).rg - .5, b = texture2D(patT, w / 4.3 + .4).gr - .5, c = texture2D(patT, w / 1.5 + .7).gr - .5; vec2 p = w + a * 1.5 + b * .9 + c * .22; vec4 s = cells(p);
  vec4 r = (cells(p + vec2(.95, .35)) + cells(p + vec2(-.35, .95)) + cells(p + vec2(-.95, -.35)) + cells(p + vec2(.35, -.95))) * .25; s.rg = mix(s.rg, r.rg, .62);      // rounds the corners of the cells
  gl_FragColor = vec4(s.r + (texture2D(patT, w / 1.9).g - .5) * .16 * smoothstep(0., .2, s.r), s.g, s.b, cells(w + b * .25).a); }`;
const SRC_F = `uniform sampler2D burnT; varying vec2 uv0;      // where smoke and light come from: the burning edge, a little from fresh ash
void main(){ vec2 u = (uv0 * 96. - 16.) / 64.; if (any(lessThan(u, vec2(0.))) || any(greaterThan(u, vec2(1.)))) { gl_FragColor = vec4(0.); return; }
  vec4 b = textureLod(burnT, u, 1.5); float edge = smoothstep(.10, .32, b.r) * (1. - smoothstep(.55, 1., b.r)); gl_FragColor = vec4(clamp(b.g * (.25 + 1.1 * edge) + b.b * .012 * b.r, 0., 1.)); }`;

// The smoke is a real volume: every point looks up which fire edge the wind has carried its smoke from.
const PLUME = `uniform sampler3D noiseT; uniform vec2 drift;
float plume(vec3 p, out float low){                          // how much smoke the wind has brought here (soft, without billows)
  low = max(p.y - textureLod(heightT, p.xz / 64. + .5, 3.).r, 0.); float U = length(wind) + .01, D = .20 * sqrt(U) * pow(low, 1.45);
  vec2 bend = (textureLod(patT, p.xz / 19. + vec2(low * .05 - t * .006, low * .09), 3.5).rg - .5) * min(low, 4.) * 1.5, back = p.xz - wind / U * D + bend;
  float r = .30 + .27 * low, gap = textureLod(patT, back / 24. + vec2(low * .06 - t * .008, t * .003), 3.).r;
  return textureLod(srcT, back / 96. + .5, log2(r * 2.)).r * smoothstep(.30, .60, gap) * smoothstep(9.5, 3., low) * (.25 + .75 * smoothstep(0., .8, low)); }
float smoke(vec3 p, float c, float low, float near){                    // the same with billows; thinner and wider with height
  float s = .30 / (1. + .16 * low); vec3 q = vec3(p.x - drift.x, p.y - t * .16, p.z - drift.y); float n = texture(noiseT, q * s).r * .62 + texture(noiseT, q * s * 2.7 + .37).r * .30 + (near > .02 ? mix(.45, texture(noiseT, q * s * 7.3 + .71).r, near) : .45) * .13;
  float full = clamp(c * (2.4 + 1.3 * low), 0., 1.); return smoothstep(.98 - full * .82, 1.22 - full * .62, n * 1.5) * full * exp(-low * .24) * 1.9; }`;
const DIM_F = `${COMMON} varying vec2 uv0; ${PLUME} void main(){ vec2 w = uv0 * 96. - 48.; vec3 p = vec3(w.x, textureLod(heightT, w / 64. + .5, 2.).r + .15, w.y); float sum = 0., low, l = .35;
  for (int i = 0; i < 12; i++) { p += sun * l; float c = plume(p, low); if (c > .004) sum += smoke(p, c, low, 0.) * l; l *= 1.16; } gl_FragColor = vec4(exp(-sum * .8)); }`;
const SMOKE_VOL_F = `${COMMON} varying vec2 uv0; ${PLUME} uniform sampler2D depthT; uniform mat4 unproj; uniform vec3 lo, hi; uniform float steps, thin, finer;
vec3 at(vec2 u, float z){ vec4 p = unproj * vec4(u * 2. - 1., z * 2. - 1., 1.); return p.xyz / p.w; }
void main(){ vec3 a = at(uv0, 0.), b = at(uv0, textureLod(depthT, uv0, 0.).r), d = b - a; float len = length(d); d /= len;
  vec3 i0 = (lo - a) / d, i1 = (hi - a) / d, mi = min(i0, i1), ma = max(i0, i1); float n0 = max(max(mi.x, mi.y), max(mi.z, 0.)), n1 = min(min(ma.x, ma.y), min(ma.z, len));
  if (n1 <= n0) { gl_FragColor = vec4(0., 0., 0., 1.); return; }
  float s = n0 + max(.09, n0 * .011) * 2. * dither(gl_FragCoord.xy), T = 1., low, l2, h; vec3 sum = vec3(0.); float mu = dot(d, sun), phase = .62 + .95 * pow(max(mu, 0.), 5.) + .16 * mu * mu;
  for (float i = 0.; i < steps && s < n1; i++) { vec3 p = a + d * s; float c = plume(p, low); h = max(.09, s * .011) * finer * (c > .006 ? 1. : 3.2); h = min(h, n1 - s + .001);
    if (c > .006) { float k = smoke(p, c, low, 1. - smoothstep(5., 15., s)) * smoothstep(0., .12, low + .03) * smoothstep(.5, 3.5, s); if (k > .002) {
      float shade = plume(p + sun * .55, l2) * 1.3 + plume(p + sun * 1.5, l2) * 1.7 + plume(p + sun * 3.2, l2) * 1.6, lit = exp(-shade * 2.4) * .82 + .18 * exp(-shade * .5);
      vec3 col = mix(vec3(.62, .57, .52), vec3(.33, .265, .21), clamp(k * .7 + c * .9 - low * .10, 0., 1.));                      // thin smoke is grey, thick smoke is brown
      vec3 L = sunC * lit * phase * .36 + skyC * (.62 + .22 * clamp(low * .3, 0., 1.)); L += vec3(1., .34, .08) * textureLod(srcT, p.xz / 96. + .5, 1.6).r * exp(-low * 2.3) * 3.4;
      float A = 1. - exp(-k * h * 1.7 * thin); vec3 x = haze(col * L, p); sum += T * A * x; T *= 1. - A; if (T < .02) break; } }
    s += h; }
  gl_FragColor = vec4(sum, T); }`;

// ---------------------------------------------------------------- the ground
const LAND_V = `${COMMON} varying vec3 P; void main(){ P = vec3(position.x, heightAt(position.xz), position.z); gl_Position = projectionMatrix * viewMatrix * vec4(P, 1.); }`;
const LAND_F = `${COMMON} uniform vec3 means[6];
const vec3 tints[5] = vec3[5](vec3(.47, .54, .36), vec3(.44, .62, .46), vec3(.36, .50, .52), vec3(.62, .68, .70), vec3(1.05, 1.15, 1.45));
varying vec3 P; uniform sampler2DArray groundT, reliefT; uniform sampler2D photoT, waterT; uniform float photoOn;
// one photographed ground without a visible repeat: two copies, each moved by a random amount that changes from place to place
void ground(float k, vec2 w, float size, float pick, out vec3 c, out vec3 r){ vec2 u = w / size, dx = dFdx(u), dy = dFdy(u); float l = pick * 8., i = floor(l), f = l - i; vec2 a = sin(vec2(3., 7.) * i) * 7.3, b = sin(vec2(3., 7.) * (i + 1.)) * 7.3;
  float seen = smoothstep(26., 110., 1. / max(max(length(dx), length(dy)), 1e-5)); c = means[int(k)]; r = vec3(.5); if (seen < .01) return;
  vec3 c1 = textureGrad(groundT, vec3(u + a, k), dx, dy).rgb, c2 = textureGrad(groundT, vec3(u + b, k), dx, dy).rgb; f = smoothstep(.2, .8, f - .1 * dot(c1 - c2, vec3(1.))); c = mix(c1, c2, f);
  c = mix(means[int(k)], c, seen); r = mix(r, mix(textureGrad(reliefT, vec3(u + a, k), dx, dy).rgb, textureGrad(reliefT, vec3(u + b, k), dx, dy).rgb, f), seen); }
void main(){ vec2 w = P.xz; float d = flat2D > .5 ? 60. : distance(eye, P); vec4 cov = texture(coverT, w / 64. + .5); vec3 n0 = normalAt(w, .16); if (flat2D > .5) n0 = normalize(n0 * vec3(1.7, 1., 1.7));      // satellite view: hill shading a little stronger
  vec4 A = texture(patT, w / 37.), B = texture(patT, w / 7.3), C = texture(patT, w / 1.7), D = texture(patT, w / .47), E = texture(patT, w / .13 + .3); float steep = 1. - n0.y;
  vec4 burn = burnAt(w); float e = burn.r + (C.g - .5) * .07 + (D.g - .5) * .04, wide = fwidth(e) + .004, burnt = smoothstep(EDGE - .01 - wide, EDGE + .02 + wide, e), island = smoothstep(.80, .88, B.g * .55 + C.r * .5) * (1. - smoothstep(.7, .98, burn.r)); burnt *= 1. - island * .8;
  float W[5]; W[0] = cov.r * (.45 + 1.1 * A.r) + cov.b * .28; W[1] = cov.r * (1.35 - 1.1 * A.r) + cov.g * .12 + cov.b * .22; W[2] = cov.g * 1.15; W[3] = cov.b * (.12 + .5 * B.r) + smoothstep(.78, .95, B.r) * .4; W[4] = cov.a * 1.3 + smoothstep(.10, .24, steep + (B.g - .5) * .12) * 1.1;
  float k1 = 0., k2 = 1., b1 = -1., b2 = -1.; for (int i = 0; i < 5; i++) { float v = W[i] + (fract((i < 2 ? C.g : i < 4 ? C.r : B.g) + float(i) * .37) - .5) * .30; if (v > b1) { b2 = b1; k2 = k1; b1 = v; k1 = float(i); } else if (v > b2) { b2 = v; k2 = float(i); } }
  vec3 c1, r1, c2, r2; float pick = texture(patT, w / 5.7 + .21).r; c1 = means[int(k1)]; r1 = vec3(.5); c2 = means[int(k2)]; r2 = vec3(.5); if (burnt < .97) { ground(k1, w, k1 > 3.5 ? .30 : .085, pick, c1, r1); if (b1 - b2 < .42) ground(k2, w, k2 > 3.5 ? .30 : .085, pick, c2, r2); else c2 = c1; }
  c1 *= tints[int(k1)]; c2 *= tints[int(k2)]; float m = smoothstep(-.22, .22, b1 - b2 + (r1.b - r2.b) * .30); vec3 mean = mix(means[int(k2)] * tints[int(k2)], means[int(k1)] * tints[int(k1)], m), col = mix(c2, c1, m), rel = mix(r2, r1, m);
  col *= .74 + .30 * D.g + .22 * E.g; if (k1 > 3.5) { vec3 far = texture(groundT, vec3(w / 1.9 + B.rg * .3, k1)).rgb / means[4]; col *= mix(vec3(1.), clamp(far, .4, 1.8), .5); }
  col *= .62 + .50 * A.g + .42 * B.r;
  if (photoOn > .5) { vec3 ph = pow(texture(photoT, w / 64. + .5).rgb, vec3(2.2)); ph = mix(vec3(dot(ph, vec3(.3, .59, .11))), ph, .62); ph = mix(col * .8, ph, mix(.45, 1., smoothstep(6., 34., d))); col = ph * mix(vec3(1.), col / max(mean, .02), .45) * 1.15; }
  float canopy = smoothstep(.30, .55, cov.g + (B.b - .3) * .35) * smoothstep(12., 40., d) * (1. - photoOn); col = mix(col, vec3(.030, .046, .017) * (.35 + 1.1 * C.b + .9 * B.b), canopy * .90);                 // forest floor hardly shows from far away
  float scorch = smoothstep(EDGE - .15, EDGE, e) * (1. - burnt); col = mix(col, col * vec3(.62, .43, .28), scorch * .85); float water = texture(waterT, w / 64. + .5).r;
  if (burnt > .01) { vec3 cb, rb; ground(5., w, .065, pick, cb, rb); float ash = smoothstep(.50, .78, B.r * .5 + C.r * .35 + D.g * .2) * (.85 - .5 * burn.b);
    vec3 black = cb * vec3(.24, .265, .30) * (.45 + .55 * D.g + .55 * E.g) + vec3(.004); black = mix(black, vec3(.20, .185, .17) * (.45 + .6 * rb.b + .5 * E.g), ash * .70); black *= .72 + .6 * A.r; float wet = wetAt(w); black = mix(black, vec3(.011, .024, .030) * (.55 + .8 * D.g + .5 * E.g), wet * .94); col = mix(col, black, burnt * (1. - .93 * water)); rel = mix(rel, rb, burnt); }
  float cut = smoothstep(.30, .62, burn.a + (C.g - .5) * .25); col = mix(col, vec3(.30, .20, .125) * (.7 + .6 * D.g), cut * .9);                               // firebreak: bare soil
  float k = .95 * (1. - smoothstep(8., 50., d) * .55); vec3 n = normalize(n0 + vec3((rel.x - .5) * k, 0., -(rel.y - .5) * k) + vec3(C.r - .5, 0., C.g - .5) * .22);
  float s = max(dot(n, sun), 0.) * (n0.y > 0. ? smoothstep(-.02, .10, dot(n0, sun)) : 1.); if (s > 0.) s *= sunlight(P + n0 * .03, gl_FragCoord.xy);
  float ao = mix(1., .52, cov.g * (1. - burnt)) * (.72 + .28 * rel.b); vec3 c = col * (sunC * s + skyC * (.55 + .45 * n.y) * ao + firelight(P));
  if (water > .02) { vec3 v = normalize(eye - P), wn = normalize(vec3((D.r - .5) * .10, 1., (D.g - .5) * .10)); vec3 r = reflect(-v, wn); r.y = abs(r.y); float fr = .03 + .97 * pow(1. - max(dot(v, wn), 0.), 5.); c = mix(c, vec3(.012, .028, .030) + skyColour(r) * fr * .8, smoothstep(.35, .65, water)); }
  if (burnt > .01) { float wet = wetAt(w) * burnt * (1. - water); if (wet > .02) { vec3 v = flat2D > .5 ? vec3(0., 1., 0.) : normalize(eye - P), wn = normalize(n0 + vec3((D.r - .5) * .16, 0., (D.g - .5) * .16)), r = reflect(-v, wn); r.y = abs(r.y); float pool = smoothstep(.42, .62, C.r * .5 + D.g * .3 + B.b * .3);      // wet: the sky shines in it
    vec3 sky = min(skyColour(r), vec3(1.)) * vec3(.62, .86, 1.); c = c * (1. - .35 * wet) + wet * (vec3(.007, .018, .024) * (.5 + pool) + sky * mix(.012, .10, pow(1. - max(dot(v, wn), 0.), 4.)) * (.15 + pool)); } }
  float hot = smoothstep(.10, .45, burn.g), line = exp(-pow((e - EDGE - .03) / max(.028, wide * 1.2), 2.)) * hot, flick = .55 + .9 * texture(patT, w / 1.3 + vec2(t * .19, t * .13)).g;
  float coals = hot * burnt * smoothstep(.66, .92, D.g * .6 + C.g * .45 + .10 * sin(t * 2.3 + D.r * 40.)) * (1. - smoothstep(.45, .95, burn.r));
  c += (vec3(1., .30, .045) * 5.5 * line * smoothstep(.25, .6, flick * (.4 + C.g)) + vec3(1., .22, .03) * 2.4 * coals) * (1. - cut);
  if (flat2D < .5) { float o = max(abs(w.x), abs(w.y)) - 32.; c = mix(c, vec3(1.), .55 * (1. - smoothstep(.02, .035 + 1.2 * fwidth(o), abs(o)))); }                    // the edge of the map: land beyond it is invented
  gl_FragColor = vec4(haze(c, P), 1.); }`;

// ---------------------------------------------------------------- trees and shrubs: photos of CC0 models from 32 directions
const WOOD_V = (shadow) => `${COMMON}
attribute vec4 at; attribute vec2 look; uniform vec4 place; uniform vec3 toEye, side, sizes[6]; uniform vec4 units[12]; uniform float grow, ortho;
varying vec2 q; varying vec3 P, R0, U0, D0, tint; varying vec4 state; flat varying vec2 tileAt; flat varying float kind3; varying float big, soaked;
void main(){ vec2 w = at.xy * place.zw + place.xy; float kind = floor(look.x + .5), r1 = at.w, r2 = look.y; vec3 sz = sizes[int(kind)]; float H = at.z * grow, s = H / sz.x, y = heightAt(w);
  vec4 b = burnAt(w); float burnt = smoothstep(EDGE - .02, EDGE + .03, b.r + (r2 - .5) * .10), bare = step(.11, r1) * step(.5, burnt); if (b.a > .45) s = 0.;
  for (int i = 0; i < 12; i++) if (distance(w, units[i].xy) < units[i].z) s = 0.;                                            // nothing grows through a vehicle
  vec3 c = vec3(w.x, y + H * .5 - .012, w.y), d = ortho > .5 ? toEye : normalize(eye - c); vec2 h = d.xz + .16 * toEye.xz / max(length(toEye.xz), .001) * step(ortho, .5); if (length(h) < .02) h = vec2(-side.z, side.x);
  kind3 = step(2.5, kind); float turn = atan(h.x, h.y), el = degrees(asin(clamp(d.y, -1., 1.))), a = mod(floor((turn - r2 * 6.283) / 6.28318 * 8. + .5 + (r1 - .5) * .3), 8.), j = (r1 - .5) * 8.;
  float row = el < 20. + j ? 0. : el < 45. + j ? 1. : el < 73. + j ? 2. : 3.; tileAt = vec2(a + 8. * mod(kind, 2.), row + 4. * floor(kind / 2.));
  vec3 R = normalize(vec3(cos(turn), 0., -sin(turn))), U = normalize(cross(d, R)); float flip = r2 > .5 ? -1. : 1.; q = vec2(position.x * flip, position.y);
  P = c + (R * position.x + U * position.y) * sz.z * s; R0 = R * flip; U0 = U; D0 = d; big = sz.z * s; vec4 A = texture(patT, w / 23.), B = texture(patT, w / 4.1);
  tint = (kind < 2.5 ? mix(vec3(.62, .86, .50), vec3(.98, .92, .56), r2 * .55 + A.r * .35) : kind < 3.5 ? mix(vec3(1.7, 2.3, 1.2), vec3(2.3, 2.3, 1.2), r2) : mix(vec3(.62, .80, .50), vec3(.86, .82, .50), r2)) * (.62 + .55 * r1 + .35 * B.r);
  soaked = wetAt(w) * burnt; float heat = smoothstep(.1, .5, b.g) * smoothstep(EDGE - .12, EDGE, b.r) * (1. - smoothstep(EDGE + .02, EDGE + .22, b.r)); state = vec4(burnt, bare, heat, smoothstep(EDGE - .13, EDGE - .02, b.r));
  gl_Position = projectionMatrix * viewMatrix * vec4(P, 1.); vec4 near = projectionMatrix * viewMatrix * vec4(P + d * big * ${shadow ? "-.10" : ".38"}, 1.); gl_Position.z = near.z / near.w * gl_Position.w; if (s == 0.) gl_Position = vec4(2., 2., 2., 1.); }`;
const WOOD_F = (shadow) => `${COMMON} uniform sampler2D colourT, shapeT, sideT; varying vec2 q; varying vec3 P, R0, U0, D0, tint; varying vec4 state; flat varying vec2 tileAt; flat varying float kind3; varying float big, soaked;
void main(){ vec2 u = q * .495 + .5; vec2 px = u * 192.; float lod = clamp(.5 * log2(max(dot(dFdx(px), dFdx(px)), dot(dFdy(px), dFdy(px)))) - .35, 0., 4.); vec2 uv = (tileAt + vec2(u.x, 1. - u.y)) / vec2(16., 12.);
  vec3 sh = textureLod(shapeT, uv, lod).rgb; float a = mix(sh.r * (1. + lod * .22), sh.b * .82, state.y);
  ${shadow ? "if (a < .45) discard; gl_FragColor = vec4(1.);" : `a = clamp((a - .42) / max(fwidth(a), .08) + .5, 0., 1.); if (a < .02) discard;
  vec3 col = pow(textureLod(colourT, uv, lod).rgb, vec3(2.2)), sd = textureLod(sideT, uv, lod).rgb; vec2 m = mix(sd.rg, vec2(sd.b, .5), state.y) * 2. - 1.; m.x *= 1.; vec3 nv = vec3(m, sqrt(max(0., 1. - dot(m, m))));
  vec3 n = normalize(R0 * nv.x + U0 * nv.y + D0 * nv.z), ball = normalize(R0 * q.x + U0 * q.y + D0 * .55 + vec3(0., .35, 0.)); n = normalize(mix(n, ball, .55 * (1. - state.y)));
  float up = clamp(q.y * .5 * abs(U0.y) + .5 + D0.y * .3, 0., 1.), open = sh.g; col *= tint; col = mix(col, vec3(dot(col, vec3(.4))) * vec3(.75, .95, .42), .35); col = mix(col, vec3(dot(col, vec3(.4))) * vec3(.98, .64, .40) * (kind3 > .5 ? .45 : 1.), max(state.w * .75, state.x) * (1. - state.y)); col = mix(col, vec3(.013, .011, .010), state.y); col = mix(col, vec3(.016, .040, .050), soaked * .85);
  vec3 S = P + D0 * nv.z * big * .35; float lit = sunlight(S, gl_FragCoord.xy), nl = dot(n, sun), front = max(nl * .85 + .15, 0.), through = pow(max(dot(-D0, sun), 0.) * .5 + .5, 3.) * .55 * (1. - state.y);
  float ao = mix(.30, 1., up) * mix(.45, 1., open); vec3 c = col * (sunC * lit * (front * mix(.55, 1.15, open) + through * vec3(.95, 1.05, .35)) + skyC * ao * (.62 + .38 * n.y) + firelight(P) * (1.15 - .6 * up));
  c += vec3(1., .30, .05) * 1.6 * state.z * smoothstep(.45, .85, texture(patT, P.xz / 1.3 + vec2(t * .21, P.y * .5 - t * .35)).g) * (1. - state.y * .5) * step(.5, flat2D);
  gl_FragColor = vec4(haze(c, P), a);`} }`;

// ---------------------------------------------------------------- flames along the fire's edge
const FIRE_V = `${COMMON} attribute vec4 at; varying vec2 q; varying vec3 how; uniform vec3 side; uniform float fireSize;
float f0(vec2 w){ return textureLod(burnT, w / 64. + .5, 1.).r; }
void main(){ vec2 w = at.xy; float r1 = at.z, r2 = at.w; for (int i = 0; i < 3; i++) { float f = f0(w), e = .13; vec2 g = vec2(f0(w + vec2(e, 0.)) - f0(w - vec2(e, 0.)), f0(w + vec2(0., e)) - f0(w - vec2(0., e))) / (2. * e); vec2 step1 = g * (EDGE + .035 * r1 - f) / max(dot(g, g), .02); w += step1 * min(1., .5 / max(length(step1), .001)); }
  vec4 b = burnAt(w); float on = smoothstep(.10, .35, b.g) * (1. - smoothstep(.05, .10, abs(b.r - EDGE - .02))) * step(distance(w, at.xy), .9) * smoothstep(.4, .9, length(vec2(f0(w + vec2(.2, 0.)) - f0(w - vec2(.2, 0.)), f0(w + vec2(0., .2)) - f0(w - vec2(0., .2)))) * 8.); // all sit on the edge; the burning ground behind it only glows
  float gust = textureLod(patT, w / 3.7 + vec2(t * .035, 0.), 0.).g, wood = textureLod(coverT, w / 64. + .5, 1.).g, k = fract(r1 * 7.31 + r2 * 3.7), H = on * fireSize * mix(.06, .29, k * k) * (.45 + 1.1 * smoothstep(.32, .72, gust)) * (1. + .9 * wood) * (.7 + .5 * b.g); H = 1.12 * H / (1. + 1.7 * H); if (b.a > .4) H = 0.;
  vec3 base = vec3(w.x, heightAt(w) - .012 + wood * .035, w.y), lean = normalize(vec3(wind.x * .085, 1., wind.y * .085)), v = flat2D > .5 ? vec3(0., 1., 0.) : normalize(eye - base), R = normalize(cross(lean, v) + side * .02);
  q = vec2(position.x * .5 + .5, position.y); how = vec3(floor(fract(r1 * 13.7) * 4.), fract(r2 * 9.1) * 48. + t * mix(15., 23., r1), .75 + .5 * r2); vec3 p = base + (R * position.x * .46 + lean * position.y * 1.35) * H * 1.3 + v * .04; gl_Position = H < .004 ? vec4(2., 2., 2., 1.) : projectionMatrix * viewMatrix * vec4(p, 1.); }`;
const FIRE_F = `uniform sampler2D flameT; varying vec2 q; varying vec3 how; float pic(float f){ f = mod(f, 48.); vec2 c = vec2(mod(f, 16.), floor(f / 16.) + how.x * 3.); return texture2D(flameT, (c + vec2(clamp(q.x, .02, .98), 1. - clamp(q.y, .01, .99))) / vec2(16., 12.)).r; }
void main(){ float f = floor(how.y), T = mix(pic(f), pic(f + 1.), how.y - f); T = max(0., T * smoothstep(-.02, .10, q.y) - .07 - q.y * .30) * 2.1 * how.z; if (T < .01) discard;
  vec3 c = vec3(1., .16, .015) * smoothstep(.02, .30, T) * 1.4 + vec3(1., .40, .04) * smoothstep(.20, .62, T) * 1.7 + vec3(1., .74, .28) * smoothstep(.74, 1.2, T) * 3.; gl_FragColor = vec4(c * .55, smoothstep(.02, .35, T) * .62); }`;

// ---------------------------------------------------------------- small soft dots: water, dust, steam, sparks
const DOT_V = `${COMMON} attribute vec4 at, col; varying vec2 q; varying vec4 c; varying vec3 P; void main(){ q = position.xy; c = col; vec4 v = viewMatrix * vec4(at.xyz, 1.); v.xy += position.xy * at.w; P = at.xyz; gl_Position = projectionMatrix * v; }`;
const DOT_F = `${COMMON} varying vec2 q; varying vec4 c; varying vec3 P; void main(){ float r = dot(q, q); if (r > 1.) discard; if (c.a < 0.) { gl_FragColor = vec4(c.rgb * (1. - r), 0.); return; }
  float a = c.a * pow(1. - r, 1.4) * (.55 + .9 * texture2D(patT, q * .11 + P.xz * 1.7).g); vec3 l = sunC * sunlight(P, gl_FragCoord.xy) * .42 + skyC * .8 + firelight(P) * .5; gl_FragColor = vec4(haze(c.rgb * l, P) * a, a); }`;

// ---------------------------------------------------------------- vehicles and people
const UNIT_V = `${COMMON} attribute vec4 paint; varying vec3 P, n; varying vec4 col; void main(){ vec4 w = modelMatrix * vec4(position, 1.); P = w.xyz; n = normalize(mat3(modelMatrix) * normal); col = paint; gl_Position = projectionMatrix * viewMatrix * w; }`;
const UNIT_F = `${COMMON} varying vec3 P, n; varying vec4 col; uniform float down; void main(){ vec3 N = normalize(n), v = normalize(eye - P), base = pow(col.rgb, vec3(2.2)); float gloss = col.a; base = mix(base, vec3(.02), down * .75);
  if (gloss > 1.5) { gl_FragColor = vec4(base * (step(0., sin(t * 11. + col.r * 3.14)) * 7. + .4), 1.); return; }
  float lit = sunlight(P + N * .012, gl_FragCoord.xy), nl = max(dot(N, sun), 0.), dirt = .82 + .3 * texture2D(patT, P.xz * 9. + P.y * 7.).g; vec3 h = normalize(sun + v), r = reflect(-v, N); r.y = abs(r.y);
  float fr = mix(.02, .06, gloss) + (.25 + .75 * gloss) * pow(1. - max(dot(N, v), 0.), 5.); vec3 c = base * dirt * (sunC * nl * lit + skyC * (.55 + .45 * N.y) * .9 + firelight(P)) + skyColour(r) * fr * gloss * .55 + sunC * lit * pow(max(dot(N, h), 0.), mix(12., 160., gloss)) * gloss * 1.6;
  gl_FragColor = vec4(haze(c, P), 1.); }`;

// ---------------------------------------------------------------- sky, glow and the final film look
const DOME_F = `${COMMON} varying vec2 uv0; uniform mat4 unproj; void main(){ vec4 p = unproj * vec4(uv0 * 2. - 1., 1., 1.); vec3 d = normalize(p.xyz / p.w - eye); vec3 c = skyColour(d); float g = pow(max(dot(d, sun), 0.), 6.);
  gl_FragColor = vec4(mix(c, hazeC * (1. + g * vec3(1., .72, .42)), exp(-max(d.y, 0.) * 13.)), 1.); }`;
const PICK_F = `uniform sampler2D m; uniform vec2 px; varying vec2 uv0; void main(){ vec3 c = vec3(0.); for (int i = 0; i < 4; i++) c += min(texture2D(m, uv0 + (vec2(i & 1, i >> 1) * 2. - 1.) * px).rgb, vec3(9.)); c *= .25; float l = max(c.r, max(c.g, c.b)); gl_FragColor = vec4(c * smoothstep(1.1, 2.6, l) * smoothstep(1.15, 2.0, c.r / max(c.b, .02)), 1.); }`;
const BLUR_F = `uniform sampler2D m; uniform vec2 px; varying vec2 uv0; void main(){ vec3 c = texture2D(m, uv0).rgb * .20; for (float i = 1.; i < 5.; i++) { float w = exp(-i * i * .11) * .165; c += (texture2D(m, uv0 + px * i * 1.5).rgb + texture2D(m, uv0 - px * i * 1.5).rgb) * w; } gl_FragColor = vec4(c, 1.); }`;
const FILM_F = `${COMMON} uniform sampler2D sceneT, volT, glowT, cellT, depthT, layerT, glowMapT; uniform vec3 show; uniform mat4 unproj; uniform float exact, smokeOn; uniform vec2 size; varying vec2 uv0;
vec3 tone(vec3 x){ x *= .82; return clamp((x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14), 0., 1.); }
float outline(float v, float at){ return 1. - smoothstep(.8, 1.9, abs(v - at) / max(fwidth(v), 1e-4)); }
void main(){ vec3 c = texture2D(sceneT, uv0).rgb; float z0 = texture2D(depthT, uv0).r; vec4 p0 = unproj * vec4(uv0 * 2. - 1., z0 * 2. - 1., 1.); vec2 here = p0.xz / p0.w; float land = step(z0, .99999) * inMap(here);
  if (show.x * land > .5) { float k = texture2D(layerT, here / 64. + .5).r; c = mix(c, vec3(.34, .035, .60) * (.12 + 1.1 * dot(c, vec3(.3, .59, .11))), k * .72); }                                                    // colour layer: purple, never fire-like
  vec2 h = .75 / size * 2.; vec4 v = (texture2D(volT, uv0 + h * vec2(.5, .25)) + texture2D(volT, uv0 + h * vec2(-.5, -.25)) + texture2D(volT, uv0 + h * vec2(-.25, .5)) + texture2D(volT, uv0 + h * vec2(.25, -.5))) * .25;
  if (smokeOn > .5) c = c * (flat2D > .5 ? mix(v.a, 1., .55 * smoothstep(1., 3., c.r) * step(c.b * 2.5, c.r)) : v.a) + v.rgb; else v.a = 1.; c += texture2D(glowT, uv0).rgb * .34 * mix(.35, 1., v.a); c = tone(c); vec3 real = vec3(0.); float realA = 0.;
  if (show.y * land > .5) { vec3 k = texture2D(glowMapT, here / 64. + .5).rgb; float p3 = smoothstep(.03, .75, k.r), p6 = smoothstep(.03, .75, k.g) * (1. - .75 * p3); vec3 l0 = vec3(.35 + .65 * dot(c, vec3(.3, .59, .11))); c = mix(c, vec3(.05, .16, .95) * l0 * 1.5, p6 * .72); c = mix(c, vec3(.92, .03, .36) * l0 * 1.6, p3 * .80); }      // Blackout forecast: +3 steps pink, +6 steps blue
  float l = dot(c, vec3(.3, .59, .11));
  c = mix(vec3(l), c, flat2D > .5 ? .74 : 1.02); c = mix(c, c * vec3(1.05, 1., .93), smoothstep(.3, .9, l)); c = mix(c, c * c * (3. - 2. * c), .28); c = mix(c, c * vec3(.94, 1., 1.07), 1. - smoothstep(0., .3, l)); c = pow(c, vec3(1. / 2.2));
  if (show.z * show.y * land > .5) { float k = texture2D(glowMapT, here / 64. + .5).b; c = mix(c, vec3(.35, .62, 1.), outline(k, .17)); c = mix(c, vec3(1., .45, .78), outline(k, .50)); c = mix(c, vec3(1.), outline(k, .83)); }      // the real CAL01 fire: now white, +3 pink, +6 blue
  if (exact > .5) { vec4 p = unproj * vec4(uv0 * 2. - 1., texture2D(depthT, uv0).r * 2. - 1., 1.); vec2 w = p.xz / p.w + 32., f = fract(w), wd = fwidth(w); if (all(greaterThan(w, vec2(0.))) && all(lessThan(w, vec2(64.)))) { vec4 k = texelFetch(cellT, ivec2(w), 0);
      vec2 g = min(f, 1. - f) / max(wd, vec2(.0001)); float line = (1. - smoothstep(.0, 1.1, min(g.x, g.y))) * smoothstep(.35, .1, max(wd.x, wd.y)); c = mix(c, k.rgb, k.a * .92); c = mix(c, vec3(1.), line * (.10 + .25 * step(.01, k.a))); } }
  vec2 e = uv0 - .5; if (flat2D < .5) c *= 1. - dot(e, e) * .42; c += (dither(gl_FragCoord.xy + fract(t) * 61.) - .5) * .022; if (flat2D > .5) { vec2 at = (unproj * vec4(uv0 * 2. - 1., 0., 1.)).xz, wd = fwidth(at); float o = max(abs(at.x), abs(at.y)) - 32.; c = mix(c, mix(vec3(dot(c, vec3(.3, .59, .11))), c, .35) * .5, step(0., o)); c = mix(c, vec3(1.), .75 * (1. - smoothstep(.6, 1.4, abs(o) / max(wd.x, wd.y)))); } gl_FragColor = vec4(c, 1.); }`;
