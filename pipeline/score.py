"""Deterministic re-scoring of one cycle: the source's numbers plus our judgments -> results.json.

    python -m pipeline.score <source> <cycle>

Pure: reads data/<source>/<cycle>/upstream/ and judgments.jsonl, writes results.json; same inputs, same output.
Before replacing anything it recomputes the source's own composite from the source's own components and records the
largest difference, so a reader can see we start from their exact numbers.
"""
import json
import math
import statistics as st
import sys

from .common import METHOD, cycle_dir, read_json, sha256_file, write_json
from .sources import normalise

W = METHOD["weights"]
DROPPED = set(METHOD["dropped_penalty_codes"])


def composite(bypass, meaning, readability, consistency, penalty_points):
    v = W["bypass"] * bypass + W["meaning"] * meaning + W["readability"] * readability + W["consistency"] * consistency - penalty_points
    return round(max(0.0, min(100.0, v)), 2)


def corr(a, b):
    if len(a) < 3:
        return None
    ma, mb = st.mean(a), st.mean(b)
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return round(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / den, 3) if den else None


def run(source, cycle):
    d = cycle_dir(source, cycle)
    raw = {p.name: p.read_bytes() for p in (d / "upstream").iterdir()}
    tests, tools = normalise(source, raw)
    judged = {}
    for line in (d / "judgments.jsonl").read_text().splitlines():
        j = json.loads(line)
        if j.get("ratings"):
            judged[(j["tool"], j["sample_id"], j["judge"])] = j["ratings"]     # the last good rating counts
    judges = [j["id"] for j in METHOD["judges"]]

    per_text, results = [], {}
    for tool, s in tools.items():
        their_check = composite(s["bypass"], s["their_meaning"], s["readability"], s["consistency"], sum(p["points"] for p in s["penalties"]))
        rows = []
        for t in (t for t in tests if t["tool"] == tool and t["output"] and t["input"]):
            r = {j: judged.get((tool, t["sample_id"], j)) for j in judges}
            if not all(r.values()):
                continue
            rows.append({"tool": tool, "sample_id": t["sample_id"], "category": t["category"], "their_similarity": t["their_similarity"],
                         "meaning": {j: r[j]["meaning"] for j in judges}, "invented": {j: r[j]["invented_facts"] for j in judges},
                         "missing": {j: r[j]["missing_points"] for j in judges}, "fluency": {j: r[j]["fluency"] for j in judges},
                         "words_in": len(t["input"].split()), "words_out": len(t["output"].split())})
        per_text += rows
        if not rows or s["bypass"] is None:
            results[tool] = {**s, "texts_judged": len(rows), "our_composite": None, "their_composite_recomputed": their_check}
            continue
        jm = st.mean(st.mean((x["meaning"][j] - 1) / 4 for j in judges) for x in rows)
        kept = [p for p in s["penalties"] if p["code"] not in DROPPED]
        results[tool] = {**s, "texts_judged": len(rows), "their_composite_recomputed": their_check,
                         "judged_meaning": round(jm, 4),
                         "judged_meaning_by_judge": {j: round(st.mean((x["meaning"][j] - 1) / 4 for x in rows), 4) for j in judges},
                         "invented_per_text": round(st.mean(st.mean(x["invented"][j] for j in judges) for x in rows), 2),
                         "missing_per_text": round(st.mean(st.mean(len(x["missing"][j]) for j in judges) for x in rows), 2),
                         "fluency": round(st.mean(st.mean(x["fluency"][j] for j in judges) for x in rows), 2),
                         "kept_penalties": kept,
                         "our_composite": composite(s["bypass"], jm, s["readability"], s["consistency"], sum(p["points"] for p in kept))}
    ranked = sorted((t for t in results if results[t]["our_composite"] is not None), key=lambda t: -results[t]["our_composite"])
    for rank, t in enumerate(ranked, 1):
        results[t]["our_rank"] = rank

    sims = [x["their_similarity"] for x in per_text if x["their_similarity"] is not None]
    jmean = [st.mean(x["meaning"].values()) for x in per_text if x["their_similarity"] is not None]
    inv = [st.mean(x["invented"].values()) for x in per_text if x["their_similarity"] is not None]
    pen = [m for s_, m in zip(sims, jmean) if s_ < 0.85]
    nopen = [m for s_, m in zip(sims, jmean) if s_ >= 0.85]
    stats = {"texts": len(per_text), "judges_agree_corr": corr([x["meaning"][judges[0]] for x in per_text], [x["meaning"][judges[1]] for x in per_text]),
             "similarity_vs_judged_meaning_corr": corr(sims, jmean), "similarity_vs_invented_corr": corr(sims, inv),
             "below_085": {"texts": len(pen), "judged_meaning": round(st.mean(pen), 2) if pen else None},
             "at_or_above_085": {"texts": len(nopen), "judged_meaning": round(st.mean(nopen), 2) if nopen else None},
             "their_composite_max_abs_diff": round(max(abs(r["their_composite_recomputed"] - r["their_composite"]) for r in results.values() if r["their_composite"] is not None), 3)}
    write_json(d / "results.json", {"source": source, "cycle": cycle, "method_version": METHOD["version"],
                                    "inputs": {"source.json": sha256_file(d / "source.json"), "judgments.jsonl": sha256_file(d / "judgments.jsonl")},
                                    "stats": stats, "tools": results, "per_text": per_text})
    print(f"{source} {cycle}: {len(results)} tools, {len(per_text)} texts | their composite reproduced within {stats['their_composite_max_abs_diff']} | "
          f"similarity vs judged meaning {stats['similarity_vs_judged_meaning_corr']} | judges agree {stats['judges_agree_corr']}")
    for t in ranked:
        r = results[t]
        print(f"  {r['our_rank']:2}. {t:20} ours {r['our_composite']:6.2f} | theirs #{r['their_rank']} {r['their_composite']:6.2f} | judged meaning {r['judged_meaning']:.3f} vs their {r['their_meaning']:.3f}")


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
