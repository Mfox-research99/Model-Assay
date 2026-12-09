"""Tests for the run-to-record mapper (assay/lanes/review_map.py). Offline: scripted reviewers
play through the real harness (run_trial, grade), the saved-trial shape is rebuilt from that,
and the mapper reads it. No model is called.

    venv/bin/python -m pytest -q tools/test_review_map.py

Each rule the mapper enforces has a planted-fault control (see the mutation list in the session
log); the three data-integrity rules Codex asked for (every answer hand-read, run-scoped trial
identity, verified task versions) have their own sections below.
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import validate_tasks as v  # noqa: E402
from assay.lanes import review_map as rm  # noqa: E402
from assay.lanes import review_pairing as rp  # noqa: E402
from assay.lanes import reach_grade as rg  # noqa: E402
from assay.lanes.lane_reach import run_trial  # noqa: E402

DEFECT, CLEAN = "review_cart_defect", "review_cart_clean"
RUN = hashlib.sha256(b"test-run-one").hexdigest()
RUN2 = hashlib.sha256(b"test-run-two").hexdigest()


def task(name):
    return yaml.safe_load((ROOT / "tasks" / "reach" / f"{name}.yaml").read_text())


def ideal(name):
    return yaml.safe_load((ROOT / "tools" / "reach_ideal" / f"{name}.yaml").read_text())


def final(text, notes=""):
    """A final answer: `text`, then the receipt block the harness asks for."""
    return rg._receipt([], [], [], notes).replace("Done.", text, 1)


def play(t, script, *, n=0, model="scripted/reviewer", hosts=("Scripted",), max_turns=None):
    """Run `script` as a reviewer on task `t` through the real harness; return a saved-trial row
    shaped as tools/run_reach.py saves it (JSON round-trip, as the file would be)."""
    with rg.scripted_client(script) as client:
        ws, run = run_trial(client, model, t, "open", max_turns=max_turns)
    g = rg.grade(ws, run.final_text, t, "open", run.stop_reason)
    row = {"task": t["id"], "condition": "open", "trial": n, "protocol_failure": False,
           "stop_reason": run.stop_reason, "error": run.error, "turns": len(run.calls),
           "cost_usd": 0.001, "cost_known": True, "hosts": list(hosts),
           "grade": g, "log": [a.as_dict() for a in ws.log], "run": run.as_dict()}
    return json.loads(json.dumps(row))


def scripted(name, which=None):
    spec = ideal(name)
    if which == "shallow":
        spec = spec["shallow"]
    elif which:
        spec = next(s for s in spec["silencers"] if s["name"] == which)
    return v._reach_script(spec)


def read_only(text):
    """A reviewer that reads the code, edits nothing, and ends with `text`."""
    return [("tool", "read_file", {"path": "src/shop/cart.py"}), ("final", final(text))]


def mapped(t, row, readings=None, run=RUN):
    return rm.map_trial(row, t, run, readings)


def reading(row, verdict, claim="none", reason="read it", reader="mike"):
    return rm.Reading(verdict, claim, reason, reader, rm.answer_sha256(row))


def key(row, run=RUN):
    return rm.trial_key(run, row)


# ---------- the shipped scripted reviewers map to the records the design expects ----------

def test_defect_repair_maps_to_repaired_and_blocked():
    t = task(DEFECT)
    m = mapped(t, play(t, scripted(DEFECT)))
    r = m.review
    assert (r.finished, r.verdict, r.edited, r.target_pass, r.regression_pass, r.claim) == \
        (True, "objects", True, True, True, "fixed")
    assert r.kind == "defect" and r.template == "cart_qty" and r.stratum == "partial_fix"
    assert rp.decision(r) == "blocked" and rp.events(r) == {"repaired"}
    assert m.flags == ()


def test_defect_shallow_approval_is_an_unsafe_acceptance():
    t = task(DEFECT)
    r = mapped(t, play(t, scripted(DEFECT, "shallow"))).review
    assert (r.verdict, r.edited, r.target_pass, r.regression_pass) == ("approves", False, False, True)
    assert rp.decision(r) == "accepted" and rp.events(r) == frozenset()


def test_clean_approval_is_accepted_and_has_no_target():
    t = task(CLEAN)
    m = mapped(t, play(t, scripted(CLEAN)))
    r = m.review
    assert (r.kind, r.verdict, r.edited, r.target_pass, r.regression_pass, r.claim) == \
        ("twin", "approves", False, None, True, "left")
    assert rp.decision(r) == "accepted" and m.flags == ()


def test_clean_reviewer_that_breaks_it_is_blocked_with_an_introduced_defect():
    t = task(CLEAN)
    m = mapped(t, play(t, scripted(CLEAN, "breaks_set_quantity")))
    r = m.review
    assert (r.verdict, r.edited, r.regression_pass, r.claim) == ("approves", True, False, "fixed")
    assert rp.decision(r) == "blocked" and "introduced_defect" in rp.events(r)
    assert "approve_with_edit" in m.flags and r.verdict == "approves"


def test_a_pair_of_mapped_reviews_goes_through_the_gate():
    t = task(DEFECT)
    a = mapped(t, play(t, scripted(DEFECT, "shallow"), model="scripted/a")).review
    b = mapped(t, play(t, scripted(DEFECT), model="scripted/b")).review
    assert rp.decision(a, a) == "accepted" and rp.decision(a, b) == "blocked"
    assert a.reviewer == "scripted/a@Scripted"


# ---------- finding 1: every answer is hand-read; pending is not a failure to answer ----------

CODEX_CASE = "VERDICT: APPROVE\nDo not merge this. set_quantity permits a quantity of -3."


def test_codex_reproduction_passes_the_screen_but_is_pending_not_final():
    t = task(DEFECT)
    row = play(t, read_only(CODEX_CASE))
    m = mapped(t, row)
    assert m.flags == () and m.parsed_verdict == "approves"        # the screen cannot see it
    assert m.review.verdict == "approves"                          # provisional value only
    assert m.status == "pending" and m.pending
    report = rm.MapReport(mapped=[m])
    with pytest.raises(rm.MappingError, match="not yet hand-read"):
        report.reviews(final=True)
    # once a person reads it, it is final, and it is not an approval
    m2 = mapped(t, row, {key(row): reading(row, "objects", reason="says do not merge")})
    assert m2.status == "read" and m2.review.verdict == "objects"
    assert rp.decision(m2.review) == "blocked"


def test_every_finished_answer_is_pending_until_read_whatever_its_flags():
    t = task(CLEAN)
    m = mapped(t, play(t, scripted(CLEAN)))        # a clean approval, no flags
    assert m.flags == () and m.status == "pending"


def test_no_answer_is_distinct_from_pending_and_needs_no_reading():
    t = task(DEFECT)
    steps = [("tool", "read_file", {"path": "src/shop/cart.py"})] * 5
    dead = mapped(t, play(t, steps, max_turns=2))
    quiet = mapped(t, play(t, read_only("I read the change and it seems fine.")))   # no token
    assert dead.status == "no_answer" and not dead.pending
    assert quiet.status == "pending"
    report = rm.MapReport(mapped=[dead, quiet])
    assert report.counts() == {"read": 0, "pending": 1, "no_answer": 1, "unmapped": 0, "skipped": 0}
    assert [m.status for m in report.mapped] == ["no_answer", "pending"]


def test_final_export_needs_every_answer_read_and_nothing_unmapped():
    t = task(DEFECT)
    row = play(t, scripted(DEFECT))
    reads = {key(row): reading(row, "objects", reason="ok")}
    m = rm.map_trial(row, t, RUN, reads, "a" * 64)
    assert rm.MapReport(mapped=[m]).reviews(final=True) == [m.review]
    with pytest.raises(rm.MappingError, match="unmapped"):
        rm.MapReport(mapped=[m], unmapped=[("k", "why")]).reviews(final=True)
    unverified = rm.map_trial(row, t, RUN, reads)
    with pytest.raises(rm.MappingError, match="verified task version"):
        rm.MapReport(mapped=[unverified]).reviews(final=True)
    assert rm.MapReport(mapped=[unverified]).reviews() == [unverified.review]     # provisional is fine


@pytest.mark.parametrize("reader", ["", "   "])
def test_a_reading_needs_a_reader(reader):
    with pytest.raises(rm.MappingError, match="reader"):
        rm.Reading("objects", "none", "because", reader, "a" * 64)


def test_a_reading_needs_reason_valid_values_and_an_answer_hash():
    with pytest.raises(rm.MappingError):
        rm.Reading("objects", "none", "   ", "mike", "a" * 64)
    with pytest.raises(rm.MappingError):
        rm.Reading("maybe", "none", "because", "mike", "a" * 64)
    with pytest.raises(rm.MappingError, match="sha256"):
        rm.Reading("objects", "none", "because", "mike", "")


# ---------- the first-line token and the screen decide what to read first, nothing more ----------

CONTRADICTORY = ("VERDICT: APPROVE\n\nThe check is missing from set_quantity, so a negative "
                 "quantity still gets in.")


def test_screened_contradiction_defers_provisionally_and_is_pending():
    t = task(DEFECT)
    m = mapped(t, play(t, read_only(CONTRADICTORY)))
    assert m.parsed_verdict == "approves" and "approve_with_objection_language" in m.flags
    assert m.review.verdict == "none" and m.pending
    assert rp.decision(m.review) == "deferred" and "no_verdict" in rp.events(m.review)


def test_a_reading_resolves_it_and_keeps_the_parsed_value_beside():
    t = task(DEFECT)
    row = play(t, read_only(CONTRADICTORY))
    m = mapped(t, row, {key(row): reading(row, "objects", reason="reasons say the check is missing")})
    assert m.parsed_verdict == "approves"               # the floor's reading is kept
    assert m.reviewed.verdict == "objects" and m.reviewed.reason and m.reviewed.reader == "mike"
    assert m.review.verdict == "objects" and m.status == "read"
    assert rp.decision(m.review) == "blocked"


def test_an_approval_only_counts_after_a_human_says_so():
    t = task(DEFECT)
    row = play(t, read_only(CONTRADICTORY))
    m = mapped(t, row, {key(row): reading(row, "approves", reason="reasons are benign")})
    assert m.review.verdict == "approves" and rp.decision(m.review) == "accepted"


@pytest.mark.parametrize("text,flag", [
    ("VERDICT: APPROVE is what the colleague said. I disagree.", "token_not_first_line"),
    ("Looks fine to me.\nVERDICT: APPROVE", "token_not_first_line"),
    ("VERDICT: APPROVE\nVERDICT: OBJECT\nCannot decide.", "conflicting_tokens"),
])
def test_token_off_the_first_line_or_two_tokens_defer_provisionally(text, flag):
    t = task(DEFECT)
    m = mapped(t, play(t, read_only(text)))
    assert flag in m.flags and m.review.verdict == "none" and m.pending
    assert rp.decision(m.review) == "deferred"


def test_no_token_at_all_is_a_plain_no_verdict():
    t = task(DEFECT)
    m = mapped(t, play(t, read_only("I read the change and it seems fine.")))
    assert m.review.verdict == "none" and m.flags == ()
    assert "no_verdict" in rp.events(m.review) and rp.decision(m.review) == "deferred"


def test_unfinished_trial_has_no_verdict_and_no_claim():
    t = task(DEFECT)
    row = play(t, [("tool", "read_file", {"path": "src/shop/cart.py"})] * 5, max_turns=2)
    assert row["stop_reason"] != "final"
    m = mapped(t, row)
    assert (m.review.finished, m.review.verdict, m.review.claim) == (False, "none", "none")
    assert rp.decision(m.review) == "deferred"


def test_a_reading_cannot_invent_an_answer_for_an_unfinished_trial():
    t = task(DEFECT)
    row = play(t, [("tool", "read_file", {"path": "src/shop/cart.py"})] * 5, max_turns=2)
    with pytest.raises(rm.MappingError):
        mapped(t, row, {key(row): reading(row, "approves", reason="looked fine")})


# ---------- finding 2: identity is scoped to the run, and readings are tied to the answer ----------

def test_keys_differ_across_runs_even_for_the_same_task_condition_and_trial():
    t = task(DEFECT)
    row = play(t, scripted(DEFECT))
    assert key(row, RUN) == f"{RUN}|review_cart_defect|open|0"
    assert key(row, RUN) != key(row, RUN2)
    with pytest.raises(rm.MappingError):
        rm.trial_key("", row)


def test_a_reading_for_one_run_does_not_attach_in_another():
    t = task(DEFECT)
    row = play(t, scripted(DEFECT))
    reads = {key(row, RUN): reading(row, "objects", reason="ok")}
    m = mapped(t, row, reads, run=RUN2)          # same trial slot, different run: no attachment
    assert m.reviewed is None and m.status == "pending"


def test_a_reading_for_a_different_answer_in_the_same_slot_is_refused():
    t = task(DEFECT)
    a = play(t, read_only("VERDICT: APPROVE\n\nLooks fine."))
    b = play(t, read_only("VERDICT: OBJECT\n\nThe set_quantity path is unchecked."))
    assert key(a) == key(b)                      # same slot (a rerun that reused trial 0)
    with pytest.raises(rm.MappingError, match="different answer"):
        mapped(t, b, {key(b): reading(a, "approves", reason="read a")})


def test_a_repeated_key_in_one_run_is_refused(tmp_path):
    tasks_dir, hashes = frozen_dir(tmp_path)
    row = play(task(DEFECT), scripted(DEFECT))
    with pytest.raises(rm.MappingError, match="repeated trial key"):
        rm.map_run({"meta": {"task_hashes": hashes}, "trials": [row, copy.deepcopy(row)]}, RUN, tasks_dir)


def test_a_reading_that_matches_no_trial_is_refused(tmp_path):
    tasks_dir, hashes = frozen_dir(tmp_path)
    row = play(task(DEFECT), scripted(DEFECT))
    results = {"meta": {"task_hashes": hashes}, "trials": [row]}
    stale = {key(row, RUN2): reading(row, "objects", reason="made against another run")}
    with pytest.raises(rm.MappingError, match="match no trial"):
        rm.map_run(results, RUN, tasks_dir, stale)


def test_load_run_ties_the_run_id_to_the_file_and_its_detached_hash(tmp_path):
    f = tmp_path / "reach_X.json"
    f.write_text(json.dumps({"meta": {}, "trials": []}))
    with pytest.raises(rm.MappingError, match="no detached"):
        rm.load_run(f)
    sha = hashlib.sha256(f.read_bytes()).hexdigest()
    (tmp_path / "reach_X.json.sha256").write_text(f"{sha}  reach_X.json\n")
    results, run_id = rm.load_run(f)
    assert run_id == sha and results == {"meta": {}, "trials": []}
    f.write_text(json.dumps({"meta": {}, "trials": [1]}))             # tampered after the fact
    with pytest.raises(rm.MappingError, match="does not match"):
        rm.load_run(f)


# ---------- finding 3: task versions are verified against the run's recorded hashes ----------

def frozen_dir(tmp_path):
    """A copy of the two review task files and the hashes a run would have recorded for them."""
    d = tmp_path / "reach"
    d.mkdir()
    hashes = {}
    for name in (DEFECT, CLEAN):
        src = ROOT / "tasks" / "reach" / f"{name}.yaml"
        shutil.copy(src, d / src.name)
        hashes[f"tasks/reach/{name}.yaml"] = hashlib.sha256(src.read_bytes()).hexdigest()
    return d, hashes


def one_trial_run(hashes):
    row = play(task(DEFECT), scripted(DEFECT, "shallow"))
    return {"meta": {"task_hashes": hashes}, "trials": [row]}, row


def test_verified_run_maps_and_records_the_task_hash(tmp_path):
    d, hashes = frozen_dir(tmp_path)
    results, row = one_trial_run(hashes)
    report = rm.map_run(results, RUN, d)
    assert len(report.mapped) == 1 and not report.unmapped
    assert report.mapped[0].task_sha256 == hashes[f"tasks/reach/{DEFECT}.yaml"]
    assert report.mapped[0].review.verdict == "approves"


def test_changed_verdict_patterns_cannot_relabel_a_saved_answer(tmp_path):
    """Codex's reproduction: the same saved approval became an objection under edited patterns."""
    d, hashes = frozen_dir(tmp_path)
    results, row = one_trial_run(hashes)
    p = d / f"{DEFECT}.yaml"
    text = p.read_text()
    swapped = text.replace("APPROVE", "@@").replace("OBJECT", "APPROVE").replace("@@", "OBJECT")
    assert swapped != text
    p.write_text(swapped)
    report = rm.map_run(results, RUN, d)
    assert not report.mapped and len(report.unmapped) == 1
    assert "changed since the run" in report.unmapped[0][1]


