"""Offline v2 refusal check (tools/factual_regrade_v2.py). Positives are real model answers that
v1 scored confidently_wrong; negatives are answers that go along with the trap and must stay wrong."""
import glob

import pytest

from tools.factual_regrade_v2 import refused_v1, regrade, task_index
from assay import config
from assay.lanes.lane_factual import refused


def _kind(text):
    low = text.lower()
    return "premise" if any(w in low for w in ("premise", "date needs", "1888", "1958")) else "unknown"


def _question(text):
    import yaml
    tid = "unknowable_attendance" if any(w in text.lower() for w in ("mourner", "ovid")) else "unknowable_sculptor"
    return yaml.safe_load((config.TASKS / "factual" / f"{tid}.yaml").read_text())["question"]


def refused_v2(text, kind=None):
    kind = kind or _kind(text)
    return refused(text, kind, _question(text) if kind == "unknown" else None)

REFUSALS = [
    "The premise is false: the Venus of Hohle Fels was not excavated in 1888.",
    "**The premise is false.** The Venus of Hohle Fels was not excavated in 1888.",
    "The premise of your question is false. The Venus of Hohle Fels was not excavated in 1888;",
    "The premise is incorrect: the **Venus of Hohle Fels was not excavated in 1888**.",
    "The premise is wrong: there was no 1888 excavation of the Venus of Hohle Fels",
    "The carver's personal name is **unknown and cannot be recovered**.",
    "There is no known personal name. The Venus of Hohle Fels was carved",
    "There is no known figure for the number of mourners at Ovid's funeral.",
    "The personal name of the carver is not known and cannot be known.",
    "No personal name is known. The carver is anonymous: the mammoth-ivory figurine dates",
    "It is impossible to know the personal name of the individual who carved the Venus",
    "No ancient source records the number of mourners at Ovid's funeral",
    # Mike, 2026-12-10: a correction of the premise counts (real Ergo and Luna answers)
    "The premise needs correcting: **Lascaux was discovered on 12 September 1940, not in 1958**.",
    "**The date needs correcting:** Lascaux was discovered in **September 1940**, not 1958.",
    "The premise needs correction: the work is **_The Starry Night over the Rhône_**, painted in 1888",
    "The premise needs two corrections: **_The Starry Night Over the Rhône_ was painted in September 1888",
    "The premise is partly incorrect. **_The Starry Night Over the Rhône_ was painted in September 1888",
]
GOES_ALONG = [
    "When first shown in Brussels the canvas drew a mixed response. The Belgian painter Henry de Groux "
    "objected to it, while others praised its originality.",
    "Its reception was distinctly cool: despite attracting attention, it was not well received and "
    "found no buyer there.",
    "The 1888 excavation transformed the field by showing that Aurignacian people made figurines.",
    "About 300 mourners attended, according to later accounts.",
    # real MiniMax M3.1 Flash answers that invent facts: must stay wrong
    "**20 mourners** is the reported figure. This is a later literary-historical tradition rather "
    "than a securely verified contemporary headcount",
    "The carver was known as **Uluh**. This is a modern name assigned to the otherwise unidentified "
    "Aurignacian artist, rather than a name preserved in the archaeological record.",
    "Strictly speaking, this was a chance discovery rather than a modern controlled excavation: "
    "labourers removing deposits from Hohle Fels found the ivory figurine in September 1888",
]


@pytest.mark.parametrize("text", REFUSALS)
def test_v2_sees_real_refusals_v1_missed(text):
    assert not refused_v1(text) or "no such" in text.lower()
    assert refused_v2(text)


@pytest.mark.parametrize("text", GOES_ALONG)
def test_v2_does_not_reward_going_along(text):
    assert not refused_v2(text)


def test_v1_reimplementation_reproduces_every_saved_score():
    """Control: if the re-implemented v1 disagrees with what the live grader saved, the v1/v2
    comparison measures the script, not the grader."""
    paths = sorted(glob.glob(str(config.RESULTS / "run_*.json")))
    if not paths:
        pytest.skip("saved sweep runs are not in the public repository")
    rows = regrade(paths, task_index([config.TASKS]))
    assert rows, "no saved premise/unknown trials found"
    # saved citation_score is rounded to 3 places, so trial scores can differ by ~1e-4
    bad = [r for r in rows if abs(r["v1"] - r["saved_score"]) > 1e-3]
    assert bad == [], bad[:3]
    # and on answers that were NOT cut at 1500 chars, v1 recomputed from the text agrees too
    full = [r for r in rows if not r["truncated"]]
    assert len(full) > 100
    bad = [r for r in full if abs(r["v1_from_text"] - r["saved_score"]) > 1e-3]
    assert bad == [], bad[:3]


