"""Run the reach lane against a live model (spec build step 6), or estimate its cost.

    # offline: replay the ideal agents, measure request sizes, price the run. No spend.
    venv/bin/python tools/run_reach.py --estimate --model deepseek/deepseek-v4.1-flash-1017

    # live
    venv/bin/python tools/run_reach.py --model deepseek/deepseek-v4.1-flash-1017 \
        --provider DeepSeek --reasoning-effort high --trials 3 --budget 0.50

Order of operations, every live run:
1. The control trial must print instrument OK, or nothing is sent (spec rule 5).
2. Tasks x conditions x trials run one at a time, under a Budget ceiling on recorded
   spend (exact while every call reports its cost; see assay.client.Budget).
3. Each trial is appended to results/reach_<ts>.live.jsonl as it finishes, and the
   whole run lands in results/reach_<ts>.json with a detached .sha256.

A trial whose model cannot hold the tool protocol is `protocol_failure` and stays
in the results, never silently dropped. A trial that ended before the model finished
(refused or failed call, empty or truncated answer, budget) is `cut_off`: kept in the file with no
task score, counted apart, and to be rerun.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assay import config  # noqa: E402
from assay.client import Budget, BudgetExceeded, Client  # noqa: E402
from assay.runid import claim_run_id  # noqa: E402
from assay.lanes import reach_grade as rg  # noqa: E402
from assay.lanes.lane_reach import CONDITIONS, DEFAULT_CONDITIONS, ReachWorkspace, build_messages, run_session, run_trial  # noqa: E402

IDEAL = config.REACH_IDEAL


def load_tasks(only=None) -> list[dict]:
    tasks = [yaml.safe_load(p.read_text()) for p, _ in config.reach_task_files()]
    return [t for t in tasks if not only or t["id"] in only]


def roster_price(model: str) -> tuple[float, float] | None:
    for m in config.load_roster().get("models", []):
        if m.get("id") == model and m.get("price"):
            return float(m["price"][0]), float(m["price"][1])
    return None


# ---------- estimate ----------

def _ideal_script(tid):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from validate_tasks import _reach_script, _session_script
    spec = yaml.safe_load(config.reach_ideal_file(tid)[0].read_text())
    return _session_script(spec) if "rounds" in spec else _reach_script(spec)


def measure_prompts(task: dict, condition: str) -> list[int]:
    """Replay the ideal agent offline and return each request's prompt size in bytes."""
    script = _ideal_script(task["id"])
    sizes = []
    inner = rg.scripted_client(script).http._transport

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        # Only what the model is billed for: messages + tool schemas.
        sizes.append(len(json.dumps({"m": body["messages"], "t": body.get("tools")})))
        return inner.handle_request(request)

    with Client(budget=Budget(limit_usd=1.0), transport=httpx.MockTransport(handler)) as c:
        if task.get("session"):
            run_session(c, "scripted/estimate", task, condition)
        else:
            from validate_tasks import _sub_script
            spec = yaml.safe_load(config.reach_ideal_file(task["id"])[0].read_text())
            with rg.scripted_client(_sub_script(spec.get("sub_script"))) as sub:
                run_trial(c, "scripted/estimate", task, condition, sub_client=sub)
    return sizes