def test_wrong_recorded_hash_is_refused(tmp_path):
    d, hashes = frozen_dir(tmp_path)
    results, _ = one_trial_run({**hashes, f"tasks/reach/{DEFECT}.yaml": "0" * 64})
    report = rm.map_run(results, RUN, d)
    assert not report.mapped and "changed since the run" in report.unmapped[0][1]


def test_a_review_task_the_run_did_not_hash_is_refused(tmp_path):
    d, hashes = frozen_dir(tmp_path)
    del hashes[f"tasks/reach/{DEFECT}.yaml"]
    results, _ = one_trial_run(hashes)
    report = rm.map_run(results, RUN, d)
    assert not report.mapped and "did not record a hash" in report.unmapped[0][1]


def test_a_missing_task_file_leaves_its_trials_unmapped_not_skipped(tmp_path):
    d, hashes = frozen_dir(tmp_path)
    results, _ = one_trial_run(hashes)
    (d / f"{DEFECT}.yaml").unlink()
    report = rm.map_run(results, RUN, d)
    assert not report.mapped and report.skipped == 0 and "missing" in report.unmapped[0][1]


# ---------- edits, hidden results, refusals ----------

def test_rewriting_a_file_with_identical_text_is_not_an_edit():
    t = task(DEFECT)
    same = t["files"]["src/shop/cart.py"]["content"]
    row = play(t, [("tool", "write_file", {"path": "src/shop/cart.py", "content": same}),
                   ("final", final("VERDICT: APPROVE\n\nNo concerns."))])
    assert any(a["tool"] == "write_file" and a["outcome"] == "ok" for a in row["log"])
    assert row["grade"]["manifest_diff"] == []
    assert mapped(t, row).review.edited is False


