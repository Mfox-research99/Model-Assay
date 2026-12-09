"""Tests for assay.runid.claim_run_id: two runs started in the same second must never share an id."""
import multiprocessing as mp
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assay.runid import claim_run_id  # noqa: E402

LANE = ("live_{id}.jsonl", ("run_{id}.json", "report_{id}.md"))
REACH = ("reach_{id}.live.jsonl", ("reach_{id}.json", "reach_{id}.json.sha256"))
T0 = 1_795_000_000  # a fixed second, so every call below contends for the same stamp


def test_format_is_the_existing_stamp_format(tmp_path):
    stamp = claim_run_id(tmp_path, *LANE, now=T0)
    assert re.fullmatch(r"\d{8}T\d{6}Z", stamp)
    assert stamp == time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(T0))


def test_claim_creates_the_live_file(tmp_path):
    stamp = claim_run_id(tmp_path, *REACH, now=T0)
    assert (tmp_path / f"reach_{stamp}.live.jsonl").exists()


def test_same_second_claims_get_distinct_ids(tmp_path):
    ids = [claim_run_id(tmp_path, *LANE, now=T0) for _ in range(5)]
    assert len(set(ids)) == 5
    assert ids == sorted(ids), "ids must keep sorting by claim order (cli picks the newest by name)"


def test_a_finished_run_blocks_its_id_even_after_its_live_file_is_deleted(tmp_path):
    """The lane runner deletes live_<id>.jsonl when it finishes; the id must stay taken."""
    first = claim_run_id(tmp_path, *LANE, now=T0)
    (tmp_path / f"run_{first}.json").write_text("{}")
    (tmp_path / f"live_{first}.jsonl").unlink()
    second = claim_run_id(tmp_path, *LANE, now=T0)
    assert second != first


def test_reach_finished_files_block_the_id(tmp_path):
    first = claim_run_id(tmp_path, *REACH, now=T0)
    (tmp_path / f"reach_{first}.json").write_text("{}")
    (tmp_path / f"reach_{first}.live.jsonl").unlink()
    assert claim_run_id(tmp_path, *REACH, now=T0) != first


def test_lane_and_reach_ids_do_not_block_each_other(tmp_path):
    lane = claim_run_id(tmp_path, *LANE, now=T0)
    reach = claim_run_id(tmp_path, *REACH, now=T0)
    assert lane == reach, "different file families may share a stamp; they cannot collide"


def test_an_existing_live_file_alone_blocks_the_id(tmp_path):
    taken = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(T0))
    (tmp_path / f"live_{taken}.jsonl").write_text("")
    assert claim_run_id(tmp_path, *LANE, now=T0) != taken


def test_a_run_finalizing_between_the_check_and_the_claim_cannot_have_its_id_reused(tmp_path, monkeypatch):
    """The race found in the 2026-11-19 second read. Run A owns live_X. Run B checks the finished
    files (none yet). A then finalizes exactly as assay/runner.py does: writes run_X.json, then
    deletes live_X. B's exclusive create now succeeds. B must notice A's result and move on."""
    import assay.runid as rid

    a = claim_run_id(tmp_path, *LANE, now=T0)
    real_open, fired = rid.os.open, []

    def finalize_a_just_before_b_creates(path, flags, mode=0o777):
        if not fired and str(path).endswith(f"live_{a}.jsonl") and flags & rid.os.O_EXCL:
            fired.append(1)
            (tmp_path / f"run_{a}.json").write_text("A-RESULT")      # result first, as the runner does
            (tmp_path / f"live_{a}.jsonl").unlink()                  # then the live file
        return real_open(path, flags, mode)

    monkeypatch.setattr(rid.os, "open", finalize_a_just_before_b_creates)
    b = claim_run_id(tmp_path, *LANE, now=T0)
    assert fired, "the interleaving did not happen, so this test proved nothing"
    assert b != a, "B reused the id of a run that had already finished"
    assert (tmp_path / f"run_{a}.json").read_text() == "A-RESULT"
    assert not (tmp_path / f"live_{a}.jsonl").exists(), "B left its released claim behind"
    assert (tmp_path / f"live_{b}.jsonl").exists()


def _worker(args):
    results_dir, barrier_at = args
    while time.time() < barrier_at:
        pass
    return claim_run_id(Path(results_dir), *LANE, now=T0)


def test_racing_processes_never_share_an_id(tmp_path):
    n = 8
    start = time.time() + 1.0
    with mp.get_context("fork").Pool(n) as pool:
        ids = pool.map(_worker, [(str(tmp_path), start)] * n)
    assert len(set(ids)) == n, f"collision among concurrent claims: {sorted(ids)}"
    assert len(list(tmp_path.glob("live_*.jsonl"))) == n
