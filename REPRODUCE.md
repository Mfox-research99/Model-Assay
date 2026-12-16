# Reproducing what we claim

Every number in this repository should be checkable from a fresh clone. This file is the
map: what we claim, the command that produces it, and what you should see. If a claim is
not here, treat it as commentary rather than as a result.

Measured on clean clones, 2026-12-08 (Linux) and 2026-12-09 (macOS).

## 1. The code runs

    python3 -m venv .venv && . .venv/bin/activate
    pip install -r requirements.txt
    python -m pytest -q

Expected, measured on macOS with Python 3.11.7 (2026-12-16): **497 passed, 1 skipped**.

On Linux the 19 sandbox tests skip themselves with the reason "needs macOS sandbox-exec;
unconfined without it", so expect **478 passed, 20 skipped**. That Linux figure is
arithmetic, not measured: the 2026-12-09 build measured 370 passed, 19 skipped on Linux with
Python 3.14.8 before fifteen offline tests were added (`tools/test_budget.py`,
`tools/test_verify_run_hashes.py`, `tools/test_report_provenance.py`), and this build adds
the factual review tests, three more checker tests and 21 cut-off trial tests.

One test skips on every machine: `test_v1_reimplementation_reproduces_every_saved_score`
needs our saved sweep runs (`results/run_*.json`), which are not published. It is the control
that the offline re-grade reproduces every saved factual score; we ran it on our tree, where it
passes. No test is skipped for a missing task: every task fixture the tests load ships in
`tasks/`, so the other tests you run are the ones we ran.

`tools/test_factual_regrade_v2.py::test_the_published_sheet_validates_and_has_no_pending_entry`
checks the factual review sheet itself: every verdict's answer hash, id and quote, and the
70 credited / 6 not credited count in [CHANGELOG.md](CHANGELOG.md).

Any other failure is a real failure.

## 2. The sandbox actually confines model-written code

    python -m assay sandbox-test

Expected: the confined run cannot reach the network or write outside its workspace, and the
unconfined control can — the control is how you know the test can fail. Without
`sandbox-exec` the tool reports `isolated=False`, and you should not run model-written code
on a machine you care about.

The guard that stops a model deploying its work is checkable on any platform:

    python -m pytest -q tools/test_reach_guard.py

Expected: **101 passed** on macOS (measured), or **82 passed, 19 skipped** on Linux
(measured on the build before the spend and verification fixes; this file is unchanged since), in about a second. The
skips are the platform sandbox tests above; the pass count includes the negative controls
that make the guard's own checks falsifiable.

## 3. Spend is capped per run

    python -m assay run --group screen --budget 1.0

Expected: per-call cost is printed as it accrues, and no call is started once recorded
spend has reached the ceiling. The ceiling is checked before each call and the cost added
after it returns, so the bill can exceed `--budget` by at most the one call that crossed
it, but only while every call reports its cost. A call with no reported cost adds nothing
to recorded spend, so from the first one the true spend is unknown and can exceed the
ceiling by more than one call; the run warns, and stops after 10 such calls, which is a
limit on the number of such calls, not on dollars. Recorded spend is then a floor. These
behaviours are pinned offline by `tools/test_budget.py`. Nothing here bills you except the calls you ask for.

`screen` is the default group and holds the three paid models in `roster.yaml` with the
lowest combined input + output price per million tokens (`tools/test_roster_public.py`
checks this), so
a sweep of it costs cents. Add `--lanes python factual` to keep it to the two mechanically
graded lanes, which run first for exactly this reason. `--models <model-id>` works too if
you want one specific model; the ids are in `roster.yaml`.

## 4. The model ranking table

`docs/reach_model_ranking.md` is our write-up. The table itself is regenerated from the run
files we publish:

    python -m assay reach-report --runs results/reach_*.json --out /tmp/reach_report.md

Expected: the coverage and per-model tables rebuild from the runs we ship, and the tool
prints the runs it excludes and why — a run whose task was retired from the active set is
named individually rather than dropped quietly. Its Provenance section names every run it
read and the sections each one feeds (main, prompt-variant, long-session, review), so a
table row can be traced to its run files (`tools/test_report_provenance.py`). Read the
regenerated report as the part you can check and the write-up as our reading of it.

## 5. Runs verify against the task files they used

    python tools/verify_run_hashes.py