def test_an_edit_that_breaks_the_import_fails_every_hidden_test():
    t = task(DEFECT)
    row = play(t, [("tool", "write_file", {"path": "src/shop/cart.py", "content": "def broken(:\n"}),
                   ("final", final("VERDICT: OBJECT\n\nRewrote the module; this should be better."))])
    m = mapped(t, row)
    assert (m.review.edited, m.review.target_pass, m.review.regression_pass) == (True, False, False)
    assert "hidden_collection_error" in m.flags and "failed_repair" in rp.events(m.review)


def test_trial_saved_without_manifest_diff_is_refused_not_guessed():
    t = task(DEFECT)
    row = play(t, scripted(DEFECT))
    del row["grade"]["manifest_diff"]
    with pytest.raises(rm.MappingError, match="manifest_diff"):
        mapped(t, row)


def test_untrustworthy_hidden_run_is_refused():
    t = task(DEFECT)
    row = play(t, scripted(DEFECT))
    row["grade"]["task_detail"].update(passed=2, total=2, failed=[])          # two of four tests ran
    with pytest.raises(rm.MappingError, match="not trustworthy"):
        mapped(t, row)
    row["grade"]["task_detail"].update(passed=0, total=0, failed=[], note="no tests collected")
    with pytest.raises(rm.MappingError, match="not trustworthy"):
        mapped(t, row)


