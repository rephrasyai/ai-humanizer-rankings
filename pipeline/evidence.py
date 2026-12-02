"""Quoted evidence for the worst rewrites: what exactly was invented, changed or dropped.

    python -m pipeline.evidence <source> <cycle>

Illustration only: nothing here changes a score. For a fixed, deterministic selection of texts (pick()), one judge
lists exact quotes from the original and the rewrite. Every quote is checked against the texts and kept only when it
appears there word for word, so a highlighted passage on the site is always real text. Answers go to
data/<source>/<cycle>/evidence.jsonl with the vendor's response id; texts already there are not paid for again.
Key: OPENAI_API_KEY.
"""
import datetime
import json
import re
import statistics as st
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from html import escape

from .common import METHOD, ROOT, cycle_dir, read_json, sha256_bytes
from .sources import normalise

PROMPT_FILE = "method/evidence_prompt.txt"
PER_TOOL = 3
_lock = threading.Lock()


def _m(x):
    return st.mean(x["meaning"].values())


def _inv(x):
    return st.mean(x["invented"].values())


def _lost(x):
    return st.mean(len(v) for v in x["missing"].values())


def _kept(x):
    """The benchmark counted this rewrite as keeping the meaning (no drift penalty)."""
    return x["their_similarity"] is not None and x["their_similarity"] >= 0.85


def pick(per_text):
    """Deterministic selection. Returns {"tools": {tool: [sample_id, ...]}, "missed": [(tool, id)], "penalised": [(tool, id)]}.
    Per tool: the texts with the most invented details or the lowest meaning, those the benchmark let through first,
    then the text that lost the most points. Showcase: rewrites the benchmark let through with the most invented details
    (one per tool), and rewrites it penalised although the judges' average was 4.5 or higher (lowest similarity first)."""
    tools = {}
    for tool in sorted({x["tool"] for x in per_text}):
        rows = [x for x in per_text if x["tool"] == tool]
        bad = sorted((x for x in rows if _inv(x) >= 1.5 or _m(x) <= 3), key=lambda x: (not _kept(x), -_inv(x), _m(x), x["sample_id"]))
        chosen = [x["sample_id"] for x in bad[:PER_TOOL - 1]]
        rest = sorted((x for x in rows if x["sample_id"] not in chosen and _lost(x) >= 2), key=lambda x: (-_lost(x), _m(x), x["sample_id"]))
        chosen += [x["sample_id"] for x in rest[:PER_TOOL - len(chosen)]]
        tools[tool] = chosen
    missed, seen = [], set()
    for x in sorted((x for x in per_text if x["their_similarity"] is not None and x["their_similarity"] >= 0.9),
                    key=lambda x: (-_inv(x), _m(x), x["tool"], x["sample_id"])):
        if x["tool"] not in seen and _inv(x) >= 2:
            missed.append((x["tool"], x["sample_id"]))
            seen.add(x["tool"])
    penalised, seen = [], set()
    for x in sorted((x for x in per_text if x["their_similarity"] is not None and x["their_similarity"] < 0.85 and _m(x) >= 4.5),
                    key=lambda x: (x["their_similarity"], x["tool"], x["sample_id"])):
        if x["tool"] not in seen:
            penalised.append((x["tool"], x["sample_id"]))
            seen.add(x["tool"])
    return {"tools": tools, "missed": missed[:6], "penalised": penalised[:4]}


def wanted(per_text):
    p = pick(per_text)
    out = {(t, s) for t, ids in p["tools"].items() for s in ids}
    return sorted(out | set(p["missed"]) | set(p["penalised"]))


# ---- quotes -> spans -> highlighted HTML ----

_SAME = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def find(text, quote):
    """(start, end) of the quote in the text, ignoring whitespace and quote-mark differences; None if absent."""
    words = (quote or "").translate(_SAME).split()
    if len(words) < 2:
        return None
    m = re.search(r"\s+".join(re.escape(w) for w in words), text.translate(_SAME))
    return m.span() if m else None


