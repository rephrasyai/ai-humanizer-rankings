"""Per-detector and per-text-type views of a scored cycle. Presentation only: the main score is score.py's.

Per detector: the benchmark's own pass rate per detector (leaderboard), next to our judged meaning.
Per text type: the main formula applied to one text type's texts (42 bypass + 32 judged meaning + 16 readability +
10 consistency, no penalties; consistency is across text types, so the tool's overall value is used). Bypass per text
is the mean of the detector scores, as both benchmarks define it; check() confirms that the per-text data reproduces
the benchmark's published per-detector rates and readability before any of it is shown.
"""
import json
import statistics as st

from .extras import load_detector_scores

W = {"bypass": 42, "meaning": 32, "readability": 16, "consistency": 10}
DETECTORS = {"gptzero": "GPTZero", "originality": "Originality.ai", "copyleaks": "Copyleaks", "pangram": "Pangram",
             "zerogpt": "ZeroGPT", "quillbot": "QuillBot AI Detector", "grammarly": "Grammarly AI Detector", "winston": "Winston AI"}
TYPES = {"academic_essay": ("academic-essays", "Academic essays", "academic essays"),
         "application_essay": ("application-essays", "Application essays", "application essays"),
         "blog_post": ("blog-posts", "Blog posts", "blog posts"),
         "business_email": ("business-emails", "Business emails", "business emails"),
         "marketing_copy": ("marketing-copy", "Marketing copy", "marketing copy"),
         "discussion_board": ("discussion-posts", "Discussion posts", "discussion board posts"),
         "news_article": ("news-articles", "News articles", "news articles")}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def per_text(c):
    """[(source tool slug, sample_id, category, bypass, readability)] from the benchmark's own per-text files."""
    up = c["dir"] / "upstream"
    ds = load_detector_scores(c["source"], c["cycle"])
    if ds is None:
        return None
    out = []
    if c["source"] == "aihumanizerbenchmark":
        tests = {t["test_id"]: t for t in json.loads((up / "tests.json").read_bytes())}
        for r in ds:
            t = tests.get(r["test_id"])
            xs = [v for v in r["scores"].values() if _num(v)]
            if t and xs:
                out.append((t["humanizer"], t["sample_id"], t["category"], st.mean(xs), t.get("readability"), r["scores"]))
    else:
        tests = {t["id"]: t for t in json.loads((up / "tests.json").read_bytes()) if t.get("status") == "complete"}
        samples = {s["id"]: s for s in json.loads((up / "samples.json").read_bytes())}
        sc = {}
        for r in ds:
            sc.setdefault(r["test_id"], {})[r["detector_slug"]] = r["raw_score"]
        for tid, t in tests.items():
            xs = [v for v in sc.get(tid, {}).values() if _num(v)]
            if xs:
                out.append((t["humanizer_slug"], t["sample_id"], samples.get(t["sample_id"], {}).get("category"), st.mean(xs),
                            t.get("readability"), sc[tid]))
    return out


def leaderboard_detectors(c):
    lb = json.loads((c["dir"] / "upstream" / "leaderboard.json").read_bytes())
    if c["source"] == "aihumanizerbenchmark":
        return {r["slug"]: r.get("perDetector") or {} for r in lb["results"]}
    return {h["slug"]: h.get("detector_breakdown") or {} for h in lb["humanizers"]}


def check(c, rows):
    """Largest difference between per-text data aggregated by us and the benchmark's published numbers."""
    lbd = leaderboard_detectors(c)
    worst_det = worst_read = 0.0
    for t in c["tools"]:
        mine = [r for r in rows if r[0] == t["slug"]]
        for det, v in lbd.get(t["slug"], {}).items():
            xs = [r[5][det] for r in mine if _num(r[5].get(det))]
            if xs and _num(v):
                worst_det = max(worst_det, abs(st.mean(xs) - v))
        rd = [r[4] for r in mine if _num(r[4])]
        if rd and _num(t.get("readability")):
            worst_read = max(worst_read, abs(st.mean(rd) - t["readability"]))
    return {"detectors": round(worst_det, 4), "readability": round(worst_read, 4)}


def detectors(c):
    """{detector: [tool dict + pass rate, sorted by pass rate]} from the leaderboard."""
    lbd = leaderboard_detectors(c)
    out = {}
    for t in c["tools"]:
        for det, v in lbd.get(t["slug"], {}).items():
            if _num(v):
                out.setdefault(det, []).append({"t": t, "pass": v})
    for det in out:
        out[det].sort(key=lambda x: (-x["pass"], -x["t"]["judged_meaning"]))
        for i, x in enumerate(out[det], 1):
            x["rank"] = i
    return out


def text_types(c):
    """{category: [{t, bypass, meaning, readability, invented, lost, texts, score, rank}]}, or None without per-text data."""
    rows = per_text(c)
    if rows is None:
        return None, None
    ok = check(c, rows)
    if ok["detectors"] > 0.001 or ok["readability"] > 0.01:      # our aggregation must match their published numbers
        return None, ok
    judged = {(x["tool"], x["sample_id"]): x for x in c["rows"]}
    out = {}
    for t in c["tools"]:
        for cat in sorted({r[2] for r in rows if r[0] == t["slug"] and r[2]}):
            rs = [r for r in rows if r[0] == t["slug"] and r[2] == cat]
            js = [judged[(t["slug"], r[1])] for r in rs if (t["slug"], r[1]) in judged]
            rd = [r[4] for r in rs if _num(r[4])]
            if not js or not rd:
                continue
            bypass, meaning, read = st.mean(r[3] for r in rs), st.mean((x["m"] - 1) / 4 for x in js), st.mean(rd)
            score = W["bypass"] * bypass + W["meaning"] * meaning + W["readability"] * read + W["consistency"] * t["consistency"]
            out.setdefault(cat, []).append({"t": t, "bypass": bypass, "meaning": meaning, "readability": read, "texts": len(js),
                                            "invented": st.mean(x["inv"] for x in js), "lost": st.mean(x["lost"] for x in js),
                                            "score": round(max(0, min(100, score)), 2)})
    for cat in out:
        out[cat].sort(key=lambda x: -x["score"])
        for i, x in enumerate(out[cat], 1):
            x["rank"] = i
    return out, ok
