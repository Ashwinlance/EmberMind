// Realistic 3D view (three.js, offline). It only DRAWS what the simulation computed; it decides nothing.
//
// Python (fireline/realistic.py) sends: ground = heights + satellite photo, panes = one run each (one byte per
// cell per step + units), and this file turns the bytes into burnt ground, flames, smoke, trees and vehicles.
// World units: 1 = one 100 m cell. x = east, z = south, y = up. The box is 64 x 64 and centred on (0, 0).
// Every flame, smoke puff and tree looks up its own cell in the "state" texture on the graphics card, so a new
// time step only uploads 64 x 64 pixels.
const THREE = globalThis.THREE;
const N = 64, HALF = 32;
const BURNED = 2, SUPPRESSED = 3, BREAK = 5, BURNING0 = 10;             // cell codes, see realistic.cell_bytes
const SUN = new THREE.Vector3(0.62, 0.62, 0.48).normalize();            // from the south-east, like in the photo
const HAZE = new THREE.Color(0.62, 0.70, 0.77);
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

// ---------------------------------------------------------------- shared shader code
const NOISE = `
float hash(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
float noise(vec2 p){ vec2 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y); }
float fbm(vec2 p){ return .55*noise(p)+.3*noise(p*2.1+7.)+.15*noise(p*4.3+3.); }
`;
const FOG = `vec3 haze(vec3 c, float d){ return mix(c, HAZE, 1.-exp(-pow(d*HAZE_K, 1.6))); }
`.replace("HAZE,", `vec3(${HAZE.toArray().map(v => v.toFixed(3))}),`).replace("HAZE_K", "0.0036");

const GROUND_V = `attribute float shade; varying vec2 vUv; varying float vShade, vDist; varying vec3 vN, vP;
void main(){ vUv=uv; vShade=shade; vN=normal; vP=position; vec4 p=modelViewMatrix*vec4(position,1.); vDist=length(p.xyz);
  gl_Position=projectionMatrix*p; }`;
// photo -> relief light -> data layer -> firebreak -> burnt ground -> embers -> light from nearby flames
const GROUND_F = NOISE + FOG + `
uniform sampler2D photoT, stateT, layerT, waterT; uniform float t, layerOn, inBox; uniform vec3 sun;
varying vec2 vUv; varying float vShade, vDist; varying vec3 vN, vP;
void main(){
  vec3 c=texture2D(photoT,vUv).rgb; c*=c;                                        // about linear light
  float flat_=sun.y, lit=clamp(dot(normalize(vN),sun)/flat_,0.,1.7);
  vec3 day=mix(vec3(.50,.56,.66),vec3(1.12,1.04,.92),clamp(lit*vShade,0.,1.5)*.78);
  c*=day*2.5; c=mix(vec3(dot(c,vec3(.3,.59,.11))),c,1.12);
  if(inBox>.5){
    c*=mix(1.,.62+.76*fbm(vUv*1500.),1.-smoothstep(10.,48.,vDist));              // fine grain close up (the photo has 10 m pixels)
    float wet=smoothstep(.35,.65,texture2D(waterT,vUv).r);
    vec3 eye=normalize(cameraPosition-vP), wn=normalize(vec3(noise(vUv*900.+t*.5)-.5,7.,noise(vUv*900.-t*.4+9.)-.5));
    vec3 lake=mix(vec3(.012,.055,.06),vec3(.30,.44,.58),.08+.92*pow(1.-max(dot(wn,eye),0.),3.))+vec3(1.,.9,.7)*pow(max(dot(reflect(-sun,wn),eye),0.),160.)*.9;
    c=mix(c,lake,wet*.85);
    vec2 w=(vec2(fbm(vUv*150.),fbm(vUv*150.+31.))-.5)*1.1/64.;                   // wobble the cell edges (< 1 cell)
    vec4 s=texture2D(stateT,vUv+w);                                              // r burnt, g heat, b put out, a firebreak
    float L=texture2D(layerT,vUv).r*layerOn;
    c=mix(c,mix(vec3(.72,.55,.86),vec3(.20,.0,.32),L)*(.35+.65*day),step(.02,L)*(.25+.5*L));
    float grain=fbm(vUv*420.);
    c=mix(c,vec3(.36,.25,.15)*(.7+.6*grain)*day,smoothstep(.35,.6,s.a)*.92);
    float burnt=smoothstep(.30,.62,s.r);
    float lum=dot(c,vec3(.3,.6,.1));
    vec3 ash=mix(vec3(.012,.010,.009),vec3(.10,.095,.09),smoothstep(.48,.85,grain))*(.6+1.3*lum)*day;
    c=mix(c,ash,burnt*.95);
    c=mix(c,vec3(.02,.13,.12)*(.6+grain)*day,smoothstep(.35,.6,s.b)*.72);        // put out: wet, blue-green tint
    float ember=smoothstep(.12,.7,s.g)*smoothstep(.40,.74,fbm(vUv*300.+vec2(0.,t*.12))+.22*s.g);
    c+=ember*vec3(1.9,.42,.05)*(.75+.25*sin(t*7.+vUv.x*900.));
    float glow=0.; for(int i=0;i<8;i++){ float a=float(i)*.785; glow+=texture2D(stateT,vUv+vec2(cos(a),sin(a))*(1.6+float(i%2)*1.6)/64.).g; }
    c+=glow/8.*vec3(.95,.27,.05)*(.38+.06*sin(t*9.+vUv.y*40.));
    vec2 e=min(vUv,1.-vUv)*64.; c=mix(c,vec3(1.),(1.-smoothstep(.0,.12,min(e.x,e.y)))*.55);   // outline of the simulated box
  } else { vec2 q=(vUv-.5)*3.; if(max(abs(q.x),abs(q.y))<.497) discard; c=mix(vec3(dot(c,vec3(.33))),c,.78); }
  gl_FragColor=vec4(sqrt(haze(c,vDist)),1.);
}`;

