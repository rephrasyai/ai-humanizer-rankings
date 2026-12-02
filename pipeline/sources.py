"""The benchmarks we re-score, and how their published files map onto one common shape.

Both publish each monthly cycle as a folder in a public GitHub repository (data under CC BY 4.0) with the same
framework: tests.json (every input and output), leaderboard.json (their scores), commit.json + nonce.txt (their
commit-reveal of the prompt draw). Field names differ slightly; normalise() returns
  tests:  [{tool, sample_id, category, input, output, status, their_similarity}]
  tools:  {tool: {their_composite, their_rank, bypass, their_meaning, readability, consistency, penalties:
                  [{code, count, points}], settings, plan}}
"""
import json

SOURCES = {
    "aihumanizerbenchmark": {
        "name": "AI Humanizer Benchmark",
        "site": "https://aihumanizerbenchmark.com",
        "repo": "AIHumanizerBenchmark/AIHumanizerBenchmark",
        "cycles_path": "data/cycles",
        "operator": "the team behind UndetectedGPT (disclosed on their site)",
        "license": "CC BY 4.0",
    },
    "humanizerbench": {
        "name": "HumanizerBench",
        "site": "https://humanizerbench.com",
        "repo": "HumanizerBench/humanizerbench",
        "cycles_path": "data/cycles",
        "operator": "WriteHuman (disclosed on their site)",
        "license": "CC BY 4.0",
    },
}
FILES = ["tests.json", "leaderboard.json", "commit.json", "nonce.txt", "samples.json"]
OPTIONAL_FILES = ["manifest.json"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def cycle_key(folder):
    """'2026-12' or 'December 2026' -> '2026-12' (sortable); None for anything else."""
    if len(folder) == 7 and folder[4] == "-" and folder[:4].isdigit():
        return folder
    parts = folder.split()
    if len(parts) == 2 and parts[0] in MONTHS and parts[1].isdigit():
        return f"{parts[1]}-{MONTHS.index(parts[0]) + 1:02d}"
    return None


def _penalties(items):
    out = []
    for p in items or []:
        count = p.get("occurrences", p.get("count", 0))
        delta = p.get("delta", p.get("score_delta", 0))
        out.append({"code": p.get("code"), "count": count, "points": abs(float(delta))})
    return out


def normalise(source, raw):
    """raw: {filename: bytes}. Returns (tests, tools)."""
    tests_raw = json.loads(raw["tests.json"])
    lb = json.loads(raw["leaderboard.json"])
    tests = []
    for t in tests_raw:
        tool = t.get("humanizer") or t.get("humanizer_slug")
        output = t.get("output") if "output" in t else t.get("output_text")
        tests.append({"tool": tool, "sample_id": t.get("sample_id"), "category": t.get("category"),
                      "input": t.get("input") if "input" in t else t.get("input_text"), "output": output,
                      "status": t.get("status"), "their_similarity": t.get("meaning_preservation")})
    if source == "humanizerbench" or "humanizers" in lb:
        samples = {s["id"]: s for s in json.loads(raw["samples.json"])} if raw.get("samples.json") else {}
        for t in tests:
            if not t["category"] and t["sample_id"] in samples:
                t["category"] = samples[t["sample_id"]].get("category")
        tools = {}
        for h in lb["humanizers"]:
            s = h.get("scores") or {}
            tools[h["slug"]] = {"their_composite": s.get("composite"), "their_rank": h.get("rank"),
                                "bypass": s.get("bypass_rate"), "their_meaning": s.get("meaning_preservation"),
                                "readability": s.get("readability"), "consistency": s.get("consistency_across_categories"),
                                "penalties": _penalties(h.get("penalties_applied")), "settings": h.get("settings_used"),
                                "plan": h.get("plan_tier_used")}
    else:
        ranked = sorted((r for r in lb["results"] if not r.get("unavailable")), key=lambda r: -r["composite"])
        tools = {}
        for rank, r in enumerate(ranked, 1):
            tools[r["slug"]] = {"their_composite": r.get("composite"), "their_rank": rank, "bypass": r.get("bypassRate"),
                                "their_meaning": r.get("meaningPreservation"), "readability": r.get("readability"),
                                "consistency": r.get("consistency"), "penalties": _penalties(r.get("penalties")),
                                "settings": r.get("settings_used"), "plan": r.get("plan_tier_used")}
    return tests, tools
