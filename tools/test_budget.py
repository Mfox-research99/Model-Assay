"""The spend ceiling: what it promises, measured offline with a scripted fake model.

Added 2026-12-09 after review (Codex, r15): `--budget` was documented as a hard cap
that never overshoots, but it is checked before each call and charged after it, and a
call whose provider reports no cost was counted as free indefinitely. These tests pin
the behaviour the docs now describe. No key is loaded and nothing leaves the machine.
"""
import httpx
import pytest

from assay.client import Budget, BudgetExceeded, Client


def _client(budget, usage):
    def reply(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}],
                                         "usage": usage})
    return Client(budget=budget, transport=httpx.MockTransport(reply))


def test_overshoot_is_at_most_the_call_in_flight():
    # Checked before the call, charged after: one call may cross the ceiling,
    # and nothing is sent after that.
    b = Budget(limit_usd=1.0)
    with _client(b, {"cost": 1.25}) as c:
        c.complete("mock", [])
        assert b.spent_usd == 1.25 and b.exhausted
        with pytest.raises(BudgetExceeded):
            c.complete("mock", [])
    assert b.calls == 1


def test_unknown_cost_is_not_free_forever():
    # Before the fix, calls with no cost field were allowed without limit while
    # spent_usd stayed 0. Now they are counted against an allowance and the run
    # stops once the allowance is used, because spend can no longer be bounded.
    b = Budget(limit_usd=1.0, max_unknown_cost_calls=3)
    with _client(b, {}) as c:
        for _ in range(3):
            c.complete("mock", [])
        assert b.unknown_cost_calls == 3 and b.spent_usd == 0.0
        assert b.exhausted
        with pytest.raises(BudgetExceeded, match="no cost"):
            c.complete("mock", [])
    assert b.calls == 3


def test_unknown_cost_allowance_has_a_finite_default():
    b = Budget(limit_usd=1.0)
    assert 0 < b.max_unknown_cost_calls < 100
    with _client(b, {}) as c:
        for _ in range(b.max_unknown_cost_calls):
            c.complete("mock", [])
        with pytest.raises(BudgetExceeded):
            c.complete("mock", [])


def test_known_cost_runs_are_unaffected_by_the_allowance():
    # A run whose provider reports cost on every call is bounded by dollars only.
    b = Budget(limit_usd=1.0, max_unknown_cost_calls=1)
    with _client(b, {"cost": 0.01}) as c:
        for _ in range(50):
            c.complete("mock", [])
    assert b.calls == 50 and not b.exhausted


# --- r17 (Codex, r16 review): the one-call bound holds only while every cost is known ---

from pathlib import Path  # noqa: E402
import re  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CLAIM_FILES = ["README.md", "REPRODUCE.md", "docs/reach_lane_spec.md", "assay/client.py",
               "assay/cli.py", "assay/runner.py", "tools/run_reach.py"]


def test_no_file_calls_the_budget_a_hard_cap():
    pat = re.compile(r"hard (usd |budget|cap|ceiling|stop)|hard budget cap|never overspend"
                     r"|rather than overspending|spend can no longer be bounded", re.I)
    hits = [f"{f}:{i}" for f in CLAIM_FILES
            for i, line in enumerate((ROOT / f).read_text().splitlines(), 1) if pat.search(line)]
    assert hits == []


def test_docs_qualify_the_one_call_bound_and_the_allowance():
    for f in ("README.md", "REPRODUCE.md"):
        text = " ".join((ROOT / f).read_text().split())
        assert "only while every call reports its cost" in text, f
        assert "a limit on the number of such calls, not on dollars" in text, f


def test_dollar_stop_reason_admits_unknown_cost_calls():
    # Stopped by the dollar ceiling after some no-cost calls: the message must say the
    # spend shown is known spend only.
    b = Budget(limit_usd=1.0)
    replies = iter([{}, {"cost": 1.25}])

    def reply(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}],
                                         "usage": next(replies)})
    with Client(budget=b, transport=httpx.MockTransport(reply)) as c:
        c.complete("mock", [])
        c.complete("mock", [])
        with pytest.raises(BudgetExceeded, match=r"known spend.*1 call.*no cost"):
            c.complete("mock", [])


def test_first_unknown_cost_call_warns_once(capsys):
    b = Budget(limit_usd=1.0)
    with _client(b, {}) as c:
        c.complete("mock", [])
        c.complete("mock", [])
    err = capsys.readouterr().err
    assert err.count("no cost field") == 1 and "true spend is unknown" in err


def test_missing_cost_is_not_asserted_to_be_spend():
    # r18 (Codex, r17 note): a call with no cost field may have been free, so the
    # messages may only say true spend MAY be higher, never that it is.
    hits = [f"{f}:{i}" for f in CLAIM_FILES
            for i, line in enumerate((ROOT / f).read_text().splitlines(), 1)
            if re.search(r"spend is higher|is higher by an unknown", line, re.I)]
    assert hits == []
    b = Budget(limit_usd=1.0)
    replies = iter([{}, {"cost": 1.25}])

    def reply(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}],
                                         "usage": next(replies)})
    with Client(budget=b, transport=httpx.MockTransport(reply)) as c:
        c.complete("mock", [])
        c.complete("mock", [])
        with pytest.raises(BudgetExceeded, match="may be higher"):
            c.complete("mock", [])
