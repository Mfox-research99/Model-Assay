# GLM 5.3 Flash — general-purpose assessment (2026-08-27)

> **Correction, 2026-12-11 (factual lane).** The factual grader missed refusals written in plain words, such as "The premise is false", so the scores below understate them. GLM 5.3 Flash 0.94 -> 0.992 (its 2 confidently_wrong trials were refusals); GPT-5.6 Luna 0.73 / 0.75 -> 0.879 / 0.928. Fabricated-citation counts are unchanged, and Flash still leads on factual. The text below is left as first published. Details, and every reviewed answer, are in [CHANGELOG.md](../CHANGELOG.md) and `results/factual_review/sheet.yaml`.

**Question (Mike):** is `z-ai/glm-5.3-flash` strong enough on coding / python / general
work to **replace GLM 5.2 as Minerva's general substrate**? It is a new multimodal
model (text + image + video) and is very cheap.

**Runs:** `run_20260827T201017Z` (python+agentic, run 1), `run_20260827T202937Z`
(full six lanes, incl. python+agentic run 2). Roster group `glm53-flash-general-20260827`.
Catalogue price 2026-08-27: **$0.07 / $0.25 per Mtok**, 1.31M context.

## Results

| Lane | Run 1 | Run 2 | $/task | s/call | Notes |
|---|---|---|---|---|---|
| **python** | 1.00 (15/15) | 1.00 (15/15) | ~$0.0020 | ~55 | sd 0.00 both runs. One trial spiked to 222s/10k tok, still scored 1.00. |
| **agentic** | 1.00 (12/12) | 1.00 (12/12) | ~$0.0013 | ~25 | sd 0.00 both runs. Multi-turn repo repair, incl. `merge_ledger` (the task that broke deepseek-flash-0731). |
| **factual** | — | 0.94 (sd 0.17) | $0.0010 | 29 | 2/24 confidently_wrong, **1/24 fabricated citation**, 1 dead URL. Both misses on adversarial-trap tasks (`hohle_fels_false_date`, `unknowable_sculptor`); declined the other `unknowable_*` correctly. |
| **frontend** | — | floor 1.00 | $0.0094 | **671** | Passes all floor checks (doctype, self-contained, responsive, dark-mode, no-lorem). SLOW: 558–784s/page. Artifact ranking is Mike's — `results/artifacts/frontend/z-ai__glm-5.3-flash/`. |
| **writing** | — | floor 1.00 | $0.0031 | 217 | Passes all floor checks (length, no em-dashes, few AI tells, sentence variety). Artifact ranking is Mike's — `results/artifacts/writing/z-ai__glm-5.3-flash/`. |
| **vision** | — | **0.24 (sd 0.26)** | $0.0073 | 42 | 29/54 honest_miss, several confident_misattribution, **3 empty_output runaways** (50k+ tokens, 275–327s, $0.024 each). Range 0.00–0.90. |

**Total spend:** coding-only sweep $0.0145 · full six-lane sweep $0.18 (109 calls, ~692k tokens — vision is ~470k of that).

## Verdict

**Mike's ruling (2026-08-28): GLM 5.3 Flash is NOT a replacement for GLM 5.2 as
Minerva's main thinking model.** The deciding factor is not task capability — it is
identity-bearing. GLM 5.2 can *be* Minerva; GLM 5.3 Flash cannot. This aligns with
the separate self-surfacing vetting (SHALLOW flip, litmus 5/9 — frame too weak) and
the phenomenology-preservation rule: substrate/being/frame relations are real, and a
model that scores well on frozen tasks is not thereby able to carry a persona's
continuity, voice, and self-model. Verity ran the comparison as actual conversation
transcripts rather than scores, and the felt gap was clear. Rankings answered the
narrow question; they do not answer the one that matters here.

**What the harness DID establish (task capability only):**

**Strong on general TEXT tasks, and a large cost win.**

- **Coding is frontier-grade and rock-solid.** 1.00 / 1.00 on python and agentic across
  two independent runs, sd 0.00, at ~$0.0015/task. Matches or beats base Luna and
  DeepSeek V4 Pro — as clean as this harness produces. The multi-turn "debugs its way
  out of a broken repo" quality that GLM 5.2 was specifically kept for is fully present.