const TREE_V = FOG + `uniform sampler2D stateT, layerT; uniform float layerOn; attribute vec3 tint; varying vec3 vC; varying float vD;
uniform vec3 sun; uniform float t;
void main(){
  vec4 b=instanceMatrix*vec4(0.,0.,0.,1.); vec2 cell=(b.xz+${HALF}.)/64.; vec4 s=texture2D(stateT,cell);
  float burnt=smoothstep(.4,.6,s.r), cut=step(.5,s.a);
  vec3 p=position; p.xz*=mix(1.,.35,burnt); p.y*=mix(1.,.72,burnt); p*=1.-cut;           // burnt trees: thin black trunks
  vec4 w=instanceMatrix*vec4(p,1.); vec4 v=modelViewMatrix*w; vD=length(v.xyz);
  float l=.55+.75*max(dot(normalize(mat3(instanceMatrix)*normal),sun),0.);
  float L=texture2D(layerT,cell).r*layerOn;                                              // trees take the colour layer too
  vec3 leaf=mix(tint,mix(vec3(.42,.30,.52),vec3(.13,.0,.22),L),step(.02,L)*(.25+.5*L));
  vC=mix(leaf*l*(.62+.5*uv.y),vec3(.018,.015,.013),burnt)+s.g*vec3(.55,.13,.02);
  gl_Position=projectionMatrix*v; }`;
const TREE_F = FOG + `varying vec3 vC; varying float vD; void main(){ gl_FragColor=vec4(sqrt(haze(vC,vD)),1.); }`;

// one small upright picture ("sprite") per flame; cells that are not burning are moved off screen
const FLAME_V = `uniform sampler2D stateT; uniform float t; uniform vec2 wind; attribute vec3 at, seed; varying vec2 q; varying float vS, vG;
void main(){
  float g=texture2D(stateT,(at.xz+${HALF}.)/64.).g; q=position.xy; vS=seed.x*17.+seed.y*5.; vG=g;
  if(g<.08){ gl_Position=vec4(2.,2.,2.,1.); return; }
  float far=clamp(-(modelViewMatrix*vec4(at,1.)).z*.021,1.,1.8);                   // drawn larger from far away, like the vehicles
  float grow=(.75+.35*sin(t*(3.+seed.z*3.)+seed.x*40.))*far, h=(.30+.85*g*g)*(.55+.8*seed.y)*grow, w=(.26+.26*g)*(.7+.5*seed.z)*far;
  vec3 p=at+vec3(seed.x-.5,0.,seed.z-.5)*.95; float up=position.y+.04;
  p.xz+=wind*up*up*h*.05;                                                        // flames lean with the wind
  vec4 v=modelViewMatrix*vec4(p,1.); v.x+=position.x*w; vec4 top=modelViewMatrix*vec4(p+vec3(0.,up*h,0.),1.);
  v.yz=top.yz; v.x+=top.x-(modelViewMatrix*vec4(p,1.)).x; gl_Position=projectionMatrix*v; }`;
