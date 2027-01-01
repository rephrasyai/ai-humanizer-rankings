# AI Humanizer Rankings

Source of [aihumanizerrankings.com](https://aihumanizerrankings.com): the public AI humanizer benchmarks
([AI Humanizer Benchmark](https://aihumanizerbenchmark.com), [HumanizerBench](https://humanizerbench.com)) re-scored
with meaning rated by two LLM judges instead of embedding similarity. Everything else (texts, rewrites, detector
results, readability, consistency) is the benchmarks' own published data, used under CC BY 4.0.

**Run by Rephrasy, which is also one of the humanizers ranked.** See [METHODOLOGY.md](METHODOLOGY.md).

## Check it yourself

No API key needed:

```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pipeline.verify --online
```

This re-hashes every file, compares each upstream file byte for byte with the benchmark's repository at the pinned
commit, re-checks the benchmarks' own manifest and commit-reveal, checks the method files against
`method/prereg.json`, and recomputes every score from the frozen files.

## Layout

| Path | What |
|---|---|
| `method/` | method definition, judge prompt, pre-registration hashes |
| `pipeline/fetch.py` | download a cycle pinned to an upstream commit, record hashes, check the source's own proofs |
| `pipeline/judge.py` | rate every rewrite with both judges; every answer is kept in `judgments.jsonl` with the vendor's response id |
| `pipeline/score.py` | deterministic re-scoring, `results.json` |
| `pipeline/extras.py`, `pipeline/views.py` | per-text detector scores (pinned and hashed like the rest) and the per-detector and per-text-type pages; checked to reproduce the benchmarks' published per-detector numbers before use |
| `pipeline/og.py` | share images for every page (Pillow, bundled Inter font, SIL OFL) |
| `pipeline/evidence.py` | quoted evidence (invented, changed, dropped) for the worst rewrites; illustration only, every quote checked against the texts |
| `pipeline/verify.py` | the checks above |
| `pipeline/build_site.py` | static site into `site/` |
| `pipeline/run.py` | all of it in one pass; run daily by `.github/workflows/update.yml` |
| `data/<source>/<cycle>/` | `upstream/` (their files, unchanged), `source.json`, `judgments.jsonl`, `results.json` |

## Running the pipeline

Judging needs `OPENAI_API_KEY` and `GOOGLE_API_KEY` (Vertex express key) as GitHub repository secrets, and the Google Cloud project number as the repository variable `GOOGLE_VERTEX_PROJECT` (the second judge runs on Vertex's global endpoint). With `GOOGLE_API=gemini` and a Gemini API key the same model is called through the Gemini API instead. The daily
workflow commits new data; Vercel builds the site on every push (`vercel.json`: `python3 -m pipeline.build_site`,
output `site/`).

Changing anything in `method/`, `pipeline/score.py`, `pipeline/sources.py` or `pipeline/judge.py` breaks the
pre-registration on purpose: bump `version` in `method/method.json`, run `python -m pipeline.prereg`, commit, and the
new method applies to cycles published after that commit.