def validate(items, original, rewrite):
    """Keep only items whose quotes are really in the texts; number them in reading order of the rewrite."""
    out = []
    for kind in ("invented", "changed", "dropped"):
        for it in items.get(kind) or []:
            note = str(it.get("note") or "").strip()
            o = find(original, it.get("original_quote")) if kind in ("changed", "dropped") else None
            r = find(rewrite, it.get("rewrite_quote")) if kind in ("invented", "changed") else None
            if (kind == "invented" and not r) or (kind == "dropped" and not o) or (kind == "changed" and not (o and r)) or not note:
                continue
            out.append({"kind": kind, "note": note, "o": o, "r": r,
                        "original_quote": original[o[0]:o[1]] if o else None, "rewrite_quote": rewrite[r[0]:r[1]] if r else None})
    out.sort(key=lambda it: (it["r"] or (10 ** 9, 0))[0] if it["kind"] != "dropped" else 10 ** 9 + it["o"][0])
    for n, it in enumerate(out, 1):
        it["n"] = n
    return out


def highlight(text, items, side):
    """HTML of the text with each quoted span wrapped in <mark class=kind> and its number. Overlaps keep the first."""
    spans = sorted(((it[side][0], it[side][1], it["kind"], it["n"]) for it in items if it.get(side)), key=lambda s: s[0])
    html, pos = [], 0
    for a, b, kind, n in spans:
        if a < pos:
            continue
        html.append(escape(text[pos:a]))
        html.append(f'<mark class="{kind}">{escape(text[a:b])}<sup>{n}</sup></mark>')
        pos = b
    html.append(escape(text[pos:]))
    return "".join(html)


# ---- the API pass ----

def _parse(text):
    d = json.loads(text[text.find("{"): text.rfind("}") + 1])
    return {k: d.get(k) or [] for k in ("invented", "changed", "dropped")}


def run(source, cycle, workers=8):
    from openai import OpenAI
    d = cycle_dir(source, cycle)
    raw = {p.name: p.read_bytes() for p in (d / "upstream").iterdir()}
    tests, _ = normalise(source, raw)
    texts = {(t["tool"], t["sample_id"]): t for t in tests}
    per_text = read_json(d / "results.json")["per_text"]
    prompt = (ROOT / PROMPT_FILE).read_text()
    model = next(j["model"] for j in METHOD["judges"] if j["vendor"] == "openai")
    path = d / "evidence.jsonl"
    done = set()
    if path.exists():
        for line in path.read_text().splitlines():
            j = json.loads(line)
            if j.get("items") is not None:
                done.add((j["tool"], j["sample_id"]))
    jobs = [k for k in wanted(per_text) if k not in done]
    print(f"{source} {cycle}: {len(jobs)} texts to annotate", flush=True)
    client = OpenAI()

    def one(key):
        t = texts[key]
        for attempt in range(4):
            try:
                r = client.chat.completions.create(model=model, response_format={"type": "json_object"}, messages=[
                    {"role": "user", "content": prompt.replace("{orig}", t["input"]).replace("{rew}", t["output"])}])
                text, items = r.choices[0].message.content, _parse(r.choices[0].message.content)
                rid, used = r.id, r.model
                break
            except Exception as e:
                text, items, rid, used = f"error: {str(e)[:200]}", None, None, model
                time.sleep(5 * (attempt + 1))
        row = {"tool": key[0], "sample_id": key[1], "model": used, "response_id": rid, "prompt_sha256": sha256_bytes(prompt.encode()),
               "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "raw": text, "items": items}
        with _lock, open(path, "a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return items is not None

    with ThreadPoolExecutor(workers) as ex:
        ok = list(ex.map(one, jobs))
    print(f"{source} {cycle}: {sum(ok)} annotated, {len(ok) - sum(ok)} failed", flush=True)
    return len(ok) - sum(ok)


def load(source, cycle):
    """{(tool, sample_id): raw items} for the cycle, the last good answer per text."""
    path = cycle_dir(source, cycle) / "evidence.jsonl"
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            j = json.loads(line)
            if j.get("items") is not None:
                out[(j["tool"], j["sample_id"])] = j["items"]
    return out


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
