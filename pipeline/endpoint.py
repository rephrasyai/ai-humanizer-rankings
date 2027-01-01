"""Where the Google judge is called: Vertex AI (default) or, with GOOGLE_API=gemini, the Gemini API.

Same model, prompt and settings, only another address for a key from another Google product. Kept out of judge.py because
that file is pre-registered; METHODOLOGY.md ("Method history") says which cycles were judged this way.
"""
import os

from . import judge


def apply():
    if os.environ.get("GOOGLE_API") == "gemini":
        judge._google_url = lambda j: f"https://generativelanguage.googleapis.com/v1beta/models/{j['model']}:generateContent"
        print("Google judge: Gemini API", flush=True)
