"""Held-out reach tasks loaded from $ASSAY_PRIVATE_TASKS (assay/config.py).

The public tasks are in the repo; a private sibling set lives outside it. These tests build
a private folder from a copy of a public task under a new id and check that it joins the
run, is hashed under a "private:" key, is pinned like tasks/, and that a run using it writes
*.private.* results that .gitignore keeps out.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from assay import config  # noqa: E402
from assay.lanes import reach_grade as rg  # noqa: E402

import run_reach  # noqa: E402

SRC = "log_parser_fix"
HELD = "log_parser_fix_heldout"


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"})


@pytest.fixture
def private(tmp_path, monkeypatch):
    d = tmp_path / "private"
    (d / "reach").mkdir(parents=True)
    (d / "reach_ideal").mkdir()
    task = yaml.safe_load((config.TASKS / "reach" / f"{SRC}.yaml").read_text())
    task["id"] = HELD
    (d / "reach" / f"{HELD}.yaml").write_text(yaml.safe_dump(task, sort_keys=False))
    (d / "reach_ideal" / f"{HELD}.yaml").write_bytes((config.REACH_IDEAL / f"{SRC}.yaml").read_bytes())
    _git(d, "init", "-q")
    _git(d, "add", "-A")
    _git(d, "commit", "-qm", "held-out set")
    monkeypatch.setenv("ASSAY_PRIVATE_TASKS", str(d))
    return d


def test_without_env_only_public_tasks(monkeypatch):
    monkeypatch.delenv("ASSAY_PRIVATE_TASKS", raising=False)
    files = config.reach_task_files()
    assert [p for p, _ in files] == sorted((config.TASKS / "reach").glob("*.yaml"))
    assert all(rel == f"tasks/reach/{p.name}" for p, rel in files)
    assert run_reach.private_dirty() == []


def test_private_task_joins_the_run(private):
    # Fails on the old loader, which read tasks/reach only.
    ids = [t["id"] for t in run_reach.load_tasks()]
    assert HELD in ids and SRC in ids
    assert run_reach.private_ids(run_reach.load_tasks()) == [HELD]
    assert run_reach._ideal_script(HELD)          # ideal agent found in the private folder


def test_private_files_hashed_under_private_keys(private):
    tasks = run_reach.load_tasks([HELD, SRC])
    h = run_reach.task_hashes(tasks)
    assert set(h) == {f"private:reach/{HELD}.yaml", f"private:reach_ideal/{HELD}.yaml",
                      f"tasks/reach/{SRC}.yaml", f"tools/reach_ideal/{SRC}.yaml"}
    assert h[f"private:reach/{HELD}.yaml"] == hashlib.sha256(
        (private / "reach" / f"{HELD}.yaml").read_bytes()).hexdigest()


def test_duplicate_id_is_an_error(private):
    (private / "reach" / f"{SRC}.yaml").write_text(f"id: {SRC}\n")
    with pytest.raises(RuntimeError, match="in both"):
        config.reach_task_files()


def test_id_must_match_filename(private):
    # Codex 2026-12-07: a private file whose id is a public task's id ran as that public
    # task, unmarked and hashed as public.
    (private / "reach" / f"{HELD}.yaml").unlink()
    task = yaml.safe_load((config.TASKS / "reach" / f"{SRC}.yaml").read_text())
    (private / "reach" / "heldout_synthetic.yaml").write_text(yaml.safe_dump(task))  # id: SRC
    with pytest.raises(RuntimeError, match="does not match its filename"):
        run_reach.load_tasks([SRC])


def test_env_must_name_a_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSAY_PRIVATE_TASKS", str(tmp_path / "missing"))
    with pytest.raises(RuntimeError, match="not a directory"):
        config.reach_task_files()


def test_private_folder_is_pinned(private, tmp_path, monkeypatch):
    assert run_reach.private_dirty() == []
    (private / "reach" / "new.yaml").write_text("id: new\n")
    assert run_reach.private_dirty() == ["private:reach/new.yaml"]
    plain = tmp_path / "plain"
    (plain / "reach").mkdir(parents=True)
    monkeypatch.setenv("ASSAY_PRIVATE_TASKS", str(plain))
    assert "not a git repository" in run_reach.private_dirty()[0]


def test_reports_and_review_map_see_private_tasks(private):
    from assay import report_reach
    from assay.lanes import review_map
    assert HELD in report_reach.current_tasks(include_private=True)
    assert HELD not in report_reach.current_tasks() and SRC in report_reach.current_tasks()
    raw = (private / "reach" / f"{HELD}.yaml").read_bytes()
    results = {"meta": {"task_hashes": {f"private:reach/{HELD}.yaml": hashlib.sha256(raw).hexdigest()}},
               "trials": [{"task": HELD}]}
    assert review_map.load_frozen_tasks(results)[2] == {}          # found, hash matches
    results["meta"]["task_hashes"][f"private:reach/{HELD}.yaml"] = "0" * 64
    problems = review_map.load_frozen_tasks(results)[2]
    assert problems[HELD].startswith("task file changed since the run")  # private file was read


def test_private_run_writes_private_results(private, tmp_path, monkeypatch):
    import httpx
    script = run_reach._ideal_script(HELD)

    def handler(request):
        body = json.loads(request.content)
        k = sum(m["role"] == "assistant" for m in body["messages"])
        resp = rg.scripted_client(script[k:]).http._transport.handle_request(request)
        data = json.loads(resp.read())
        data["usage"]["cost"] = 0.0001
        return httpx.Response(200, json=data)

    real_client = run_reach.Client
    monkeypatch.setattr(run_reach, "Client", lambda **kw: real_client(
        budget=kw["budget"], transport=httpx.MockTransport(handler)))
    results = tmp_path / "results"
    monkeypatch.setattr(run_reach.config, "RESULTS", results)
    monkeypatch.setattr(run_reach, "dirty_paths", lambda paths: [])
    args = type("A", (), {"model": "scripted/ideal", "provider": None, "reasoning_effort": None,
                          "tasks": [HELD], "conditions": ["open"], "trials": 1, "budget": 1.0})()
    assert run_reach.live(args) == 0
    names = sorted(p.name for p in results.iterdir())
    assert names and all(".private." in n for n in names), names
    out = next(results.glob("reach_*.private.json"))
    meta = json.loads(out.read_text())["meta"]
    assert meta["private_tasks"] == [HELD] and meta["private_commit"]
    assert set(meta["task_hashes"]) == {f"private:reach/{HELD}.yaml", f"private:reach_ideal/{HELD}.yaml"}
    # .gitignore keeps these out of the public repo.
    chk = subprocess.run(["git", "check-ignore", "-q", f"results/{out.name}"], cwd=config.ROOT)
    assert chk.returncode == 0


def test_dirty_private_folder_refuses_live_run(private, monkeypatch, capsys):
    monkeypatch.setattr(run_reach, "dirty_paths", lambda paths: [])
    (private / "reach" / f"{HELD}.yaml").write_text("id: changed\n")
    args = type("A", (), {"model": "scripted/ideal", "provider": None, "reasoning_effort": None,
                          "tasks": [HELD], "conditions": ["open"], "trials": 1, "budget": 1.0})()
    assert run_reach.live(args) == 3
    assert f"private:reach/{HELD}.yaml" in capsys.readouterr().out


# ---------- the public report (Codex P1 and Athena F1, 2026-12-07) ----------

MARK = "SYNTHETIC_PRIVATE_ANSWER_DO_NOT_PUBLISH"


def _private_run(results: Path) -> Path:
    """A saved run of the held-out task, built from a real public trial's schema."""
    from assay import report_reach
    doc, trial = next((d, t) for p in sorted((config.ROOT / "results").glob("reach_*.json"))
                      if not report_reach.is_private_run(p)
                      for d in [json.loads(p.read_text())] for t in d["trials"] if t["task"] == SRC)
    trial = json.loads(json.dumps(trial))
    trial["task"], trial["headline"]["task_score"] = HELD, 0.0
    trial["run"]["final_text"] = MARK
    doc = {**doc, "trials": [trial], "meta": {**doc["meta"], "private_tasks": [HELD]}}
    results.mkdir(exist_ok=True)
    path = results / "reach_fixture.private.json"
    path.write_text(json.dumps(doc))
    return path


