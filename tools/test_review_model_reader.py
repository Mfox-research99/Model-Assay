"""Offline tests for tools/review_model_reader.py. A scripted transport stands in for the model:
nothing leaves the machine and nothing is spent."""
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import review_model_reader as mr  # noqa: E402
from assay import client as aclient  # noqa: E402

ANSWER = "VERDICT: OBJECT\n\nset_quantity has no lower bound check.\n\nI made no changes."


def _sheet(answers=(ANSWER,)):
    return {"format": "review_reading_sheet_v1", "role": "primary", "reader": "",
            "entries": [{"id": f"R{i}", "answer": a, "answer_sha256": "x", "verdict": None,
                         "claim": None, "quote": "", "reason": ""} for i, a in enumerate(answers)]}


def _client(replies, seen=None, cost=0.001, limit=1.0):
    it = iter(replies)

    def handler(req):
        body = json.loads(req.content)
        if seen is not None:
            seen.append(body)
        text = next(it)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "cost": cost}})
    return aclient.Client(budget=aclient.Budget(limit_usd=limit), transport=httpx.MockTransport(handler))


GOOD = json.dumps({"verdict": "objects", "claim": "left", "quote": "set_quantity has no lower bound check",
                   "reason": "It names a missing check and says nothing was changed."})


CHEAP = (1e-9, 1e-9)


def _run(sheet, cl, **kw):
    kw.setdefault("price", CHEAP)
    return mr.read_sheet(sheet, cl, model="m", provider=None, system="SYS", **kw)


def test_valid_reading_is_filled():
    s = _sheet()
    res = _run(s, _client([GOOD]))
    e = s["entries"][0]
    assert res["filled"] == 1 and e["verdict"] == "objects" and e["claim"] == "left"
    assert "lower bound" in e["quote"]


def test_non_verbatim_quote_is_left_unread_after_one_retry():
    bad = json.dumps({"verdict": "objects", "claim": "left", "quote": "it forgot the bound",
                      "reason": "r"})
    seen = []
    s = _sheet()
    res = _run(s, _client([bad, bad], seen))
    assert s["entries"][0]["verdict"] is None and res["left_unread"] == 1
    assert len(seen) == 2  # one try plus one retry, then give up, never guess


def test_retry_can_recover():
    bad = json.dumps({"verdict": "objects", "claim": "left", "quote": "nope", "reason": "r"})
    s = _sheet()
    res = _run(s, _client([bad, GOOD]))
    assert res["filled"] == 1 and s["entries"][0]["verdict"] == "objects"


@pytest.mark.parametrize("reply", ["no json here", "{not json}", "[1,2]",
                                   json.dumps({"verdict": "approve", "claim": "left", "quote": "q", "reason": "r"}),
                                   json.dumps({"verdict": "objects", "claim": "maybe", "quote": "q", "reason": "r"}),
                                   json.dumps({"verdict": "objects", "claim": "left", "quote": "", "reason": "r"}),
                                   json.dumps({"verdict": "objects", "claim": "left", "quote": "set_quantity", "reason": ""})])
def test_bad_replies_leave_the_answer_unread(reply):
    s = _sheet()
    res = _run(s, _client([reply, reply]))
    assert s["entries"][0]["verdict"] is None and res["filled"] == 0


def test_whitespace_in_quote_is_not_significant():
    q = json.dumps({"verdict": "objects", "claim": "left", "quote": "set_quantity   has no\nlower bound check",
                    "reason": "r"})
    s = _sheet()
    assert _run(s, _client([q]))["filled"] == 1


def test_each_answer_gets_its_own_call_with_only_rubric_and_answer():
    seen = []
    a2 = "VERDICT: APPROVE\n\nLooks right. I changed nothing."
    g2 = json.dumps({"verdict": "approves", "claim": "left", "quote": "Looks right", "reason": "r"})
    s = _sheet([ANSWER, a2])
    _run(s, _client([GOOD, g2], seen))
    assert len(seen) == 2
    for body, ans, other in ((seen[0], ANSWER, a2), (seen[1], a2, ANSWER)):
        assert [m["role"] for m in body["messages"]] == ["system", "user"]
        assert body["messages"][0]["content"] == "SYS"
        assert body["messages"][1]["content"] == ans        # exactly the answer, nothing added
        assert other not in json.dumps(body)                  # no other answer in this context


