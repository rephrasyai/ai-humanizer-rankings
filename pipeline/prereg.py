"""Pre-registration: fix the method before a cycle is scored.

    python -m pipeline.prereg            # write method/prereg.json for the current method version
    python -m pipeline.prereg --check    # exit 1 if a method file changed since

prereg.json holds the sha256 of every file that decides a score (method, judge prompt, scoring code, data mapping).
Committing it to git before a cycle appears upstream is the proof that the method was not tuned to that cycle's
results: the commit time is public, and verify.py fails if any of these files changes afterwards. A real change of
method means a new version number and a new prereg.json, and only applies to later cycles.
"""
import datetime
import sys

from .common import METHOD, ROOT, read_json, sha256_file, write_json

FILES = ["method/method.json", METHOD["judge_prompt_file"], "pipeline/score.py", "pipeline/sources.py", "pipeline/judge.py"]

if __name__ == "__main__":
    path = ROOT / "method/prereg.json"
    if "--check" in sys.argv:
        pre = read_json(path)
        bad = [f for f, h in pre["files"].items() if sha256_file(ROOT / f) != h]
        print("ok" if not bad else "changed: " + ", ".join(bad))
        sys.exit(1 if bad else 0)
    write_json(path, {"version": METHOD["version"], "written": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                      "note": "Method v2 was written on 2026-12-02, after the December 2026 cycles of both sources had been looked at "
                              "(v2 only swaps the second judge; see method.json 'changes'). Those cycles are therefore marked as "
                              "not pre-registered. Every later cycle is scored with the files hashed here, committed before the "
                              "cycle was published upstream.",
                      "files": {f: sha256_file(ROOT / f) for f in FILES}})
    print("wrote", path)
