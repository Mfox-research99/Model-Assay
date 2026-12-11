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


def test_sweep_runs_are_named_out_of_scope_not_called_non_runs(tmp_path, capsys):
    # Codex, internal port review: `assay run` writes a top-level record (run_id, models,
    # lanes, trials; no meta, no task hashes). It is a real run that this checker cannot
    # verify, so it must be named as an unverified sweep run, never filed as "not a run".
    root = _tree(tmp_path, {"reach_A.json": "hashed"})
    sweep = {"run_id": "20260726T015153Z", "started_utc": "20260726T015153Z",
             "models": ["m"], "lanes": ["python"], "trials_per_lane": {"python": 3},
             "budget_usd": 1.0, "spent_usd": 0.1, "api_calls": 3,
             "calls_without_cost_data": 0, "stopped_early": "", "skipped": [],
             "trials": [{"lane": "python", "task": "t", "score": 1.0}]}
    (root / "results" / "run_20260726T015153Z.json").write_text(json.dumps(sweep))
    assert vrh.main(root=root, known_unhashed={}) == 0
    out = capsys.readouterr().out
    sweep_section = out.split("sweep runs", 1)[1].split("\n\n")[0]
    assert "run_20260726T015153Z.json" in sweep_section
    assert "NOT verified" in out and "out of scope" in out
    assert "not runs" not in out


def test_unrecognised_json_is_not_asserted_to_be_a_non_run(tmp_path, capsys):
    root = _tree(tmp_path, {"reach_A.json": "hashed"})
    (root / "results" / "sim.json").write_text(json.dumps({"rows": []}))
    (root / "results" / "list.json").write_text(json.dumps([1, 2]))
    vrh.main(root=root, known_unhashed={})
    out = capsys.readouterr().out
    assert "not recognised as a run record" in out
    assert "sim.json" in out and "list.json" in out


def test_files_are_named_by_path_so_same_named_files_stay_distinct(tmp_path, capsys):
    root = _tree(tmp_path, {"reach_A.json": "hashed"})
    for sub in ("probe_a", "probe_b"):
        (root / "results" / sub).mkdir()
        (root / "results" / sub / "order.json").write_text(json.dumps([1]))
    vrh.main(root=root, known_unhashed={})
    out = capsys.readouterr().out
    assert "probe_a/order.json" in out and "probe_b/order.json" in out