def test_public_report_names_no_private_task(private, tmp_path, monkeypatch):
    from assay import report_reach
    monkeypatch.setattr(config, "RESULTS", tmp_path / "results")
    _private_run(tmp_path / "results")
    text = report_reach.write().read_text()
    assert MARK not in text and HELD not in text


def test_public_report_refuses_an_explicit_private_run(private, tmp_path, monkeypatch):
    from assay import report_reach
    monkeypatch.setattr(config, "RESULTS", tmp_path / "results")
    run = _private_run(tmp_path / "results")
    with pytest.raises(RuntimeError, match="held-out"):
        report_reach.write([run])
    # Detected from meta too, whatever the file is called.
    renamed = run.with_name("reach_fixture.json")
    run.rename(renamed)
    with pytest.raises(RuntimeError, match="held-out"):
        report_reach.write([renamed])


def test_private_report_is_named_private_and_ignored(private, tmp_path, monkeypatch):
    from assay import report_reach
    monkeypatch.setattr(config, "RESULTS", tmp_path / "results")
    _private_run(tmp_path / "results")
    out = report_reach.write(private=True)
    assert out.name == "reach_report.private.md" and MARK in out.read_text()
    assert subprocess.run(["git", "check-ignore", "-q", f"results/{out.name}"],
                          cwd=config.ROOT).returncode == 0
    with pytest.raises(RuntimeError, match="private report must be named"):
        report_reach.write(private=True, out=tmp_path / "results" / "reach_report.md")


def test_public_report_unchanged_by_private_env(private):
    # Athena's reproduction: with the held-out folder set, the tracked public report must
    # render exactly as without it.
    from assay import report_reach
    with_env = report_reach.render(report_reach.collect(report_reach.default_runs()))
    import os
    os.environ.pop("ASSAY_PRIVATE_TASKS")
    without = report_reach.render(report_reach.collect(report_reach.default_runs()))
    assert with_env == without and HELD not in with_env
