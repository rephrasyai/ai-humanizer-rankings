# About

AI Humanizer Rankings re-scores the public AI humanizer benchmarks every month. Two benchmarks,
[AI Humanizer Benchmark](https://aihumanizerbenchmark.com) and [HumanizerBench](https://humanizerbench.com), test the
tools and publish every input, every rewrite and every detector result. They rate "meaning" with embedding similarity.
We keep their data and their formula and replace only that one part: two LLM judges read each original and its
rewrite and rate whether the content survived.

## Who runs this site

This site is run by [Rephrasy](https://rephrasy.ai), which makes an AI humanizer. Rephrasy is one of the tools both
benchmarks test, so it appears in the rankings here too, marked "ours".

Because of that, the site is built so that nobody has to take our word for anything:

- We do not run our own tests. Every text, rewrite and detector result comes from the benchmarks' published data,
  pinned to their GitHub commits and checked against their own hashes.
- The method, the judge prompt and the scoring code are hashed before each cycle is published, so they cannot be
  tuned to a result afterwards.
- Every judge answer is published with the vendor's response id, and every score can be recomputed with one command.
  See the [proofs](../proofs/).

Both benchmarks are run by humanizer companies as well (AI Humanizer Benchmark by the team behind UndetectedGPT,
HumanizerBench by WriteHuman) and say so on their sites.

## Credits

Benchmark data from AI Humanizer Benchmark and HumanizerBench, used under CC BY 4.0. Meaning ratings, re-scoring and
this site: Rephrasy. How the scores are computed: [methodology](../methodology/). All code and data:
[github.com/rephrasyai/ai-humanizer-rankings](https://github.com/rephrasyai/ai-humanizer-rankings).