const FLAME_F = NOISE + `uniform float t; varying vec2 q; varying float vS, vG;
void main(){
  float n=fbm(vec2(q.x*2.6+vS,q.y*2.4-t*2.3+vS)); float x=q.x+(n-.5)*1.1*q.y;
  float body=1.-abs(x)*(1.35+1.9*q.y); float f=smoothstep(0.,.62,body-q.y*.72+(n-.42)*.8)*smoothstep(0.,.10,q.y+.03);
  if(f<.02) discard;
  vec3 c=mix(vec3(.75,.09,.01),vec3(1.,.42,.05),smoothstep(.1,.5,f)); c=mix(c,vec3(1.,.86,.42),smoothstep(.55,1.,f)*(.45+.55*vG));
  gl_FragColor=vec4(c*f,f*.62); }`;                                             // half glow, half solid

// smoke: each puff is born at a burning cell, rises, spreads and drifts with the simulated wind
const SMOKE_V = `uniform sampler2D stateT; uniform float t; uniform vec2 wind; attribute vec3 at, seed; varying vec2 q; varying float vA, vS, vL;
void main(){
  float g=texture2D(stateT,(at.xz+${HALF}.)/64.).g; q=position.xy; vS=seed.x*9.+seed.z*4.;
  if(g<.08){ gl_Position=vec4(2.,2.,2.,1.); return; }
  float life=fract(t*(.085+.03*seed.y)+seed.x+seed.z*.37); vL=life; float sp=length(wind);
  vec3 p=at+vec3(seed.y-.5,.35,seed.x-.5)*.9;
  p.xz+=wind*(life*1.35+life*life*.9); p.y+=life*(9.5-min(sp,12.)*.42)*(.65+.7*seed.y);
  p.xz+=vec2(sin(life*7.+seed.x*20.),cos(life*6.+seed.z*20.))*life*.8;
  float size=.55+life*(3.6+1.8*seed.y); vA=smoothstep(0.,.10,life)*pow(1.-life,1.2)*(.24+.40*g);
  vec4 v=modelViewMatrix*vec4(p,1.); float a=seed.z*6.3+life*1.2;
  v.xy+=mat2(cos(a),sin(a),-sin(a),cos(a))*position.xy*size; gl_Position=projectionMatrix*v; }`;
const SMOKE_F = NOISE + `varying vec2 q; varying float vA, vS, vL;
void main(){
  float r=length(q); if(r>1.) discard; float n=fbm(q*1.7+vS+vL*1.5);
  float a=vA*smoothstep(1.,.15,r+(n-.5)*.9); if(a<.004) discard;
  vec3 c=mix(vec3(.30,.26,.23),vec3(.66,.65,.64),smoothstep(0.,.6,vL))*(.75+.5*n); c+=vec3(.55,.20,.05)*pow(1.-vL,7.);
  gl_FragColor=vec4(c,a); }`;

