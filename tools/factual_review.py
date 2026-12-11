#!/usr/bin/env python3
"""Sign pre-read factual review entries (Mike, 2026-12-10: "You pre-read, I sign").

    # sign every pre-read still pending, as read:
    python tools/factual_review.py sign --reader Michael --words "<his words>"
    # sign all, reversing some pre-reads:
    ... --reverse Fe4b72155ef20=credit Ffd24ab47bcac=no_credit
    # sign only some:
    ... --ids F0125d2cc04c1 F05b043d76bf1
    python tools/factual_review.py status

A pre-read never counts by itself; only signed verdicts do (assay/factual_review.py).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml  # noqa: E402

from assay import factual_review as FR  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sign")
    s.add_argument("--reader", required=True)
    s.add_argument("--words", required=True, help="the signer's own words authorising this signature")
    s.add_argument("--ids", nargs="*", default=None)
    s.add_argument("--reverse", nargs="*", default=[], help="ID=credit|no_credit")
    g = sub.add_parser("sign-agreed", help="sign entries where pre-read and second read agree")
    g.add_argument("--words", required=True, help="Michael's words authorising agreed signatures")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "sign":
        over = dict(r.split("=", 1) for r in a.reverse)
        n = FR.sign(FR.public_sheet(), a.reader, a.words, ids=a.ids, overrides=over)
        print(f"signed {n} entries")
    if a.cmd == "sign-agreed":
        n, dis = FR.sign_agreed(FR.public_sheet(), a.words)
        print(f"signed {n} agreed entries; disagreements for Michael: {dis or 'none'}")
    path = FR.public_sheet()
    if path.exists():
        es = yaml.safe_load(path.read_text())["entries"]
        v = FR.load_verdicts(path)
        print(f"{len(es)} entries, pre-read {sum(bool(e.get('pre_read')) for e in es)}, "
              f"signed credit {list(v.values()).count('credit')}, no_credit {list(v.values()).count('no_credit')}, "
              f"unsigned {len(es) - len(v)}")


if __name__ == "__main__":
    main()
