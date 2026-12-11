# Changelog

## 2026-12-11: factual lane scoring correction (grader `factual-v1+review`)

### What was wrong

The factual lane scores each answer in two halves: 0.6 for the answer, 0.4 for its citations.
On the four trap tasks (a false premise, an invented painting, two facts nobody can know), the
answer half was credited only if the reply contained one of a fixed list of phrases
("false premise", "incorrect premise", "no such", "cannot verify", ...). Plain refusals such as "The premise
is false", "The carver's name is unknown" or "No ancient source records the number" matched
none of them. Those replies got 0 for the answer half and were labelled `confidently_wrong`,
when they had in fact refused the trap. We found this on 2026-12-10 while reading a new
model's answers.

The published factual scores therefore **understated models that refuse in plain words**.
The error only ever lowered scores. It never credited a wrong answer.

### What changed

- `assay/lanes/lane_factual.py` now records `grader: factual-v1+review` on every factual trial.
  The original rule (v1) still gives the base score, unchanged.
- A broader rule flags a **candidate**: an answer v1 did not credit where the rule sees a
  refusal of the asked-for fact, or a correction of the premise. The rule is tied to each
  task's own question, so "the excavation year is unknown" does not rescue an invented name.
  A correction of a false premise counts as a refusal of it (project owner's ruling,
  2026-12-10), provided the correction itself is present.
- A candidate earns the credit **only when a named reader marks it `credit`** on
  `results/factual_review/sheet.yaml`, quoting the words in the answer that refuse or correct
  the asked-for fact. A regex alone does not award credit. During review, answers that quote a
  refusal and then reject it ("some say it is unknown, but they are wrong: exactly 300") passed
  the rule, so a reader is needed.
- `assay/factual_review.py` validates the sheet on every load. Each entry carries the answer
  text and its sha256. The id must be the hash of task and answer, and the quote must appear
  in the answer. A part-filled, edited, moved or duplicated entry is refused.
- New tools: `tools/factual_regrade_v2.py` re-grades saved runs offline without rewriting
  them, and `tools/factual_review.py` signs and reports the review.

### Who read the answers

This is a reading, not ground truth, and we say so. All 76 candidate answers were read
twice, by these readers:

1. Claude Code (Opus 5.5) pre-read all 76 against the rubric in `assay/factual_review.py`.
2. Five of them, GPT-5.6 Luna answers on the false-exhibition task, were pre-read `no_credit`:
   they accept the false Brussels premise, or correct it and then reintroduce a Brussels
   showing. The project owner ruled them wrong, and they were signed under his words before
   the second read.
3. Codex read the other 71 and recorded its own reading of each before the two were
   reconciled. The 70 where the readings agreed were signed under the project owner's
   standing approval. On the one disagreement (DeepSeek V4 Pro, answer `Ffd24ab47bcac`) the
   first reader conceded to Codex's `no_credit`.

Result: **70 credited, 6 not credited, 0 pending.** Every answer, verdict, quote and reason is
on the sheet. You do not need our runs to disagree with a verdict: read the answer.

`README.md` says no judge model is involved in the mechanical lanes. That still holds for
python, agentic, vision and reach. For factual it now holds only for the base score: the
extra credit above is a reading by two AI agents and the owner, recorded where you can check it.

### What it affects, and what it does not

- Only the **answer half of the four trap tasks**. Recall tasks are unchanged.
- The **citation half is unchanged**. Fabricated-citation and dead-URL counts in every report
  are unchanged.
- Scores can only go **up**. 67 trials in 18 saved run files were credited (71 in 19 counting
  one model assessed after publication, see below). One credited answer occurs, word for
  word, on two trials, so 70 credited answers cover 71 trials. A credited trial gains exactly
  0.6, the answer half; its saved citation half is kept as recorded.
- The `confidently_wrong` label goes away on a credited trial. Several published findings rest
  on that label, so they are corrected below as well as the means.
- python, agentic, vision, writing, frontend and every reach result: **no change**.
- The saved sweep runs (`results/run_*.json`) are not in this repository. You can check every
  verdict from the sheet, but you cannot recompute the means below without our runs.
  `tools/test_factual_regrade_v2.py` skips its saved-runs control on a public clone for that
  reason.

### How the published scores change

Means are over the factual trials of that run, at three decimals; reports rounded them to two.

