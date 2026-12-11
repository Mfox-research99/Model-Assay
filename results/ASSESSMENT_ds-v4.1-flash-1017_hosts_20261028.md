# DeepSeek V4.1 Flash 1017: first-party repeat + three cheap hosts (2026-10-28)

> **Correction, 2026-12-11 (factual lane).** The factual grader missed refusals written in plain words, such as "The premise is false", so the scores below understate them. Factual: DeepSeek 0.89 -> 0.963, DeepInfra 0.88 -> 0.988, Morph 0.85 -> 0.963, Sail fp4 0.74 -> 0.887, the 10-19 prior 0.94 -> 0.975. Finding 4 changes: Sail's 4 confidently_wrong trials were all refusals, so it has none. It is still the lowest host on factual. Fabricated-citation counts are unchanged. The text below is left as first published. Details, and every reviewed answer, are in [CHANGELOG.md](../CHANGELOG.md) and `results/factual_review/sheet.yaml`.

**Question (Mike):** run the assay on V4.1 Flash 1017 only (no web or writing checks), then
compare with logged results. The model now has 36 OpenRouter endpoints ($0.011-$0.45/Mtok in),
so the run also asks whether the cheap hosts give the same model.

**Runs** (python 3 trials/task, factual 2, agentic 2; `--reasoning-effort high`; each run
host-pinned with `--provider`, fallbacks off):

| run | host (declared precision) | list $/Mtok in/out |
|---|---|---|
| `run_20261028T174003Z` | DeepSeek (unknown) | 0.150 / 0.600 |
| `run_20261028T174006Z` | DeepInfra (fp8) | 0.078-0.147 / 0.235-0.441 (3 endpoints) |
| `run_20261028T174012Z` | Morph (fp8) | 0.044 / 0.383 |
| `run_20261028T174009Z` | Sail Research (fp4) | VOID: upstream 429 after 8 calls |
| `run_20261028T180844Z` | Sail Research (fp4), retry | 0.101 / 0.150 |

The first four started within 9 s of each other, so they share the same time window. The Sail
retry ran about 25 minutes later.

## Results

| host | python | agentic | factual (fabricated trials) | python s/call | run $ |
|---|---|---|---|---|---|
| DeepSeek (repeat) | 1.00 | 0.88 (1 protocol_failure) | 0.89 (2/16) | 27 | $0.064 |
| DeepSeek 10-19 (prior) | 1.00 | 0.88 (1 protocol_failure) | 0.94 (1/16) | 20 | $0.064 |
| DeepInfra fp8 | 1.00 | **0.50** (4 protocol_failure) | 0.88 (1/16) | **85** | $0.031 |
| Morph fp8 | **0.73** (4 empty_output) | 0.75 (2 protocol_failure) | 0.85 (2/16) | 23 | $0.025 |
| Sail fp4 (retry) | 1.00 | 0.62 (3 protocol_failure) | **0.74** (2/16, 4 confidently_wrong, 1 api_error) | **99** | ~$0.020 |

Key usage check (`GET /api/v1/key`): $5.1318 -> $5.2830 (+$0.151) across all five runs,
consistent with the per-run reports.

## Findings

1. **First-party DeepSeek replicates 10-19.** python 1.00 both runs, agentic 0.88 both runs,
   factual 0.94 -> 0.89 (within the noise of n=16). The model on its own host is stable.
2. **The agentic miss is a real, replicated format weakness, not a one-off.** On both
   first-party runs the miss was `cascade_repair` t1: a bare ```python block instead of the
   required file-block format. Every host failed `cascade_repair` at least once, and the 3 cheap
   hosts failed it on both trials. So it is a model trait on that task, and the cheap hosts
   make it worse (DeepInfra also failed `window_stats_repair` 2/2; Sail also failed
   `security_monitor_repair` once).
3. **Morph: 4/15 python calls came back empty** (finish_reason=stop, all tokens were reasoning,
   1.8k-7k of them). DeepSeek, DeepInfra and Sail returned zero empty outputs on the same tasks.
   That points at the host, but the cause is not proven from this run.
4. **Sail fp4: correct but slow, weakest on facts.** python 1.00 at 99 s/call (4x first-party),
   factual 0.74 with 4 confidently_wrong trials, the most of any host. Its first run was
   throttled upstream (429 "temporarily rate-limited"), so availability is a risk as well.
5. **DeepInfra fp8: right answers, slow, worst at the format.** python 1.00 at about 3x the
   latency; agentic 0.50.
6. **Price.** The cheap hosts cost 30-50% of first-party per run. On this screen none of them
   matched it: each lost on agentic format compliance, and each lost on either speed (DeepInfra,
   Sail) or empty outputs (Morph).

## Verdict

Pin to the **first-party DeepSeek host** for any role that uses this model. The cheap hosts
save about half the cost and pay for it in reliability, chiefly at following an output format,
which is exactly what agent work depends on. Separately from host choice, any harness that
needs a strict file or edit format from this model should validate and retry, because
`cascade_repair` fails on the format even first-party.

## Caveats

- Cheap hosts: one run each (n=2-3 per task). First-party: n=2 runs. Spread is shown, not averaged away.
- Precision is what the host DECLARED; first-party says "unknown". Host and precision are
  confounded, so these results do not separate "fp8/fp4" from "this host's serving stack".
- One model only. These host effects are not evidence about other models on these hosts.
- Lanes: python, agentic, factual. Web, writing, frontend and vision were not run (as asked).
- The first Sail run (`run_20261028T174009Z`) is void (24 api_error); only the retry is scored.
