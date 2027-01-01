"""Paths, hashing, HTTP and the method definition shared by every pipeline step."""
import hashlib
import json
import os
import re
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SITE = ROOT / "site"
METHOD = json.loads((ROOT / "method/method.json").read_text())
JUDGE_PROMPT = (ROOT / METHOD["judge_prompt_file"]).read_text()
UA = {"User-Agent": "ai-humanizer-rankings-pipeline"}


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    return sha256_bytes(Path(path).read_bytes())


def http_get(url, params=None, as_json=False, tries=4):
    headers = dict(UA)
    if os.environ.get("GITHUB_TOKEN") and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    for attempt in range(tries):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=120)
            if r.status_code == 200:
                return r.json() if as_json else r.content
            if r.status_code == 404:
                return None
        except requests.RequestException:
            pass
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed after {tries} tries")


def without_keys(text):
    """Vendor error messages can quote the request URL, and Google's carries the API key. Everything in data/ is public."""
    return re.sub(r"([?&]key=)[^&\s\"'\\)]+", r"\1[removed]", text)


def cycle_dir(source, cycle):
    return DATA / source / cycle


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=False) + "\n")
