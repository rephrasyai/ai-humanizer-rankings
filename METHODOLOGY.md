# Methodology (version 2)

## What this site does

Two public benchmarks test AI humanizers every month and publish everything: the prompts, every input text, every
rewrite, every detector result and their scoring code. Both are run by companies that sell a humanizer and are
ranked in their own benchmark, and both say so on their sites: AI Humanizer Benchmark is run by the team behind
UndetectedGPT, HumanizerBench by WriteHuman.

We do not run our own tests. We take each benchmark's published cycle as it is and change one thing: how meaning is measured.

## Why meaning

Both benchmarks score a tool with the same formula:

    42 x bypass + 32 x meaning + 16 x readability + 10 x consistency - penalties

Meaning is the cosine similarity of OpenAI `text-embedding-3-large` embeddings of the original and the rewrite,
rescaled so that 0.75 counts as 0 and 1.0 as 1. On top of that, every text below 0.85 costs one more point
("meaning drift").

Embedding similarity measures whether two texts are about the same topic in similar words. It does not measure
whether the facts are still right. A rewrite that invents plausible details on the same topic can come out
*closer* to the original than a faithful rewrite that rewords more freely. On every cycle page we publish how well
the benchmark's similarity agrees with our judges' meaning ratings, text by text, for all tools.

## What we change

1. **Meaning is rated by two LLM judges from different vendors** (OpenAI `gpt-6.1-sol` and Google
   `gemini-4-neon`). Each judge sees only the original and the rewrite, never the tool's name, and rates meaning
   from 1 to 5, counts invented details and lists the points that were lost. The full prompt is in
   `method/judge_prompt.txt` in the [repository](https://github.com/rephrasyai/ai-humanizer-rankings) and on the [proofs page](../proofs/#judge-prompt).
2. Per text we average the two judges' meaning ratings and map 1-5 to 0-1 as (m - 1) / 4. A tool's meaning is the
   mean over its texts.
3. **The meaning-drift penalty is dropped**, because meaning is already 32% of the score.

## What we keep

Everything else comes from the source benchmark unchanged: the texts, the rewrites, bypass rate (their detectors),
readability, consistency across categories, and every penalty other than meaning drift (length, identical output,
refusals). The weights stay 42 / 32 / 16 / 10.

Before we change anything we recompute the benchmark's own composite from its own published components and show the
difference on the proofs page (it is 0.00 when we reproduce them exactly).

## What we publish

For every cycle: the source files at the exact upstream git commit with their sha256, every judge answer with the
model version and response id the vendor returned, the per-text ratings, the results and the code that computed
them. `python -m pipeline.verify` re-checks all of it without any API key.

## Pre-registration

The files that decide a score (this method, the judge prompt, the scoring and data-mapping code) are hashed into
`method/prereg.json` and committed to git before a cycle is published upstream. The verification fails if any of
them changes afterwards. A change of method gets a new version number and applies only to later cycles.

Version 1 was written on 2026-12-02, after we had looked at the December 2026 cycles. Those two cycles are marked
as not pre-registered.

## Limits

- LLM judges are not perfect and do not always agree; that is why there are two, from different vendors, and why
  their agreement is published.
- Each tool has 30-33 texts per cycle. Differences of a few hundredths in meaning are within noise.
- We judge each text once; a re-run of the judges would give slightly different numbers.
- We only re-score what the benchmarks publish. If they change their tests, our numbers change with them.

## Credit

The texts, rewrites and detector results belong to the two benchmarks and are used under CC BY 4.0. All credit
for running the tests goes to them.

## Pages per detector and per text type

These pages use the same published data, nothing else. Per detector: the benchmark's own pass rate for that
detector (the average human score the detector gave), next to our judged meaning. Per text type: the main formula
applied to that text type's texts only (detector pass rate, judged meaning and readability of those texts; consistency
is measured across text types, so the tool's overall value is used; no penalties). Before any of this is shown, the
build checks that the per-text detector scores reproduce the benchmark's published per-detector rates and readability
exactly.

## Method history

- **January 2027, no change of method:** `gemini-4-neon` was called through Google's Gemini API instead of Vertex AI, because
  of an access problem with the Vertex key. Model, judge prompt and settings are the same; the hashed method files are unchanged.
- **Version 2 (2026-12-02):** the second judge is Google `gemini-4-neon` instead of `gemini-3.8-flash`. Both were run on
  every December 2026 text. Flash rated almost everything 5 of 5 and agreed poorly with the GPT judge (0.38 and 0.64);
  Neon agrees much better (0.63 and 0.77) and the rankings barely moved (rank correlation 0.99 and 0.97). The version 1
  method, its judge answers and results stay in the repository (`method/v1/`, `data/<source>/2026-12/v1/`).
- **Version 1 (2026-12-02):** first published method.
