"""Sweep driver: lanes x tasks x trials x models, with a spend ceiling."""
from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .client import Budget, BudgetExceeded, Client
from .lanes import LANES, SCREEN_ORDER, Trial
from .runid import claim_run_id


# Lanes that cannot be run against a text-only model.
IMAGE_LANES = {"vision"}


def _input_modalities(client: Client) -> dict[str, set]:
    """Live capability map, so vision is gated on what a model can actually
    accept rather than on what the roster claims."""
    try:
        return {
            m["id"]: set((m.get("architecture") or {}).get("input_modalities") or [])
            for m in client.list_models()
        }
    except Exception:
        return {}


def run_sweep(
    models: list[str],
    lane_names: list[str],
    *,
    trials: dict[str, int] | None = None,
    only_tasks: list[str] | None = None,
    budget_usd: float = 5.0,
    run_id: str | None = None,
    model_lanes: dict[str, list[str]] | None = None,
    reasoning_effort: str | None = None,
    provider_pin: list[str] | None = None,
    verbose: bool = True,
) -> dict:
    trials = trials or {}
    model_lanes = model_lanes or {}
    config.RESULTS.mkdir(parents=True, exist_ok=True)
    # A caller-supplied id is used as given (the relay path). Otherwise claim an id no other run
    # has used, so two runs started in the same second cannot share and overwrite result files.
    run_id = run_id or claim_run_id(config.RESULTS, "live_{id}.jsonl",
                                    ("run_{id}.json", "report_{id}.md"))
    ordered = [n for n in SCREEN_ORDER if n in lane_names]

    budget = Budget(limit_usd=budget_usd)
    results: list[Trial] = []
    skipped: list[dict] = []
    stopped = ""

    # Append each trial as it lands. A sweep can run for hours, and losing an
    # hour of paid-for calls to a stop or a crash is not acceptable when the
    # fix is one line per trial.
    config.RESULTS.mkdir(parents=True, exist_ok=True)
    live_path = config.RESULTS / f"live_{run_id}.jsonl"
    live = live_path.open("a", buffering=1)

    with Client(budget=budget, reasoning_effort=reasoning_effort, provider_pin=provider_pin) as client:
        modalities = _input_modalities(client)

        for model in models:
            allowed = model_lanes.get(model)
            for lane_name in ordered:
                if allowed and lane_name not in allowed:
                    skipped.append({"model": model, "lane": lane_name,
                                    "reason": "not in this model's lane list"})
                    if verbose:
                        print(f"  - {model} | {lane_name}: skipped, not in lane list")
                    continue

                mods = modalities.get(model)
                if lane_name in IMAGE_LANES and mods is not None and "image" not in mods:
                    skipped.append({"model": model, "lane": lane_name,
                                    "reason": f"text-only model (accepts {sorted(mods)})"})
                    if verbose:
                        print(f"  - {model} | {lane_name}: skipped, not multimodal")
                    continue

                lane = LANES[lane_name]()
                try:
                    tasks = lane.load_tasks(only=only_tasks)
                except FileNotFoundError as exc:
                    if verbose:
                        print(f"  ! skipping {lane_name}: {exc}")
                    continue
                n = trials.get(lane_name, lane.default_trials)

                for task in tasks:
                    for trial in range(1, n + 1):
                        if verbose:
                            print(f"  {model} | {lane_name}/{task['id']} t{trial}/{n} ",
                                  end="", flush=True)
                        started = time.time()
                        try:
                            t = lane.run_one(client, model, task, trial)
                        except BudgetExceeded as exc:
                            stopped = str(exc)
                            if verbose:
                                print(f"\n  ! {exc}")
                            break
                        except Exception as exc:  # a lane bug must not kill the sweep
                            t = Trial(lane=lane_name, task=task["id"], model=model,
                                      trial=trial, score=0.0,
                                      failure_mode="harness_error",
                                      detail={"error": f"{type(exc).__name__}: {exc}"})
                        results.append(t)
                        live.write(json.dumps(t.as_dict()) + "\n")
                        if verbose:
                            flag = t.failure_mode or "ok"
                            print(f"score={t.score:.2f} ${t.cost_usd:.4f} "
                                  f"{t.total_tokens}tok {time.time()-started:.1f}s [{flag}]")
                    if stopped:
                        break
                if stopped:
                    break
            if stopped:
                break

    payload = {
        "run_id": run_id,
        "started_utc": run_id,
        "models": models,
        "lanes": ordered,
        # None means the model chose for itself; a value means every call in this
        # run asked for that thinking effort. Runs are not comparable without it.
        "reasoning_effort": reasoning_effort,
        "provider_pin": provider_pin,
        "trials_per_lane": {n: trials.get(n, LANES[n].default_trials) for n in ordered},
        "budget_usd": budget_usd,
        "spent_usd": round(budget.spent_usd, 6),
        "api_calls": budget.calls,
        "calls_without_cost_data": budget.unknown_cost_calls,
        "stopped_early": stopped,
        "skipped": skipped,
        "trials": [t.as_dict() for t in results],
    }

    live.close()
    config.RESULTS.mkdir(parents=True, exist_ok=True)
    out = config.RESULTS / f"run_{run_id}.json"
    out.write_text(json.dumps(payload, indent=2))
    live_path.unlink(missing_ok=True)  # superseded by the assembled run file
    payload["_path"] = str(out)
    if verbose:
        print(f"\nKnown spend ${budget.spent_usd:.4f} over {budget.calls} calls -> {out}")
        if budget.unknown_cost_calls:
            print(f"WARNING: {budget.unknown_cost_calls} calls returned no cost field; "
                  "totals are a floor, not the true spend.")
    return payload


def summarize(payload: dict) -> dict:
    """Collapse trials into per-model, per-lane aggregates."""
    from statistics import mean, pstdev

    by: dict[tuple[str, str], list[dict]] = {}
    for t in payload["trials"]:
        by.setdefault((t["model"], t["lane"]), []).append(t)

    rows = []
    for (model, lane), ts in sorted(by.items()):
        scores = [t["score"] for t in ts]
        cost = sum(t["cost_usd"] for t in ts)
        toks = sum(t["prompt_tokens"] + t["completion_tokens"] for t in ts)
        modes = Counter(t["failure_mode"] for t in ts if t["failure_mode"])
        n_tasks = len({t["task"] for t in ts})
        rows.append({
            "model": model,
            "lane": lane,
            "trials": len(ts),
            "tasks": n_tasks,
            "score_mean": round(mean(scores), 4),
            "score_sd": round(pstdev(scores), 4) if len(scores) > 1 else 0.0,
            "score_min": round(min(scores), 4),
            "score_max": round(max(scores), 4),
            "cost_usd": round(cost, 6),
            "cost_per_task": round(cost / n_tasks, 6) if n_tasks else 0.0,
            "tokens": toks,
            "latency_s_mean": round(mean([t["latency_s"] for t in ts]), 2),
            "human_judged": bool(ts and not ts[0]["graded"]),
            "failure_modes": dict(modes),
        })
    return {"run_id": payload["run_id"], "rows": rows,
            "spent_usd": payload.get("spent_usd", 0.0)}


def load_run(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def latest_run() -> dict:
    runs = sorted(config.RESULTS.glob("run_*.json"))
    if not runs:
        raise FileNotFoundError("no runs in results/")
    return load_run(runs[-1])
