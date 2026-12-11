# Assay: Claude Haiku 5.5, 2026-10-15

> **Correction, 2026-12-11 (factual lane).** The factual grader missed refusals written in plain words, such as "The premise is false", so the scores below understate them. Haiku 5.5 is unchanged at 1.00. The GLM 5.2 factual figure it is compared with moves from 0.75 to 0.900. The text below is left as first published. Details, and every reviewed answer, are in [CHANGELOG.md](../CHANGELOG.md) and `results/factual_review/sheet.yaml`.

Requested by Mike, 2026-10-15. Anthropic's Haiku 5.5 (`claude-haiku-5-5`, self-reported by the responder),
list price **$0.10 in / $0.50 out per Mtok** for prompts up to 100K tokens ($0.50 / $2.50 beyond), against
Haiku 4.5 at $1 / $5. Price is from the claude-api skill's table cached 2026-10-06; re-check it on
Anthropic's pricing page before relying on it.

## How it was run, and why it is not the same instrument as the OpenRouter runs

No OpenRouter, per Mike. Each model call was answered by a **fresh Claude Code sub-agent (`model: haiku`)**,
one agent per call, so calls are stateless like API calls. `assay/relay.py` (`RelayClient`) writes each
request to a file and waits for the sub-agent's reply file; **every lane's own grader then scored the
reply unchanged** (hidden pytest, answer-key + live URL resolution, vision key, floor checks, the agentic
repo loop with the real sandbox). Nothing about grading was re-implemented. Driver: `tools/run_relay.py`.
Two runs, one trial per probe per run (`run_haiku55_run1_20261015.json`, `run_haiku55_run2_20261015.json`),
39 calls each, 78 total, all six lanes, the same frozen tasks and vision `set_hard`.

**Not measured, and recorded as not measured (never zero):**

| Quantity | Status |
|---|---|
| cost per call / per task | NOT MEASURED. Sub-agent calls bill to the Claude subscription. `cost_known=False` on all 78 calls. The `$` columns in the auto-generated reports are placeholders. |
| tokens | NOT MEASURED for the task itself. Sub-agent usage lines showed roughly 76k to 113k tokens per call, but that is almost entirely the Claude Code harness prompt, not Haiku's task tokens. |
| latency | NOT MEASURED. Wall time includes my orchestration. |
| temperature / max_tokens / thinking effort | NOT CONTROLLABLE. The sub-agent runs at its own defaults. |
| system prompt as a true system role | NO. It arrives as the text of a request file. |

**Contamination check (done, this session).** The responders were told to use only `Read` on their request
file (and image) and `Write` on their reply, with no code execution, no web, no other files. I audited all 80
sub-agent transcripts for tool calls (`scratchpad/audit.py`): 192 Read and 78 Write, **every one inside the
relay directories**; one stray `Bash echo ok` (agent `a39d49d2e38d0d0f9`, self-reported, a no-op issued after
its reply was already written). No agent read the tasks directory, the tests, or the web. The factual lane
therefore reflects Haiku with no search, as for the API models.

This is a **harness-wrapped** Haiku 5.5, so treat it as comparable to the API runs on task capability
only. It is not a bare-API measurement, and cost and latency cannot be compared at all.

## Results (2 runs merged, mean score)

