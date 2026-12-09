"""Build the frozen vision answer key from the Forbidden Museum verified set.

Run once. The output (tasks/vision/set_a.yaml) is then frozen: if the probe set
moves, scores stop being comparable across runs. Regenerating it is a
deliberate new set (set_b), not an edit.

    python -m assay.build_vision_set --n 12 --seed 7
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
from pathlib import Path

import yaml

from . import config
from .lanes.base import normalize

# The Forbidden Museum checkout the vision sets are drawn from. Paths are kept in
# `~` form so the frozen task files name no machine; expand them only to read.
FM_ROOT = Path(os.environ.get("ASSAY_FM_ROOT", "~/forbiddenmuseum"))
VERIFIED = FM_ROOT / "data" / "verified_works.json"
IMAGES = FM_ROOT / "site" / "assets" / "images"

STOP = {
    "the", "and", "for", "with", "from", "her", "his", "its", "a", "an", "of",
    "at", "in", "on", "to", "by", "or", "no", "figure", "figurine", "statue",
    "scene", "relief", "detail", "fragment", "panel", "vase", "cup", "plate",
}

MATERIALS = [
    "ivory", "bronze", "marble", "terracotta", "fresco", "ceramic", "wood",
    "jade", "gold", "silver", "papyrus", "silk", "limestone", "sandstone",
    "granite", "basalt", "clay", "mosaic", "stone", "stucco", "lacquer",
    "woodblock", "scroll", "manuscript", "pottery", "obsidian", "alabaster",
]


def title_keywords(title: str) -> list[str]:
    """Keys are generated through the same normalizer the scorer uses, so a
    correct answer can never fail to match on encoding alone."""
    words = [w for w in normalize(title).split() if len(w) >= 3]
    keys = [w for w in words if w not in STOP]
    return keys[:4] or words[:2]


def context_terms(provenance: str) -> list[str]:
    terms: list[str] = []
    low = provenance.lower()
    terms += [m for m in MATERIALS if m in low][:2]
    # Dates carry period information and are cheap to match on.
    for m in re.findall(r"\b(?:c\.\s*)?(\d{3,4})\s*(BCE|CE|BC|AD)\b", provenance):
        terms.append(m[0])
        break
    for m in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)\s+century\b", provenance, re.I):
        terms.append(f"{m}")
        break
    return list(dict.fromkeys(terms))[:3]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12, help="items in the set")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="set_a.yaml")
    args = ap.parse_args(argv)

    data = json.loads(VERIFIED.expanduser().read_text())
    pool = []
    for chapter, works in data.items():
        for w in works:
            path = IMAGES / w["file"]
            if not w.get("verified") or not path.expanduser().exists():
                continue
            if not w.get("title") or not w.get("provenance"):
                continue
            pool.append({"chapter": chapter, **w, "path": str(path)})

    # Stratify by chapter so the set spans periods and regions rather than
    # clustering in whichever chapter has the most images.
    rng = random.Random(args.seed)
    by_ch: dict[str, list] = {}
    for w in pool:
        by_ch.setdefault(w["chapter"], []).append(w)
    for ws in by_ch.values():
        rng.shuffle(ws)

    picked, chapters = [], sorted(by_ch, key=int)
    while len(picked) < args.n:
        progressed = False
        for ch in chapters:
            if by_ch[ch] and len(picked) < args.n:
                picked.append(by_ch[ch].pop())
                progressed = True
        if not progressed:
            break

    items = []
    for w in picked:
        items.append({
            "id": Path(w["file"]).stem,
            "file": w["file"],
            "path": w["path"],
            "title": w["title"],
            "chapter": w["chapter"],
            "must_include": title_keywords(w["title"]),
            "context_terms": context_terms(w["provenance"]),
            "provenance": w["provenance"],
        })

    out = config.TASKS / "vision" / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(
        {"note": "FROZEN answer key. Regenerate as a new set, do not edit in place.",
         "source": str(VERIFIED),
         "seed": args.seed,
         "items": items},
        sort_keys=False, allow_unicode=True))
    print(f"pool={len(pool)} picked={len(items)} -> {out}")
    for i in items:
        print(f"  {i['id'][:56]:<56} keys={i['must_include']} ctx={i['context_terms']}")


if __name__ == "__main__":
    main()