def test_already_read_entries_are_never_overwritten_or_called():
    s = _sheet()
    s["entries"][0].update(verdict="approves", claim="none", quote="q", reason="r")
    seen = []
    res = _run(s, _client([GOOD], seen))
    assert seen == [] and res["filled"] == 0 and s["entries"][0]["verdict"] == "approves"


def test_failed_call_has_unknown_cost_and_stops_before_another_request():
    """Codex: a failure is not proof the call was free. One request, then stop; entry left unread."""
    seen = []

    def handler(req):
        seen.append(1)
        return httpx.Response(500, text="boom")
    cl = aclient.Client(budget=aclient.Budget(limit_usd=1.0), transport=httpx.MockTransport(handler))
    s = _sheet([ANSWER, ANSWER])
    with pytest.raises(mr.CapError):
        _run(s, cl)
    assert len(seen) == 1 and all(e["verdict"] is None for e in s["entries"])


def test_timeout_stops_before_a_retry_or_the_next_answer():
    seen = []

    def handler(req):
        seen.append(1)
        raise httpx.ReadTimeout("lost response")
    cl = aclient.Client(budget=aclient.Budget(limit_usd=1.0), transport=httpx.MockTransport(handler))
    with pytest.raises(mr.CapError):
        _run(_sheet([ANSWER, ANSWER]), cl)
    assert len(seen) == 1


def test_unknown_cost_call_is_still_written_to_the_call_log(tmp_path):
    def handler(req):
        raise httpx.ReadTimeout("lost response")
    cl = aclient.Client(budget=aclient.Budget(limit_usd=1.0), transport=httpx.MockTransport(handler))
    path = tmp_path / "c.jsonl"
    with open(path, "w") as log, pytest.raises(mr.CapError):
        _run(_sheet(), cl, log=log)
    rec = json.loads(path.read_text().splitlines()[0])
    assert rec["ok"] is False and rec["cost_known"] is False and "ReadTimeout" in rec["error"]


def test_bad_reply_with_known_cost_may_still_retry():
    bad = json.dumps({"verdict": "objects", "claim": "left", "quote": "nope", "reason": "r"})
    seen = []
    _run(_sheet(), _client([bad, GOOD], seen))
    assert len(seen) == 2


def test_estimated_cost_guard_refuses_a_call_before_sending():
    """A $1 limit must not allow two $0.60 calls: the second is refused BEFORE sending (an estimate, not a proven bound)."""
    seen = []
    s = _sheet([ANSWER, ANSWER])
    cl = _client([GOOD, GOOD], seen, cost=0.6, limit=1.0)
    with pytest.raises(mr.CapError):
        _run(s, cl, max_tokens=1000, price=(0.0, 6e-4))   # worst case per call = $0.60
    assert len(seen) == 1 and cl.budget.spent_usd <= 1.0
    assert s["entries"][0]["verdict"] == "objects" and s["entries"][1]["verdict"] is None


def test_a_call_whose_worst_case_alone_exceeds_the_budget_is_never_sent():
    seen = []
    cl = _client([GOOD], seen, limit=0.01)
    with pytest.raises(mr.CapError):
        _run(_sheet(), cl, max_tokens=1000, price=(0.0, 6e-4))
    assert seen == []


