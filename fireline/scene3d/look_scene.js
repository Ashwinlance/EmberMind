// The picture's frame in the app: one to three maps side by side, buttons, time slider, labels and the loading screen.
// All tabs share ONE graphics engine (drone.js). The tab on screen borrows it; the others keep only their data, time and camera.
// Used by the Streamlit tabs, by scripts/make_video.py and by scripts/look_trial.py.
const CSS = `
.fl{position:relative;width:100%;overflow:hidden;border-radius:8px;background:#20262d;font:13px/1.35 system-ui,sans-serif;color:#fff;user-select:none}
.fl canvas{position:absolute;inset:0;display:block;width:100%;height:100%;touch-action:none;cursor:grab;outline:0}.fl canvas:active{cursor:grabbing}
.fl .p{position:absolute;top:0;height:100%;pointer-events:none;overflow:hidden;border-left:2px solid rgba(255,255,255,.85);box-sizing:border-box}.fl .p:first-of-type{border-left:0}.fl .v{position:absolute;inset:0}
.fl .t{position:absolute;left:10px;top:8px;padding:6px 10px;border-radius:6px;background:rgba(12,16,22,.70);max-width:68%}.fl .t b{font-size:14px}.fl .sim,.fl .n b{color:#ff9a4d;font-weight:700}
.fl .w{position:absolute;right:10px;top:8px;padding:6px 10px;border-radius:6px;background:rgba(12,16,22,.70);text-align:center}.fl .w svg{display:block;margin:0 auto 2px}
.fl .s{position:absolute;left:0;right:0;bottom:0;background:rgba(12,16,22,.76);padding:6px 10px}
.fl .r{display:flex;gap:6px;align-items:center;flex-wrap:wrap}.fl button{background:rgba(255,255,255,.14);color:#fff;border:1px solid rgba(255,255,255,.35);border-radius:6px;padding:4px 9px;font:inherit;cursor:pointer;white-space:nowrap}
.fl button:hover,.fl button[aria-pressed=true]{background:#ff7a1a;border-color:#ff7a1a;color:#111}.fl button:focus-visible,.fl input:focus-visible{outline:2px solid #fff;outline-offset:1px}
.fl input{flex:1;min-width:110px;accent-color:#ff7a1a}.fl .n{font-size:11.5px;opacity:.94;margin-top:4px}.fl .k{white-space:nowrap}.fl .k i{display:inline-block;width:10px;height:10px;border:1px solid #fff9;margin:0 4px -1px 0}
.fl .m{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:#20262d;padding:20px;text-align:center;font-size:15px;transition:opacity .35s;z-index:2}` + PIN_CSS;
const QUALITY = ["Auto", "High", "Fast"], EXACT = [["rgb(255,145,20)", "burning"], ["rgb(40,30,30)", "burned"], ["rgb(60,215,200)", "put out"], ["rgb(230,230,230)", "firebreak"]];
const compass = d => ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(d / 45) % 8], nap = ms => new Promise(r => setTimeout(r, ms));
const LOOK = globalThis.emberLook = globalThis.emberLook || { eng: null, ground: null, owner: null, queue: Promise.resolve() };

function engineFor(d) {                                                 // the shared engine with this map's land; built again only when the map changes
  return LOOK.queue = LOOK.queue.catch(() => {}).then(async () => {
    if (LOOK.eng && LOOK.ground === d.ground.id) return LOOK.eng;
    if (LOOK.owner) LOOK.owner.release(); if (LOOK.eng) { LOOK.eng.gl.dispose(); LOOK.eng.gl.forceContextLoss(); LOOK.eng = null; }
    const e = new DroneView(); await e.open(d.ground, d.look); e.canvas.addEventListener("webglcontextlost", ev => { ev.preventDefault(); if (LOOK.eng !== e) return; const o = LOOK.owner; LOOK.eng = null; if (o) { o.release(); o.message("The graphics card reset. Choose another view and come back."); } });
    LOOK.ground = d.ground.id; return LOOK.eng = e; });
}

