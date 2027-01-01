"""One pass of the whole pipeline. This is what the scheduled GitHub Action runs.

    python -m pipeline.run              # new cycles only, then verify and build
    python -m pipeline.run --dry-run    # only list what would be fetched and judged

For every source: list the cycles upstream; any cycle without results.json is fetched (pinned to the upstream commit),
judged, scored. Cycles that already have results are frozen and never touched again. Then every cycle is verified and
the site rebuilt. Judging needs OPENAI_API_KEY and GOOGLE_API_KEY; everything else needs no key.
A cycle that fails a check (commit-reveal, manifest) is still fetched for the record but not judged or published.
"""
import sys

from . import build_site, evidence, extras, fetch, judge, ping, score, verify
from .common import DATA, cycle_dir, read_json, without_keys
from .sources import SOURCES


# Cycles before this one are never judged automatically: back-filling costs API money and is a deliberate decision
# (python -m pipeline.run --since 2026-09 does it by hand).
FIRST_CYCLE = "2026-12"


def remove_keys(folder):
    for p in [*folder.glob("*.json"), *folder.glob("*.jsonl")]:
        text = p.read_text()
        if (clean := without_keys(text)) != text:
            p.write_text(clean)


def main(argv):
    dry = "--dry-run" in argv
    since = argv[argv.index("--since") + 1] if "--since" in argv else FIRST_CYCLE
    ok, bad, _ = verify.check_prereg()
    if not ok:
        sys.exit(f"method files changed since pre-registration ({', '.join(bad)}); bump the method version and run pipeline.prereg first")
    new, pending = [], []
    for source in SOURCES:
        for cycle in fetch.list_cycles(source):
            if cycle >= since and not (cycle_dir(source, cycle) / "results.json").exists():
                # a cycle that is already pinned here is complete; otherwise wait until upstream has published all of it
                missing = [] if (cycle_dir(source, cycle) / "source.json").exists() else fetch.missing_files(source, cycle)
                if missing:
                    pending.append(f"{source} {cycle} (no {', '.join(missing)} yet)")
                else:
                    new.append((source, cycle))
    if pending:
        print("not published yet, checked again on the next run:", "; ".join(pending))
    print("new cycles:", ", ".join(f"{s} {c}" for s, c in new) or "none")
    if dry:
        return
    if new and (down := ping.check()):        # before paying for the judge that does work
        sys.exit(f"not judging anything, no answer from: {', '.join(down)}")
    for source, cycle in new:
        if not (cycle_dir(source, cycle) / "source.json").exists():   # a half-done cycle keeps its pinned commit
            fetch.get(source, cycle)
            extras.get(source, cycle)          # per-text detector scores for the detector and text-type pages
        checks = read_json(cycle_dir(source, cycle) / "source.json")["checks"]
        if checks.get("commit_reveal", {}).get("nonce_sha256_matches") is False or not all(checks.get("upstream_manifest", {}).values()):
            print(f"{source} {cycle}: the source's own proofs do not check out, not scoring it", checks)
            continue
        try:
            failed_ratings = judge.run(source, cycle)
        finally:
            remove_keys(cycle_dir(source, cycle))
        if failed_ratings:
            print(f"{source} {cycle}: some ratings failed, scoring on the next run")
            continue
        score.run(source, cycle)
        failed_evidence = evidence.run(source, cycle)
        remove_keys(cycle_dir(source, cycle))
        if failed_evidence:          # illustration only; a failure does not hold the cycle back
            print(f"{source} {cycle}: some evidence answers failed, retried on the next run")
    for d in sorted(DATA.glob("*/*")):
        if (d / "results.json").exists() and not (d / "extra.json").exists():
            extras.get(d.parent.name, d.name)
    failed = False
    for source, cycle in sorted((d.parent.name, d.name) for d in DATA.glob("*/*") if (d / "results.json").exists()):
        problems = verify.verify(source, cycle)
        print(f"verify {source} {cycle}: {'ok' if not problems else problems}")
        failed = failed or bool(problems)
    if failed:
        sys.exit("verification failed, site not rebuilt")
    build_site.build()


if __name__ == "__main__":
    main(sys.argv[1:])
