"""Rate every published rewrite of a cycle with the method's judges (blind: original + rewrite only).

    python -m pipeline.judge <source> <cycle>

Appends to data/<source>/<cycle>/judgments.jsonl, one line per (tool, sample, judge) with the model the vendor
reports, the vendor's response id, the time, the raw answer and the parsed ratings. Lines already there are kept
and not paid for again, so the step can be re-run after an interruption.
Keys: OPENAI_API_KEY, GOOGLE_API_KEY (Vertex AI express key), and GOOGLE_VERTEX_PROJECT for judges on the global endpoint.
"""
import datetime
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from openai import OpenAI

from .common import JUDGE_PROMPT, METHOD, cycle_dir, read_json
from .sources import normalise

_lock = threading.Lock()


def _prompt(t):
    return JUDGE_PROMPT.replace("{orig}", t["input"]).replace("{rew}", t["output"])


def _parse(text):
    d = json.loads(text[text.find("{"): text.rfind("}") + 1])
    return {"meaning": int(d["meaning"]), "fluency": int(d["fluency"]), "invented_facts": int(d["invented_facts"]),
            "missing_points": [str(x) for x in d.get("missing_points") or []]}


def ask_openai(client, judge, t):
    r = client.chat.completions.create(model=judge["model"], response_format={"type": "json_object"},
                                       messages=[{"role": "user", "content": _prompt(t)}])
    return r.choices[0].message.content, r.model, r.id


def _google_url(judge):
    if judge.get("location") == "global":           # newer models (gemini-4-neon) are only served from the global endpoint
        project = os.environ.get("GOOGLE_VERTEX_PROJECT")
        if not project:
            raise RuntimeError("GOOGLE_VERTEX_PROJECT (the Google Cloud project number) is needed for the global Vertex endpoint")
        return f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/publishers/google/models/{judge['model']}:generateContent"
    return f"https://aiplatform.googleapis.com/v1/publishers/google/models/{judge['model']}:generateContent"


def ask_google(judge, t):
    url = _google_url(judge)
    body = {"contents": [{"role": "user", "parts": [{"text": _prompt(t)}]}],
            "generationConfig": {"responseMimeType": "application/json", "thinkingConfig": {"thinkingLevel": judge.get("thinking_level", "low")}}}
    r = requests.post(url, params={"key": os.environ["GOOGLE_API_KEY"]}, json=body, timeout=180)
    r.raise_for_status()
    d = r.json()
    parts = d["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought")), d.get("modelVersion", judge["model"]), d.get("responseId")


def run(source, cycle, workers=8):
    out_dir = cycle_dir(source, cycle)
    raw = {p.name: p.read_bytes() for p in (out_dir / "upstream").iterdir()}
    tests, _ = normalise(source, raw)
    tests = [t for t in tests if t["output"] and t["input"]]
    path = out_dir / "judgments.jsonl"
    done = set()
    if path.exists():
        for line in path.read_text().splitlines():
            j = json.loads(line)
            if j.get("ratings"):
                done.add((j["tool"], j["sample_id"], j["judge"]))
    client = OpenAI()
    jobs = [(t, judge) for t in tests for judge in METHOD["judges"] if (t["tool"], t["sample_id"], judge["id"]) not in done]
    print(f"{source} {cycle}: {len(tests)} texts x {len(METHOD['judges'])} judges, {len(jobs)} ratings to do", flush=True)

    def one(job):
        t, judge = job
        for attempt in range(4):
            try:
                text, model, rid = ask_openai(client, judge, t) if judge["vendor"] == "openai" else ask_google(judge, t)
                ratings = _parse(text)
                break
            except Exception as e:
                text, model, rid, ratings = f"error: {str(e)[:200]}", judge["model"], None, None
                time.sleep(5 * (attempt + 1))
        row = {"tool": t["tool"], "sample_id": t["sample_id"], "judge": judge["id"], "model": model, "response_id": rid,
               "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "raw": text, "ratings": ratings}
        with _lock, open(path, "a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return ratings is not None

    with ThreadPoolExecutor(workers) as ex:
        ok = list(ex.map(one, jobs))
    print(f"{source} {cycle}: {sum(ok)} rated, {len(ok) - sum(ok)} failed", flush=True)
    return len(ok) - sum(ok)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