class FireScene {
  constructor(host) {
    this.host = host; this.box = document.createElement("div"); this.box.className = "fl";
    this.box.innerHTML = `<style>${CSS}</style><div class="s"><div class="r"><span class="play"><button data-a="play" aria-label="Play or pause">⏸</button> <button data-a="speed" aria-label="Playback speed">1×</button></span><input type="range" min="0" step="0.01" aria-label="Time step">
<span class="cams"><button data-c="close">Close</button> <button data-c="medium">Medium</button> <button data-c="wide">Wide</button> <button data-c="unit">Unit</button> <button data-a="orbit">Orbit</button></span><button class="cams2" data-c="all">Whole map</button>
<button data-a="smoke" aria-pressed="true" title="Smoke is only drawn. The simulation is the same with it on or off.">Smoke</button><button data-a="exact" title="Every square is one simulated 100 m cell">Exact cells</button><button data-a="quality" title="Auto draws less only while this computer is too slow. The simulation is the same in every setting.">Quality: Auto</button></div><div class="n"></div></div><div class="m">Loading the landscape…</div>`;
    host.appendChild(this.box); this.$ = s => this.box.querySelector(s); this.panes = []; this.step = 0; this.speed = 1; this.time = 0; this.visible = true; this.playing = !matchMedia("(prefers-reduced-motion: reduce)").matches; this.cam = "wide"; this.smoky = true; this.exact = false; this.flat = false; this.view = null; this.map = null;
    try { this.quality = localStorage.getItem("fireline-quality"); } catch (e) { /* storage is blocked: start with Auto */ } if (!QUALITY.includes(this.quality)) this.quality = "Auto";
    this.box.querySelectorAll("button").forEach(b => { b.onclick = () => this.press(b.dataset); }); this.$("input").oninput = e => { this.step = +e.target.value; this.play(false); };
    this.watch = new IntersectionObserver(e => { const now = e[e.length - 1]; this.visible = now.isIntersecting; this.seen = now.intersectionRatio >= .5; if (this.visible) this.wake(); }, { threshold: [0, .5] }); this.watch.observe(this.box);
    this.sizer = new ResizeObserver(() => this.resize()); this.sizer.observe(this.box);
    let last = performance.now(); const tick = now => { this.raf = requestAnimationFrame(tick); const dt = Math.min(.1, (now - last) / 1000); last = now; if (this.visible && this.shownNow && this.mine() && !this.manual) { this.advance(dt); this.eng.adapt(dt); } }; this.raf = requestAnimationFrame(tick);
  }
  mine() { return LOOK.owner === this && LOOK.eng; } get eng() { return LOOK.eng; }
  message(t) { const m = this.$(".m"); clearTimeout(this.fade); if (t) { m.textContent = t; m.style.display = "flex"; m.style.opacity = 1; this.shownNow = false; } else { m.style.opacity = 0; this.shownNow = true; this.fade = setTimeout(() => { m.style.display = "none"; }, 380); } }

