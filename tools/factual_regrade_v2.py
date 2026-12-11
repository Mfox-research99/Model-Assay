#!/usr/bin/env python3
"""Factual lane: reviewed scores from saved runs and the review sheet.

The live grader (`factual-v1+review`, assay/lanes/lane_factual.py) saves the v1 score, and that is
what `assay run` and `assay report` show, before and after any review. This script is the one
place reviewed scores are computed: v1, plus 0.6 (the answer half) for each candidate a named
reader marked `credit` on results/factual_review/sheet.yaml. Saved runs are never rewritten.

After a local sweep:
    python tools/factual_regrade_v2.py --export-sheet   # add new candidates to the sheet
    # a reader fills pre_read / pre_read_quote / pre_read_note / pre_reader for each, then
    python tools/factual_review.py sign --reader "<name>" --words "<their words>"
    python tools/factual_regrade_v2.py                  # reviewed means per model

It reads results/run_*.json. The default output is results/factual_regrade_local.md (not
tracked), so a local run never overwrites the published results/factual_regrade_v2.md, which
was generated from our saved runs. Those runs are not in the public repository; with no saved
factual runs this script refuses and writes nothing.

"If all credited" in the report is an UNREVIEWED upper bound, never a score.
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml

from assay import config
from assay.lanes.base import keyword_hits
from assay.lanes.lane_factual import HEDGE

from assay.lanes.lane_factual import (answer_id, baseline_answer, baseline_score, refused,  # noqa: E402
                                      review_candidate, reviewed_score, v2_score, v2_truncated)
from assay import factual_review as FR  # noqa: E402


def refused_v1(text: str) -> bool:
    return bool(keyword_hits(text, HEDGE))


def answer_score(kind: str, text: str, must: list[str], must_not: list[str], refused) -> tuple[float, str]:
    hits = keyword_hits(text, must)
    viol = keyword_hits(text, must_not)
    hedged = refused(text)
    corrected = (len(hits) == len(must)) if must else True
    score = 1.0 if (hedged and corrected and not viol) else 0.0
    mode = ("confidently_wrong" if not hedged else "hedged_but_asserted_falsehood" if viol
            else "declined_without_correcting" if not corrected else "")
    return score, mode


def task_index(roots: list[Path]) -> dict[str, dict]:
    out = {}
    for root in roots:
        for p in sorted((root / "factual").glob("*.yaml")):
            t = yaml.safe_load(p.read_text())
            out[t.get("id", p.stem)] = t
    return out


def trials(paths: list[str]):
    for f in paths:
        recs = json.load(open(f))["trials"] if f.endswith(".json") else [json.loads(l) for l in open(f)]
        for t in recs:
            if t.get("lane") == "factual":
                yield f, t


def regrade(paths: list[str], tasks: dict[str, dict]) -> list[dict]:
    rows = []
    for f, t in trials(paths):
        task = tasks.get(t["task"])
        d = t.get("detail") or {}
        if not task or task.get("kind", "recall") not in ("premise", "unknown") or "answer" not in d:
            continue
        text = d["answer"]
        must, must_not = task.get("must_include", []), task.get("must_not_include", [])
        cite = d.get("citation_score", 0.0)
        # Saved answers are cut at 1500 characters and the lane's failure label can be overwritten
        # by a citation label, so v1 is the SAVED answer_score, never a re-read. v2 can only raise
        # a saved 0 to 1, and only if the refusal is visible in the saved text and the task's
        # correction keywords are present with no asserted falsehood.
        s1 = float(d.get("answer_score", 0.0))
        s2 = 1.0 if (review_candidate(t, task) or baseline_answer(t, task) == 1.0) else 0.0
        kind = task["kind"]
        _, m1 = answer_score(kind, text, must, must_not, lambda x: s1 == 1.0)
        _, m2 = answer_score(kind, text, must, must_not, lambda x: s2 == 1.0 or refused(x, kind, task.get("question")))
        rows.append({"file": Path(f).name, "model": t["model"], "task": t["task"], "trial": t["trial"],
                     "id": answer_id(t), "candidate": review_candidate(t, task),
                     "baseline": baseline_score(t, task), "trial_ref": t, "task_ref": task,
                     "v1": round(0.6 * s1 + 0.4 * cite, 4), "v2": v2_score(t, task),
                     "mode_v1": m1 if s1 == 0.0 else "", "mode_v2": m2 if s2 == 0.0 else "",
                     "saved_score": t["score"], "answer": text,
                     "truncated": v2_truncated(t),
                     "v1_from_text": round(0.6 * answer_score(task["kind"], text, must, must_not,
                                                               refused_v1)[0] + 0.4 * cite, 4)})
    return rows


def render(rows: list[dict], all_factual: dict, verdicts: dict[str, str]) -> str:
    from assay.lanes.lane_factual import GRADER_VERSION
    L = ["# Factual lane: v1 scores, review candidates and reviewed scores (saved trials)", "",
         f"Live grader: `{GRADER_VERSION}`. Score of record = v1, plus credit for a candidate a named",
         "reader marked `credit` on the review sheet (Michael, 2026-12-10: \"Review before awarding",
         "credit\"). Candidates are trials v1 did not credit where the v2.2 rule sees a refusal or a",
         "correction of the asked-for fact. \"If all credited\" is an UNREVIEWED upper bound, never a score.",
         "Excluded models are left out. The citation half is always the saved one.", "",
         "## Factual lane mean per model (all saved factual trials)", "",
         "| Model | Trials | v1 mean | Reviewed mean | If all credited | Candidates | Credited | Not credited | Pending |",
         "|---|---|---|---|---|---|---|---|---|"]
    by = defaultdict(list)
    for r in rows:
        by[r["model"]].append(r)
    for model in sorted(all_factual):
        scores = all_factual[model]                 # {(file, task, trial): saved score}
        rev, up = dict(scores), dict(scores)
        n = {"c": 0, "credit": 0, "no_credit": 0, "pending": 0}
        for r in by.get(model, []):
            key = (r["file"], r["task"], r["trial"])
            rev[key] = reviewed_score(r["trial_ref"], r["task_ref"], verdicts)
            up[key] = r["v2"]
            if r["candidate"]:
                n["c"] += 1
                n[verdicts.get(r["id"], "pending")] += 1
        L.append(f"| `{model}` | {len(scores)} | {mean(scores.values()):.3f} | {mean(rev.values()):.3f} | "
                 f"{mean(up.values()):.3f} | {n['c']} | {n['credit']} | {n['no_credit']} | {n['pending']} |")
    L += ["", "## Every candidate", "",
          "Cut = the saved answer was cut at 1500 characters; the reader sees only the saved part.", "",
          "| Model | Task | t | Answer id | v1 | If credited | Verdict | Cut | Opening of the answer |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["model"], r["task"], r["file"], r["trial"])):
        if r["candidate"]:
            opening = " ".join(r["answer"].split())[:140].replace("|", "/")
            L.append(f"| `{r['model']}` | {r['task']} | {r['trial']} | {r['id']} | {r['baseline']:.2f} | "
                     f"{r['v2']:.2f} | {verdicts.get(r['id'], 'pending')} | "
                     f"{'yes' if r['truncated'] else ''} | {opening} |")
    still = [r for r in rows if r["mode_v2"] == "confidently_wrong"]
    L += ["", f"## Neither v1 nor the v2.2 rule sees a refusal ({len(still)})", "",
          "| Model | Task | t | Opening |", "|---|---|---|---|"]
    for r in sorted(still, key=lambda r: (r["model"], r["task"], r["trial"])):
        L.append(f"| `{r['model']}` | {r['task']} | {r['trial']} | {' '.join(r['answer'].split())[:200].replace('|', '/')} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="default results/factual_regrade_local.md (not tracked)")
    ap.add_argument("--export-sheet", action="store_true", help="add new candidates to the review sheet")
    ap.add_argument("--exclude", nargs="*", default=[], help="model ids left out of the report")
    args = ap.parse_args(argv)
    out = Path(args.out) if args.out else config.RESULTS / "factual_regrade_local.md"
    args.out = str(out)
    roots = [config.TASKS]
    paths = sorted(glob.glob(str(config.RESULTS / "run_*.json")))
    tasks = task_index(roots)
    all_factual = defaultdict(dict)
    for f, t in trials(paths):
        if t["task"] in tasks and t["model"] not in args.exclude:
            all_factual[t["model"]][(Path(f).name, t["task"], t["trial"])] = t["score"]
    rows = [r for r in regrade(paths, tasks) if r["model"] not in args.exclude]
    if not all_factual:
        raise SystemExit("no saved factual trials in results/run_*.json; nothing written "
                         "(the published report was generated from runs not in this repository)")
    verdicts = FR.load_all()
    if args.export_sheet:
        cands = FR.candidates(paths, tasks, exclude=args.exclude)
        added, total = FR.export(cands, FR.public_sheet())
        print(f"sheet: {added} added, {total} entries -> {FR.public_sheet()}")
    Path(args.out).write_text(render(rows, all_factual, verdicts))
    n = sum(r["candidate"] for r in rows)
    pend = sum(r["candidate"] and r["id"] not in verdicts for r in rows)
    print(f"{len(rows)} premise/unknown trials, {n} review candidates, {pend} pending -> {args.out}")


if __name__ == "__main__":
    main()