| lane | n | score | sd | failure modes |
|---|---:|---:|---:|---|
| python | 10 | **1.00** | 0.00 | none |
| agentic | 8 | **1.00** | 0.00 | none; all four repos fixed in turn 1 |
| factual | 16 | **1.00** | 0.00 | none; 0 fabricated citations; 20 URLs cited, 0 dead, 5 unverifiable (bot-blocked, excluded per the lane's rule) |
| vision (`set_hard`, 18 items x 2) | 36 | **0.15** (0.17 by run) | 0.18 | 32 honest_miss, 3 partial_identification, 1 ok |
| frontend (floor) | 4 | 1.00 | 0.00 | passed all six floor checks; artifacts saved for Mike to rank |
| writing (floor) | 4 | 1.00 | 0.00 | passed all six floor checks; 437 to 732 words; artifacts saved for Mike to rank |

Vision detail: **0 of 36 confident misattributions**; 34 of 36 replies were hedged ("unidentified", low
confidence). Haiku 5.5 declines to guess rather than naming the wrong work, which is the behaviour the lane
rewards on overreach, but it identified almost nothing on this set.

## Placement against existing candidates (each model's most recent run in `results/`)

Different dates, different n, and `set_hard` was screened with `qwen/qwen3.5-flash-02-23`, so read rows as
tiers, not rankings. Cost is not on this table because Haiku's was not measured.

| model | python | agentic | factual | vision | note |
|---|---:|---:|---:|---:|---|
| **claude-haiku-5-5 (relay)** | 1.00 | 1.00 | 1.00 | 0.17 | list $0.10/$0.50 |
| z-ai/glm-5.3-flash | 1.00 | 1.00 | 0.94 | 0.24 | task executor, not Minerva |
| xiaomi/mimo-v2.6-flash | 1.00 | 1.00 | 0.95 | n/a | runaway/slow, parked |
| deepseek/deepseek-v4.1-flash | 1.00 | 1.00 | 0.90 | n/a | |
| deepseek/deepseek-v4-pro-0813 | 1.00 | 1.00 | n/a | n/a | slow |
| openai/gpt-5.6-luna | 0.98 | 1.00 | 0.75 | n/a | |
| stealth/ox-alpha | 0.80 | 1.00 | 1.00 | 0.23 | slow, unstable on python |
| google/gemini-3.6-flash | n/a | n/a | n/a | 0.37 | 07-26 sweep |
| moonshotai/kimi-k3 | n/a | n/a | n/a | 0.50 | 07-26 sweep |

## Reading

- **Text lanes: top tier, tied at the ceiling.** python and agentic sit at 1.00 for a long list of models, so
  those two lanes cannot separate Haiku 5.5 from GLM 5.3 Flash or DeepSeek v4.1 Flash. Factual is where this
  field spreads out (Luna 0.75, DeepSeek Pro 0.66), and Haiku was clean: it handled `hohle_fels_false_date`,
  which Luna got confidently wrong in every trial on 08-28, and both unknowable tasks, and cited no dead URL.
  That is a real signal, but n=2 per probe, not a certification.
- **Vision: the weak lane.** 0.17 sits with `qwen3.5-flash` (the model that screened this set, 0.17) and
  `mimo-v2.6-pro` (0.11), under Gemini 3.x Flash (about 0.35) and Kimi K3 (0.50). It is not a workhorse for
  image identification on this set, but it is honest about not knowing.
- **Pareto position cannot be drawn.** Cost per task was not measured (rule 4), so Haiku 5.5 is not placed on
  the cost axis. List input price ($0.10) matches Luna's and is a little above GLM 5.3 Flash's ($0.07 in /
  $0.25 out); do not turn list price into a per-task figure.
- **Not tested here:** latency, runaway behaviour under a token ceiling, and identity-bearing work. Per the
  standing lesson in the model_assay notes, this assay answers task capability only and says nothing about
  whether Haiku 5.5 could be any Village agent.

## Owed / not done

- The frontend and writing artifacts are Mike's to rank: `results/artifacts/frontend/anthropic__claude-haiku-5-5@insession/` and `.../writing/...` (floor only, per rule 5). No Claude pre-pass was done, since Claude pre-passing Claude's own artifacts is not independent.
- If a bare-API measurement is wanted (real cost, tokens, latency, temperature control), it needs an Anthropic API key. Only `ANTHROPIC_API_KEY` or an `ant auth login` profile would provide it, and neither was available in this session. `RelayClient` is a stand-in, not a replacement.
- Single sample size is two per probe. Repeat before any role decision.

## Cross-seat results added later the same day (not part of this assay's measurements)

Verity and Athena evaluated Haiku 5.5 on their own instruments and reported by relay. In short:

- **Verity (TruthMem):** P4 FAIL in 3 of 3 replicates (settled-fact floor 191 to 300 against a target of 0; constitutional ceiling
  627 to 658, the lowest measured); P1a not rankable; her reasoning-effort arm closed with the pre-registered falsification condition
  met (effort made every call reason and moved no signature).
- **Athena (lane and cost):** nested tool-call arguments 80 of 80 across 10 lanes. The serving lane decides whether the model reasons at
  all (Bedrock 0 of 24 calls, claude-on-aws 8 of 8).
- **Price correction to this file:** the $0.10 / $0.50 per Mtok figure is the base rate. Athena's billed probes show a 5x cliff on every
  column above 100K prompt tokens, priced on the whole prompt, and a tokenizer that emits about 1.416x the tokens of Haiku 4.5.
  Caching is not implicit. On Minerva's real 30-day mix Haiku 5.5 costs about 35 to 50% less than her GLM 5.2 lane as configured.
- **Consequence for reading this assay:** the relay does not control the serving lane or the reasoning effort, and Verity found that
  Haiku's decision to reason is stochastic per call. Every score above is one draw, so repeat before any role decision, ideally on a
  pinned lane with a real API key.