  // ---- buttons, mouse and keys
  press(d) {
    if (d.c) return this.camera(d.c); const a = d.a; if (a === "play") this.play(!this.playing); if (a === "speed") { this.speed = this.speed >= 4 ? 1 : this.speed * 2; this.$("[data-a=speed]").textContent = this.speed + "×"; }
    if (a === "orbit") { this.orbiting = !this.orbiting; this.cam = null; this.goal = null; } if (a === "smoke") this.smoky = !this.smoky; if (a === "exact") this.exact = !this.exact; if (a === "quality") this.setQuality(QUALITY[(QUALITY.indexOf(this.quality) + 1) % 3]); this.show();
  }
  show() {
    const on = (q, v) => this.box.querySelectorAll(q).forEach(b => b.setAttribute("aria-pressed", v(b))); on("[data-c]", b => b.dataset.c === (this.flat ? (this.map ? "" : "all") : this.cam)); on("[data-a=smoke]", () => this.smoky); on("[data-a=exact]", () => this.exact); on("[data-a=orbit]", () => !!this.orbiting);
    this.$(".cams").style.display = this.flat ? "none" : ""; this.$(".cams2").style.display = this.flat ? "" : "none"; this.$("[data-a=quality]").textContent = "Quality: " + this.quality; if (!this.data) return;
    const n = this.$(".n"), b = document.createElement("b"); n.textContent = ""; b.textContent = "SIMULATED "; n.append(b); if (this.exact) { n.append("exact cells: every square is one simulated 100 m cell "); EXACT.forEach(([c, t]) => { const k = document.createElement("span"); k.className = "k"; k.innerHTML = `<i style="background:${c};margin-left:9px"></i>`; k.append(t); n.append(k); }); } else n.append(this.data.note); this.resize();
  }
  play(on) { if (on && this.step >= this.last - .01) this.step = 0; this.playing = on; this.$("[data-a=play]").textContent = on ? "⏸" : "▶"; }
  setQuality(q) { this.quality = q; try { localStorage.setItem("fireline-quality", q); } catch (e) { /* not remembered then */ } if (this.mine()) { this.eng.auto = q === "Auto"; this.eng.tooSlow = undefined; this.eng.setLevel(q === "Fast" ? 3 : 0); } }
  camera(name) { this.cam = name; this.orbiting = false; if (name === "all") this.map = null; if (this.mine() && !this.flat) { this.eng.panes.forEach(p => p.moment(this.step)); this.goal = this.pane().frame(name); } this.aimed = this.stepNow(); this.show(); }
  pane() { return this.eng.panes[this.eng.panes.length - 1]; } stepNow() { return Math.floor(this.step); }
  wire(on) {                                                            // the canvas belongs to the tab that is on screen
    const c = this.eng.canvas, free = () => { this.cam = null; this.goal = null; this.orbiting = false; this.show(); }; let g = null; if (!on) { ["onpointerdown", "onpointermove", "onpointerup", "onpointercancel", "onpointerleave", "oncontextmenu", "onkeydown", "onwheel"].forEach(k => { c[k] = null; }); return; }
    c.onpointerdown = e => { g = [e.clientX, e.clientY, e.button || e.shiftKey]; c.setPointerCapture(e.pointerId); c.focus({ preventScroll: true }); }; c.onpointerup = c.onpointercancel = () => { g = null; }; c.oncontextmenu = e => e.preventDefault(); c.onpointerleave = () => { if (!g) c.blur(); };
    c.onpointermove = e => { if (!g) return; const dx = e.clientX - g[0], dy = e.clientY - g[1], v = this.eng.view; if (Math.abs(dx) + Math.abs(dy) < 1) return; if (this.flat) { if (!this.map) { this.map = { ...this.eng.map }; this.show(); } const k = 2 * this.map.half / this.eng.h; this.map.x -= dx * k; this.map.z -= dy * k; }
      else { if (this.cam || this.goal || this.orbiting) free(); if (g[2]) { const k = v.d * .0016, s = Math.sin(v.turn), o = Math.cos(v.turn); v.x = clamp(v.x - (dx * o + dy * s) * k, -40, 40); v.z = clamp(v.z - (-dx * s + dy * o) * k, -40, 40); } else { v.turn -= dx * .006; v.tilt = clamp(v.tilt - dy * .004, .05, 1.5); } } g[0] = e.clientX; g[1] = e.clientY; };
    const zoom = k => { if (this.flat) { if (!this.map) { this.map = { ...this.eng.map }; this.show(); } this.map.half = clamp(this.map.half * k, 3, 60); } else { if (this.cam || this.goal) free(); this.eng.view.d = clamp(this.eng.view.d * k, 1.2, 80); } };
    c.onwheel = e => { if (c.getRootNode().activeElement !== c) return; e.preventDefault(); zoom(Math.exp(e.deltaY * .001)); };      // the wheel zooms only after a click, else it scrolls the page
    c.onkeydown = e => { const k = { ArrowLeft: ["turn", .1], ArrowRight: ["turn", -.1], ArrowUp: ["tilt", -.06], ArrowDown: ["tilt", .06] }[e.key]; if (k && !this.flat) { e.preventDefault(); free(); const v = this.eng.view; v[k[0]] += k[1]; v.tilt = clamp(v.tilt, .05, 1.5); } if (e.key === "+" || e.key === "-") { e.preventDefault(); zoom(e.key === "+" ? .9 : 1.1); } };
  }

