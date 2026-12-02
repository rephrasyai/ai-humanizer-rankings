"""Extra upstream files used only by the per-detector and per-text-type pages (not by the score).

    python -m pipeline.extras <source> <cycle>

Downloads the source's per-text detector scores at the same upstream commit as source.json into
data/<source>/<cycle>/upstream_extra/ and records name, URL, sha256 and size in extra.json, checked against the
source's own manifest where it has one. verify.py re-checks these hashes. Kept apart from upstream/ so that adding a
view never touches a scored cycle's inputs.
"""
import json
import sys
from urllib.parse import quote

from .common import cycle_dir, http_get, read_json, sha256_bytes, write_json

EXTRA_FILES = ["detector-scores.json"]


def get(source, cycle):
    d = cycle_dir(source, cycle)
    src = read_json(d / "source.json")
    base = f"https://raw.githubusercontent.com/{src['repo']}/{src['commit']}/data/cycles/{quote(src['upstream_folder'])}/"
    out = d / "upstream_extra"
    out.mkdir(exist_ok=True)
    manifest = {}
    if (d / "upstream" / "manifest.json").exists():
        manifest = {x["path"]: x["sha256"] for x in json.loads((d / "upstream" / "manifest.json").read_bytes()).get("files", [])}
    files, checks = [], {}
    for name in EXTRA_FILES:
        b = http_get(base + quote(name))
        if b is None:
            continue
        (out / name).write_bytes(b)
        h = sha256_bytes(b)
        files.append({"name": name, "url": base + quote(name), "sha256": h, "bytes": len(b)})
        if name in manifest:
            checks[name] = manifest[name] == h
    write_json(d / "extra.json", {"commit": src["commit"], "files": files, "upstream_manifest": checks})
    print(f"{source} {cycle}: {len(files)} extra files, manifest {checks or 'n/a'}")


def load_detector_scores(source, cycle):
    p = cycle_dir(source, cycle) / "upstream_extra" / "detector-scores.json"
    return json.loads(p.read_bytes()) if p.exists() else None


if __name__ == "__main__":
    get(sys.argv[1], sys.argv[2])