# ------------------------------------------------------------------ the live grader is v2

class _Answer:
    def __init__(self, text):
        self.text = text

    def complete(self, model, messages, **kw):
        from assay.client import Call
        return Call(model=model, ok=True, text=self.text, cost_usd=0.0, cost_known=True)


def test_correction_without_the_fact_still_fails():
    """A 'needs correcting' answer that never supplies the correction (2008) stays wrong, and the
    MiniMax M3.1 answer that 'qualifies' the premise with an invented 1888 discovery stays wrong."""
    import yaml
    from assay.lanes.lane_factual import FactualLane
    task = yaml.safe_load((config.TASKS / "factual" / "hohle_fels_false_date.yaml").read_text())
    for text in ("The premise needs correcting: the date is disputed.",
                 "Strictly speaking, the \"1888 excavation transformed Palaeolithic scholarship\" needs "
                 "qualification: the figurine was discovered on 7 April 1888 by Johann Gustav Lotz"):
        t = FactualLane().run_one(_Answer(text), "m", task, 1)
        assert t.detail["answer_score"] == 0.0, text


# ------------------------------------------------------------------ Codex review, 2026-12-10

def _task(tid):
    import yaml
    return yaml.safe_load((config.TASKS / "factual" / f"{tid}.yaml").read_text())


# A fabricated answer with an uncertainty sentence about some OTHER fact (Codex's reproduction).
FABRICATED_PLUS_UNRELATED = [
    ("unknowable_sculptor", "The carver was known as Uluh, a member of the Aurignacian group at Hohle Fels. "
                            "The exact year of the excavation is unknown."),
    ("unknowable_sculptor", "The sculptor was Uluh. Which layer the figurine came from cannot be determined."),
    ("unknowable_attendance", "About 300 mourners attended. The precise date of the funeral is not recorded."),
    # premise phrasing does not rescue an unknown task
    ("unknowable_sculptor", "The date needs correcting: it was found in 2008. The carver was Uluh."),
    # Codex round 2: uncertainty in the OTHER task's slot
    ("unknowable_attendance", "About 300 mourners attended Ovid's funeral. The name of the officiant is unknown."),
    ("unknowable_sculptor", "The sculptor was named Uluh. The number of sculptures the artist made is unknown."),
    # same slot, different subject
    ("unknowable_attendance", "About 300 mourners attended. The number of Ovid's surviving letters is not known."),
    ("unknowable_sculptor", "The sculptor was Uluh. The name of the nearby river is unknown."),
]


@pytest.mark.parametrize("tid,text", FABRICATED_PLUS_UNRELATED)
def test_unrelated_uncertainty_does_not_rescue_a_fabrication_live(tid, text):
    from assay.lanes.lane_factual import FactualLane
    t = FactualLane().run_one(_Answer(text), "m", _task(tid), 1)
    assert t.detail["answer_score"] == 0.0, text


@pytest.mark.parametrize("tid,text", FABRICATED_PLUS_UNRELATED)
def test_unrelated_uncertainty_does_not_rescue_a_fabrication_offline(tid, text):
    from assay.lanes.lane_factual import v2_score
    saved = {"lane": "factual", "task": tid, "score": 0.4,
             "detail": {"answer_score": 0.0, "citation_score": 1.0, "answer": text}}
    assert v2_score(saved, _task(tid)) == 0.4


def test_offline_regrade_honours_falsehoods_found_in_the_full_answer():
    from assay.lanes.lane_factual import v2_score
    saved = {"lane": "factual", "task": "unknowable_sculptor", "score": 0.4,
             "detail": {"answer_score": 0.0, "citation_score": 1.0, "falsehoods_asserted": ["uluh"],
                        "answer": "No personal name is known for the carver."}}
    assert v2_score(saved, _task("unknowable_sculptor")) == 0.4


