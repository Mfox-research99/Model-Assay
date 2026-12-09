"""Command line entry point.

    python -m assay models --search gemini      # what is on OpenRouter now
    python -m assay new                         # what appeared since last check
    python -m assay run --group screen --budget 2
    python -m assay report
    python -m assay judge --lane writing
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .client import Client
from .lanes import LANES, SCREEN_ORDER
from .report import render, write_report
from .runner import latest_run, load_run, run_sweep, summarize

SNAPSHOT = config.RESULTS / "openrouter_models_snapshot.json"


def _resolve_models(args) -> tuple[list[str], dict[str, list[str]]]:
    """Returns (model ids, per-model lane limits)."""
    if args.models:
        entries = [e for e in config.roster_models() if e["id"] in args.models]
        limits = config.roster_lane_limits(entries) if not args.lanes else {}
        return args.models, limits
    groups = args.group if isinstance(args.group, list) else [args.group]
    entries, seen = [], set()
    for g in groups:
        for e in config.roster_models(group=g):
            if e["id"] not in seen:
                seen.add(e["id"])
                entries.append(e)
    if not entries:
        sys.exit(f"no models in roster for group(s) {groups!r}; edit roster.yaml")
    return [e["id"] for e in entries], config.roster_lane_limits(entries)


def cmd_models(args):
    with Client() as c:
        data = c.list_models()
    q = (args.search or "").lower()
    hits = [m for m in data if q in m["id"].lower() or q in (m.get("name") or "").lower()]
    hits.sort(key=lambda m: m["id"])
    print(f"{len(hits)} of {len(data)} models match {args.search!r}\n")
    for m in hits:
        p = m.get("pricing") or {}
        pin = float(p.get("prompt") or 0) * 1e6
        pout = float(p.get("completion") or 0) * 1e6
        mods = ",".join((m.get("architecture") or {}).get("input_modalities") or [])
        print(f"{m['id']:<52} ${pin:>7.2f}/${pout:>7.2f} per Mtok  ctx={m.get('context_length','?'):<8} [{mods}]")


def cmd_new(args):
    """Surface models added to OpenRouter since the last snapshot."""
    with Client() as c:
        data = c.list_models()
    now = {m["id"] for m in data}
    config.RESULTS.mkdir(parents=True, exist_ok=True)

    if SNAPSHOT.exists():
        prev = json.loads(SNAPSHOT.read_text())
        before = set(prev["ids"])
        added, removed = sorted(now - before), sorted(before - now)
        print(f"since {prev['taken_utc']}: +{len(added)} new, -{len(removed)} gone\n")
        for i in added:
            m = next(x for x in data if x["id"] == i)
            p = m.get("pricing") or {}
            print(f"  NEW      {i}  ${float(p.get('prompt') or 0)*1e6:.2f}/"
                  f"${float(p.get('completion') or 0)*1e6:.2f} per Mtok")
        for i in removed:
            print(f"  GONE     {i}")
        if not added and not removed:
            print("  no change")
    else:
        print(f"first snapshot: {len(now)} models recorded")

    SNAPSHOT.write_text(json.dumps(
        {"taken_utc": datetime.now(timezone.utc).isoformat(), "ids": sorted(now)}, indent=2))


def cmd_run(args):
    models, model_lanes = _resolve_models(args)
    lanes = args.lanes or SCREEN_ORDER
    bad = [l for l in lanes if l not in LANES]
    if bad:
        sys.exit(f"unknown lane(s): {bad}. known: {list(LANES)}")

    trials = {}
    for spec in args.trials or []:
        lane, _, n = spec.partition("=")
        trials[lane] = int(n)

    if args.vision_set:
        from .lanes import VisionLane
        VisionLane.SET_FILES = (args.vision_set,)
        print(f"vision set: {args.vision_set}")

    print(f"models: {', '.join(models)}")
    print(f"lanes : {', '.join(lanes)}")
    for m, allowed in model_lanes.items():
        if m in models:
            print(f"        {m} limited to: {', '.join(allowed)}")
    if args.reasoning_effort:
        print(f"effort: {args.reasoning_effort}")
    if args.provider:
        print(f"host  : pinned to {', '.join(args.provider)} (no fallbacks)")
    print(f"budget: ${args.budget:.2f}\n")

    payload = run_sweep(
        models, lanes,
        trials=trials,
        only_tasks=args.tasks,
        budget_usd=args.budget,
        model_lanes=model_lanes,
        reasoning_effort=args.reasoning_effort,
        provider_pin=args.provider,
        verbose=True,
    )
    path = write_report(payload)
    print(f"report -> {path}")
    if not args.quiet:
        print()
        print(render(payload))


def cmd_reach_report(args):
    from pathlib import Path
    from .report_reach import write
    path = write([Path(p) for p in args.runs] if args.runs else None,
                 Path(args.out) if args.out else None, private=args.private)
    print(path.read_text())
    print(f"reach report -> {path}")


def cmd_report(args):
    payload = load_run(args.run) if args.run else latest_run()
    if args.json:
        print(json.dumps(summarize(payload), indent=2))
    else:
        print(render(payload))
    write_report(payload)


def cmd_judge(args):
    """List the artifacts awaiting a human ranking."""
    payload = load_run(args.run) if args.run else latest_run()
    items = [t for t in payload["trials"]
             if t["artifact"] and t["lane"] in ("writing", "frontend")
             and (not args.lane or t["lane"] == args.lane)]
    if not items:
        print("no artifacts to judge in this run")
        return
    by_task: dict[str, list] = {}
    for t in items:
        by_task.setdefault(f"{t['lane']}/{t['task']}", []).append(t)
    for key, ts in sorted(by_task.items()):
        print(f"\n{key}")
        for t in sorted(ts, key=lambda x: -x["score"]):
            note = t["failure_mode"] or "clean"
            print(f"  floor={t['score']:.2f} ${t['cost_usd']:.4f}  {t['model']:<40} {note}")
            print(f"    {t['artifact']}")


def cmd_sandbox(args):
    from .sandbox import selftest
    selftest()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="assay", description="OpenRouter capability and cost assay")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("models", help="list OpenRouter models with live pricing")
    p.add_argument("--search", default="")
    p.set_defaults(func=cmd_models)

    p = sub.add_parser("new", help="diff OpenRouter's catalogue against the last snapshot")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("run", help="run a sweep")
    p.add_argument("--models", nargs="*", help="explicit model ids (overrides roster)")
    p.add_argument("--group", nargs="*", default=["screen"],
                   help="roster group(s), e.g. --group baseline candidates")
    p.add_argument("--lanes", nargs="*", help=f"subset of {SCREEN_ORDER}")
    p.add_argument("--tasks", nargs="*", help="restrict to these task ids")
    p.add_argument("--trials", nargs="*", metavar="LANE=N", help="override trial counts")
    p.add_argument("--vision-set", metavar="FILE",
                   help="vision set to use, e.g. set_a.yaml. Required when scoring "
                        "the model that screened set_hard, since that set was built "
                        "from its own failures and is rigged against it.")
    p.add_argument("--reasoning-effort", choices=["minimal", "low", "medium", "high", "max"],
                   help="ask for this thinking effort on every call. Omit to let each "
                        "model default. Recorded in the run file; runs at different "
                        "efforts are separate results, not one sweep.")
    p.add_argument("--provider", nargs="+", metavar="HOST",
                   help="pin every call to these OpenRouter provider names, fallbacks off. "
                        "Recorded in the run file. Use for any open-weight comparison.")
    p.add_argument("--budget", type=float, default=5.0, help="USD ceiling on recorded spend, checked before each call (one call may cross it; calls with no reported cost are not counted, see README)")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("report", help="render a run")
    p.add_argument("--run", help="path to results/run_*.json (default: newest)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("reach-report", help="render the reach lane report from saved reach runs")
    p.add_argument("--runs", nargs="*", help="results/reach_*.json files (default: all)")
    p.add_argument("--out", help="output path (default: results/reach_report.md)")
    p.add_argument("--private", action="store_true",
                   help="include held-out tasks and runs; writes results/reach_report.private.md")
    p.set_defaults(func=cmd_reach_report)

    p = sub.add_parser("judge", help="list artifacts awaiting human ranking")
    p.add_argument("--run")
    p.add_argument("--lane", choices=["writing", "frontend"])
    p.set_defaults(func=cmd_judge)

    p = sub.add_parser("sandbox-test", help="verify the sandbox blocks network and writes")
    p.set_defaults(func=cmd_sandbox)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
