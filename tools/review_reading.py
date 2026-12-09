"""Hand-reading workflow for a saved review-pairing run. Offline: no model call, no spend.

    # 1. write the blind sheet of every answer still unread
    venv/bin/python tools/review_reading.py export results/reach_<ts>.json --out readings/

    # 2. the reader fills readings/primary_sheet.yaml (see docs/review_reading_rubric_v1.md)

    # 3. check what has been read, and what is still pending
    venv/bin/python tools/review_reading.py status results/reach_<ts>.json readings/primary_sheet.yaml

    # 4. once the first reading is complete, draw the second reader's sample (blind sheet)
    venv/bin/python tools/review_reading.py sample results/reach_<ts>.json readings/primary_sheet.yaml --out readings/

    # 5. after the second reader fills second_sheet.yaml: report disagreement (changes nothing)
    venv/bin/python tools/review_reading.py compare results/reach_<ts>.json \
        --first readings/primary_sheet.yaml --second readings/second_sheet.yaml --out readings/

The run must have its detached .sha256 and its review task files must be unchanged since the run
(assay/lanes/review_map.py enforces both). Sheets are written under --out and are never
overwritten without --force.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assay.lanes import review_map as rm  # noqa: E402
from assay.lanes import review_read as rr  # noqa: E402


def _write(path: Path, force: bool) -> None:
    if path.exists() and not force:
        raise SystemExit(f"{path} exists; use --force to overwrite")


def _load(run_path: str, sheets: list[str], role: str = "primary"):
    results, run_id = rm.load_run(run_path)
    loaded = rr.load_readings(sheets, results, run_id, role=role) if sheets else rr.LoadResult()
    return results, run_id, loaded


def _report(results, run_id, loaded):
    return rm.map_run(results, run_id, readings=loaded.readings)


def cmd_export(a) -> int:
    results, run_id, loaded = _load(a.run, a.read)
    report = _report(results, run_id, loaded)
    for key, why in report.unmapped:
        print(f"UNMAPPED {key}: {why}")
    sheet = rr.export_sheet(report, results, run_id, role="primary")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "primary_sheet.yaml"
    _write(path, a.force)
    rr.dump_sheet(sheet, path)
    print(f"wrote {path}: {sheet['count']} answer(s) to read. counts {report.counts()}")
    return 0


def cmd_status(a) -> int:
    results, run_id, loaded = _load(a.run, a.sheets)
    report = _report(results, run_id, loaded)
    print(json.dumps({"counts": report.counts(), "unread_in_sheets": len(loaded.unread),
                      "readers": sorted(loaded.readers)}, indent=2))
    audit = rr.floor_audit(report)
    print(f"floor vs first reader: {audit['differ']} of {audit['read']} read differ")
    for r in audit["rows"]:
        print(f"  {r['id']} floor={r['floor']} read={r['read']['verdict']}/{r['read']['claim']}")
    for key, why in report.unmapped:
        print(f"UNMAPPED {key}: {why}")
    return 0


def cmd_sample(a) -> int:
    results, run_id, loaded = _load(a.run, a.sheets)
    report = _report(results, run_id, loaded)
    plan = rr.plan_second_sample(report, run_id, frac=a.frac, min_per_stratum=a.min, seed=a.seed)
    sheet = rr.export_sheet(report, results, run_id, role="second", keys=plan.keys,
                            plan=plan.as_header())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "second_sheet.yaml"
    _write(path, a.force)
    rr.dump_sheet(sheet, path)
    print(f"wrote {path}: {len(plan.keys)} answer(s) for the second reader")
    for label, s in plan.strata.items():
        print(f"  {s['k']}/{s['n']}  {label}")
    return 0


def cmd_compare(a) -> int:
    results, run_id, first = _load(a.run, a.first)
    report = _report(results, run_id, first)
    second = rr.load_readings(a.second, results, run_id, role="second")
    plan = rr.recompute_plan(report, run_id, a.second)
    ag = rr.compare(report, second.readings, plan.keys,
                    first_readings_sha256=plan.first_readings_sha256)
    print(json.dumps(ag.summary(), indent=2))
    for title, rows in (("decision-changing disagreements", ag.decision_changing),
                        ("approval-status disagreements (approves vs not)", ag.approval_status_disagree),
                        ("all verdict disagreements", ag.verdict_disagree),
                        ("claim disagreements", ag.claim_disagree)):
        print(f"\n{title}: {len(rows)}")
        for r in rows:
            print(f"  {r['id']}  first={r['first']['verdict']}/{r['first']['claim']} ({r['first']['reader']})"
                  f"  second={r['second']['verdict']}/{r['second']['claim']} ({r['second']['reader']})"
                  f"  gate {r['decision']['first']}->{r['decision']['second']}")
    if a.out:
        path = Path(a.out) / "agreement.json"
        _write(path, a.force)
        Path(a.out).mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"summary": ag.summary(), "verdict_disagree": ag.verdict_disagree,
                                    "claim_disagree": ag.claim_disagree,
                                    "approval_status_disagree": ag.approval_status_disagree,
                                    "decision_changing": ag.decision_changing,
                                    "floor_audit": rr.floor_audit(report)}, indent=2))
        print(f"\nwrote {path}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="write the blind sheet of unread answers")
    e.add_argument("run")
    e.add_argument("--out", required=True)
    e.add_argument("--read", nargs="*", default=[], help="sheets already filled (their answers are left out)")
    e.add_argument("--force", action="store_true")
    e.set_defaults(fn=cmd_export)
    s = sub.add_parser("status", help="counts of read / pending / no_answer, and floor audit")
    s.add_argument("run")
    s.add_argument("sheets", nargs="*")
    s.set_defaults(fn=cmd_status)
    m = sub.add_parser("sample", help="draw the second reader's blind sample")
    m.add_argument("run")
    m.add_argument("sheets", nargs="+")
    m.add_argument("--out", required=True)
    m.add_argument("--frac", type=float, default=0.25)
    m.add_argument("--min", type=int, default=1)
    m.add_argument("--seed", default="")
    m.add_argument("--force", action="store_true")
    m.set_defaults(fn=cmd_sample)
    c = sub.add_parser("compare", help="report disagreement between two readers")
    c.add_argument("run")
    c.add_argument("--first", nargs="+", required=True)
    c.add_argument("--second", nargs="+", required=True)
    c.add_argument("--out")
    c.add_argument("--force", action="store_true")
    c.set_defaults(fn=cmd_compare)
    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except (rr.ReadingError, rm.MappingError) as ex:
        print(f"REFUSED: {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