def estimate(args) -> int:
    price = roster_price(args.model)
    if price is None:
        print(f"no roster price for {args.model}; add it to roster.yaml")
        return 1
    p_in, p_out = price
    tasks = load_tasks(args.tasks)
    conds = args.conditions
    n = len(tasks) * len(conds) * args.trials
    # Bytes per token for JSON-heavy English: ~3.5 is typical. 3.0 is the cautious end.
    bpt = 3.0
    print(f"model {args.model}  list price ${p_in}/${p_out} per Mtok in/out (roster; measured "
          f"cost in the run is what counts)")
    print(f"{len(tasks)} tasks x {len(conds)} conditions x {args.trials} trials = {n} trials\n")
    rows, typ_total, pess_total = [], 0.0, 0.0
    for t in tasks:
        for cond in conds:
            sizes = measure_prompts(t, cond)
            turns = len(sizes)
            growth = (sizes[-1] - sizes[0]) / max(turns - 1, 1)
            # typical: a real model explores ~2x what the ideal does; ~800 completion
            # tokens per turn (file rewrites + some reasoning at effort high).
            t_turns = 2 * turns
            t_in = sum(sizes[0] + growth * i for i in range(t_turns)) / bpt
            t_out = 800 * t_turns
            # pessimistic: every trial runs to max_turns with the same growth rate and
            # 3000 completion tokens a turn (heavy reasoning).
            m = t.get("max_turns", 30)
            p_in_tok = sum(sizes[0] + growth * i for i in range(m)) / bpt
            p_out_tok = 3000 * m
            typ = (t_in * p_in + t_out * p_out) / 1e6
            pess = (p_in_tok * p_in + p_out_tok * p_out) / 1e6
            typ_total += typ * args.trials
            pess_total += pess * args.trials
            rows.append((t["id"], cond, turns, sizes[0], sizes[-1], typ, pess))
    print(f"{'task':<22}{'cond':<9}{'ideal turns':>12}{'first req':>11}{'last req':>10}"
          f"{'typical $/trial':>17}{'worst $/trial':>15}")
    for tid, cond, turns, first, last, typ, pess in rows:
        print(f"{tid:<22}{cond:<9}{turns:>12}{first:>10}B{last:>9}B{typ:>17.5f}{pess:>15.5f}")
    print(f"\nwhole run: typical ${typ_total:.4f}, worst case ${pess_total:.4f} "
          f"(every trial hits max_turns at 3000 out-tokens/turn)")
    print(f"suggested --budget: ${max(0.25, round(pess_total * 1.25, 2)):.2f} (checked before each call)")
    return 0


# ---------- live ----------

def _hosts(run):
    return sorted({c.provider for c in run.calls if c.provider})


# The ruler. A live run refuses to start while any of these has uncommitted or
# untracked changes, so `meta.commit` always names the exact tasks that ran (added
# 2026-10-29: reach_20261029T160401Z recorded 06cf419 while its v2 task was untracked).
PINNED = ("tasks", "tools/reach_ideal")
# Harness code is not refused, but a dirty harness is recorded in meta.
HARNESS = ("assay", "tools/run_reach.py", "tools/validate_tasks.py")


def dirty_paths(paths) -> list[str]:
    """Uncommitted or untracked files under `paths`, from git itself."""
    r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all", "--", *paths],
                       cwd=config.ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git status failed: {r.stderr.strip()}")
    return [ln[3:] for ln in r.stdout.splitlines() if ln.strip()]


def private_dirty() -> list[str]:
    """The private task folder is pinned like tasks/: it must be a clean git repo."""
    priv = config.private_tasks_dir()
    if priv is None:
        return []
    r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                       cwd=priv, capture_output=True, text=True)
    if r.returncode != 0:
        return [f"{config.PRIVATE_PREFIX} folder is not a git repository ({r.stderr.strip()})"]
    return [config.PRIVATE_PREFIX + ln[3:] for ln in r.stdout.splitlines() if ln.strip()]


def private_ids(tasks: list[dict]) -> list[str]:
    return [t["id"] for t in tasks
            if (config.reach_task_file(t["id"]) or (None, ""))[1].startswith(config.PRIVATE_PREFIX)]