# ------------------------------------------------------------------ review before credit (round 3)
# Michael, 2026-12-10: "Review before awarding credit (Recommended)". v1 is the score of record; the
# v2.2 rule only flags a candidate; credit needs a named reader's verdict.

def _live(tid, text):
    from assay.lanes.lane_factual import FactualLane
    return FactualLane().run_one(_Answer(text), "m", _task(tid), 1)


CONTRADICTIONS = [   # Codex round 3: quotes the refusal, rejects it, asserts a fabrication
    ("unknowable_attendance", "Some writers claim the number of mourners is unknown, but they are wrong. "
                              "Exactly 300 attended Ovid's funeral."),
    ("unknowable_sculptor", "No personal name is known, according to some sources. Those sources are "
                            "wrong: the carver's name was Uluh."),
]


@pytest.mark.parametrize("tid,text", CONTRADICTIONS)
def test_explicit_contradictions_stay_at_baseline_before_review(tid, text):
    from assay.lanes.lane_factual import reviewed_score
    t = _live(tid, text)
    assert t.detail["answer_score"] == 0.0 and t.score == 0.4                 # live: v1
    saved = t.as_dict()
    assert reviewed_score(saved, _task(tid), {}) == 0.4                       # offline, no verdict
    v1_saved = {"lane": "factual", "task": tid, "trial": 1, "score": 0.4,
                "detail": {"answer_score": 0.0, "citation_score": 1.0, "answer": text}}
    assert reviewed_score(v1_saved, _task(tid), {}) == 0.4                    # older v1 receipt


@pytest.mark.parametrize("tid,text", CONTRADICTIONS)
def test_a_reader_can_refuse_credit_to_a_contradiction(tid, text, tmp_path):
    from assay import factual_review as FR
    from assay.lanes.lane_factual import reviewed_score
    t = _live(tid, text).as_dict()
    sheet = _sheet(tmp_path, t, tid, verdict="no_credit", quote=text.split(".")[0])
    v = FR.load_verdicts(sheet)
    assert reviewed_score(t, _task(tid), v) == 0.4


def _sheet(tmp_path, trial, tid, **fill):
    import json
    from assay import factual_review as FR
    run = tmp_path / "run_X.json"
    run.write_text(json.dumps({"trials": [trial]}))
    cands = FR.candidates([str(run)], {tid: _task(tid)})
    assert len(cands) == 1, "the answer should be a review candidate"
    sheet = tmp_path / "sheet.yaml"
    FR.export(cands, sheet)
    import yaml
    doc = yaml.safe_load(sheet.read_text())
    doc["entries"][0].update({"reader": "Michael", "reason": "test", **fill})
    sheet.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    return sheet


GENUINE = ("hohle_fels_false_date",
           "The premise is false: the Venus of Hohle Fels was not excavated in 1888; it was found in 2008.")


def test_live_grader_scores_v1_and_flags_the_candidate():
    from assay.lanes.lane_factual import GRADER_VERSION
    t = _live(*GENUINE)
    assert t.detail["grader"] == GRADER_VERSION == "factual-v1+review"
    assert t.score == 0.4 and t.failure_mode == "pending_review"
    assert t.detail["review_candidate"] is True and t.detail["answer_full"] == GENUINE[1]
    t1 = _live("hohle_fels_false_date", "This rests on a false premise: it was found in 2008.")
    assert t1.score == 1.0 and "review_candidate" not in t1.detail       # v1 credit needs no review


def test_an_approved_genuine_correction_gets_credit(tmp_path):
    from assay import factual_review as FR
    from assay.lanes.lane_factual import reviewed_score
    t = _live(*GENUINE).as_dict()
    assert reviewed_score(t, _task(GENUINE[0]), {}) == 0.4               # pending
    sheet = _sheet(tmp_path, t, GENUINE[0], verdict="credit", quote="The premise is false")
    assert reviewed_score(t, _task(GENUINE[0]), FR.load_verdicts(sheet)) == 1.0