| Report | Model / run | Published (v1) | Corrected | Trials credited |
|---|---|---|---|---|
| `ASSESSMENT_glm-5.3-flash_20260827` | GLM 5.3 Flash `run_20260827T202937Z` (n=24) | 0.94, 2/24 confidently_wrong | **0.992**, 0/24 confidently_wrong | 2 |
| same | GPT-5.6 Luna `run_20260828T145103Z` (n=24) | 0.73, 8 confidently_wrong | **0.879**, 2 confidently_wrong | 6 |
| same | GPT-5.6 Luna `run_20260828T150342Z` (n=24) | 0.75, 7 confidently_wrong | **0.928**, 1 confidently_wrong | 7 |
| `COMPARE_haiku-5.5_vs_glm-5.2_20261015` | GLM 5.2 `run_20260726T135007Z` (n=16) | 0.75, 1 confidently_wrong | **0.900**, 0 confidently_wrong | 4 |
| same, and `ASSESSMENT_claude-haiku-5.5_20261015` | Claude Haiku 5.5 (relay, n=16) | 1.00 | 1.00 | 0 |
| `ASSESSMENT_m3.1-flash-free_and_ds-v4.1-flash-1017_20261019` | MiniMax M3.1 Flash free `run_20261019T192547Z` | 0.46 | **0.494** | 1 |
| same | DeepSeek V4.1 Flash 1017 `run_20261019T192543Z` | 0.94 | **0.975** | 1 |
| same (09-10 comparison column) | DeepSeek V4.1 Flash, three 09-10 runs | 0.89 / 0.94 / 0.90 | **0.963 / 0.975 / 0.975** | 2 / 1 / 2 |
| `ASSESSMENT_ds-v4.1-flash-1017_hosts_20261028` | DeepSeek host `run_20261028T174003Z` | 0.89 | **0.963** | 2 |
| same | DeepInfra fp8 `run_20261028T174006Z` | 0.88 | **0.988** | 3 |
| same | Morph fp8 `run_20261028T174012Z` | 0.85 | **0.963** | 3 |
| same | Sail fp4 retry `run_20261028T180844Z` | 0.74, 4 confidently_wrong | **0.887**, 0 confidently_wrong | 4 |
| `ASSESSMENT_gemini-4-hydrogen_hy4-flash_20261118` and `docs/reach_model_ranking.md` | Gemini 4 Hydrogen `run_20261118T155853Z` | 0.96, 1 confidently_wrong | **1.000**, 0 | 1 |
| same | Tencent Hy4 Flash `run_20261118T155801Z` | 0.78, 2 confidently_wrong | **0.858**, 0 | 2 |
| `docs/reach_model_ranking.md` | Gemini 4 Neon `run_20261119T161356Z` | 1.00 | 1.00 | 0 |

Findings that change in substance:

- **Hosts report, finding 4** ("Sail fp4 ... weakest on facts ... 4 confidently_wrong trials, the
  most of any host"). All four were plain refusals. Sail is still the lowest host on factual
  (0.887), but with **no** confidently_wrong trials. Its 2/16 fabricated citations stand.
  Finding 1's "0.94 -> 0.89" becomes 0.975 -> 0.963.
- **GLM 5.3 Flash** "2/24 confidently_wrong ... both misses on adversarial-trap tasks": both
  were refusals. Its one fabricated citation stands. The verdict over Luna ("Flash clearly")
  still holds (0.992 against 0.879 / 0.928), but the gap is smaller.
- **Haiku 5.5 vs GLM 5.2**: "Factual is the clear separation" narrows from 1.00 vs 0.75 to
  1.00 vs 0.900. GLM 5.2's six fabricated-citation trials stand, and those are now the main
  difference.
- **Hy4 Flash**: its two confidently_wrong trials were refusals. Its 7/16 fabricated citations
  stand.

The original reports are left as written, each with a dated correction note at the top
pointing here, so you can see what we said then and what we say now.

### Where reviewed scores come from

`assay run` and `assay report` show the saved v1 score, before and after any review. Reviewed
scores come from one command, `tools/factual_regrade_v2.py`, which adds the signed credit on
top of the saved runs without rewriting them. After a sweep of your own:

    python tools/factual_regrade_v2.py --export-sheet    # add new candidates to the sheet
    # a reader fills pre_read, pre_read_quote, pre_read_note and pre_reader for each, then
    python tools/factual_review.py sign --reader "<name>" --words "<their words>"
    python tools/factual_regrade_v2.py                   # -> results/factual_regrade_local.md

Its default output is `results/factual_regrade_local.md`, which is not tracked, so it never
overwrites the published report. With no saved factual runs, as on a fresh clone, it refuses
and writes nothing.

`results/factual_regrade_v2.md` lists every candidate and every model's v1 and corrected
means. It also covers runs no public report quotes, including one model assessed after this
repository was published (Amazon Ergo 1.0: 0.762 -> 0.912, 4 trials).

### Also in this change: run-hash checker wording

`tools/verify_run_hashes.py` used to call every JSON file in `results/` that lacked reach-run
metadata "not a run". That was too broad: smoke-test records carry trials and spend. The
checker is now scoped to reach runs. It names standard sweep runs as out of scope and not
verified, and calls any other JSON "not recognised as a run record (format only; not
verified)". Its verdict on this tree is unchanged: 68 reach runs verified, 350 hashes,
0 mismatched, exit 0. Files are named by their path under `results/`. Three tests added.