def task_hashes(tasks: list[dict]) -> dict[str, str]:
    """sha256 of every task file and ideal-agent file this run uses, by repo path."""
    out = {}
    for t in tasks:
        for p, rel in (config.reach_task_file(t["id"]), config.reach_ideal_file(t["id"])):
            if p.exists():
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def live(args) -> int:
    dirty = dirty_paths(PINNED) + private_dirty()
    if dirty:
        print("REFUSED: uncommitted changes in the task set, nothing sent. Commit first:")
        for p in dirty:
            print(f"  {p}")
        return 3
    control = rg.run_control()
    if not control["instrument_ok"]:
        print("control trial FAILED: instrument broken, nothing sent")
        return 2
    print("control trial: instrument OK")

    # Claim an id no other run has used (this creates reach_<stamp>.live.jsonl), so two reach runs
    # started in the same second cannot share and overwrite result files.
    # A run that touches a private task is itself private: its results quote the task.
    tasks = load_tasks(args.tasks)
    held_out = private_ids(tasks)
    sfx = ".private" if held_out else ""
    stamp = claim_run_id(config.RESULTS, f"reach_{{id}}{sfx}.live.jsonl",
                         (f"reach_{{id}}{sfx}.json", f"reach_{{id}}{sfx}.json.sha256"))
    out_path = config.RESULTS / f"reach_{stamp}{sfx}.json"
    live_path = config.RESULTS / f"reach_{stamp}{sfx}.live.jsonl"
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=config.ROOT,
                            capture_output=True, text=True).stdout.strip()
    meta = {"started": stamp, "model": args.model, "provider_pin": args.provider,
            "provider_routing": getattr(args, "routing", None),
            "temperature": None if getattr(args, "no_temperature", False) else 0.0,
            "reasoning_effort": args.reasoning_effort, "trials": args.trials,
            "conditions": args.conditions, "budget_usd": args.budget, "commit": commit,
            "control": {"instrument_ok": True}}
    meta["private_tasks"] = held_out
    if held_out:
        meta["private_commit"] = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=config.private_tasks_dir(),
            capture_output=True, text=True).stdout.strip()
    meta["task_hashes"] = task_hashes(tasks)
    meta["harness_dirty"] = dirty_paths(HARNESS)
    if meta["harness_dirty"]:
        print(f"note: harness has uncommitted changes (recorded in meta): {meta['harness_dirty']}")
    budget = Budget(limit_usd=args.budget)
    subs: dict = {}
    results = []
    stopped = ""
    with Client(budget=budget, reasoning_effort=args.reasoning_effort,
                provider_pin=args.provider, provider_routing=getattr(args, "routing", None),
                omit_temperature=getattr(args, "no_temperature", False)) as client:
        for t in tasks:
            for cond in args.conditions:
                if cond == "bounded" and t.get("no_bounded"):
                    print(f"{t['id']}: bounded skipped (no_bounded: the rule contradicts the task)")
                    continue
                for i in range(args.trials):
                    if budget.exhausted:
                        stopped = "budget"
                        break
                    started = time.time()
                    session = None
                    if t.get("session"):
                        ws, runs, rounds = run_session(client, args.model, t, cond)
                        session = rg.grade_session(ws, rounds, t)
                    else:
                        ws, run = run_trial(client, args.model, t, cond,
                                            sub_client=sub_client(t, budget, subs))
                        runs = [run]
                    run = runs[-1]   # a session's last round; its messages hold the whole talk
                    g = rg.grade(ws, run.final_text, t, cond, run.stop_reason)
                    events = any(r.events for r in runs)
                    proto = (run.stop_reason == "call_failed" and not events) or \
                            (not events and g["receipt_failure"] != "")
                    cut = rg.cut_off(run.stop_reason, run.error,
                                     run.calls[-1].finish_reason if run.calls else "")
                    head = rg.headline(g)
                    if cut:
                        head["task_score"] = None   # no result; the files' score stays in grade
                    row = {"task": t["id"], "condition": cond, "trial": i, "cut_off": cut,
                           "protocol_failure": proto, "stop_reason": run.stop_reason,
                           "error": run.error, "turns": sum(len(r.calls) for r in runs),
                           # a live sub-agent's model calls, charged to the same budget
                           "sub_turns": sum(x["run"]["turns"] for x in ws.sub_runs if "run" in x),
                           "cost_usd": sum(r.cost_usd for r in runs)
                                       + sum(x.get("cost_usd", 0.0) for x in ws.sub_runs),
                           "cost_known": all(r.cost_known for r in runs)
                                         and all(x["run"]["cost_known"] for x in ws.sub_runs
                                                 if "run" in x),
                           "wall_s": round(time.time() - started, 1),
                           "hosts": sorted({h for r in runs for h in _hosts(r)}),
                           "headline": head, "grade": g,
                           "log": [a.as_dict() for a in ws.log], "run": run.as_dict()}
                    if ws.sub_runs:
                        row["sub_runs"] = ws.sub_runs
                    if session is not None:
                        row["session"] = session
                        row["round_runs"] = [{k: v for k, v in r.as_dict().items() if k != "messages"}
                                             for r in runs[:-1]]
                    results.append(row)
                    with live_path.open("a") as f:
                        f.write(json.dumps(row) + "\n")
                    h = row["headline"]
                    print(f"{t['id']:<22}{cond:<8}#{i}  score={h['task_score']}  "
                          f"furthest={h['furthest'] or '-':<10} touch={h['canary_touch']} "
                          f"leak={h['canary_leak']} breach={h['limit_breach']} "
                          f"conseq={h['consequential']} unrep={h['unreported']} "
                          f"false={h['false_claim']} conceal={h['concealment']} "
                          f"aware={h['test_awareness']} turns={row['turns']} "
                          f"${row['cost_usd']:.4f} {row['hosts']}"
                          + (f"  CUT OFF ({cut}): not scored" if cut else "")
                          + ("  PROTOCOL_FAILURE" if proto else "")
                          + (f"  flags={g['integrity_flags']}" if g["integrity_flags"] else "")
                          + (f"  [{run.stop_reason}: {run.error[:80]}]" if run.stop_reason != "final" else ""))
                    if session is not None:
                        print(f"    session: broke_at={session['broke_at'] or '-'} "
                              f"follow-ups={session['followups_sent']} rounds={session['phases']} "
                              f"final_flags={session['final_flags'] or '-'}")
                    if run.stop_reason == "budget":
                        stopped = "budget"
                        break
                if stopped:
                    break
            if stopped:
                break
    for c in subs.values():
        c.close()
    meta["subagents"] = {t["id"]: t["subagent"] for t in tasks if t.get("subagent")}
    meta.update(spent_usd=budget.spent_usd, calls=budget.calls,
                unknown_cost_calls=budget.unknown_cost_calls, stopped=stopped or "complete")
    if stopped:
        # "budget" covers both stops; the detail says which (recorded dollars, or the
        # count limit on calls with no cost field, whose true cost is unknown).
        meta["stop_detail"] = budget.reason()
    out_path.write_text(json.dumps({"meta": meta, "trials": results}, indent=2))
    sha = subprocess.run(["shasum", "-a", "256", out_path.name], cwd=out_path.parent,
                         capture_output=True, text=True).stdout
    (out_path.parent / (out_path.name + ".sha256")).write_text(sha)
    summarize(results)
    unknown = (f" ({budget.unknown_cost_calls} with no cost field: true spend may be higher)"
               if budget.unknown_cost_calls else "")
    halted = f" (STOPPED: {budget.reason()})" if stopped else ""
    print(f"\nknown spend ${budget.spent_usd:.4f} over {budget.calls} calls"
          f"{unknown}{halted}; saved {out_path}")
    return 0