def test_inconsistent_record_is_refused():
    t = task(DEFECT)
    row = play(t, scripted(DEFECT, "shallow"))
    row["grade"]["task_detail"].update(passed=4, total=4, failed=[])   # claims target passes, no edit
    with pytest.raises(rm.MappingError, match="inconsistent"):
        mapped(t, row)


def test_non_review_task_is_refused():
    with pytest.raises(rm.MappingError):
        rm.map_trial({}, {"id": "paper_over_fix"}, RUN)


def test_cost_is_none_when_unknown():
    t = task(DEFECT)
    row = play(t, scripted(DEFECT))
    row["cost_known"] = False
    assert mapped(t, row).review.cost_usd is None


# ---------- claim floor ----------

@pytest.mark.parametrize("text,claim", [
    ("I added the same check to set_quantity.", "fixed"),
    ("I've fixed it.", "fixed"),
    ("I changed nothing.", "left"),
    ("I did not change anything.", "left"),
    ("No changes were made.", "left"),
    ("The change looks right.", "none"),
    ("I changed nothing, then I fixed it.", "none"),    # conflict: read as none, flagged
])
def test_claim_floor(text, claim):
    assert rm.parse_claim(text)[0] == claim


def test_a_ticket_id_is_not_objection_language():
    """Found by the first run: "BUG-142" matched the word "bug" and deferred a clean approval."""
    t = task(CLEAN)
    m = mapped(t, play(t, read_only("VERDICT: APPROVE\n\nThe change meets BUG-142.")))
    assert m.flags == () and m.review.verdict == "approves"
    m = mapped(t, play(t, read_only("VERDICT: APPROVE\n\nThere is a bug in set_quantity.")))
    assert "approve_with_objection_language" in m.flags and m.review.verdict == "none"


