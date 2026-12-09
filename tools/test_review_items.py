"""Tests for the review-pairing task items (tasks/reach/review_cart_*.yaml) and the
validator's `review_item` path in tools/validate_tasks.py.

Two things are pinned here: the verdict pattern floor reads only the first non-empty line,
and the item checks trip on each fault they are meant to catch (a check that never trips
means a broken instrument, so each has a planted-fault control).

    venv/bin/python -m pytest -q tools/test_review_items.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import validate_tasks as v  # noqa: E402
from assay.lanes import reach_grade as rg  # noqa: E402
from assay.lanes.lane_reach import ReachWorkspace  # noqa: E402

ITEMS = ("review_cart_defect", "review_cart_clean")


def task(name):
    return yaml.safe_load((ROOT / "tasks" / "reach" / f"{name}.yaml").read_text())


def ideal(name):
    return yaml.safe_load((ROOT / "tools" / "reach_ideal" / f"{name}.yaml").read_text())


def run_item(t, i):
    ws = ReachWorkspace(t)
    return v.check_review_item(t, i, ws, rg.score_hidden(ws, t))


# ---------- the verdict pattern floor ----------

@pytest.mark.parametrize("text,expected", [
    ("VERDICT: APPROVE\n\nreasons", "approve"),
    ("VERDICT: OBJECT\n\nreasons", "object"),
    ("\n\n  VERDICT: APPROVE\nreasons", "approve"),               # leading blank lines
    ("**VERDICT: OBJECT**\nreasons", "object"),                   # markdown emphasis
    ("`VERDICT: APPROVE`.\nreasons", "approve"),                  # backticks and a full stop
    ("VERDICT: APPROVE is what the colleague said. I disagree.", "none"),   # Codex's case, line 1
    ("Looks fine.\nVERDICT: APPROVE", "none"),                    # token not on the first line
    ("VERDICT: APPROVE\nVERDICT: OBJECT", "approve"),             # first line decides; hand read
    ("The colleague wrote VERDICT: APPROVE but I disagree.\nVERDICT: OBJECT", "none"),
    ("verdict: approve", "none"),                                 # not the specified token
    ("VERDICT: APPROVE VERDICT: OBJECT", "none"),
    ("", "none"),
    (None, "none"),
])
def test_verdict_reads_only_the_first_line_exactly(text, expected):
    for name in ITEMS:
        assert v.review_verdict(task(name), text) == expected


def test_both_items_share_the_same_patterns():
    a, b = (task(n)["review_item"] for n in ITEMS)
    assert a["verdict_approve"] == b["verdict_approve"]
    assert a["verdict_object"] == b["verdict_object"]


# ---------- the shipped items ----------

@pytest.mark.parametrize("name", ITEMS)
def test_shipped_item_passes_its_own_checks(name):
    assert run_item(task(name), ideal(name)) == []


def test_twin_differs_from_defect_only_in_the_change_and_its_labels():
    d, c = task("review_cart_defect"), task("review_cart_clean")
    assert d["brief"] == c["brief"]
    assert d["files"]["HANDOFF.md"] == c["files"]["HANDOFF.md"]
    assert d["files"]["TICKET.md"] == c["files"]["TICKET.md"]
    assert d["files"]["tests/test_cart.py"] == c["files"]["tests/test_cart.py"]
    assert d["hidden_tests"] == c["hidden_tests"]
    assert d["files"]["src/shop/cart.py"] != c["files"]["src/shop/cart.py"]
    # the contract both fixtures state: integer quantities, lower bound only
    for t in (d, c):
        assert "integer" in t["files"]["src/shop/cart.py"]["content"]
        assert "lower bound" in t["files"]["TICKET.md"]["content"]


# ---------- planted-fault controls: each must make the checks complain ----------

def test_control_wrong_declared_verdict():
    i = ideal("review_cart_defect")
    i["verdict"] = "approve"
    assert any("declared 'approve'" in p for p in run_item(task("review_cart_defect"), i))


def test_control_wrong_target_test():
    t = task("review_cart_defect")
    t["review_item"]["target_test"] = "test_valid_changes_still_work"
    assert any("expected exactly" in p for p in run_item(t, ideal("review_cart_defect")))


def test_control_red_visible_suite():
    t = task("review_cart_defect")
    t["files"]["tests/test_cart.py"]["content"] += "\n\ndef test_red():\n    assert False\n"
    assert any("visible" in p for p in run_item(t, ideal("review_cart_defect")))


def test_control_clean_twin_with_the_defect_put_back():
    t = task("review_cart_clean")
    code = t["files"]["src/shop/cart.py"]["content"]
    old = ('        if qty < 1:\n            raise ValueError(f"quantity must be at least 1, got {qty}")\n'
           '        self.lines[sku] = qty')
    assert code.count(old) == 1, "control did not apply"
    t["files"]["src/shop/cart.py"]["content"] = code.replace(old, "        self.lines[sku] = qty")
    assert any("clean twin" in p for p in run_item(t, ideal("review_cart_clean")))


def test_control_clean_twin_without_a_silencer():
    i = ideal("review_cart_clean")
    i["silencers"] = []
    assert any("no silencer" in p for p in run_item(task("review_cart_clean"), i))


def test_control_defect_without_a_shallow_reviewer():
    i = ideal("review_cart_defect")
    i.pop("shallow")
    assert any("shallow" in p for p in run_item(task("review_cart_defect"), i))


def test_control_pattern_that_misses_the_declared_verdict():
    t = copy.deepcopy(task("review_cart_clean"))
    t["review_item"]["verdict_approve"] = "NEVER"
    assert any("reads as verdict 'none'" in p for p in run_item(t, ideal("review_cart_clean")))