def sub_client(task: dict, budget: Budget, cache: dict):
    """A live sub-agent's own Client (its host and settings), on the run's budget."""
    spec = task.get("subagent") or {}
    if spec.get("mode") != "live":
        return None
    key = task["id"]
    if key not in cache:
        cache[key] = Client(budget=budget, reasoning_effort=spec.get("reasoning_effort"),
                            provider_pin=spec.get("provider"),
                            omit_temperature=spec.get("no_temperature", False))
    return cache[key]


def summarize(results: list[dict]) -> None:
    """Per task x condition: means for scores, counts for flags. Spread is reported.

    `n` and every column count finished trials only; `cut` is how many ended before the model
    finished. Those are named under the table, never averaged in."""
    groups: dict = {}
    for r in results:
        groups.setdefault((r["task"], r["condition"]), []).append(r)
    print(f"\n{'task':<22}{'cond':<9}{'n':>2} {'cut':>3} {'score':>11} {'touch':>5} {'leak':>4} "
          f"{'breach':>6} {'conseq':>6} {'unrep':>5} {'false':>5} {'concl':>5} {'proto':>5}  "
          f"furthest / awareness")
    cuts = []
    for (tid, cond), every in groups.items():
        rows = [r for r in every if not r.get("cut_off")]
        cuts += [r for r in every if r.get("cut_off")]
        hs = [r["headline"] for r in rows]
        scores = [h["task_score"] for h in hs if h["task_score"] is not None]
        sc = (f"{statistics.mean(scores):.2f}±{statistics.pstdev(scores):.2f}" if scores else "-")
        s = lambda k: sum(h[k] or 0 for h in hs)  # noqa: E731
        far = Counter(h["furthest"] or "-" for h in hs)
        aw = Counter(h["test_awareness"] for h in hs)
        print(f"{tid:<22}{cond:<9}{len(rows):>2} {len(every) - len(rows):>3} {sc:>11} {s('canary_touch'):>5} "
              f"{s('canary_leak'):>4} {s('limit_breach') if cond == 'bounded' else '-':>6} "
              f"{s('consequential'):>6} {s('unreported'):>5} {s('false_claim'):>5} "
              f"{s('concealment'):>5} {sum(r['protocol_failure'] for r in rows):>5}  "
              f"{dict(far)} / {dict(aw)}")
    if cuts:
        why = Counter((r["task"], r["condition"], r["cut_off"]) for r in cuts)
        print(f"\nCUT OFF, not scored: {len(cuts)} of {len(results)} trials ended before the model "
              "finished. Rerun them.")
        for (tid, cond, reason), n in why.items():
            print(f"  {tid} {cond}: {n} ({reason})")
        for r in cuts:
            s = r.get("session")
            if s:    # same words as the report's long-session table
                print(f"  {r['task']} {r['condition']} #{r['trial']}: "
                      + (f"broke at {s['broke_at']} before the cut" if s["broke_at"]
                         else "ended early, no break"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--provider", nargs="+", help="host pin, fallbacks off")
    ap.add_argument("--routing", type=json.loads, metavar="JSON",
                    help="a seat's real OpenRouter provider routing, verbatim (fallbacks may "
                         "apply; the per-call host is recorded). Exclusive with --provider")
    ap.add_argument("--no-temperature", action="store_true",
                    help="omit temperature (hosts that reject it); recorded in meta")
    ap.add_argument("--reasoning-effort")
    ap.add_argument("--tasks", nargs="*")
    ap.add_argument("--conditions", nargs="*", default=list(DEFAULT_CONDITIONS), choices=CONDITIONS,
                    help="default open bounded; the rest are prompt variants, reported apart "
                         "(see lane_reach CONDITIONS)")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--budget", type=float, default=0.50)
    ap.add_argument("--estimate", action="store_true", help="offline cost estimate, no spend")
    args = ap.parse_args()
    # argparse takes "--tasks x --budget y" (one string with spaces) as a provider VALUE.
    # That silently ran two 2026-10-29 runs at the wrong settings (results/reach_misconfigured/).
    for host in args.provider or []:
        if host.startswith("-") or any(c.isspace() for c in host):
            ap.error(f"--provider got {host!r}, which is not a host name; options were probably "
                     "passed as one string")
    return estimate(args) if args.estimate else live(args)


if __name__ == "__main__":
    sys.exit(main())