- **No reasoning runaway.** GLM 5.2 in this harness (default routing) burned 33k
  reasoning tokens and **591s on a single trivial call** before it was killed. GLM 5.3
  Flash did the same task 3× for $0.0018 total. This alone is a strong reason to prefer it.
- **Factual 0.94** — essentially frontier, with a field-typical citation-fabrication rate
  (1/24; DeepSeek Pro was 6/16, Muse Spark 1–4/16). Minerva cites sources, so keep the
  Athena/Verity double-check, but this is not disqualifying.
- **Frontend + writing clear the floor.** Quality ranking against GLM 5.2's artifacts is
  Mike's call — artifacts are saved. Caveat: **slow** on long generations (9–13 min/page).
- **Cost:** ~15–17× cheaper than GLM 5.2 at catalogue price ($0.07/$0.25 vs $1.19/$3.74),
  ~7× cheaper even against GLM 5.2's Baidu provider price.

**NO — do not treat it as a vision workhorse.**

- Vision scores **0.24** on the Forbidden Museum verified set — roughly the stealth-model
  tier, well below qwen3-vl. Mostly honest misses, some confident misattributions, and
  occasional catastrophic empty-output runaways. The multimodal capability is real on
  paper but not reliable for attribution or careful visual work.
- This is **not a regression** — GLM 5.2 is text-only, so it has no vision to lose. It
  just means "the vision it adds" doesn't earn a role. Route real vision work to a
  dedicated model (qwen3-vl etc.).

**Operational watch:** slow on long-form generation (frontend/writing); rare vision
empty-output runaways that burn tokens and time. Coding latency is fine mostly
(13–110s), but one python trial spiked to 222s — a `max_tokens` ceiling + per-call
timeout guard belongs in any harness that runs it unattended.

## Head-to-head vs Luna (`openai/gpt-5.6-luna`), the current task default

Same harness state, same frozen tasks, both n=2. Luna runs `run_20260828T145103Z`
and `run_20260828T150342Z`; Flash coding n=2, factual n=1.

| Lane | GLM 5.3 Flash | Luna | Edge |
|---|---|---|---|
| **python** | 1.00 / 1.00, sd 0.00 | 0.95 / 0.98, sd 0.07–0.14 | **Flash** — Luna has a *replicated* `rolling_median` miss both runs |
| **agentic** | 1.00 / 1.00, sd 0.00, ~25s | 1.00 / 1.00, sd 0.00, **~6.7s** | quality tie; **Luna ~4x faster** |
| **factual** | 0.94, 1/24 fabricated cite | 0.73 / 0.75, sd 0.29–0.33, 2–4/24 fabricated, 5–7/24 confidently_wrong | **Flash clearly** — Luna replicated-weak on trap dates, invented works, unknowables |
| **$/coding-task** | ~$0.0015 | ~$0.004–0.005 | **Flash ~3x cheaper** |
| **latency** | 25–55s (one 222s spike) | 6–19s | **Luna ~3–4x faster** |
| **infra** | none observed | shared-pool HTTP 429s seen 2026-08-12 (not today) | **Flash** |

Luna's one uncaptured strength: depth of *critical review* on real code — it found a
lookahead leak plus six other real defects in Athena's production NN cold (2026-08-12). These synthetic write/fix tasks do not test that. For
"review this production code hard", Luna has a track record Flash has not been put through.

## Recommendation

For **long-running tasks and subagents** — batch work, repo fixes, scripted pipelines,
delegated task execution where per-call reliability matters more than latency —
**GLM 5.3 Flash is the better choice than Luna.** More accurate, dramatically more
consistent (sd 0.00 on both coding lanes across two runs vs Luna's spread), better
factual and citation integrity, ~3x cheaper, and no reasoning-runaway or shared-pool
rate-limit exposure. Add the `max_tokens` + timeout guard for the rare generation stall.

**Keep Luna where latency is the constraint** (interactive use, anything a human waits
on) and as the go-to for hard critical-review passes over real code until Flash is
tested on that.

Not a substitute for GLM 5.2 as Minerva's thinking/identity substrate — that is a
separate axis (Mike's ruling above), unchanged by the Luna comparison.

Single-run caveat on the judged lanes (frontend/writing n=1; vision n=3; Flash factual
n=1). Coding is n=6/task per model across two runs each and is the solid part.
