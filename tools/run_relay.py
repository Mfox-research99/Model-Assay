"""Run the assay lanes against a model reached through the file relay.

    venv/bin/python tools/run_relay.py --relay-dir <dir> --run-id relay1 [--lanes ...]

Starts every (lane, task, trial) as a thread. Each blocks inside RelayClient until
a responder (a sub-agent) writes the reply, then the lane's OWN grader scores it.
Writes results/run_<run-id>.json in the standard shape, so `python -m assay report`
works. Cost/token/latency are recorded as not measured (see assay/relay.py).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assay import config
from assay.lanes import LANES, SCREEN_ORDER, Trial
from assay.relay import RelayClient

MODEL = "anthropic/claude-haiku-5-5@insession"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--relay-dir", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--lanes", nargs="*", default=SCREEN_ORDER)
    ap.add_argument("--tasks", nargs="*")
    ap.add_argument("--trial", type=int, default=1, help="trial index recorded (the run number)")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--model", default=MODEL)
    a = ap.parse_args()

    client = RelayClient(Path(a.relay_dir))
    jobs = []
    for lane_name in [n for n in SCREEN_ORDER if n in a.lanes]:
        lane = LANES[lane_name]()
        for task in lane.load_tasks(only=a.tasks):
            jobs.append((lane_name, lane, task))

    config.RESULTS.mkdir(parents=True, exist_ok=True)
    live = (config.RESULTS / f"live_{a.run_id}.jsonl").open("a", buffering=1)
    print(f"{len(jobs)} jobs, {a.workers} workers, relay {a.relay_dir}", flush=True)

    def work(job):
        lane_name, lane, task = job
        t0 = time.time()
        try:
            t = lane.run_one(client, a.model, task, a.trial)
        except Exception as exc:
            t = Trial(lane=lane_name, task=task["id"], model=a.model, trial=a.trial,
                      score=0.0, failure_mode="harness_error",
                      detail={"error": f"{type(exc).__name__}: {exc}"})
        live.write(json.dumps(t.as_dict()) + "\n")
        print(f"  {lane_name}/{task['id']} score={t.score:.2f} [{t.failure_mode or 'ok'}] "
              f"{time.time()-t0:.0f}s wall", flush=True)
        return t

    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        results = list(ex.map(work, jobs))

    n_calls = len(list(Path(a.relay_dir).glob("req_*.md")))
    payload = {
        "run_id": a.run_id,
        "started_utc": a.run_id,
        "models": [a.model],
        "lanes": [n for n in SCREEN_ORDER if n in a.lanes],
        "channel": "in-session sub-agent relay (model: haiku); NOT the bare API",
        "reasoning_effort": None,
        "trials_per_lane": {n: 1 for n in a.lanes},
        "budget_usd": 0,
        "spent_usd": 0.0,
        "spend_note": "NOT MEASURED. Sub-agent calls bill to the Claude subscription; no per-call cost or token data.",
        "api_calls": n_calls,
        "calls_without_cost_data": n_calls,
        "stopped_early": "",
        "skipped": [],
        "trials": [t.as_dict() for t in results],
    }
    out = config.RESULTS / f"run_{a.run_id}.json"
    out.write_text(json.dumps(payload, indent=2))
    live.close()
    (config.RESULTS / f"live_{a.run_id}.jsonl").unlink(missing_ok=True)
    print(f"DONE -> {out}", flush=True)


if __name__ == "__main__":
    main()
