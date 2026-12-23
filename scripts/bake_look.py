"""Turns the big CC0 downloads (scripts/fetch_look.py) into the small files the app uses: fireline/static/look/ (about 15 MB).

    python scripts/bake_look.py            # about a minute, local Chrome, offline

Trees   every model is photographed from 32 directions (8 around x 4 heights) into one sheet: colour, shape, surface direction,
        and the same tree without leaves for burnt ground. The scene then shows the photo nearest to the camera's direction.
Ground  colour, and surface direction + height, of 6 photographed grounds.
Sky     the upper half of a photographed sky, and its average colours for haze and shade."""
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.fetch_look import GROUNDS, SHRUBS, SKY, TREES  # noqa: E402

RAW, OUT = Path("data/raw/look"), Path("fireline/static/look")
CHROME = [Path(p) for p in ("C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")]
TILE, TURNS, HEIGHTS = 192, 8, [8, 32, 58, 88]                # pixels per photo, directions around, degrees above the ground


def run_page(html, folder, got, flags=(), timeout=300, size=(1280, 720)):
    """Open a page in a hidden local Chrome with `folder` served on this computer only. The page sends results with POST;
    got(name, bytes) receives them; the page is closed when it posts to /done."""
    done = threading.Event()

    class Handler(http.server.SimpleHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

        def __init__(self, *a):
            super().__init__(*a, directory=str(folder))

        def do_GET(self):
            if self.path == "/page.html":
                raw = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            else:
                super().do_GET()

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            if self.path == "/done":
                done.set()
            else:
                got(self.path[1:], raw)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.handle_error = lambda *a: None                                  # closing the page cuts its connections: fine
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        exe = next(p for p in CHROME if p.exists())
        p = subprocess.Popen([str(exe), "--headless=new", f"--user-data-dir={tmp}", "--no-first-run", "--ignore-gpu-blocklist", "--use-angle=d3d11",
                              f"--window-size={size[0]},{size[1]}", *flags, f"http://127.0.0.1:{srv.server_port}/page.html"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ok = done.wait(timeout)
        p.terminate()
        p.wait(20)
    srv.shutdown()
    if not ok:
        raise TimeoutError("the page did not finish")


BAKE = """<!doctype html><script type="importmap">{"imports":{"three":"./bake/three.module.js"}}</script><script type=module>
import * as T from "three"; import {GLTFLoader} from "./bake/jsm/loaders/GLTFLoader.js";
const J=__JOB__, S=J.tile, W=S*J.turns, HH=S*J.heights.length, say=(n,b)=>fetch("/"+n,{method:"POST",body:b});
try{
const R=new T.WebGLRenderer({antialias:false}); R.setClearColor(0,0); R.outputColorSpace=T.LinearSRGBColorSpace; R.autoClear=false; await say("log/gpu",R.getContext().getParameter(R.getContext().getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL));
const V=`varying vec2 u; varying vec3 n,p; void main(){u=uv; n=normalize(normalMatrix*normal); p=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`;
// mode 0 colour, 1 = surface direction x, y as seen + how far out in the crown (inner parts get less light)
const F=`uniform sampler2D map; uniform vec3 base, c, r; uniform float mode, woody; varying vec2 u; varying vec3 n,p; void main(){ vec3 a=texture2D(map,u).rgb*base; vec3 N=normalize(n); if(!gl_FrontFacing) N=-N;
 float o=clamp(length((p-c)/r),0.,1.); gl_FragColor=mode<.5?vec4(pow(a,vec3(1./2.2)),1.):vec4(N.xy*.5+.5,woody>.5?mix(o,1.,.25):o,1.); }`;
const big=new T.WebGLRenderTarget(S*4,S*4,{samples:4}), sheet=new T.WebGLRenderTarget(W,HH), cam=new T.OrthographicCamera(-1,1,1,-1,.01,1000);
const Q=new T.Mesh(new T.PlaneGeometry(2,2),new T.ShaderMaterial({uniforms:{m:{value:big.texture}},depthTest:false,vertexShader:`varying vec2 u; void main(){u=uv; gl_Position=vec4(position.xy,0.,1.);}`,
 fragmentShader:`uniform sampler2D m; varying vec2 u; void main(){ vec4 s=vec4(0.); for(int i=0;i<4;i++)for(int j=0;j<4;j++){ s+=texture2D(m,u+(vec2(i,j)-1.5)/${S*4}.); } gl_FragColor=vec4(s.rgb/max(s.a,.001),s.a/16.); }`})), QS=new T.Scene(); QS.add(Q); const qc=new T.Camera();
for(const name of J.models){
 const g=(await new GLTFLoader().loadAsync(`models/${name}/${name}.gltf`)).scene; g.updateMatrixWorld(true);
 let roots=g.children.length>1?g.children:[g]; const tris=o=>{let n=0;o.traverse(m=>{if(m.isMesh)n+=m.geometry.attributes.position.count});return n}; const root=roots.reduce((a,b)=>tris(b)>tris(a)?b:a);
 const scene=new T.Scene(), box=new T.Box3().setFromObject(root), mid=box.getCenter(new T.Vector3()), low=box.min.y, high=box.max.y-low, leafy=[], all=[];
 const c=new T.Vector3(0,high*.55,0), r=new T.Vector3((box.max.x-box.min.x)/2,high*.5,(box.max.z-box.min.z)/2); let wide=0;
 root.traverse(m=>{ if(!m.isMesh) return; const geo=m.geometry.clone().applyMatrix4(m.matrixWorld).translate(-mid.x,-low,-mid.z), mt=Array.isArray(m.material)?m.material[0]:m.material, leaf=/lea(f|ves)|foliage|flower/i.test(mt.name);
   const o=new T.Mesh(geo,new T.ShaderMaterial({vertexShader:V,fragmentShader:F,side:T.DoubleSide,uniforms:{map:{value:mt.map},base:{value:mt.color},mode:{value:0},woody:{value:leaf?0:1},c:{value:c},r:{value:r}}})); if(mt.map) mt.map.colorSpace=T.NoColorSpace; 
   if(mt.map){ o.material.fragmentShader=F.replace("texture2D(map,u).rgb*base","pow(texture2D(map,u).rgb,vec3(2.2))"); } else o.material.fragmentShader=F.replace("texture2D(map,u).rgb*base","base");
   const P=geo.attributes.position; for(let i=0;i<P.count;i+=7) wide=Math.max(wide,Math.hypot(P.getX(i),P.getZ(i))); scene.add(o); all.push(o); if(leaf) leafy.push(o); });
 let half=0; for(const e of J.heights){ const a=e*Math.PI/180; half=Math.max(half,wide,high/2*Math.cos(a)+wide*Math.sin(a)*.9); } half*=1.02; cam.left=cam.bottom=-half; cam.right=cam.top=half; cam.near=.1; cam.far=half*8; cam.updateProjectionMatrix();
 await say("log/"+name,JSON.stringify({high,wide,half,meshes:all.map(o=>1).length,leafy:leafy.length,names:[...new Set(all.map(o=>o.geometry.attributes.position.count))]}));
 for(const [pass,mode,bare] of [["colour",0,0],["shape",1,0],["bare",1,1]]){
  for(const o of leafy) o.visible=!bare; for(const o of all) o.material.uniforms.mode.value=mode; R.setRenderTarget(sheet); R.setViewport(0,0,W,HH); R.clear();
  J.heights.forEach((e,j)=>{ for(let i=0;i<J.turns;i++){ const a=i/J.turns*2*Math.PI, h=e*Math.PI/180, d=half*4; cam.position.set(Math.sin(a)*Math.cos(h)*d,high/2+Math.sin(h)*d,Math.cos(a)*Math.cos(h)*d); cam.up.set(0,1,0); cam.lookAt(0,high/2,0);
    R.setRenderTarget(big); R.clear(); R.render(scene,cam); sheet.viewport.set(i*S,j*S,S,S); R.setRenderTarget(sheet); R.render(QS,qc); } });
  const px=new Uint8Array(W*HH*4); R.readRenderTargetPixels(sheet,0,0,W,HH,px); await say(`sheet/${name}/${pass}`,px); }
 all.forEach(o=>o.geometry.dispose()); }
}catch(e){ await say("log/error",String(e.stack||e)); } await say("done","");
</script>"""


def spread(rgb, solid):
    """Fill the empty parts with the colours next to them, so small versions of the picture get no dark edges."""
    from scipy.ndimage import distance_transform_edt
    at = distance_transform_edt(~solid, return_distances=False, return_indices=True)
    return rgb[tuple(at)]


def trees(models):
    sheets, info, began = {}, {}, time.time()

    def got(name, raw):
        kind, *rest = name.split("/")
        if kind == "log":
            print("  ", round(time.time() - began), "s", rest, raw.decode()[:200], flush=True)
            if rest[0] == "error":
                raise RuntimeError(raw.decode())
            if raw[:1] == b"{":
                info[rest[0]] = json.loads(raw)
        else:
            sheets[tuple(rest)] = np.frombuffer(raw, np.uint8).reshape(len(HEIGHTS), TILE, TILE * TURNS, 4)[:, ::-1].reshape(-1, TILE * TURNS, 4)

    def photograph(m):
        for wait in (40, 60, 90):                                           # a hidden Chrome sometimes hangs at the start: try again
            try:
                return run_page(BAKE.replace("__JOB__", json.dumps(dict(models=[m], tile=TILE, turns=TURNS, heights=HEIGHTS))), RAW, got, timeout=wait)
            except TimeoutError:
                print("  ", m, "- no answer, trying again", flush=True)
        raise TimeoutError(m)
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(photograph, models))
    size = (len(HEIGHTS) * TILE, TILE * TURNS)
    colour, shape, bare = (np.zeros((3 * size[0], 2 * size[1], 3), np.uint8) for _ in range(3))
    for k, m in enumerate(models):
        at = (slice(k // 2 * size[0], (k // 2 + 1) * size[0]), slice(k % 2 * size[1], (k % 2 + 1) * size[1]))
        c, s, b = (sheets[m, p] for p in ("colour", "shape", "bare"))
        solid = c[..., 3] > 40
        colour[at] = spread(c[..., :3], solid)
        n = spread(s[..., :3], solid)
        shape[at] = np.dstack([c[..., 3], n[..., 2], b[..., 3]])                                   # alpha, openness, alpha without leaves
        bare[at] = np.dstack([n[..., 0], n[..., 1], spread(b[..., :3], b[..., 3] > 40)[..., 0]])   # direction x, y, direction x of the bare tree
    for name, a, q in (("trees_colour", colour, 88), ("trees_shape", shape, 92), ("trees_side", bare, 88)):
        Image.fromarray(a).save(OUT / f"{name}.webp", quality=q, method=3)
    return {m: dict(high=round(i["high"], 3), wide=round(i["wide"], 3), half=round(i["half"], 3)) for m, i in info.items()}


def grounds():
    out = []
    for k, name in enumerate(GROUNDS):
        d, n, h = (np.asarray(Image.open(RAW / "ground" / f"{name}_{kind}.jpg").convert("RGB")) for kind in ("Diffuse", "nor_gl", "Displacement"))
        lo, hi = np.percentile(h[..., 0], (1, 99))
        Image.fromarray(d).save(OUT / f"ground{k}.jpg", quality=86)
        Image.fromarray(np.dstack([n[..., 0], n[..., 1], np.clip((h[..., 0] - lo) / max(hi - lo, 1) * 255, 0, 255).astype(np.uint8)])).save(OUT / f"relief{k}.jpg", quality=86)
        out.append([round(float(v), 4) for v in ((d / 255.) ** 2.2).mean((0, 1))])
    return out


def flames(kinds=4, frames=48, w=64, h=96, k=2):
    """Moving flames, computed here (a small 2D hot-gas simulation; only a picture, nothing to do with the fire model).
    Four different flames, `frames` pictures each that repeat without a jump. Grey value = how hot."""
    from scipy.ndimage import gaussian_filter, map_coordinates, zoom
    W, H, warm = w * k // 2, h * k // 2, 70                                 # computed on a W x H grid, rows count upwards
    yy, xx = np.meshgrid(np.arange(H), np.arange(W), indexing="ij")
    ky, kx = np.meshgrid(np.fft.fftfreq(2 * H) * 2 * np.pi, np.fft.fftfreq(W) * 2 * np.pi, indexing="ij")
    k2 = kx ** 2 + ky ** 2
    k2[0, 0] = 1
    sheets = []
    for kind in range(kinds):
        rng = np.random.default_rng(40 + kind)
        u, v, T, film = np.zeros((H, W)), np.zeros((H, W)), np.zeros((H, W)), []
        wide = [.30, .22, .36, .17][kind] * W
        for n in range(warm + frames + 12):
            for _ in range(3):
                back = lambda f, m="nearest": map_coordinates(f, [yy - v, xx - u], order=1, mode=m)             # noqa: E731
                u, v, T = back(u), back(v), back(T, "constant")
                puff = zoom(rng.random((3, 12)), (H / 3, W / 12), order=1)
                spot = np.exp(-((xx - W / 2 - 2 * np.sin(n * .3 + kind)) / wide) ** 4) * (yy < 5)
                T = np.maximum(T, spot * np.clip(1.9 * puff - .35, 0, 1.3))
                T = np.maximum(T - .013 - .035 * np.exp(-T * 5), 0)                                            # thin, cool parts go out first
                v = (v + .16 * T + .25 * spot * puff) * .985
                u = (u + gaussian_filter(rng.standard_normal((H, W)), 4) * 1.3 * (T > .05)) * .90
                curl = np.gradient(v, axis=1) - np.gradient(u, axis=0)                                          # keeps small swirls alive
                gy, gx = np.gradient(np.abs(curl))
                size = np.hypot(gx, gy) + 1e-5
                u, v = u + .16 * gy / size * curl, v - .16 * gx / size * curl
                U, V, D = np.vstack([u, u[::-1]]), np.vstack([v, -v[::-1]]), np.vstack([T, T[::-1]])
                fu, fv, grow = np.fft.fft2(U), np.fft.fft2(V), np.fft.fft2(gaussian_filter(D, 1) * .045 - .045 * D.mean())
                p = (kx * fu + ky * fv + 1j * grow) / k2                                                        # solid ground below; hot gas expands
                u, v = np.fft.ifft2(fu - kx * p).real[:H], np.fft.ifft2(fv - ky * p).real[:H]
            if n >= warm:
                film.append(T.copy())
        film = np.array(film)
        mix = np.linspace(1, 0, 12)[:, None, None]                          # blend the start into what follows the end
        film[:12] = film[:12] * (1 - mix) + film[frames:frames + 12] * mix
        edge = np.clip((W / 2 - 1 - np.abs(xx - W / 2 + .5)) / 4, 0, 1) * np.clip((H - 1 - yy) / 8, 0, 1)
        film = [np.clip(zoom(f * edge, 2 / k * w / W * k / 2, order=1), 0, 1.3) / 1.3 for f in film[:frames]]
        sheets.append(np.vstack([np.hstack([f[::-1] for f in film[r * 16:(r + 1) * 16]]) for r in range(frames // 16)]))
    return (np.vstack(sheets) * 255).astype(np.uint8)


def read_hdr(path):
    """Radiance .hdr -> float32 picture (only the common run-length form)."""
    raw = Path(path).read_bytes()
    at = raw.index(b"\n\n") + 2
    end = raw.index(b"\n", at)
    _, h, _, w = raw[at:end].split()
    h, w, at = int(h), int(w), end + 1
    out = np.zeros((h, 4, w), np.uint8)
    for y in range(h):
        assert raw[at] == 2 and raw[at + 1] == 2
        at += 4
        for ch in range(4):
            x = 0
            while x < w:
                n = raw[at]
                if n > 128:
                    out[y, ch, x:x + n - 128] = raw[at + 1]
                    x, at = x + n - 128, at + 2
                else:
                    out[y, ch, x:x + n] = np.frombuffer(raw, np.uint8, n, at + 1)
                    x, at = x + n, at + 1 + n
    e = out[:, 3].astype(np.float32)
    return np.moveaxis(out[:, :3], 1, 2).astype(np.float32) * np.ldexp(1., out[:, 3].astype(int) - 136)[..., None].astype(np.float32) * (e > 0)[..., None]


def sky():
    a = read_hdr(RAW / "sky" / f"{SKY}.hdr")
    h, w, _ = a.shape
    lum = a.sum(2)
    r, c = np.unravel_index(lum.argmax(), lum.shape)
    up = a[:h // 2]
    scale = float(np.percentile(up, 97))
    Image.fromarray((np.clip(up / scale / 2, 0, 1) ** (1 / 2.2) * 255 + .5).astype(np.uint8)).save(OUT / "sky.jpg", quality=93)
    weight = np.cos(np.linspace(np.pi / 2, 0, h // 2))[:, None, None]
    calm = np.minimum(up, scale * 1.5) / scale
    return dict(sun_height=round(float(90 - 180 * (r + .5) / h), 1), sun_turn=round(float(360 * (c + .5) / w), 1),
                horizon=[round(float(v), 3) for v in calm[-h // 24:].mean((0, 1))], dome=[round(float(v), 3) for v in (calm * weight).sum((0, 1)) / weight.sum() / w])


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    MODELS = [m for m in TREES + SHRUBS if (RAW / "models" / m / f"{m}.bin").exists()]
    look = dict(tile=TILE, turns=TURNS, heights=HEIGHTS, models=MODELS, trees=sum(m in TREES for m in MODELS), grounds=GROUNDS, sky=SKY)
    with ThreadPoolExecutor(4) as ex:                                   # the four jobs do not depend on each other
        jobs = dict(ground_mean=ex.submit(grounds), light=ex.submit(sky), size=ex.submit(trees, MODELS), flames=ex.submit(flames))
    Image.fromarray(jobs.pop("flames").result()).save(OUT / "flames.jpg", quality=90)
    look.update({k: j.result() for k, j in jobs.items()})
    (OUT / "look.json").write_text(json.dumps(look, indent=1), encoding="utf-8")
    print(json.dumps(look))
    print("total MB", round(sum(p.stat().st_size for p in OUT.iterdir()) / 1e6, 1))