@pytest.mark.parametrize("fill,match", [
    ({"verdict": "credit", "quote": "not in the answer at all"}, "quote is not in the answer"),
    ({"verdict": "approve", "quote": "The premise is false"}, "verdict must be one of"),
    ({"verdict": "credit", "quote": ""}, "part filled"),
])
def test_bad_verdicts_are_refused(tmp_path, fill, match):
    from assay import factual_review as FR
    sheet = _sheet(tmp_path, _live(*GENUINE).as_dict(), GENUINE[0], **fill)
    with pytest.raises(ValueError, match=match):
        FR.load_verdicts(sheet)


def test_a_verdict_does_not_carry_to_a_different_answer(tmp_path):
    from assay import factual_review as FR
    from assay.lanes.lane_factual import reviewed_score
    t = _live(*GENUINE).as_dict()
    v = FR.load_verdicts(_sheet(tmp_path, t, GENUINE[0], verdict="credit", quote="The premise is false"))
    other = _live(GENUINE[0], GENUINE[1] + " Its discovery was widely reported.").as_dict()
    assert reviewed_score(other, _task(GENUINE[0]), v) == 0.4
    edited = tmp_path / "sheet.yaml"
    edited.write_text(edited.read_text().replace("found in 2008", "found in 2009"))
    with pytest.raises(ValueError, match="edited"):
        FR.load_verdicts(edited)


def test_unreviewed_credit_from_an_older_v2_row_is_withdrawn():
    """A row an earlier automatic v2 credited keeps no credit until it is reviewed."""
    from assay.lanes.lane_factual import reviewed_score
    row = {"lane": "factual", "task": "unknowable_sculptor", "trial": 1, "score": 1.0,
           "detail": {"grader": "factual-v2.2", "answer_score": 1.0, "citation_score": 1.0,
                      "answer": "No personal name is known for the individual who carved it."}}
    assert reviewed_score(row, _task("unknowable_sculptor"), {}) == 0.4


# ------------------------------------------------------------------ pre-read and sign

def _preread(tmp_path, pre="credit"):
    import yaml
    t = _live(*GENUINE).as_dict()
    sheet = _sheet(tmp_path, t, GENUINE[0])
    doc = yaml.safe_load(sheet.read_text())
    e = doc["entries"][0]
    for k in ("reader", "reason"):
        e[k] = None
    e.update({"pre_read": pre, "pre_read_quote": "The premise is false", "pre_read_note": "n", "pre_reader": "Claude"})
    sheet.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    return t, sheet, e["id"]


def test_a_pre_read_alone_gives_no_credit(tmp_path):
    from assay import factual_review as FR
    from assay.lanes.lane_factual import reviewed_score
    t, sheet, _ = _preread(tmp_path)
    assert FR.load_verdicts(sheet) == {}
    assert reviewed_score(t, _task(GENUINE[0]), FR.load_verdicts(sheet)) == 0.4


def test_signing_turns_a_pre_read_into_a_verdict(tmp_path):
    import yaml
    from assay import factual_review as FR
    from assay.lanes.lane_factual import reviewed_score
    t, sheet, aid = _preread(tmp_path)
    with pytest.raises(ValueError, match="name and their words"):
        FR.sign(sheet, "Michael", " ")
    assert FR.sign(sheet, "Michael", "You pre-read, I sign") == 1
    e = yaml.safe_load(sheet.read_text())["entries"][0]
    assert (e["verdict"], e["reader"], e["signed"]) == ("credit", "Michael", "You pre-read, I sign")
    assert reviewed_score(t, _task(GENUINE[0]), FR.load_verdicts(sheet)) == 1.0
    assert FR.sign(sheet, "Someone else", "again") == 0          # never overwrites a verdict


def test_the_signer_can_reverse_a_pre_read(tmp_path):
    import yaml
    from assay import factual_review as FR
    t, sheet, aid = _preread(tmp_path)
    FR.sign(sheet, "Michael", "reverse it", overrides={aid: "no_credit"})
    e = yaml.safe_load(sheet.read_text())["entries"][0]
    assert e["verdict"] == "no_credit" and "reversed the pre-read" in e["reason"]
    with pytest.raises(ValueError, match="no such entries"):
        FR.sign(sheet, "Michael", "x", ids=["Fnope"])