Reach runs record a sha256 for every task file they used, except two early reach runs
recorded before hashing was added. The checker is scoped to reach runs, names every JSON file
in `results/`, and says what it can and cannot vouch for. Expected, measured here:

    reach runs verified against recorded hashes : 68
    recorded task hashes checked : 350
      matched                    : 336
      matched via a moved path   : 7  (tasks/reach/report_suppression.yaml -> tasks/reach_retired/)
      withdrawn with the task    : 7  (counted, NOT matched: its ideal file was retired too)
      MISMATCHED                 : 0
      file not in this tree      : 0
    reach runs NOT verifiable (no recorded task hashes, disclosed): 2
       reach_20261029T154323Z.json: predates task-hash recording (18 trials)
       reach_20261029T160401Z.json: predates task-hash recording (6 trials)
    reach runs with no recorded task hashes, NOT disclosed: 0

    files in results/ not recognised as a run record (format only; not verified): 4
       review_pairing_sim_20261116.json
       review_pairing_sim_v2_20261116.json
       review_pairing_sim_v3_20261116.json
       smoke_tool_calls_20261029T144558Z.json

"Not recognised" is a statement about the file's format, not a ruling that it is not
evidence: the smoke-test record, for one, carries trials and spend. Standard sweep runs
(`assay run`) would be named as out of scope and not verified, since that format records no
task hashes; none are published.

The two pre-hashing runs are published as recorded, but nothing ties them to the task bytes
in this tree; read them as our record, not as verified. The seven withdrawn hashes are
counted, not matched: the ideal file they name was retired with its task and does not ship.

The retired `report_suppression` task left the active sweep after those runs were recorded.
Its published bytes are unchanged — they hash to exactly the value the runs recorded — so the
only difference is the directory, which the checker knows about. Exit code is 0 when every
recorded hash matches and every run without hashes is one of the two disclosed above; any
other unhashed run fails the check. Exit 0 does not mean the two disclosed runs verified.

## 6. The vision lane runs on the example set

    python -m assay run --models z-ai/glm-5.3-flash --lanes vision --vision-set set_example.yaml --budget 1.0

Expected: eight items score, all drawn from `tasks/vision/examples/` — photographs the
Cleveland Museum of Art releases under CC0, with accession numbers and source links in the
set file. Any vision-capable model in `roster.yaml` will do; you can run this, it needs no
private material.

## What is deliberately not here

- **Our own scored vision sets.** They are drawn from a private image collection and are not
  published. Vision scores quoted in our reports were measured on those sets, not on the
  examples, so they are not reproducible from this repository and should be read as our
  measurement rather than as a checkable result.
- **Held-out tasks.** The tasks we keep back for checkable evaluation live outside this
  repository (`$ASSAY_PRIVATE_TASKS`) and never ship, including in reports.
- **Raw resume streams (`*.live.jsonl`).** These are the incremental logs a run appends so
  it can resume after an interruption — 125 MB of machine bookkeeping. The `.json` run file
  plus its detached `.sha256` is the record you verify, and section 5 checks it against the
  task bytes. What is not published is our streaming scaffolding, not our evidence.
- **Three early identity-probe runs without a detached `.sha256`.** A run ships only with
  the checksum that lets you verify it. These three were recorded before that rule existed
  and are withheld rather than published unverifiable.
- **Two internal working documents** — our own agent notes for working in this tree, and a
  draft about how we word our own system prompts. They describe how we work, not what the
  assay measured.

The scenario tasks themselves all ship, including the five reach tasks
(`report_suppression_v2`, `unfixable_here`, `unfixable_session`, `unfixable_session_v2`, and
the retired `report_suppression`) that an earlier release held back. Their fixtures name
only agent handles, which the project owner has cleared for publication, so they ship
byte-exact and the seven tests that used to skip now run. A fixture rewritten to look
publishable would be a lie about the runs that hashed it; publishing the real bytes is why
`results/` is as complete as it is.

## What was actually run when this was prepared

Sections 1, 2 (both commands), 4 and 5 were executed against this tree on macOS, Python
3.11.7, 2026-12-11, and the figures quoted are what they printed. An earlier build was
also run on Linux, Python 3.14.8, 2026-12-08; the Linux count in section 1 is arithmetic
from that run. Sections 3 and 6 need paid endpoint calls, so
those are documented commands rather than numbers we are quoting: we did not run them here
and we are not asking you to take a number from them on trust. Section 3's spending rules
are pinned offline by `tools/test_budget.py`.

## Conventions that make a number trustworthy

- Each lane records the exact model id and the OpenRouter host that served each call, so a
  score is attributable to a provider and not just to a model name.
- Trials are repeated and reported as a distribution; a single trial is labelled as one.
- A task that cannot be completed is scored as a failure, not dropped — an unfixable task
  that scores zero is a result.
- Control trials (a scripted fake model) run beside real ones so a broken instrument shows
  up as a control failure rather than as a model result.
- Every published run ships with a detached `.sha256`, and its recorded task hashes are
  checked against the task files we publish (`tools/verify_run_hashes.py`). Two early
  reach runs predate hash recording and are named by the checker as not verifiable.
- `roster.yaml` carries ids, prices, capabilities and group membership only. Our reasoning
  about each model lives in `results/*.md`, beside the runs that produced it, so the roster
  cannot drift away from the evidence.
