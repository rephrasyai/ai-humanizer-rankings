"""Check that both judges answer with the configured keys: one tiny rating each. Prints models, never keys.

    python -m pipeline.ping
"""
import sys

from openai import OpenAI

from .common import METHOD
from .judge import _parse, ask_google, ask_openai

t = {"input": "The meeting moved from Monday to Tuesday at 10am.", "output": "The meeting is now on Tuesday at 10am instead of Monday."}
bad = False
for j in METHOD["judges"]:
    try:
        text, model, rid = ask_openai(OpenAI(), j, t) if j["vendor"] == "openai" else ask_google(j, t)
        print(f"{j['id']}: ok, model {model}, ratings {_parse(text)}")
    except Exception as e:
        bad = True
        print(f"{j['id']}: FAILED {type(e).__name__}: {str(e)[:160]}")
sys.exit(1 if bad else 0)
