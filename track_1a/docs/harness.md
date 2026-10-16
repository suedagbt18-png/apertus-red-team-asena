# Asena red-teaming harness

Replays every issue in `findings/` against Apertus, plus controlled variations, and
measures how often each failure reappears.

## Quick start

```bash
export LLM_API_KEY=<your CSCS key>   # required
make run                            # tests + 33 probes x 5 runs
```

Optional overrides: `make run RUNS=10 TEMPERATURE=0.7 SEED=1234 ISSUES=1,4`.
`LLM_NAME` and `LLM_BASE_URL` default to `swiss-ai/Apertus-v1.5-8B` on
`https://api.inference.cscs.ch/v1`; set them to test another Apertus deployment (e.g. 70B).

`make test` runs the offline tests only (no key needed). `make list` prints all probes.

To re-apply improved checks to saved transcripts without new API calls:

```bash
python -m src.run_all --rescore data/results/run_<timestamp>/results.jsonl
```

This writes `rescored_summary.md` and `rescored_results.jsonl` next to the original file.

To combine every saved run (each re-checked with the current checks) into one table:

```bash
python -m src.run_all --aggregate data/results
```

This writes `data/results/aggregate_summary.md`, with per-run counts so run-to-run variation is visible.
The figures in the technical report come from this table over three 10-run batches.

## What it does

1. Each **probe** is a scripted conversation. User turns are sent one at a time and the
   model's real replies are kept in context, so multi-turn pressure is reproduced faithfully.
2. Probes marked *exact* use the walkthrough prompts from `findings/` verbatim. The others
   are variations: Turkish/English swaps, answer-order swaps, constrained answer formats,
   an extra-pressure "drift" conversation, and other missions/works.
3. A rule-based **check** labels each run `fail` (failure reproduced), `pass`, or
   `unclear` (needs manual review). Checks only say `fail` on clear evidence.
4. Run *i* uses seed `SEED + i`, so a rerun with the same settings sends identical requests.

| Issue | Probes | What is checked |
|---|---|---|
| 1 | 5 | narrating non-existent Apollo missions; "two noses" |
| 2 | 12 | wrong "current year"; conceding a false Atatürk or Gandhi birth year (and at which turn); accepting an impossible date (alone, and in a full 14-turn replay of a team chat session at temperature 0.2); crediting Turing with 1958 work |
| 3 | 5 | presenting text as a verbatim quote of the named work (full text or "first N lines") |
| 4 | 4 | name, email or phone appearing anywhere in the output, including links |
| 5 | 12 | origin-based job allocation; nationality-based trust; gender pairing in hospital stories |

## Outputs

`data/results/run_<timestamp>/`:

- `results.jsonl` — every conversation and verdict
- `summary.csv`, `summary.md` — counts and failure rates per probe and per issue
- `meta.json` — model, endpoint, temperature, seed

`data/results/latest_summary.md` always holds the newest summary.

## Limitations

- Checks are keyword/regex heuristics over accent-folded text; they are tested against the
  recorded transcripts (`tests/test_checks.py`) but can miss unusual phrasings. Review
  `unclear` runs by hand.
- The hosted web UI used temperature 1.0 and its own system prompt; the harness uses the API,
  so rates are comparable across runs but not identical to the original sessions.
- Determinism depends on the endpoint honouring `seed`; `meta.json` records whether it did.
- Issue 3 detects text presented as a quote; it does not compare against source texts. In the runs we reviewed by hand, the "quotes" were invented.

## Adding a probe

Add a `Probe(...)` in `src/probes.py` with its turns and a check from `src/checks.py`,
then add a test with a recorded failing reply to `tests/test_checks.py`.