// ---------------------------------------------------------------- small builders
function sky() {                                                        // painted gradient behind everything
  const c = document.createElement("canvas"); c.width = 4; c.height = 256; const g = c.getContext("2d");
  const l = g.createLinearGradient(0, 0, 0, 256);
  [[0, "#5f8fbd"], [0.38, "#a9c4d6"], [0.62, "#dcd9cc"], [1, "#c9ccc8"]].forEach(([p, k]) => l.addColorStop(p, k));
  g.fillStyle = l; g.fillRect(0, 0, 4, 256);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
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
  const g = new THREE.Group(), B = (a, b, c) => new THREE.BoxGeometry(a, b, c);
  if (kind === "engine" || kind === "team") {
    g.add(part(B(1.25, .5, .62), 0xc4161c, -.12, .48, 0), part(B(.48, .62, .62), 0xd9252b, .74, .54, 0),
      part(B(.06, .28, .52), 0x9fc6de, .99, .66, 0), part(B(1.3, .08, .64), 0xf2f2f2, -.12, .42, 0),
      part(B(.9, .07, .18), 0xb9bec4, -.2, .80, 0), part(B(.16, .1, .5), 0x2f7dff, .70, .90, 0));
    const w = new THREE.CylinderGeometry(.17, .17, .7, 10); w.rotateX(Math.PI / 2);
    for (const x of [-.5, .62]) g.add(part(w, 0x15171a, x, .18, 0));
  } else if (kind === "crew") {
    [[-.32, .1], [.05, -.25], [.36, .18]].forEach(([x, z]) => g.add(
      part(new THREE.CylinderGeometry(.11, .14, .42, 7), 0xf08a1d, x, .40, z), part(B(.2, .22, .14), 0x2b3440, x, .11, z),
      part(new THREE.SphereGeometry(.12, 8, 6), 0xffe14a, x, .70, z)));
  } else {
    g.add(part(B(.42, .14, .26), 0x22262c, 0, 0, 0), part(new THREE.SphereGeometry(.09, 8, 6), 0xc03cff, 0, -.1, .08));
    for (const [x, z] of [[-.42, -.42], [.42, -.42], [-.42, .42], [.42, .42]]) {
      const arm = part(B(.6, .04, .05), 0x22262c, x / 2, .03, z / 2); arm.rotation.y = -Math.atan2(z, x);
      const rotor = part(new THREE.CylinderGeometry(.26, .26, .015, 14), 0xdfe7ee, x, .08, z);
      rotor.material.transparent = true; rotor.material.opacity = .55; g.add(arm, rotor);
    }
  }
  return g;
}
const FLAME_BLEND = { blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor };
function sprites(vs, fs, perCell, ground, blend) {                   // `perCell` instanced quads on every cell
  const g = new THREE.InstancedBufferGeometry(), q = [-1, 0, 0, 1, 0, 0, 1, 1, 0, -1, 1, 0], full = [-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0];
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(vs === SMOKE_V ? full : q), 3)); g.setIndex([0, 1, 2, 0, 2, 3]);
  const n = N * N * perCell, at = new Float32Array(n * 3), seed = new Float32Array(n * 3);
  for (let k = 0; k < n; k++) {
    const i = k % (N * N), x = i % N + .5 - HALF, z = Math.floor(i / N) + .5 - HALF;
    at.set([x, ground.height(x, z), z], k * 3); seed.set([rnd(k, 1), rnd(k, 2), rnd(k, 3)], k * 3);
  }
  g.setAttribute("at", new THREE.InstancedBufferAttribute(at, 3)); g.setAttribute("seed", new THREE.InstancedBufferAttribute(seed, 3));
  g.instanceCount = n;
  return [g, m => { const o = new THREE.Mesh(g, m); o.frustumCulled = false; return o; }, { vertexShader: vs, fragmentShader: fs, ...blend, transparent: true, depthWrite: false }];
}
const rnd = (k, s) => { const v = Math.sin(k * 12.9898 + s * 78.233) * 43758.5453; return v - Math.floor(v); };   // repeatable

