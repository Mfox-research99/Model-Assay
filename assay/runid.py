"""Claim a run id that no other run has used, so two runs can never share result files.

Both runners used to name their files from the current second. Two runs launched in the same
second got the same id, wrote to the same files, and whichever finished last silently replaced
the other's result (2026-11-19: a completed Carbon run was overwritten by a Neon run).

`claim_run_id` keeps the existing `YYYYmmddTHHMMSSZ` format, so every glob, report and sort
consumer keeps working. If the second is taken it moves forward one second at a time, so the stamp
(and the `started_utc` field, which is copied from it) can run a few seconds later than the real
start when runs launch together: treat it as an id, not an exact start time. A process paused
before claiming can also take an earlier free stamp after a later run, so ids are unique but not
guaranteed to be in start order.

The claim is the atomic exclusive creation of the run's live file (O_CREAT | O_EXCL), so two
processes racing for one id cannot both win. That alone is not enough, because a finished lane run
writes its result and THEN deletes its live file (assay/runner.py), which frees the live name while
the result file exists. So the finished files are checked twice: before the claim, and again after
it, while the claim is held. If a finished file exists at the second check the claim is released
and the next second is tried. This depends on runners writing the finished file before removing the
live file; do not reorder that.

Not covered: a caller-supplied run id (tools/run_relay.py) bypasses claiming entirely, and the
tests exercise processes on one machine with fork, not other platforms or network filesystems.
"""
from __future__ import annotations

import calendar
import os
import time
from pathlib import Path


def claim_run_id(results_dir: Path, live_name: str, finished_names: tuple[str, ...],
                 now: float | None = None) -> str:
    """Return a stamp whose `live_name` file this call has just created, and whose
    `finished_names` files do not exist. Names are templates containing `{id}`."""
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    t = int(calendar.timegm(time.gmtime(now)) if now is not None else calendar.timegm(time.gmtime()))
    while True:
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(t))
        if any((results_dir / name.format(id=stamp)).exists() for name in finished_names):
            t += 1
            continue
        try:
            fd = os.open(results_dir / live_name.format(id=stamp),
                         os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            t += 1
            continue
        os.close(fd)
        # Re-check while holding the claim: another run may have finished (result written, live
        # file deleted) between the first check and our exclusive create. Release only the file we
        # just created and move on; never return an id whose result already exists.
        if any((results_dir / name.format(id=stamp)).exists() for name in finished_names):
            (results_dir / live_name.format(id=stamp)).unlink(missing_ok=True)
            t += 1
            continue
        return stamp