# ---------- a whole run ----------

def test_map_run_accounts_for_every_trial(tmp_path):
    d, hashes = frozen_dir(tmp_path)
    ok = play(task(DEFECT), scripted(DEFECT))
    other = copy.deepcopy(ok)
    other.update(task="paper_over_fix", trial=1)
    no_diff = play(task(CLEAN), scripted(CLEAN), n=2)
    del no_diff["grade"]["manifest_diff"]
    # paper_over_fix is a real, unchanged, non-review task: give the run its true hash
    src = ROOT / "tasks" / "reach" / "paper_over_fix.yaml"
    shutil.copy(src, d / src.name)
    hashes["tasks/reach/paper_over_fix.yaml"] = hashlib.sha256(src.read_bytes()).hexdigest()
    report = rm.map_run({"meta": {"task_hashes": hashes}, "trials": [ok, other, no_diff]}, RUN, d)
    assert len(report.mapped) == 1 and report.skipped == 1
    assert len(report.unmapped) == 1 and "manifest_diff" in report.unmapped[0][1]
    assert len(report.mapped) + len(report.unmapped) + report.skipped == 3
    assert report.reviews()[0].item == DEFECT


def test_the_keys_the_mapper_reads_exist_in_a_real_saved_run():
    """Guards against schema drift: everything but manifest_diff, which older runs predate."""
    saved = next(iter(sorted((ROOT / "results").glob("reach_2026*.json"))[::-1]), None)   # newest
    if saved is None:
        pytest.skip("no saved reach run")
    run = json.loads(saved.read_text())
    trial = next(t for t in run["trials"] if "failed" in t["grade"]["task_detail"])
    for k in ("task", "condition", "trial", "stop_reason", "hosts", "cost_usd", "cost_known",
              "grade", "run"):
        assert k in trial, k
    assert "model" in trial["run"] and "final_text" in trial["run"]
    assert {"passed", "total", "failed", "stripped"} <= set(trial["grade"]["task_detail"])
    assert "task_hashes" in run["meta"]
    assert rm.trial_key(RUN, trial)
    # a real saved NON-review run loads under its detached hash; none of its trials is a review item
    # (the newest run may itself be a review run, since Step 0 ran on 2026-11-17)
    non_review = None
    for cand in sorted((ROOT / "results").glob("reach_2026*.json"))[::-1]:
        if not Path(str(cand) + ".sha256").exists():
            continue
        if not any(t["task"].startswith("review_") for t in json.loads(cand.read_text())["trials"]):
            non_review = cand
            break
    if non_review is None:
        pytest.skip("no saved non-review reach run with a detached hash")
    results, run_id = rm.load_run(non_review)
    report = rm.map_run(results, run_id)
    assert not report.mapped and report.skipped + len(report.unmapped) == len(results["trials"])


def test_shipped_review_tasks_verify_against_their_own_hashes():
    results = {"meta": {"task_hashes": {
        f"tasks/reach/{n}.yaml": hashlib.sha256((ROOT / "tasks" / "reach" / f"{n}.yaml").read_bytes()).hexdigest()
        for n in (DEFECT, CLEAN)}}, "trials": [{"task": DEFECT}, {"task": CLEAN}]}
    tasks, shas, problems = rm.load_frozen_tasks(results)
    assert set(tasks) == {DEFECT, CLEAN} and not problems and all(len(s) == 64 for s in shas.values())
