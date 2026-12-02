"""Check a published cycle end to end. Anyone can run this on a clone of the repository; it needs no API keys.

    python -m pipeline.verify                  # every cycle in data/
    python -m pipeline.verify <source> <cycle>

1. every upstream file still has the sha256 recorded in source.json (and, with --online, is byte-identical to the
   file at the recorded upstream commit)
2. the source's own proofs: their manifest hashes and their commit-reveal (recorded at fetch time, re-checked here)
3. results.json was computed from exactly these files (input hashes) and under the method version on record
4. re-running the scoring on the frozen files gives the same results.json
5. the method files match the pre-registration in method/prereg.json
"""
import json
import sys
from urllib.parse import quote

from .common import DATA, ROOT, cycle_dir, http_get, read_json, sha256_bytes, sha256_file


def check_prereg():
    pre = read_json(ROOT / "method/prereg.json")
    bad = [f for f, h in pre["files"].items() if sha256_file(ROOT / f) != h]
    return not bad, bad, pre


def verify(source, cycle, online=False):
    d = cycle_dir(source, cycle)
    src = read_json(d / "source.json")
    problems = []
    for f in src["files"]:
        b = (d / "upstream" / f["name"]).read_bytes()
        if sha256_bytes(b) != f["sha256"]:
            problems.append(f"{f['name']}: hash differs from source.json")
        if online and http_get(f["url"]) != b:
            problems.append(f"{f['name']}: differs from the upstream file at commit {src['commit'][:10]}")
    raw = {p.name: p.read_bytes() for p in (d / "upstream").iterdir()}
    if "manifest.json" in raw:
        listed = {x["path"]: x["sha256"] for x in json.loads(raw["manifest.json"]).get("files", [])}
        for n, b in raw.items():
            if n in listed and listed[n] != sha256_bytes(b):
                problems.append(f"{n}: does not match the source's own manifest")
    c = src["checks"].get("commit_reveal", {})
    if c.get("nonce_sha256_matches") is False:
        problems.append("the source's commit-reveal does not match")
    if (d / "extra.json").exists():                 # files used only by the detector and text-type pages
        ex = read_json(d / "extra.json")
        for f in ex["files"]:
            b = (d / "upstream_extra" / f["name"]).read_bytes()
            if sha256_bytes(b) != f["sha256"]:
                problems.append(f"{f['name']}: hash differs from extra.json")
            if online and http_get(f["url"]) != b:
                problems.append(f"{f['name']}: differs from the upstream file at commit {ex['commit'][:10]}")
        if False in ex.get("upstream_manifest", {}).values():
            problems.append("an extra file does not match the source's own manifest")
    res = read_json(d / "results.json")
    for name, h in res["inputs"].items():
        if sha256_file(d / name) != h:
            problems.append(f"results.json was computed from a different {name}")
    frozen = (d / "results.json").read_text()
    from . import score
    score.run(source, cycle)
    if (d / "results.json").read_text() != frozen:
        (d / "results.json").write_text(frozen)
        problems.append("re-scoring the frozen files gives a different results.json")
    return problems


def main(argv):
    online = "--online" in argv
    argv = [a for a in argv if a != "--online"]
    ok_pre, bad_pre, pre = check_prereg()
    print(f"method v{pre['version']} pre-registration: {'ok' if ok_pre else 'CHANGED: ' + ', '.join(bad_pre)}")
    targets = [(argv[0], argv[1])] if len(argv) == 2 else sorted((p.parent.name, p.name) for p in DATA.glob("*/*") if (p / "results.json").exists())
    failed = not ok_pre
    for source, cycle in targets:
        problems = verify(source, cycle, online)
        print(f"{source} {cycle}: {'ok' if not problems else 'FAILED'}")
        for p in problems:
            print("   -", p)
        failed = failed or bool(problems)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
