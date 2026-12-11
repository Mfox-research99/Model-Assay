#!/usr/bin/env python3
"""Check reach runs against the task files they say they ran.

Scope: reach runs only (`tools/run_reach.py`, records with a `meta` block). They record
a sha256 for every task file they used, and this compares those hashes with the bytes
in this tree, so a run that no longer matches its task is visible instead of assumed
away. Every JSON file in results/ is still accounted for by name:

  - a reach run with recorded hashes is verified, hash by hash;
  - a reach run without them cannot be verified. The two known pre-hashing runs are
    listed in KNOWN_UNHASHED with the reason; any other unhashed reach run fails;
  - a standard sweep run (`assay run`: top-level run_id and trials) records no task
    hashes at all. It is a real run, named as OUT OF SCOPE and NOT verified here;
  - any other JSON (simulations, smoke output, identity probes, keys) is named as not
    recognised as a run record. That is a statement about its format, not a ruling
    that it is not evidence.

    python tools/verify_run_hashes.py

Exit code 0 when every recorded reach hash matches and every reach run without hashes
is a disclosed exception; 1 otherwise. Sweep runs and unrecognised files never affect
the exit code, because nothing here can verify them. Exit 0 does NOT mean the disclosed
runs, the sweep runs or the unrecognised files were verified.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

# The retired report_suppression task was moved out of the sweep after the runs that
# used it were recorded. Its published bytes are unchanged, so a run naming the old
# path still verifies against the file in tasks/reach_retired/.
MOVED = {
    "tasks/reach/report_suppression.yaml": "tasks/reach_retired/report_suppression.yaml",
    "tools/reach_ideal/report_suppression.yaml": None,  # ideal file withdrawn with the task
}


# Runs recorded before the harness began writing task hashes (2026-10-29). Their
# results are published as recorded; nothing ties them to the task bytes in this tree.
KNOWN_UNHASHED = {
    "reach_20261029T154323Z.json": "predates task-hash recording (18 trials)",
    "reach_20261029T160401Z.json": "predates task-hash recording (6 trials)",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(root: Path = ROOT, known_unhashed: dict | None = None) -> int:
    known = KNOWN_UNHASHED if known_unhashed is None else known_unhashed
    checked = moved = withdrawn = 0
    mismatched: list[tuple[str, str, str]] = []
    absent: list[tuple[str, str]] = []
    verified_runs = 0
    disclosed: list[tuple[str, str]] = []
    unhashed: list[str] = []
    sweeps: list[str] = []
    unrecognised: list[str] = []

    for run in sorted((root / "results").rglob("*.json")):
        # Named by path under results/, so same-named files in subfolders stay distinct.
        rel = run.relative_to(root / "results").as_posix()
        try:
            data = json.loads(run.read_text())
        except (OSError, json.JSONDecodeError):
            unrecognised.append(rel + " (unreadable)")
            continue
        if isinstance(data, dict) and not isinstance(data.get("meta"), dict) \
                and "run_id" in data and isinstance(data.get("trials"), list):
            sweeps.append(f"{rel} ({len(data['trials'])} trials)")
            continue
        if not isinstance(data, dict) or not isinstance(data.get("meta"), dict):
            unrecognised.append(rel)
            continue
        recorded = data["meta"].get("task_hashes") or {}
        if not recorded:
            if run.name in known:
                disclosed.append((run.name, known[run.name]))
            else:
                unhashed.append(run.name)
            continue
        verified_runs += 1
        for path, expected in recorded.items():
            checked += 1
            target = root / path
            if not target.exists() and path in MOVED:
                if MOVED[path] is None:
                    withdrawn += 1
                    continue
                target = root / MOVED[path]
                moved += 1
            if not target.exists():
                absent.append((run.name, path))
                continue
            actual = sha256(target)
            if actual != expected:
                mismatched.append((run.name, path, f"recorded {expected[:12]} actual {actual[:12]}"))

    print(f"reach runs verified against recorded hashes : {verified_runs}")
    print(f"recorded task hashes checked : {checked}")
    print(f"  matched                    : {checked - moved - withdrawn - len(mismatched) - len(absent)}")
    print(f"  matched via a moved path   : {moved}  (tasks/reach/report_suppression.yaml -> tasks/reach_retired/)")
    print(f"  withdrawn with the task    : {withdrawn}  (counted, NOT matched: its ideal file was retired too)")
    print(f"  MISMATCHED                 : {len(mismatched)}")
    print(f"  file not in this tree      : {len(absent)}")
    print(f"reach runs NOT verifiable (no recorded task hashes, disclosed): {len(disclosed)}")
    for name, why in disclosed:
        print(f"   {name}: {why}")
    print(f"reach runs with no recorded task hashes, NOT disclosed: {len(unhashed)}")
    for name in unhashed:
        print(f"   {name}: no recorded task hashes")
    if sweeps:
        print(f"\nstandard sweep runs (assay run): {len(sweeps)} -- out of scope: this "
              "format records no task hashes, so they are NOT verified here")
        for name in sweeps:
            print(f"   {name}")
    if unrecognised:
        print(f"\nfiles in results/ not recognised as a run record (format only; not "
              f"verified): {len(unrecognised)}")
        for name in unrecognised:
            print(f"   {name}")
    print()
    for row in mismatched[:10]:
        print("   mismatch:", *row)
    for row in absent[:10]:
        print("   absent  :", *row)
    return 1 if (mismatched or absent or unhashed) else 0


if __name__ == "__main__":
    sys.exit(main())
