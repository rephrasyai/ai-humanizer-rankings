"""Check that both judges answer with the configured keys: one tiny rating each. Prints models, never keys.

    python -m pipeline.ping
"""
import sys

from openai import OpenAI

from . import endpoint
from .common import METHOD, without_keys
from .judge import _parse, ask_google, ask_openai

SAMPLE = {"input": "The meeting moved from Monday to Tuesday at 10am.", "output": "The meeting is now on Tuesday at 10am instead of Monday."}


def check():
    """Ids of the judges that do not answer."""
    endpoint.apply()
    bad = []
    for j in METHOD["judges"]:
        try:
            text, model, _ = ask_openai(OpenAI(), j, SAMPLE) if j["vendor"] == "openai" else ask_google(j, SAMPLE)
            print(f"{j['id']}: ok, model {model}, ratings {_parse(text)}", flush=True)
        except Exception as e:
            bad.append(j["id"])
            print(f"{j['id']}: FAILED {type(e).__name__}: {without_keys(str(e))[:300]}", flush=True)
    return bad


if __name__ == "__main__":
    sys.exit(1 if check() else 0)