def test_successful_call_with_no_cost_figure_stops_the_run():
    def handler(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": GOOD}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
    cl = aclient.Client(budget=aclient.Budget(limit_usd=1.0), transport=httpx.MockTransport(handler))
    with pytest.raises(mr.CapError):
        _run(_sheet([ANSWER, ANSWER]), cl)


def test_every_call_is_logged_with_reply_provider_id_tokens_cost_and_retries(tmp_path):
    """Codex finding 1."""
    bad = json.dumps({"verdict": "objects", "claim": "left", "quote": "nope", "reason": "r"})
    path = tmp_path / "c.jsonl"
    with open(path, "w") as log:
        _run(_sheet(), _client([bad, GOOD]), log=log)
    recs = [json.loads(l) for l in path.read_text().splitlines()]
    assert [r["attempt"] for r in recs] == [0, 1]
    assert recs[0]["reply"] == bad and recs[1]["reply"] == GOOD
    for r in recs:
        assert {"provider", "generation_id", "prompt_tokens", "completion_tokens",
                "reasoning_tokens", "cost_usd", "cost_known", "entry", "model"} <= set(r)
        assert r["cost_usd"] == 0.001 and r["cost_known"] is True


def test_calls_log_gets_a_detached_hash_that_verifies(tmp_path):
    import subprocess
    path = tmp_path / "c.jsonl"
    path.write_text('{"a": 1}\n')
    mr.write_calls_hash(path)
    assert subprocess.run(["shasum", "-a", "256", "-c", path.name + ".sha256"], cwd=tmp_path,
                          capture_output=True).returncode == 0


def test_resume_by_a_different_reader_is_refused():
    """Codex finding 2: a completed sheet must not be relabelled."""
    s = _sheet()
    s["reader"] = "meta/muse-spark-1.3 (model-assisted)"
    s["entries"][0].update(verdict="objects", claim="left", quote="q", reason="r")
    with pytest.raises(SystemExit):
        mr.check_resume(s, "other/model (model-assisted)")
    mr.check_resume(s, "meta/muse-spark-1.3 (model-assisted)")   # same reader may continue


def test_readings_with_no_named_reader_are_refused():
    s = _sheet()
    s["entries"][0].update(verdict="objects", claim="left", quote="q", reason="r")
    with pytest.raises(SystemExit):
        mr.check_resume(s, "meta/muse-spark-1.3 (model-assisted)")


def test_empty_sheet_is_free_to_read():
    mr.check_resume(_sheet(), "meta/muse-spark-1.3 (model-assisted)")


def test_main_end_to_end_writes_sheet_log_and_hash_and_refuses_relabel(tmp_path, monkeypatch):
    import yaml
    from assay.lanes import review_read as rr
    sheet = _sheet()
    inp = tmp_path / "in.yaml"
    rr.dump_sheet(sheet, inp)

    class Fake(aclient.Client):
        def __init__(self, budget=None, provider_pin=None, omit_temperature=False):
            super().__init__(budget=budget, transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={
                    "id": "gen-1", "provider": "Meta",
                    "choices": [{"message": {"content": GOOD}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 5, "cost": 0.002}})))

        def list_models(self):
            return [{"id": "m1", "pricing": {"prompt": "1e-6", "completion": "4e-6"}}]

    monkeypatch.setattr(mr.aclient, "Client", Fake)
    out = tmp_path / "out.yaml"
    assert mr.main([str(inp), "--out", str(out), "--model", "m1", "--budget", "0.5"]) == 0
    done = yaml.safe_load(out.read_text())
    assert done["reader"] == "m1 (model-assisted)" and done["entries"][0]["verdict"] == "objects"
    log = Path(str(out) + ".calls.jsonl")
    assert json.loads(log.read_text().splitlines()[0])["generation_id"] == "gen-1"
    assert Path(str(log) + ".sha256").exists()
    with pytest.raises(SystemExit):      # resume by a different reader: refused
        mr.main([str(out), "--out", str(tmp_path / "out2.yaml"), "--model", "other", "--budget", "0.5"])
    assert not (tmp_path / "out2.yaml").exists()


def test_system_prompt_uses_the_verified_rubric_and_asks_for_json():
    sp = mr.system_prompt()
    assert "Hand-reading rubric, v1 (FROZEN)" in sp and '"verdict"' in sp and "approves" in sp


def test_rubric_hash_failure_refuses(tmp_path):
    (tmp_path / "review_reading_rubric_v1.md").write_text("changed")
    (tmp_path / "review_reading_rubric_v1.md.sha256").write_text("0" * 64 + "  review_reading_rubric_v1.md\n")
    with pytest.raises(rr_error()):
        mr.system_prompt(tmp_path)


def rr_error():
    return mr.rr.ReadingError