  // ---- data from the page (every rerun)
  async update(d) {
    this.box.style.height = d.height + "px"; const turn = this.turn = (this.turn || 0) + 1, first = !this.data;
    if (!this.data || this.data.id !== d.id) {
      const runs = await Promise.all(d.runs.map(async r => ({ ...r, codes: await inflate(r.codes), layers: r.layers ? await inflate(r.layers) : null, glow: r.glow ? await inflate(r.glow) : null }))); if (turn !== this.turn) return;
      const same = this.runsId === d.runs_id, live = d.live && this.liveKey === d.live && !same && this.runs.length === runs.length;
      if (live) runs.forEach((r, i) => { const o = this.runs[i], codes = new Uint8Array(o.codes.length + r.codes.length); codes.set(o.codes); codes.set(r.codes, o.codes.length); r.codes = codes; r.steps = [...o.steps, ...r.steps]; });      // a live incident grows: remember it and glide to the new moment
      else if (same && d.live) runs.forEach((r, i) => { r.codes = this.runs[i].codes; r.steps = this.runs[i].steps; });
      this.runs = runs; this.last = Math.max(...runs.map(r => r.steps.length)) - 1; this.runsId = d.runs_id; this.liveKey = d.live;
      if (d.live) { this.step = live ? Math.max(0, this.last - 1) : this.last; this.gliding = true; this.playing = false; } else if (!same) { this.step = Math.min(d.start, this.last); this.start = d.start; this.gliding = false; this.play(this.last > 0 && this.playing); } this.fresh = true;
    }
    if (!d.live && d.start !== this.start) { this.start = d.start; this.step = Math.min(d.start, this.last); this.play(false); }      // the page's own slider moved
    if (d.replay && d.replay !== this.replayed) { this.replayed = d.replay; this.step = 0; this.play(true); }                          // the page's Play button
    if (first && d.glow_view) this.smoky = false; if (first || this.flat !== !!d.flat) this.aimed = undefined; this.flat = !!d.flat; this.data = d; const bar = this.last > 0 && !d.live; this.$("input").max = this.last; this.$("input").style.display = this.$(".play").style.display = bar ? "" : "none"; this.show();
    if (this.mine() && LOOK.ground === d.ground.id && this.panes.length === this.runs.length) this.feed(); else await this.wake(true);
  }
  feed() { this.eng.panes.forEach((p, i) => { if (this.fresh) p.setRun(this.runs[i]); p.realFire = !!this.data.real_fire; p.lit = undefined; }); this.fresh = false; this.eng.flat = this.flat; if (!this.visible) this.render(); }

  // ---- borrow the engine, warm it up behind the loading screen, then show the picture
  async wake(force) {
    if (!this.data || this.busy || (!force && this.mine()) || (!this.visible && !this.manual) || !this.box.clientWidth) return; this.busy = true; const id = this.data.ground.id;
    try { this.message("Loading the landscape…"); const e = await engineFor(this.data); if (this.gone) return; this.take(e); if (!this.manual) await this.warm(); this.message(""); }
    catch (err) { console.error(err); this.message("This browser could not show the realistic picture (" + err.message + "). Choose \"3D cells\" or \"2D cells\" above."); }
    finally { this.busy = false; } if (!this.gone && this.data.ground.id !== id) await this.wake(true);
  }
  take(e) {
    if (LOOK.owner && LOOK.owner !== this) LOOK.owner.release(); LOOK.owner = this; this.box.prepend(e.canvas); this.panes.forEach(p => p.remove());
    this.panes = this.runs.map((_, i) => { const h = document.createElement("div"); h.className = "p"; h.innerHTML = `<div class="v"></div><div class="t"></div><div class="w"></div>`; h.style.cssText = `left:${100 * i / this.runs.length}%;width:${100 / this.runs.length}%`; this.box.insertBefore(h, this.$(".s")); return h; });
    e.setPanes(this.panes.map(p => p.firstChild)); this.fresh = true; this.feed(); this.wire(true); e.auto = this.quality === "Auto"; e.tooSlow = undefined; e.level = this.quality === "Fast" ? 3 : this.level || 0; if (this.view) Object.assign(e.view, this.view); this.resize(); e.step = this.step; e.panes.forEach(p => p.moment(this.step));
    if (!this.view && this.cam) Object.assign(e.view, this.pane().frame(this.cam)); this.aimed = this.stepNow();
  }
  release() { if (LOOK.owner !== this) return; const e = this.eng; if (e) { this.view = { ...e.view }; this.level = e.auto ? e.level : 0; this.wire(false); e.canvas.remove(); e.setPanes([]); } LOOK.owner = null; this.message("Loading the landscape…"); }
  async warm() {                                                        // the slow first pictures, and finding the right quality, happen behind the loading screen
    const e = this.eng, px = new Uint8Array(4), G = e.gl.getContext(), t0 = performance.now(); let skip = 3, took = []; this.message("Preparing the picture…");
    while (this.mine() && performance.now() - t0 < 6000) { await nap(4); const a = performance.now(); e.t = this.time += .03; this.render(); G.readPixels(0, 0, 1, 1, G.RGBA, G.UNSIGNED_BYTE, px); if (skip-- > 0) continue; took.push(performance.now() - a); if (took.length < 5) continue; took.sort((a, b) => a - b); if (!e.auto || took[2] < 30 || e.level >= 5) break; e.setLevel(Math.min(5, e.level + (took[2] > 90 ? 2 : 1))); took = []; skip = 1; }
    this.warmed = Math.round(performance.now() - t0); e.calm = 0;
  }
  resize() { const w = this.box.clientWidth, h = this.box.clientHeight; if (!this.mine() || !w || !h) return; const e = this.eng, bar = this.$(".s").offsetHeight; if (e.fullW !== w || e.h !== h || e.sized !== e.level + "/" + e.panes.length) { e.sized = e.level + "/" + e.panes.length; e.resize(w, h); } e.bar = bar; }

