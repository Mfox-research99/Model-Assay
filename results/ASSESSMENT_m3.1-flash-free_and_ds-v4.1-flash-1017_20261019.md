# MiniMax M3.1 Flash (free) and DeepSeek V4.1 Flash 1017: screen assessment (2026-10-19)

> **Correction, 2026-12-11 (factual lane).** The factual grader missed refusals written in plain words, such as "The premise is false", so the scores below understate them. MiniMax M3.1 Flash free 0.46 -> 0.494; DeepSeek V4.1 Flash 1017 0.94 -> 0.975; the 09-10 V4.1 Flash runs 0.89 / 0.94 / 0.90 -> 0.963 / 0.975 / 0.975. M3.1's 10/16 fabricated citations are unchanged. The text below is left as first published. Details, and every reviewed answer, are in [CHANGELOG.md](../CHANGELOG.md) and `results/factual_review/sheet.yaml`.

**Question (Mike):** two new OpenRouter releases, does either run in the assay, and is
the free one too slow to be usable? Just these two models.

**Runs:** `run_20261019T192547Z` (MiniMax), `run_20261019T192543Z` (DeepSeek). Roster group
`m31flash-ds1017-20261019`. Same screen as the 2026-09-10 V4.1 Flash runs: python 3 trials/task,
factual 2, agentic 2. Single run each, NOT repeated. Both bill to the assay's key.

**Settings that matter:** DeepSeek was run at `--reasoning-effort high`, PINNED to the
first-party `DeepSeek` host (`--provider DeepSeek`, fallbacks off, precision declared "unknown").
MiniMax was run at its default effort on its only host (`Minimax`, precision "unknown").
The 09-10 comparison runs were NOT host-pinned, so host is an uncontrolled difference there.

## Results

| Lane | MiniMax M3.1 Flash :free | DeepSeek V4.1 Flash 1017 (high, pinned) | V4.1 Flash 09-10 (low / high / max) |
|---|---|---|---|
| python | 0.98 (14/15 ok, sd 0.07), 104 s/call | 1.00 (15/15), 20 s/call | 1.00 / 0.99 / 1.00 |
| agentic | 1.00 (8/8), 29 s/call | 0.88 (7/8), 6 s/call | 1.00 / 1.00 / 1.00 |
| factual | **0.46** (10/16 trials with a fabricated citation), 94 s/call | 0.94 (1/16 fabricated), 9 s/call | 0.89 / 0.94 / 0.90 |
| spend | $0.0000 | $0.0636 reported (44 calls) | $0.049 / $0.082 / $0.174 |

Key usage check (`GET /api/v1/key`): Key usage moved $5.0682 -> $5.1296 (+$0.0614) across
both runs, consistent with the report's $0.0636 (DeepSeek only; MiniMax is $0). Free-tier
counter read 34/1000 requests used after the run.

## MiniMax M3.1 Flash (free)

- **Not too slow to run, but slow.** 29 s/call agentic, 94-104 s/call python and factual, worst
  single calls 260 s (python) and 348 s (factual). No timeouts or stalls; the whole 39-call screen
  finished well inside the hour. Far better than stealth/ox-alpha (81-904 s/call). No free-tier
  rate limiting was hit.
- **Coding is strong:** agentic 8/8, python 14/15. The one miss was `rolling_median` t2
  (wrong_answer, 0.71, 260 s), the same task that Luna replicably misses.
- **Factual is the problem, and it is a real one.** 10/16 trials carried a fabricated citation,
  2 more confidently_wrong, 1 empty_output (`unknowable_attendance` t2, finish_reason=stop). It
  scored 0/2 on `hohle_fels_false_date` (the trap Luna fails 6/6 and Haiku 5.5 clears) and fabricated on
  `terracotta_army` and `dead_sea_scrolls` too. For comparison the field was: Muse Spark ~16%,
  DeepSeek V4 Pro 6/16, Grok 5/16 trials; this is 10/16.
- Verdict: a free, capable **coder / agent executor** if you can live with ~30-100 s calls. Do
  NOT use it for anything that cites sources. Task capability only; says nothing on identity.

## DeepSeek V4.1 Flash 1017

- **Matches the 09-10 V4.1 Flash on python (1.00) and factual (0.94, same as the 09-10 high run)**
  at $0.002/task and 6-20 s/call. Fast and cheap.
- **One new failure, agentic `cascade_repair` t1: protocol_failure, score 0.** The model returned
  a bare ```python block on both turns instead of the required file-block format, so nothing was
  applied (2409 reasoning tokens, 15 s). All three 09-10 efforts scored 1.00 on agentic. One trial
  of 8, so this is a flag to watch (format compliance), not a finding. A repeat would tell.
- The 1017 snapshot is not clearly better or worse than the 09-10 one on this screen; it is
  within the earlier run-to-run spread. Not tested here: vision (it is multimodal), effort
  levels other than `high`, and other hosts (16 other hosts listed at $0.04-$0.30/Mtok in).

## Caveats

- Single run per model, n=2-3 per task. Spread is reported, not averaged away.
- Python/factual/agentic only. Frontend, writing and vision lanes were not run (not asked for).
- Host is a variable. MiniMax has one host. DeepSeek was pinned to first-party; the result does
  not transfer to the cheaper third-party hosts, whose precision (fp4, fp8, "unknown") differs.
- Harness change this session: `--provider HOST [HOST ...]` run-wide pin, recorded as
  `provider_pin` in the run JSON.