// ---------------------------------------------------------------- the ground: same for every pane
class Ground {
  static async load(d) {
    const g = new Ground(); g.d = d; g.n = d.n; g.exag = d.exaggeration;
    const raw = new Uint16Array((await inflate(d.heights)).buffer);
    g.y = Float32Array.from(raw, v => v / 10 / 100 * d.exaggeration);     // decimetres above the lowest point -> cells
    const w = await inflate(d.water), m = Math.sqrt(w.length); g.water = new THREE.DataTexture(w, m, m, THREE.RedFormat);
    g.water.magFilter = g.water.minFilter = THREE.LinearFilter; g.water.unpackAlignment = 1; g.water.needsUpdate = true; g.veg = bytes(d.veg); g.photo = await photo(d.photo);
    g.near = g.mesh(g.y, g.n, N, true);
    if (d.around) {
      const a = new Uint16Array((await inflate(d.around.heights)).buffer);
      g.farPhoto = await photo(d.around.photo);
      g.far = g.mesh(Float32Array.from(a, v => (v / 10 - d.around.offset) / 100 * d.exaggeration - .12), d.around.n, 3 * N, false);
    }
    g.trees = g.plant(); return g;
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
  plant() {                                                             // trees where the land cover says forest, coloured from the photo
    const out = []; const { px, size } = this.photo;
    for (let i = 0; i < N * N; i++) {
      const v = this.veg[i], many = v === 2 || v === 3 ? 11 : v === 4 ? 2 : 0;
      for (let k = 0; k < many; k++) {
        const s = i * 12 + k, x = i % N + rnd(s, 4) - HALF, z = Math.floor(i / N) + rnd(s, 5) - HALF;
        const p = 4 * (Math.min(size - 1, Math.floor((z + HALF) / N * size)) * size + Math.min(size - 1, Math.floor((x + HALF) / N * size)));
        const [r, g, b] = [px[p] / 255, px[p + 1] / 255, px[p + 2] / 255];
        if (g < r * .98 || r + g + b > 1.25) continue;                  // the photo shows bare ground, road or roof here
        out.push({ x, z, y: this.height(x, z), s: .75 + .6 * rnd(s, 6), a: rnd(s, 7) * 6.3, c: [r * r * 1.9 + .008, g * g * 2.1 + .014, b * b * 1.7 + .004], cone: v === 3 });
      }
    }
    return out;
  }
}

// ---------------------------------------------------------------- one run (one half of a side-by-side)
class Pane {
  constructor(ground, hud) {
    this.g = ground; this.hud = hud; this.scene = new THREE.Scene(); this.scene.background = sky();
    this.scene.add(new THREE.HemisphereLight(0xdfe9f5, 0x6b5a45, 1.7)); const sun = new THREE.DirectionalLight(0xfff1d8, 2.4);
    sun.position.copy(SUN); this.scene.add(sun);
    const tex = (data, f) => { const t = new THREE.DataTexture(data, N, N, f); t.magFilter = t.minFilter = THREE.LinearFilter; t.needsUpdate = true; return t; };
    this.cur = new Uint8Array(N * N * 4); this.state = tex(this.cur, THREE.RGBAFormat); this.layer = tex(new Uint8Array(N * N), THREE.RedFormat);
    this.layer.unpackAlignment = 1; this.wind = new THREE.Vector2();
    const u = this.u = { stateT: { value: this.state }, layerT: { value: this.layer }, waterT: { value: ground.water }, layerOn: { value: 0 }, t: { value: 0 }, wind: { value: this.wind }, sun: { value: SUN } };
    const land = (geo, ph, inBox) => new THREE.Mesh(geo, new THREE.ShaderMaterial({ vertexShader: GROUND_V, fragmentShader: GROUND_F, uniforms: { ...u, photoT: { value: ph.tex }, inBox: { value: inBox } } }));
    this.scene.add(land(ground.near, ground.photo, 1)); if (ground.far) this.scene.add(land(ground.far, ground.farPhoto, 0));
    for (const cone of [true, false]) {
      const list = ground.trees.filter(t => t.cone === cone); if (!list.length) continue;
      const geo = cone ? new THREE.ConeGeometry(.115, .44, 5, 1, true) : new THREE.IcosahedronGeometry(.15, 0); geo.translate(0, cone ? .22 : .10, 0);
      const mesh = new THREE.InstancedMesh(geo, new THREE.ShaderMaterial({ vertexShader: TREE_V, fragmentShader: TREE_F, uniforms: u }), list.length);
      const m = new THREE.Matrix4(), q = new THREE.Quaternion(), tint = new Float32Array(list.length * 3);
      list.forEach((t, k) => { q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), t.a); m.compose(new THREE.Vector3(t.x, t.y - .04, t.z), q, new THREE.Vector3(t.s, t.s, t.s)); mesh.setMatrixAt(k, m); tint.set(t.c, k * 3); });
      geo.setAttribute("tint", new THREE.InstancedBufferAttribute(tint, 3)); mesh.frustumCulled = false; this.scene.add(mesh);
    }
    for (const [vs, fs, k, blend, order] of [[SMOKE_V, SMOKE_F, 4, { blending: THREE.NormalBlending }, 3], [FLAME_V, FLAME_F, 6, FLAME_BLEND, 2]]) {
      const [, make, opt] = sprites(vs, fs, k, ground, blend); const o = make(new THREE.ShaderMaterial({ ...opt, uniforms: u })); o.renderOrder = order; this.scene.add(o);
    }
    this.marks = new THREE.Group(); this.scene.add(this.marks); this.units = {}; this.tags = {};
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
    this.lastUnits = {};
    s.units.forEach((u, i) => {
      const [id, kind, r0, c0, down] = u, v = s2.units[i] || u, old = this.fromUnits && intro < 1 && this.fromUnits[id];
      const R = old ? lerp(old[0], r0, intro) : lerp(r0, v[2], f), C = old ? lerp(old[1], c0, intro) : lerp(c0, v[3], f);
      this.lastUnits[id] = [R, C]; this.unit(id, kind, R, C, down, v[3] - c0 || (old ? c0 - old[1] : 0), v[2] - r0 || (old ? r0 - old[0] : 0));
    });
    const seen = new Set(); s.labels.forEach(([r1, c1, name]) => { seen.add(name); this.tag(name, r1, c1, name === "A" ? "rgba(150,20,10,.88)" : "rgba(190,60,0,.92)", clamp((this.far || 60) * .1, 1.8, 6)); });
    if (this.run.star && s.star) { seen.add("★"); this.tag("★", ...this.run.star, "rgba(255,230,0,.95)", 1.6, "#222"); }
    for (const k in this.tags) this.tags[k].visible = seen.has(k);
    this.now = s; this.nowStep = a;
  }
  tag(name, r, c, bg, up, fg) {
    let o = this.tags[name]; if (!o) { o = this.tags[name] = new THREE.Group(); o.add(label(name, bg, fg));
      o.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, -1, 0)]), new THREE.LineBasicMaterial({ color: 0xffffff }))); this.marks.add(o); }
    o.children[1].scale.y = up;
    const x = c + .5 - HALF, z = r + .5 - HALF, p = new THREE.Vector3(x, this.g.height(x, z) + up, z); o.position.lerp(p, o.userData.on ? .15 : 1); o.userData.on = true;
  }
  unit(id, kind, r, c, down, dx, dz) {
    let o = this.units[id + down]; if (!o) {
      for (const k of [id + 0, id + 1]) if (this.units[k]) this.marks.remove(this.units[k]);
      o = this.units[id + down] = new THREE.Group(); o.userData.body = unitModel(kind); o.add(o.userData.body);
      const l = label(down ? id + " ✕ DOWN" : id, down ? "rgba(70,70,70,.9)" : { engine: "#1f6fd1", team: "#1f6fd1", crew: "#f4f4f4", drone: "#8a22c4" }[kind], kind === "crew" && !down ? "#222" : "#fff"); l.scale.multiplyScalar(.82); o.userData.label = l; o.add(l);
      if (down) o.userData.body.traverse(m => m.material && m.material.color.setScalar(.22));
    }
    if (!o.parent) { for (const k of [id + 0, id + 1]) if (this.units[k]) this.marks.remove(this.units[k]); this.marks.add(o); }
    const x = c + .5 - HALF, z = r + .5 - HALF; o.position.set(x, this.g.height(x, z) + (kind === "drone" ? 3.2 : 0), z);
    if (Math.abs(dx) + Math.abs(dz) > .05) o.userData.body.rotation.y = -Math.atan2(dz, dx);
  }
  draw(renderer, cam, t) {
    this.u.t.value = t; const placed = []; this.far = cam.position.distanceTo(this.marks.position);
    for (const o of this.marks.children) if (o.userData.body) {         // models keep a readable size when zoomed out
      const far = cam.position.distanceTo(o.position), k = clamp(far * .02, .5, 2.2); o.userData.body.scale.setScalar(k);
      const above = placed.filter(p => p.distanceTo(o.position) < far * .055).length; placed.push(o.position);
      o.userData.label.position.y = k * 1.05 + .15 + above * far * .026;                  // units side by side: stack their labels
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
const CAMS = { oblique: [5, -4, 1.0, 61, -0.45], top: [0, 0, 0.02, 92, 0], fire: null };
const compass = d => ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(d / 45) % 8];

class FireScene {
  constructor(host) {
    this.host = host; this.box = document.createElement("div"); this.box.className = "fl";
    this.box.innerHTML = `<style>${CSS}</style><canvas tabindex="0" aria-label="3D view of the simulated fire"></canvas><div class="s"><div class="r">
<span class="play"><button data-a="play" aria-label="Play or pause">⏸</button> <button data-a="speed" aria-label="Playback speed">1×</button></span><input type="range" min="0" step="0.01" aria-label="Time step">
<button data-c="oblique">Overview</button><button data-c="fire">Follow fire</button><button data-c="top">Top</button><button data-a="orbit">Orbit</button></div><div class="n"></div></div><div class="m">Loading the terrain…</div>`;
    host.appendChild(this.box); this.$ = s => this.box.querySelector(s); this.canvas = this.$("canvas"); this.panes = []; this.huds = [];
    this.step = 0; this.speed = 1; this.playing = !matchMedia("(prefers-reduced-motion: reduce)").matches; this.intro = 1; this.time = 0; this.visible = true; this.dpr = Math.min(devicePixelRatio || 1, 1.5);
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
    this.box.querySelectorAll("button").forEach(b => { b.onclick = () => b.dataset.c ? this.camera(b.dataset.c) : b.dataset.a === "play" ? this.play(!this.playing) : b.dataset.a === "orbit" ? this.orbit(!this.orbiting) : this.setSpeed(this.speed >= 4 ? 1 : this.speed * 2); });
    this.$("input").oninput = e => { this.step = +e.target.value; this.play(false); };
  }
  play(on) { if (on && this.step >= this.last - .01) this.step = 0; this.playing = on; this.$("[data-a=play]").textContent = on ? "⏸" : "▶"; }
  setSpeed(k) { this.speed = k; this.$("[data-a=speed]").textContent = k + "×"; }
  orbit(on) { this.orbiting = on; this.$("[data-a=orbit]").setAttribute("aria-pressed", on); }
  setFollow(on) { this.follow = on; this.$("[data-c=fire]").setAttribute("aria-pressed", on); }
  camera(name) { this.moved = name !== "oblique"; this.setFollow(name === "fire"); if (name !== "fire") { const [x, z, tilt, dist, turn] = CAMS[name]; this.goal = { x, z, tilt, dist: dist * this.back, turn }; } else this.goal = { tilt: 1.08, dist: 30, turn: this.view.turn }; }
  fireCentre() { const p = this.panes[this.panes.length - 1], L = p && p.now && p.now.labels; if (!L || !L.length) return null; return { x: L.reduce((s, l) => s + l[1], 0) / L.length + .5 - HALF, z: L.reduce((s, l) => s + l[0], 0) / L.length + .5 - HALF }; }

  async update(d) {
    if (!this.gl) return; this.box.style.height = d.height + "px"; const turn = this.turn = (this.turn || 0) + 1;
    if (this.groundId !== d.ground.id) { this.message("Loading the terrain…"); this.ground = await Ground.load(d.ground); if (turn !== this.turn) return; this.groundId = d.ground.id; this.panes = []; this.huds.forEach(h => h.remove()); this.huds = []; }
    while (this.panes.length < d.runs.length) { const h = document.createElement("div"); h.className = "p"; h.innerHTML = `<div class="t"></div><div class="w"></div>`; this.box.insertBefore(h, this.$(".s")); this.huds.push(h); this.panes.push(new Pane(this.ground, h)); }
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
    this.message(""); this.ready = true; this.resize(); if (!this.visible) this.render();
  }
  resize() { const w = this.box.clientWidth, h = this.box.clientHeight; if (!this.gl || !w || !h) return; this.w = w; this.h = h; this.gl.setPixelRatio(this.dpr); this.gl.setSize(w, h, false);
    const k = this.panes.length || 1; this.back = Math.max(1, 1.08 * h * k / w);       // narrow maps: step back so both fires stay in view
    if (!this.moved) this.view.dist = CAMS.oblique[3] * this.back;
    this.huds.forEach((e, i) => { e.style.left = 100 * i / k + "%"; e.style.width = 100 / k + "%"; }); }
  adapt(dt) {                                                           // slow graphics card: draw fewer pixels, never fewer steps
    this.slow = lerp(this.slow || .02, dt, .05); this.fps = 1 / this.slow; this.since = (this.since || 0) + dt;
    if (this.since > 2 && this.slow > .045 && this.dpr > .7) { this.dpr = Math.max(.7, this.dpr * .8); this.since = 0; this.resize(); }
  }
  advance(dt) {                                                         // at 1x a whole run plays in about 18 s
    this.time += dt; if (this.playing && this.seen && this.last > 0) { this.step = Math.min(this.last, this.step + dt * Math.max(2.5, this.last / 18) * this.speed); if (this.step >= this.last) this.play(false); }
    if (this.intro < 1) this.intro = Math.min(1, this.intro + dt / 1.6);
    const v = this.view; if (this.orbiting) v.turn += dt * .09;
    const c = this.follow && this.fireCentre(); if (c) { v.x = lerp(v.x, c.x, dt * 1.6); v.z = lerp(v.z, c.z, dt * 1.6); }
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
    this.manual = true; Object.assign(this.view, o.view || {}); if (o.step !== undefined) this.step = o.step; this.time = o.time; this.panes.forEach(p => { p.windSet = o.gentle; }); this.render(); return true;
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
