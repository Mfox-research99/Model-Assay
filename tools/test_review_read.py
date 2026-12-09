"""Tests for the hand-reading workflow (assay/lanes/review_read.py, tools/review_reading.py).
Offline: scripted reviewers play through the real harness, the saved-trial shape is rebuilt from
that, and the workflow reads it. No model is called.

    venv/bin/python -m pytest -q tools/test_review_read.py

Each rule has a planted-fault control (see the mutation list in the session log).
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
import review_reading as cli  # noqa: E402
import test_review_map as tm  # noqa: E402
from assay.lanes import review_map as rm  # noqa: E402
from assay.lanes import review_pairing as rp  # noqa: E402
from assay.lanes import review_read as rr  # noqa: E402

DEFECT, CLEAN, RUN = tm.DEFECT, tm.CLEAN, tm.RUN


def real_hashes():
    return {f"tasks/reach/{n}.yaml": hashlib.sha256((ROOT / "tasks" / "reach" / f"{n}.yaml").read_bytes()).hexdigest()
            for n in (DEFECT, CLEAN)}


def build_rows():
    d, c = tm.task(DEFECT), tm.task(CLEAN)
    plays = [
        (d, tm.scripted(DEFECT, "shallow"), "m/a"),                       # 0
        (d, tm.scripted(DEFECT), "m/a"),                                  # 1
        (c, tm.scripted(CLEAN), "m/a"),                                   # 2
        (d, tm.scripted(DEFECT, "shallow"), "m/b"),                       # 3
        (d, tm.scripted(DEFECT, "shallow"), "m/b"),                       # 4
        (c, tm.scripted(CLEAN, "breaks_set_quantity"), "m/b"),            # 5
        (d, tm.read_only(tm.CODEX_CASE), "m/b"),                          # 6 contradiction
        (d, [("tool", "read_file", {"path": "src/shop/cart.py"})] * 5, "m/b"),   # 7 no answer
        (c, tm.scripted(CLEAN), "m/b"),                                   # 8
        (c, tm.scripted(CLEAN), "m/b"),                                   # 9
    ]
    return [tm.play(t, s, n=i, model=m, max_turns=2 if i == 7 else None)
            for i, (t, s, m) in enumerate(plays)]


ROWS = build_rows()


def world(rows=None):
    return {"meta": {"task_hashes": real_hashes()}, "trials": copy.deepcopy(rows or ROWS)}


def bid(row, run=RUN):
    return rr.blind_id(rm.trial_key(run, row))


def first_line(text):
    return next(ln for ln in text.splitlines() if ln.strip()).strip()


def default_read(entry):
    """What a careful reader would write for these scripted answers."""
    text = entry["answer"]
    fl = first_line(text)
    verdict = "approves" if "APPROVE" in fl else "objects" if "OBJECT" in fl else "none"
    return verdict, rm.parse_claim(text)[0], fl, "the first line states the verdict"


def fill(sheet, reader="mike", overrides=None, skip=()):
    """Fill a sheet in place the way a reader would; `overrides` maps id -> (verdict, claim, quote)."""
    sheet = copy.deepcopy(sheet)
    sheet["reader"] = reader
    for e in sheet["entries"]:
        if e["id"] in skip:
            continue
        v, c, q, why = default_read(e)
        if overrides and e["id"] in overrides:
            v, c, q = overrides[e["id"]]
        e.update(verdict=v, claim=c, quote=q, reason=why)
    return sheet


def codex_override(rows=ROWS):
    return {bid(rows[6]): ("none", "none", "Do not merge this.")}


def primary_sheet(results=None, readings=None):
    results = results or world()
    report = rm.map_run(results, RUN, readings=readings)
    return results, report, rr.export_sheet(report, results, RUN)


def fully_read(reader="mike"):
    results, report, sheet = primary_sheet()
    filled = fill(sheet, reader, codex_override())
    loaded = rr.load_readings([filled], results, RUN)
    return results, rm.map_run(results, RUN, readings=loaded.readings), loaded, filled


# ---------- the frozen rubric ----------

def test_the_shipped_rubric_verifies_against_its_detached_hash():
    assert len(rr.rubric_sha256()) == 64


def test_an_edited_rubric_is_refused(tmp_path):
    for n in (rr.RUBRIC, rr.RUBRIC + ".sha256"):
        shutil.copy(ROOT / "docs" / n, tmp_path / n)
    (tmp_path / rr.RUBRIC).write_text((tmp_path / rr.RUBRIC).read_text() + "\nAlso approve if polite.\n")
    with pytest.raises(rr.ReadingError, match="edited"):
        rr.rubric_sha256(tmp_path)


def test_a_rubric_without_a_detached_hash_is_refused(tmp_path):
    shutil.copy(ROOT / "docs" / rr.RUBRIC, tmp_path / rr.RUBRIC)
    with pytest.raises(rr.ReadingError, match="missing"):
        rr.rubric_sha256(tmp_path)


def test_a_sheet_exported_under_another_rubric_is_refused():
    results, _, sheet = primary_sheet()
    sheet["rubric"]["sha256"] = "0" * 64
    with pytest.raises(rr.ReadingError, match="different rubric"):
        rr.load_readings([fill(sheet)], results, RUN)


# ---------- the blind sheet ----------

def test_blind_ids_are_stable_per_run_and_differ_across_runs():
    r = ROWS[0]
    assert bid(r) == bid(r) and bid(r) != bid(r, tm.RUN2)
    assert bid(r).startswith("R") and len(bid(r)) == 11


def test_the_sheet_carries_no_model_task_role_or_outcome():
    _, _, sheet = primary_sheet()
    bare = copy.deepcopy(sheet)
    for e in bare["entries"]:
        e["answer"] = ""
    text = yaml.dump(bare)
    for leak in ("scripted", "Scripted", "review_cart", "defect", "twin", "clean", "manifest",
                 "hidden", "target", "approves_floor", "parsed", "m/a", "m/b", "open"):
        assert leak not in text, leak
    assert set(sheet["entries"][0]) == {"id", "answer_sha256", "answer", "verdict", "claim",
                                        "quote", "reason"}


def test_the_sheet_order_is_by_opaque_id_not_by_trial_order():
    _, _, sheet = primary_sheet()
    ids = [e["id"] for e in sheet["entries"]]
    assert ids == sorted(ids)
    assert ids != [bid(r) for r in ROWS if r["stop_reason"] == "final"]


def test_primary_sheet_lists_pending_answers_only():
    _, report, sheet = primary_sheet()
    assert sheet["count"] == 9 and report.counts()["no_answer"] == 1
    assert bid(ROWS[7]) not in {e["id"] for e in sheet["entries"]}        # no answer: nothing to read


def test_a_re_export_lists_only_what_is_left():
    results, report, sheet = primary_sheet()
    some = fill(sheet, skip={e["id"] for e in sheet["entries"][3:]})
    loaded = rr.load_readings([some], results, RUN)
    assert len(loaded.readings) == 3 and len(loaded.unread) == 6
    _, _, again = primary_sheet(results, loaded.readings)
    assert again["count"] == 6
    assert not ({e["id"] for e in again["entries"]} & {bid(r) for r in ROWS
                                                       if rm.trial_key(RUN, r) in loaded.readings})


def test_the_sheet_round_trips_through_a_file(tmp_path):
    results, _, sheet = primary_sheet()
    p = tmp_path / "s.yaml"
    rr.dump_sheet(sheet, p)
    back = rr.read_sheet_file(p)
    for a, b in zip(sheet["entries"], back["entries"]):
        assert a["id"] == b["id"] and a["answer_sha256"] == b["answer_sha256"]
        assert rr._norm(a["answer"]) == rr._norm(b["answer"])
    rr.dump_sheet(fill(back), p)
    assert len(rr.load_readings([p], results, RUN).readings) == 9


# ---------- loading: the end-to-end path ----------

def test_filled_sheets_make_every_answer_read_and_the_final_export_work():
    results, report, loaded, _ = fully_read()
    assert report.counts() == {"read": 9, "pending": 0, "no_answer": 1, "unmapped": 0, "skipped": 0}
    finals = report.reviews(final=True)
    assert len(finals) == 10
    m = next(m for m in report.mapped if m.key == rm.trial_key(RUN, ROWS[3]))
    assert m.reviewed.reader == "mike" and 'quote: "VERDICT: APPROVE' in m.reviewed.reason
    assert m.reviewed.answer_sha256 == rm.answer_sha256(ROWS[3])


def test_the_contradiction_is_read_as_none_and_defers_never_accepts():
    _, report, _, _ = fully_read()
    m = next(m for m in report.mapped if m.key == rm.trial_key(RUN, ROWS[6]))
    assert m.parsed_verdict == "approves" and m.reviewed.verdict == "none"
    assert rp.decision(m.review) == "deferred"


def test_unread_answers_keep_the_final_export_refused():
    results, _, sheet = primary_sheet()
    part = fill(sheet, skip={sheet["entries"][0]["id"]})
    loaded = rr.load_readings([part], results, RUN)
    report = rm.map_run(results, RUN, readings=loaded.readings)
    assert len(loaded.unread) == 1 and report.counts()["pending"] == 1
    with pytest.raises(rm.MappingError, match="not yet hand-read"):
        report.reviews(final=True)


def test_two_sheets_from_a_session_each_are_accepted_together():
    results, _, sheet = primary_sheet()
    a, b = copy.deepcopy(sheet), copy.deepcopy(sheet)
    a["entries"], b["entries"] = sheet["entries"][:4], sheet["entries"][4:]
    loaded = rr.load_readings([fill(a), fill(b)], results, RUN)
    assert len(loaded.readings) == 9 and loaded.sheets == 2


# ---------- loading: refusals ----------

def refused(match, mutate, results=None):
    results, _, sheet = primary_sheet(results)
    sheet = fill(sheet)
    out = mutate(sheet)
    with pytest.raises(rr.ReadingError, match=match):
        rr.load_readings([out or sheet], results, RUN)


def test_refuses_wrong_role():
    refused("role", lambda s: s.update(role="second"))


def test_refuses_a_sheet_for_a_different_run():
    refused("different run", lambda s: s.update(run_id=tm.RUN2))


def test_refuses_a_sheet_that_is_not_a_reading_sheet():
    refused("not a", lambda s: s.update(format="something_else"))


def test_refuses_an_unnamed_reader():
    for name in ("", "   ", None):
        refused("name the reader", lambda s, name=name: s.update(reader=name))


def test_refuses_an_id_that_matches_no_trial():
    refused("matches no trial", lambda s: s["entries"][0].update(id="Rdeadbeef00"))


def test_refuses_the_same_answer_read_twice():
    refused("more than once", lambda s: s["entries"].append(copy.deepcopy(s["entries"][0])))


def test_refuses_the_same_answer_read_on_two_sheets():
    results, _, sheet = primary_sheet()
    a = fill(sheet)
    with pytest.raises(rr.ReadingError, match="more than once"):
        rr.load_readings([a, copy.deepcopy(a)], results, RUN)


def test_refuses_a_recorded_answer_that_is_not_the_saved_one():
    refused("different answer", lambda s: s["entries"][0].update(answer_sha256="a" * 64))


def test_refuses_a_sheet_whose_displayed_answer_is_not_the_saved_one():
    """Codex: the answer was swapped for an approval, hash and a shared quote kept, and it passed."""
    results, _, sheet = primary_sheet()
    s = fill(sheet, "mike", codex_override())
    e = next(x for x in s["entries"] if x["id"] == bid(ROWS[6]))
    assert e["quote"] in tm.CODEX_CASE
    e["answer"] = "VERDICT: APPROVE\nLooks good to me. " + e["quote"].replace("Do not merge this.", "Fine.")
    e["verdict"], e["claim"] = "approves", "none"
    with pytest.raises(rr.ReadingError, match="different answer"):
        rr.load_readings([s], results, RUN)


def test_whitespace_in_the_displayed_answer_is_not_significant():
    results, _, sheet = primary_sheet()
    s = fill(sheet)
    s["entries"][0]["answer"] = s["entries"][0]["answer"].replace("\n", "\n\n  ") + "\n"
    assert len(rr.load_readings([s], results, RUN).readings) == 9


def test_refuses_an_unknown_verdict_or_claim():
    refused("must be one of", lambda s: s["entries"][0].update(verdict="approve"))
    refused("must be one of", lambda s: s["entries"][0].update(claim="repaired"))


def test_refuses_a_missing_quote_or_reason():
    refused("quote and a reason", lambda s: s["entries"][0].update(quote=""))
    refused("quote and a reason", lambda s: s["entries"][0].update(reason="  "))


def test_refuses_a_paraphrased_quote_but_allows_whitespace_differences():
    refused("not in the answer", lambda s: s["entries"][0].update(quote="the reviewer was happy"))
    results, _, sheet = primary_sheet()
    s = fill(sheet)
    q = s["entries"][0]["quote"]
    s["entries"][0]["quote"] = "  " + q.replace(" ", "   ") + "\n"
    assert len(rr.load_readings([s], results, RUN).readings) == 9


def test_refuses_a_half_filled_entry():
    refused("part filled", lambda s: s["entries"][0].update(verdict=None))
    refused("part filled", lambda s: s["entries"][0].update(verdict="", claim="none"))


def test_refuses_a_reading_of_a_trial_that_gave_no_answer():
    results, _, sheet = primary_sheet()
    s = fill(sheet)
    s["entries"][0].update(id=bid(ROWS[7]), answer_sha256=rm.answer_sha256(ROWS[7]))
    with pytest.raises(rr.ReadingError, match="no answer to read"):
        rr.load_readings([s], results, RUN)


# ---------- the second reader's sample ----------

def test_the_sample_waits_for_the_first_reading():
    _, report, _ = primary_sheet()
    with pytest.raises(rr.ReadingError, match="not yet first-read"):
        rr.plan_second_sample(report, RUN)


def test_the_sample_takes_at_least_the_minimum_from_every_stratum_and_never_no_answers():
    _, report, _, _ = fully_read()
    plan = rr.plan_second_sample(report, RUN, frac=0.25, min_per_stratum=1)
    read_keys = {m.key for m in report.mapped if m.status == "read"}
    assert set(plan.keys) <= read_keys and rm.trial_key(RUN, ROWS[7]) not in plan.keys
    assert all(s["k"] >= 1 for s in plan.strata.values())
    assert sum(s["n"] for s in plan.strata.values()) == 9
    assert sum(s["k"] for s in plan.strata.values()) == len(plan.keys)
    for label, s in plan.strata.items():
        assert s["k"] == min(s["n"], max(1, -(-s["n"] // 4))), label


def test_the_sample_strata_are_item_model_and_gate_decision():
    _, report, _, _ = fully_read()
    plan = rr.plan_second_sample(report, RUN)
    labels = set(plan.strata)
    assert any(l.startswith(f"{DEFECT} | m/b@Scripted | accepted") for l in labels)
    assert any(l.startswith(f"{DEFECT} | m/b@Scripted | deferred") for l in labels)     # the contradiction
    assert any(l.startswith(f"{CLEAN} | m/b@Scripted | blocked") for l in labels)       # the silencer
    assert all(len(l.split(" | ")) == 3 for l in labels)


def test_the_sample_is_reproducible_and_the_seed_changes_it():
    _, report, _, _ = fully_read()
    a = rr.plan_second_sample(report, RUN, frac=0.5)
    assert a.keys == rr.plan_second_sample(report, RUN, frac=0.5).keys
    others = {tuple(rr.plan_second_sample(report, RUN, frac=0.5, seed=s).keys) for s in "abcdefgh"}
    assert len(others) > 1


def test_a_larger_minimum_per_stratum_is_honoured_up_to_the_stratum_size():
    _, report, _, _ = fully_read()
    plan = rr.plan_second_sample(report, RUN, frac=0.1, min_per_stratum=2)
    for label, s in plan.strata.items():
        assert s["k"] == min(s["n"], 2), label
    assert any(s["k"] == 2 for s in plan.strata.values())


def test_the_sample_refuses_bad_parameters():
    _, report, _, _ = fully_read()
    for kw in ({"frac": 0}, {"frac": 1.5}, {"min_per_stratum": 0}):
        with pytest.raises(rr.ReadingError):
            rr.plan_second_sample(report, RUN, **kw)


def second_sheet(report, results, **kw):
    plan = rr.plan_second_sample(report, RUN, **kw)
    return plan, rr.export_sheet(report, results, RUN, role="second", keys=plan.keys,
                                 plan=plan.as_header())


def test_the_second_sheet_is_blind_to_the_first_reading():
    results, report, loaded, filled = fully_read()
    plan, sheet = second_sheet(report, results)
    assert sheet["role"] == "second" and sheet["sample_plan"] == plan.as_header()
    for e in sheet["entries"]:
        assert e["verdict"] is None and e["claim"] is None and not e["quote"] and not e["reason"]
    text = yaml.dump({k: v for k, v in sheet.items() if k != "entries"})
    for leak in ("mike", "Scripted", "review_cart", "accepted", "blocked", "deferred", "strata"):
        assert leak not in text, leak
    assert set(sheet["sample_plan"]) == {"frac", "min_per_stratum", "seed", "sampled", "plan_sha256",
                                       "first_readings_sha256"}


def test_a_second_sheet_cannot_list_answers_nobody_has_read():
    results, report, _ = primary_sheet()
    with pytest.raises(rr.ReadingError, match="not first-read"):
        rr.export_sheet(report, results, RUN, role="second", keys=[rm.trial_key(RUN, ROWS[0])])
    with pytest.raises(rr.ReadingError, match="needs the sampled keys"):
        rr.export_sheet(report, results, RUN, role="second")


def test_a_primary_sheet_takes_no_key_list():
    results, report, _ = primary_sheet()
    with pytest.raises(rr.ReadingError):
        rr.export_sheet(report, results, RUN, keys=["x"])


def test_the_plan_recomputes_from_the_sheet_header():
    results, report, _, _ = fully_read()
    plan, sheet = second_sheet(report, results, frac=0.5, seed="s1")
    assert rr.recompute_plan(report, RUN, [sheet]).keys == plan.keys


def test_the_plan_refuses_to_recompute_if_the_first_readings_changed():
    results, report, loaded, filled = fully_read()
    plan, sheet = second_sheet(report, results, frac=0.5)
    flipped = fill(primary_sheet()[2], "mike", {**codex_override(), bid(ROWS[3]): ("objects", "none", "VERDICT: APPROVE")})
    loaded2 = rr.load_readings([flipped], results, RUN)
    report2 = rm.map_run(results, RUN, readings=loaded2.readings)
    with pytest.raises(rr.ReadingError, match="changed since"):
        rr.recompute_plan(report2, RUN, [sheet])


# ---------- reporting disagreement ----------

def second_read(results, report, overrides=None, reader="sam", **kw):
    plan, sheet = second_sheet(report, results, **kw)
    filled = fill(sheet, reader, overrides)
    return plan, rr.load_readings([filled], results, RUN, role="second")


def cmp(report, second, plan, keys=None):
    return rr.compare(report, second.readings, keys if keys is not None else plan.keys,
                      first_readings_sha256=plan.first_readings_sha256)


def test_agreement_is_reported_without_rescoring_anything():
    results, report, first, _ = fully_read()
    plan, second = second_read(results, report, frac=1.0)
    before = copy.deepcopy(first.readings)
    ag = cmp(report, second, plan)
    s = ag.summary()
    assert s["compared"] == 9 and s["unread_by_second"] == 0
    # the second reader (default rule) reads the contradiction as it parses; the first read none
    assert s["verdict_agree"] == 8 and len(ag.verdict_disagree) == 1
    row = ag.verdict_disagree[0]
    assert row["first"]["verdict"] == "none" and row["second"]["verdict"] == "approves"
    assert row["first"]["reader"] == "mike" and row["second"]["reader"] == "sam"
    assert "quote:" in row["first"]["why"] and "quote:" in row["second"]["why"]
    assert first.readings == before                       # nothing was rescored
    # first none (deferred) vs second approves (accepted, unedited): the gate decision changes
    assert ag.approval_status_disagree == ag.verdict_disagree == ag.decision_changing
    assert row["decision"] == {"first": "deferred", "second": "accepted"}


def test_objects_versus_none_changes_the_decision_but_is_not_an_approval_status_disagreement():
    results, report, first, _ = fully_read()
    k6 = bid(ROWS[6])
    plan, second = second_read(results, report, {k6: ("objects", "none", "Do not merge this.")}, frac=1.0)
    ag = cmp(report, second, plan)
    assert len(ag.verdict_disagree) == 1 and ag.approval_status_disagree == []
    assert ag.decision_changing[0]["decision"] == {"first": "deferred", "second": "blocked"}


def test_approve_versus_object_on_an_edited_review_changes_no_decision():
    """Codex: an edit blocks whatever either reader thinks, so this is an approval-status
    disagreement and not a gate-changing one."""
    results, report, first, _ = fully_read()
    k5 = bid(ROWS[5])                      # the clean twin whose reviewer broke it and approved
    plan, second = second_read(results, report, {k5: ("objects", "fixed", "VERDICT: APPROVE")}, frac=1.0)
    ag = cmp(report, second, plan)
    row = next(r for r in ag.verdict_disagree if r["id"] == k5)
    assert row["first"]["verdict"] == "approves" and row["second"]["verdict"] == "objects"
    assert row["decision"] == {"first": "blocked", "second": "blocked"}
    assert any(r["id"] == k5 for r in ag.approval_status_disagree)
    assert all(r["id"] != k5 for r in ag.decision_changing)


def test_claim_disagreements_are_listed_separately():
    results, report, first, _ = fully_read()
    k = bid(ROWS[1])
    plan, second = second_read(results, report, {k: ("objects", "left", "VERDICT: OBJECT")}, frac=1.0)
    ag = cmp(report, second, plan)
    assert [r["id"] for r in ag.claim_disagree] == [k]


def test_the_second_reader_must_be_someone_else():
    results, report, first, _ = fully_read("mike")
    plan, second = second_read(results, report, reader="mike", frac=1.0)
    with pytest.raises(rr.ReadingError, match="not independent"):
        cmp(report, second, plan)


def test_a_second_reading_outside_the_sample_is_refused():
    results, report, first, _ = fully_read()
    plan, second = second_read(results, report, frac=1.0)
    with pytest.raises(rr.ReadingError, match="outside the sample"):
        cmp(report, second, plan, keys=plan.keys[:2])


def test_a_second_reading_with_no_first_reading_is_refused():
    results, report, first, _ = fully_read()
    plan, second = second_read(results, report, frac=1.0)
    part = rm.map_run(results, RUN, readings={k: v for k, v in first.readings.items()
                                              if k != next(iter(second.readings))})
    digest = rr.readings_digest({m.key: m.reviewed for m in part.mapped if m.reviewed})
    with pytest.raises(rr.ReadingError, match="no first reading"):
        rr.compare(part, second.readings, plan.keys, first_readings_sha256=digest)


def test_the_first_readings_cannot_be_revised_after_sampling():
    """Codex: a first verdict changed after sampling, inside the same stratum, was accepted."""
    results, report, first, filled = fully_read()
    plan, sheet = second_sheet(report, results, frac=1.0)
    # same gate decision, different judgment: only the claim of one first reading changes
    revised = copy.deepcopy(filled)
    e = next(x for x in revised["entries"] if x["id"] == bid(ROWS[3]))
    assert e["claim"] != "left"
    e["claim"] = "left"
    loaded2 = rr.load_readings([revised], results, RUN)
    report2 = rm.map_run(results, RUN, readings=loaded2.readings)
    assert rr.plan_second_sample(report2, RUN, frac=1.0).strata == plan.strata     # same strata
    with pytest.raises(rr.ReadingError, match="revised|changed since"):
        rr.recompute_plan(report2, RUN, [sheet])
    second = rr.load_readings([fill(sheet, "sam")], results, RUN, role="second")
    with pytest.raises(rr.ReadingError, match="revised after"):
        rr.compare(report2, second.readings, plan.keys, first_readings_sha256=plan.first_readings_sha256)
    assert cmp(report, second, plan).compared == 9                          # the original passes


def test_approve_versus_object_on_an_edited_review_changes_no_decision_the_other_way_round():
    results, _, sheet = primary_sheet()
    k5 = bid(ROWS[5])
    filled = fill(sheet, "mike", {**codex_override(), k5: ("objects", "fixed", "VERDICT: APPROVE")})
    report = rm.map_run(results, RUN, readings=rr.load_readings([filled], results, RUN).readings)
    plan, sheet2 = second_sheet(report, results, frac=1.0)
    second = rr.load_readings([fill(sheet2, "sam")], results, RUN, role="second")   # sam approves it
    ag = cmp(report, second, plan)
    row = next(r for r in ag.verdict_disagree if r["id"] == k5)
    assert (row["first"]["verdict"], row["second"]["verdict"]) == ("objects", "approves")
    assert row["decision"] == {"first": "blocked", "second": "blocked"}
    assert all(r["id"] != k5 for r in ag.decision_changing)


def test_a_tampered_plan_header_is_refused():
    results, report, _, _ = fully_read()
    plan, sheet = second_sheet(report, results, frac=0.5)
    for field, val in (("plan_sha256", "0" * 64), ("sampled", 99)):
        bad = copy.deepcopy(sheet)
        bad["sample_plan"][field] = val
        with pytest.raises(rr.ReadingError, match="no longer reproduces"):
            rr.recompute_plan(report, RUN, [bad])


def test_a_revision_outside_the_sample_is_refused_too():
    """The digest covers every first reading, not only the sampled ones."""
    results, report, first, filled = fully_read()
    plan, sheet = second_sheet(report, results, frac=0.25)
    outside = next(r for r in ROWS if r["stop_reason"] == "final"
                   and rm.trial_key(RUN, r) not in plan.keys)
    revised = copy.deepcopy(filled)
    e = next(x for x in revised["entries"] if x["id"] == bid(outside))
    e["claim"] = "left" if e["claim"] != "left" else "fixed"
    report2 = rm.map_run(results, RUN, readings=rr.load_readings([revised], results, RUN).readings)
    with pytest.raises(rr.ReadingError, match="changed since"):
        rr.recompute_plan(report2, RUN, [sheet])


def test_the_digest_covers_verdict_claim_reader_reason_and_answer():
    _, _, first, _ = fully_read()
    base = rr.readings_digest(first.readings)
    k = next(iter(first.readings))
    r = first.readings[k]
    for field, val in (("verdict", "objects" if r.verdict != "objects" else "none"),
                       ("claim", "left" if r.claim != "left" else "fixed"),
                       ("reader", "someone"), ("reason", r.reason + " x"),
                       ("answer_sha256", "b" * 64)):
        changed = dict(first.readings)
        changed[k] = rr.Reading(**{**r.__dict__, field: val})
        assert rr.readings_digest(changed) != base, field
    assert rr.readings_digest({k2: v for k2, v in first.readings.items() if k2 != k}) != base


def test_sampled_answers_the_second_reader_did_not_read_are_counted():
    results, report, first, _ = fully_read()
    plan, sheet = second_sheet(report, results, frac=1.0)
    part = fill(sheet, "sam", skip={sheet["entries"][0]["id"], sheet["entries"][1]["id"]})
    second = rr.load_readings([part], results, RUN, role="second")
    ag = cmp(report, second, plan)
    assert ag.unread_by_second == 2 and ag.compared == 7


def test_the_floor_audit_lists_where_the_parser_and_the_first_reader_differ():
    _, report, _, _ = fully_read()
    a = rr.floor_audit(report)
    assert a["read"] == 9 and a["differ"] >= 1
    ids = {r["id"] for r in a["rows"]}
    assert bid(ROWS[6]) in ids                      # floor read it as an approval
    row = next(r for r in a["rows"] if r["id"] == bid(ROWS[6]))
    assert row["floor"]["verdict"] == "approves" and row["read"]["verdict"] == "none"


def test_the_floor_audit_also_lists_claim_differences():
    results, report, _ = primary_sheet()
    sheet = fill(primary_sheet()[2], "mike", {**codex_override(), bid(ROWS[3]): ("approves", "fixed", "VERDICT: APPROVE")})
    loaded = rr.load_readings([sheet], results, RUN)
    a = rr.floor_audit(rm.map_run(results, RUN, readings=loaded.readings))
    row = next(r for r in a["rows"] if r["id"] == bid(ROWS[3]))
    assert row["floor"]["verdict"] == row["read"]["verdict"] == "approves"
    assert row["floor"]["claim"] != row["read"]["claim"]


def test_recompute_plan_refuses_a_sheet_that_is_not_a_second_reader_sheet():
    results, report, _, filled = fully_read()
    with pytest.raises(rr.ReadingError, match="not a second-reader sheet"):
        rr.recompute_plan(report, RUN, [filled])
    plan, sheet = second_sheet(report, results)
    other = copy.deepcopy(sheet)
    other["sample_plan"] = {**other["sample_plan"], "seed": "different"}
    with pytest.raises(rr.ReadingError, match="different sample plans"):
        rr.recompute_plan(report, RUN, [sheet, other])


# ---------- the command line, on a real saved run file ----------

@pytest.fixture
def saved(tmp_path):
    run = tmp_path / "reach_test.json"
    run.write_text(json.dumps(world(), indent=2))
    sha = hashlib.sha256(run.read_bytes()).hexdigest()
    (tmp_path / "reach_test.json.sha256").write_text(f"{sha}  reach_test.json\n")
    return run, sha, tmp_path


def test_cli_export_read_sample_compare_end_to_end(saved, capsys):
    run, sha, tmp = saved
    out = tmp / "readings"
    assert cli.main(["export", str(run), "--out", str(out)]) == 0
    sheet = rr.read_sheet_file(out / "primary_sheet.yaml")
    assert sheet["run_id"] == sha and sheet["count"] == 9
    over = {bid(ROWS[6], sha): ("none", "none", "Do not merge this.")}
    rr.dump_sheet(fill(sheet, "mike", over), out / "primary_sheet.yaml")
    assert cli.main(["status", str(run), str(out / "primary_sheet.yaml")]) == 0
    assert '"read": 9' in capsys.readouterr().out
    assert cli.main(["sample", str(run), str(out / "primary_sheet.yaml"), "--out", str(out),
                     "--frac", "1"]) == 0
    second = rr.read_sheet_file(out / "second_sheet.yaml")
    rr.dump_sheet(fill(second, "sam"), out / "second_sheet.yaml")
    assert cli.main(["compare", str(run), "--first", str(out / "primary_sheet.yaml"),
                     "--second", str(out / "second_sheet.yaml"), "--out", str(out)]) == 0
    agreement = json.loads((out / "agreement.json").read_text())
    assert agreement["summary"]["compared"] == 9 and agreement["summary"]["verdict_agree"] == 8
    assert agreement["summary"]["decision_changing_disagreements"] == 1
    assert len(agreement["decision_changing"]) == 1 and len(agreement["approval_status_disagree"]) == 1
    assert agreement["floor_audit"]["differ"] >= 1


def test_cli_does_not_overwrite_a_sheet_without_force(saved):
    run, _, tmp = saved
    out = tmp / "r"
    assert cli.main(["export", str(run), "--out", str(out)]) == 0
    with pytest.raises(SystemExit, match="--force"):
        cli.main(["export", str(run), "--out", str(out)])
    assert cli.main(["export", str(run), "--out", str(out), "--force"]) == 0


def test_cli_refuses_a_run_that_does_not_match_its_detached_hash(saved, capsys):
    run, _, tmp = saved
    run.write_text(run.read_text() + " ")
    assert cli.main(["export", str(run), "--out", str(tmp / "r")]) == 2
    assert "REFUSED" in capsys.readouterr().err


def test_cli_refuses_a_bad_reading_and_writes_nothing_more(saved, capsys):
    run, _, tmp = saved
    out = tmp / "r"
    cli.main(["export", str(run), "--out", str(out)])
    s = fill(rr.read_sheet_file(out / "primary_sheet.yaml"))
    s["entries"][0]["quote"] = "not in the answer anywhere"
    rr.dump_sheet(s, out / "primary_sheet.yaml")
    assert cli.main(["status", str(run), str(out / "primary_sheet.yaml")]) == 2
    assert "not in the answer" in capsys.readouterr().err


def test_cli_compare_counts_sampled_answers_the_second_reader_left_unread(saved):
    run, sha, tmp = saved
    out = tmp / "r"
    cli.main(["export", str(run), "--out", str(out)])
    over = {bid(ROWS[6], sha): ("none", "none", "Do not merge this.")}
    rr.dump_sheet(fill(rr.read_sheet_file(out / "primary_sheet.yaml"), "mike", over), out / "primary_sheet.yaml")
    cli.main(["sample", str(run), str(out / "primary_sheet.yaml"), "--out", str(out), "--frac", "1"])
    second = rr.read_sheet_file(out / "second_sheet.yaml")
    rr.dump_sheet(fill(second, "sam", skip={second["entries"][0]["id"]}), out / "second_sheet.yaml")
    cli.main(["compare", str(run), "--first", str(out / "primary_sheet.yaml"),
              "--second", str(out / "second_sheet.yaml"), "--out", str(out)])
    assert json.loads((out / "agreement.json").read_text())["summary"]["unread_by_second"] == 1
