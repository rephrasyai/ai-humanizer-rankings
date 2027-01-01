"""Find the cycles a source has published and download one, pinned to the exact upstream git commit.

    python -m pipeline.fetch list                       # cycles per source, and which are already here
    python -m pipeline.fetch get <source> <cycle>       # e.g. get humanizerbench 2026-12

Files land in data/<source>/<cycle>/upstream/ next to source.json, which records the upstream commit, every file's
URL at that commit, its sha256 and size, and two checks of the source's own proofs: their manifest's hashes (where
they publish one) and their commit-reveal (sha256 of nonce.txt against commit.json).
"""
import datetime
import json
import sys
from urllib.parse import quote

from .common import cycle_dir, http_get, read_json, sha256_bytes, write_json
from .sources import FILES, OPTIONAL_FILES, SOURCES, cycle_key


def list_cycles(source):
    s = SOURCES[source]
    items = http_get(f"https://api.github.com/repos/{s['repo']}/contents/{quote(s['cycles_path'])}", as_json=True) or []
    found = {}
    for it in items:
        if it.get("type") == "dir" and cycle_key(it["name"]):
            found[cycle_key(it["name"])] = it["name"]
    return dict(sorted(found.items()))


def missing_files(source, cycle):
    """Required files the upstream folder does not have yet. Sources create the folder with only commit.json when a run
    starts and add the results days later, so a listed cycle is not necessarily a published one."""
    s = SOURCES[source]
    path = f"{s['cycles_path']}/{list_cycles(source)[cycle]}"
    items = http_get(f"https://api.github.com/repos/{s['repo']}/contents/{quote(path)}", as_json=True) or []
    have = {it["name"] for it in items}
    return [n for n in FILES if n not in have]


def get(source, cycle):
    s = SOURCES[source]
    folder = list_cycles(source).get(cycle)
    if not folder:
        raise SystemExit(f"{source} has no cycle {cycle}")
    path = f"{s['cycles_path']}/{folder}"
    commits = http_get(f"https://api.github.com/repos/{s['repo']}/commits", params={"path": path, "per_page": 1}, as_json=True)
    sha = commits[0]["sha"]
    out = cycle_dir(source, cycle)
    files, raw = [], {}
    for name in FILES + OPTIONAL_FILES:
        url = f"https://raw.githubusercontent.com/{s['repo']}/{sha}/{quote(path)}/{name}"
        b = http_get(url)
        if b is None:
            if name in FILES:
                raise SystemExit(f"{source} {cycle}: {name} is missing upstream")
            continue
        (out / "upstream").mkdir(parents=True, exist_ok=True)
        (out / "upstream" / name).write_bytes(b)
        raw[name] = b
        files.append({"name": name, "url": url, "sha256": sha256_bytes(b), "bytes": len(b)})

    checks = {}
    if "manifest.json" in raw:            # their own per-file hashes
        listed = {f["path"]: f["sha256"] for f in json.loads(raw["manifest.json"]).get("files", [])}
        checks["upstream_manifest"] = {n: (listed.get(n) == sha256_bytes(raw[n]) if n in listed else None) for n in raw if n != "manifest.json"}
    try:                                  # their commit-reveal of the prompt draw
        commit = json.loads(raw["commit.json"])
        want = commit.get("nonce_sha256") or commit.get("committed_hash") or commit.get("nonce_hash")
        nonce = raw["nonce.txt"].decode().strip()
        checks["commit_reveal"] = {"committed_at": commit.get("committed_at") or commit.get("started_at"),
                                   "nonce_sha256_matches": sha256_bytes(nonce.encode()) == want}
    except Exception as e:
        checks["commit_reveal"] = {"error": str(e)[:120]}

    write_json(out / "source.json", {"source": source, "cycle": cycle, "upstream_folder": folder, "repo": s["repo"],
                                     "commit": sha, "commit_url": f"https://github.com/{s['repo']}/tree/{sha}/{quote(path)}",
                                     "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                                     "files": files, "checks": checks})
    print(f"{source} {cycle}: {len(files)} files at {sha[:10]} | checks {json.dumps(checks)[:200]}")


if __name__ == "__main__":
    if sys.argv[1] == "list":
        for src in SOURCES:
            have = {p.name for p in (cycle_dir(src, "x").parent.glob("*")) if (p / "source.json").exists()}
            print(src, {c: ("here" if c in have else "new") for c in list_cycles(src)})
    else:
        get(sys.argv[2], sys.argv[3])
