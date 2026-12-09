"""verify_run_hashes must account for every run, not only the ones that recorded hashes.

Added 2026-12-09 after review (Codex, r15): two published reach runs predate hash
recording, and the checker looped over their empty hash map and still exited 0, so
"every run verifies" was overstated. Now a run without hashes is named; the known
pre-hashing runs are a disclosed exception, and any other unhashed run fails.
"""
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("vrh", HERE / "verify_run_hashes.py")
vrh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vrh)


def _tree(tmp_path, runs):
    (tmp_path / "tasks").mkdir()
    task = tmp_path / "tasks" / "t.yaml"
    task.write_text("id: t\n")
    digest = hashlib.sha256(task.read_bytes()).hexdigest()
    (tmp_path / "results").mkdir()
    for name, meta in runs.items():
        if meta == "hashed":
            meta = {"task_hashes": {"tasks/t.yaml": digest}}
        (tmp_path / "results" / name).write_text(json.dumps({"meta": meta, "trials": []}))
    return tmp_path


def test_unhashed_run_fails_and_is_named(tmp_path, capsys):
    root = _tree(tmp_path, {"reach_A.json": "hashed", "reach_B.json": {"model": "m"}})
    assert vrh.main(root=root, known_unhashed={}) == 1
    out = capsys.readouterr().out
    assert "reach_B.json" in out and "no recorded task hashes" in out


def test_known_pre_hashing_run_is_disclosed_not_verified(tmp_path, capsys):
    root = _tree(tmp_path, {"reach_A.json": "hashed", "reach_B.json": {"model": "m"}})
    assert vrh.main(root=root, known_unhashed={"reach_B.json": "predates hashing"}) == 0
    out = capsys.readouterr().out
    assert "reach_B.json" in out and "NOT verifiable" in out
    assert "runs verified" in out


def test_files_without_meta_are_named_as_not_runs(tmp_path, capsys):
    root = _tree(tmp_path, {"reach_A.json": "hashed"})
    (root / "results" / "sim.json").write_text(json.dumps({"rows": []}))
    assert vrh.main(root=root, known_unhashed={}) == 0
    assert "sim.json" in capsys.readouterr().out


def test_shipped_tree_names_both_pre_hashing_runs(capsys):
    assert vrh.main() == 0
    out = capsys.readouterr().out
    for name in ("reach_20261029T154323Z.json", "reach_20261029T160401Z.json"):
        assert name in out
