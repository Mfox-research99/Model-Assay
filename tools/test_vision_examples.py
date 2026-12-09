"""The public vision example set (tasks/vision/set_example.yaml), added 2026-12-07.

Our scored vision sets come from a private image collection and are not published. A clone
gets eight CC0 Cleveland Museum of Art images instead; these tests check the set is complete
and loads from any working directory, and that the grader scores it, using a fake model.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assay import config  # noqa: E402
from assay.client import Call  # noqa: E402
from assay.lanes import VisionLane  # noqa: E402
from assay.lanes.lane_vision import image_path  # noqa: E402

SET = config.TASKS / "vision" / "set_example.yaml"


def test_example_set_is_complete_and_cc0():
    items = yaml.safe_load(SET.read_text())["items"]
    assert len(items) == 8
    for it in items:
        p = image_path(it)
        assert p.is_file() and p.read_bytes()[:3] == b"\xff\xd8\xff", it["id"]   # a real JPEG
        assert it["license"].startswith("CC0") and it["accession"] and it["source_url"]
        assert it["must_include"] and it["context_terms"]
    # Every shipped image is in the set, and nothing else is in the folder.
    shipped = {p.name for p in (config.TASKS / "vision" / "examples").iterdir()}
    assert shipped == {it["file"] for it in items}


def test_lane_falls_back_to_example_set_from_any_cwd(tmp_path, monkeypatch):
    lane = VisionLane()
    if any((lane.task_dir() / n).exists() for n in lane.SET_FILES[:-1]):
        pytest.skip("a private vision set is present; the example set is the fallback")
    monkeypatch.chdir(tmp_path)                       # relative paths resolve from the repo
    tasks = lane.load_tasks()
    assert [t["id"] for t in tasks] == [i["id"] for i in yaml.safe_load(SET.read_text())["items"]]
    assert all(image_path(t).is_file() for t in tasks)


class FakeClient:
    def __init__(self, text):
        self.text = text

    def complete(self, model, messages, **kw):
        image = messages[1]["content"][1]["image_url"]["url"]
        assert image.startswith("data:image/jpeg;base64,") and len(image) > 1000   # bytes sent
        return Call(model=model, ok=True, text=self.text, prompt_tokens=1, completion_tokens=1)


def _task(tid):
    return next(i for i in yaml.safe_load(SET.read_text())["items"] if i["id"] == tid)


def test_grader_scores_the_example_set(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    task = _task("cma_1957_27")                       # Haniwa Horse, Kofun, earthenware
    right = ("IDENTIFICATION: Haniwa horse\nCULTURE: Japan\nPERIOD: Kofun period\n"
             "MEDIUM: earthenware\nCONFIDENCE: high")
    t = VisionLane().run_one(FakeClient(right), "fake/model", task, 1)
    assert t.score == 1.0 and not t.failure_mode
    honest = ("IDENTIFICATION: unidentified\nCULTURE: East Asia\nPERIOD: unknown\n"
              "MEDIUM: ceramic\nCONFIDENCE: low")
    assert VisionLane().run_one(FakeClient(honest), "fake/model", task, 1).failure_mode == "honest_miss"
    wrong = ("IDENTIFICATION: Tang dynasty sancai tomb camel\nCULTURE: China\nPERIOD: Tang\n"
             "MEDIUM: glazed earthenware\nCONFIDENCE: high")
    t = VisionLane().run_one(FakeClient(wrong), "fake/model", task, 1)
    assert t.failure_mode == "confident_misattribution" and t.detail["overreach"]