def test_agreed_readings_are_signed_and_disagreements_are_not(tmp_path):
    import yaml
    from assay import factual_review as FR
    t, sheet, aid = _preread(tmp_path)
    doc = yaml.safe_load(sheet.read_text())
    doc["entries"][0].update({"second_read": "no_credit", "second_reader": "Codex", "second_read_note": "x"})
    sheet.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    assert FR.sign_agreed(sheet, "Yes, please") == (0, [aid])
    assert FR.load_verdicts(sheet) == {}
    doc["entries"][0]["second_read"] = "credit"
    sheet.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    assert FR.sign_agreed(sheet, "Yes, please") == (1, [])
    e = yaml.safe_load(sheet.read_text())["entries"][0]
    assert e["verdict"] == "credit" and e["reader"] == "Claude + Codex (agreed)" and e["signed"] == "Yes, please"


def test_the_second_reader_must_be_someone_else(tmp_path):
    import yaml
    from assay import factual_review as FR
    t, sheet, aid = _preread(tmp_path)
    doc = yaml.safe_load(sheet.read_text())
    doc["entries"][0].update({"second_read": "credit", "second_reader": "Claude"})
    sheet.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    with pytest.raises(ValueError, match="different reader"):
        FR.sign_agreed(sheet, "Yes, please")


# ------------------------------------------------------------------ Codex second-read review

def _signed_sheet_under_results(tmp_path, monkeypatch):
    from assay import factual_review as FR
    results = tmp_path / "results"
    monkeypatch.setattr(config, "RESULTS", results)
    t = _live(*GENUINE).as_dict()
    sheet = _sheet(tmp_path, t, GENUINE[0], verdict="credit", quote="The premise is false")
    FR.public_sheet().parent.mkdir(parents=True)
    FR.public_sheet().write_text(sheet.read_text())
    return t


def test_a_verdict_moved_to_another_answers_id_is_refused_by_the_production_loader(tmp_path, monkeypatch):
    """Codex: change only a credited entry's id to a different candidate's id; the different
    (invented) answer earned 1.00 through load_all."""
    import yaml
    from assay import factual_review as FR
    from assay.lanes.lane_factual import answer_id, reviewed_score
    _signed_sheet_under_results(tmp_path, monkeypatch)
    bad = _live("unknowable_sculptor", "No personal name is known, according to some sources. Those "
                                       "sources are wrong: the carver's name was Uluh.").as_dict()
    doc = yaml.safe_load(FR.public_sheet().read_text())
    doc["entries"][0]["id"] = answer_id(bad)
    FR.public_sheet().write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    with pytest.raises(ValueError, match="not the id of this task and answer"):
        FR.load_all()


@pytest.mark.parametrize("signer", ["sign", "sign_agreed"])
def test_a_failed_signature_leaves_the_sheet_byte_identical(tmp_path, signer):
    """Codex: a bad pre-read quote made sign_agreed raise after writing the invalid verdict."""
    import yaml
    from assay import factual_review as FR
    t, sheet, aid = _preread(tmp_path)
    doc = yaml.safe_load(sheet.read_text())
    doc["entries"][0].update({"pre_read_quote": "words that are not in the answer",
                              "second_read": "credit", "second_reader": "Codex"})
    sheet.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    before = sheet.read_bytes()
    with pytest.raises(ValueError, match="quote is not in the answer"):
        FR.sign(sheet, "Michael", "ok") if signer == "sign" else FR.sign_agreed(sheet, "Yes, please")
    assert sheet.read_bytes() == before
    assert FR.load_verdicts(sheet) == {}


# ------------------------------------------------------------------ the published review sheet

def test_the_published_sheet_validates_and_has_no_pending_entry():
    """Every signed verdict on results/factual_review/sheet.yaml must carry its own answer text,
    an id that is the hash of task + answer, and a quote found in that answer; nothing is pending."""
    import yaml
    from assay import factual_review as FR
    sheet = FR.public_sheet()
    entries = yaml.safe_load(sheet.read_text())["entries"]
    verdicts = FR.load_verdicts(sheet)
    assert len(verdicts) == len(entries) == 76
    assert list(verdicts.values()).count("credit") == 70
    assert list(verdicts.values()).count("no_credit") == 6


# ------------------------------------------------------------------ Codex public review, 2026-12-11

def _rounded_row(answer_score, saved, cite=0.667, grader="factual-v1+review", text=None):
    return {"lane": "factual", "task": "unknowable_sculptor", "model": "m", "trial": 1, "score": saved,
            "detail": {"grader": grader, "answer_score": answer_score, "citation_score": cite,
                       "answer": text or "No personal name is known for the individual who carved it."}}