  // ---- time and picture
  advance(dt) {
    this.time += dt; const e = this.eng, v = e.view; if (this.gliding) this.step = Math.min(this.last, this.step + dt / 1.5);
    else if (this.playing && this.seen && this.last > 0) { this.step = Math.min(this.last, this.step + dt * Math.max(2.5, this.last / 18) * this.speed); if (this.step >= this.last) this.play(false); }      // at 1x a whole run plays in about 18 s
    if (this.orbiting) v.turn += dt * .09;
    if (this.cam && !this.flat && this.aimed !== this.stepNow()) { this.aimed = this.stepNow(); e.panes.forEach(p => p.moment(this.step)); const g = this.pane().frame(this.cam); if (this.playing && this.cam !== "unit") g.turn = v.turn + clamp(Math.atan2(Math.sin(g.turn - v.turn), Math.cos(g.turn - v.turn)), -.35, .35); this.goal = g; }      // a chosen camera follows the fire
    if (this.goal) { const g = this.goal, k = Math.min(1, dt * 2.4); let far = 0; for (const q in g) { let d = g[q] - v[q]; if (q === "turn") d = Math.atan2(Math.sin(d), Math.cos(d)); v[q] += d * k; far = Math.max(far, Math.abs(d)); } if (far < .004) this.goal = null; }
    this.render();
  }
  render() {
    const e = this.eng; e.t = this.time; e.step = this.step; e.exact = this.exact; e.smoky = this.smoky; e.flat = this.flat; if (this.flat) e.map = this.map || e.fit(); e.render();
    e.panes.forEach((p, i) => this.head(p, i)); const s = this.$("input"); if (s.getRootNode().activeElement !== s) s.value = this.step;
  }
  head(p, i) {                                                          // title, burned area and wind of one map
    const s = p.now, turn = this.flat ? 0 : p.view.turn, h = this.panes[i], key = [p.nowStep, s.burned, Math.round(turn * 20), p.run.title, this.data.minutes].join(); if (h.dataset.k === key) return; h.dataset.k = key;
    const [sp, from] = s.wind, a = from + 180 + turn * 180 / Math.PI, t = h.children[1], x = h.children[2], b = document.createElement("b"), q = document.createElement("span"); t.textContent = ""; b.textContent = p.run.title; q.className = "sim"; q.textContent = "SIMULATED ";
    t.append(b, document.createElement("br"), q, `${this.data.minutes.replace("{t}", s.t)} · ${s.burned} ha burned` + (s.contained ? " · contained" : "")); x.innerHTML = `<svg width="34" height="34" viewBox="-17 -17 34 34" aria-hidden="true"><g transform="rotate(${a.toFixed(0)})"><path d="M0-15 8 6 0 1-8 6Z" fill="#4fc3f7"/></g></svg>${sp.toFixed(0)} m/s<br>from ${compass(from)}`;
  }
  still(o) {                                                            // scripts/make_video.py: draw one exact moment, always at full quality
    if (!this.mine()) { this.manual = true; this.take(this.eng); this.message(""); this.eng.auto = false; this.eng.setLevel(0); } this.cam = null; Object.assign(this.eng.view, o.view || {}); if (o.step !== undefined) this.step = o.step; this.time = o.time; this.render(); return true;
  }
  dispose() { this.gone = true; cancelAnimationFrame(this.raf); this.watch.disconnect(); this.sizer.disconnect(); this.release(); this.box.remove(); }
}

// ---------------------------------------------------------------- Streamlit calls this on every rerun
const VIEWS = new WeakMap(); globalThis.FireScene = FireScene;
export default function ({ data, parentElement }) {
  let v = VIEWS.get(parentElement); if (!v) { v = new FireScene(parentElement); VIEWS.set(parentElement, v); } globalThis.fireScenes = (globalThis.fireScenes || new Set()).add(v);
  v.update(data).catch(e => { console.error(e); v.message("The realistic picture failed: " + e.message); });
  return () => { v.dispose(); globalThis.fireScenes.delete(v); VIEWS.delete(parentElement); };
}
