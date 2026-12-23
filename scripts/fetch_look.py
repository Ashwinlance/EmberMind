"""One-off download of the free CC0 pictures and models behind the drone and satellite look (needs internet, no key).

    python scripts/fetch_look.py      -> data/raw/look/ (about 260 MB, gitignored; only the small baked results are kept in the project)

Everything comes from Poly Haven (https://polyhaven.com, licence CC0). three.js' own model loader (MIT) is needed for baking only.
Every file is checked against the checksum Poly Haven publishes."""
import concurrent.futures as cf
import hashlib
import json
import urllib.request
from pathlib import Path

OUT = Path("data/raw/look")
TREES = ["island_tree_01", "island_tree_02", "tree_small_02"]
SHRUBS = ["searsia_burchellii", "searsia_lucida"]
GROUNDS = ["withered_grass", "leafy_grass", "forest_leaves_02", "dry_ground_rocks", "aerial_rocks_02", "burned_ground_01"]
SKY = "table_mountain_1_puresky"
LOADER = "https://cdn.jsdelivr.net/npm/three@0.159.0/examples/jsm/"


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "asset-fetch/1.0"}), timeout=300).read()


def save(job):
    url, md5, path = job
    if path.exists() and (md5 is None or hashlib.md5(path.read_bytes()).hexdigest() == md5):
        return 0
    raw = get(url)
    if md5 and hashlib.md5(raw).hexdigest() != md5:
        raise ValueError(f"checksum of {path.name} is wrong")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    print(f"  {path.as_posix()}  {len(raw) / 1e6:.1f} MB", flush=True)
    return len(raw)


def jobs():
    info = lambda name: json.loads(get(f"https://api.polyhaven.com/files/{name}"))      # noqa: E731
    for name in TREES + SHRUBS:
        g = info(name)["gltf"]["1k"]["gltf"]
        yield g["url"], g["md5"], OUT / "models" / name / f"{name}.gltf"
        for rel, f in g["include"].items():
            if ".." in Path(rel).parts or Path(rel).is_absolute():
                raise ValueError(f"unexpected file name {rel}")
            yield f["url"], f["md5"], OUT / "models" / name / rel
    for name in GROUNDS:
        d = info(name)
        for kind in ("Diffuse", "nor_gl", "Displacement"):
            f = d[kind]["1k"]["jpg"]
            yield f["url"], f["md5"], OUT / "ground" / f"{name}_{kind}.jpg"
    f = info(SKY)["hdri"]["2k"]["hdr"]
    yield f["url"], f["md5"], OUT / "sky" / f"{SKY}.hdr"
    yield "https://cdn.jsdelivr.net/npm/three@0.159.0/build/three.module.js", None, OUT / "bake" / "three.module.js"
    for f in ("loaders/GLTFLoader.js", "utils/BufferGeometryUtils.js"):
        yield LOADER + f, None, OUT / "bake" / "jsm" / f


if __name__ == "__main__":
    with cf.ThreadPoolExecutor(6) as ex:
        n = sum(ex.map(save, list(jobs())))
    print(f"done, {n / 1e6:.0f} MB downloaded -> {OUT}")