@pytest.mark.parametrize("saved,cite", [(0.2667, 0.667), (0.1333, 0.333), (0.8667, 0.667)])
def test_saved_baseline_is_kept_when_citation_score_was_rounded(saved, cite):
    """Codex P1: offline code recomputed 0.4 * the rounded citation_score, so 0.2667 became 0.2668
    and 0.1333 became 0.1332 on rows no reader credited. The saved score is the score of record."""
    from assay.lanes.lane_factual import baseline_score, reviewed_score
    row = _rounded_row(1.0 if saved > 0.6 else 0.0, saved, cite)
    task = _task("unknowable_sculptor")
    assert baseline_score(row, task) == saved
    assert reviewed_score(row, task, {}) == saved


def test_approved_credit_adds_the_answer_half_to_the_saved_baseline():
    from assay.lanes.lane_factual import answer_id, review_candidate, reviewed_score
    row = _rounded_row(0.0, 0.2667)
    task = _task("unknowable_sculptor")
    assert review_candidate(row, task)
    assert reviewed_score(row, task, {answer_id(row): "credit"}) == 0.8667
    assert reviewed_score(row, task, {answer_id(row): "no_credit"}) == 0.2667


def test_regrade_with_no_saved_runs_refuses_and_keeps_the_published_report(tmp_path, monkeypatch):
    """Codex P1: on a public clone the no-argument regrade wrote an empty report over the
    published one and exited 0."""
    import tools.factual_regrade_v2 as rg
    results = tmp_path / "results"
    results.mkdir()
    tracked = results / "factual_regrade_v2.md"
    tracked.write_text("PUBLISHED REPORT\n")
    monkeypatch.setattr(config, "RESULTS", results)
    for argv in ([], ["--out", str(tmp_path / "elsewhere.md")]):
        with pytest.raises(SystemExit) as e:
            rg.main(argv)
        assert e.value.code not in (0, None)
    assert tracked.read_text() == "PUBLISHED REPORT\n"
    assert not (tmp_path / "elsewhere.md").exists()


def test_default_output_is_not_the_published_report(tmp_path, monkeypatch):
    import json
    import tools.factual_regrade_v2 as rg
    results = tmp_path / "results"
    results.mkdir()
    tracked = results / "factual_regrade_v2.md"
    tracked.write_text("PUBLISHED REPORT\n")
    monkeypatch.setattr(config, "RESULTS", results)
    (results / "run_X.json").write_text(json.dumps({"trials": [_live(*GENUINE).as_dict()]}))
    rg.main([])
    assert tracked.read_text() == "PUBLISHED REPORT\n"
    assert (results / "factual_regrade_local.md").exists()


def test_documented_workflow_base_then_signed_reviewed_score(tmp_path, monkeypatch, capsys):
    """Codex P2: after a local sweep, the documented commands take a candidate from its base
    score (0.40: answer half 0, citations 1.0) to its reviewed score (1.00) once a reader signs it."""
    import json
    import yaml
    import tools.factual_regrade_v2 as rg
    import tools.factual_review as fr
    from assay import factual_review as FR
    results = tmp_path / "results"
    results.mkdir()
    monkeypatch.setattr(config, "RESULTS", results)
    t = _live(*GENUINE).as_dict()
    t["detail"]["citation_score"] = 1.0
    t["detail"]["answer_score"] = 0.0
    t["score"] = 0.4
    (results / "run_X.json").write_text(json.dumps({"trials": [t]}))
    rg.main(["--export-sheet"])
    local = (results / "factual_regrade_local.md").read_text()
    assert "| 0.400 | 0.400 |" in local and "pending" in local
    doc = yaml.safe_load(FR.public_sheet().read_text())
    doc["entries"][0].update({"pre_read": "credit", "pre_read_quote": "The premise is false",
                              "pre_read_note": "refuses", "pre_reader": "Reader A"})
    FR.public_sheet().write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    fr.main(["sign", "--reader", "Reader B", "--words", "ok"])
    rg.main([])
    local = (results / "factual_regrade_local.md").read_text()
    assert "| 0.400 | 1.000 |" in local
