"""Build a DIFFICULT vision set by measuring difficulty rather than guessing it.

Iconic objects tell you nothing: every multimodal model names the Venus of
Hohle Fels. The discriminating items are the ones a competent cheap model gets
wrong. So:

1. Build a candidate pool stratified across all 20 chapters, keeping only items
   with a DISTINCTIVE answer key. Distinctiveness is measured as corpus
   document frequency: a key term appearing in many titles ("temple", "site")
   cannot separate a right answer from a lucky guess.
2. Score the whole pool once with a cheap multimodal model.
3. Keep the hardest items, plus a few mid-difficulty ones so the set is not
   entirely floor, and freeze the result.

The screening model's failures are a proxy for difficulty, not a ground truth
about it. Items nothing can identify are as uninformative as items everything
can, which is why a mid band is retained deliberately.

    python tools/build_hard_vision_set.py --pool 60 --keep 18
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml

from assay import config
from assay.build_vision_set import IMAGES, VERIFIED, context_terms, title_keywords
from assay.client import Budget, Client
from assay.lanes import VisionLane
from assay.lanes.base import normalize

SCREEN_MODEL = "qwen/qwen3.5-flash-02-23"

# Words that are capitalised in a title without naming anything.
NOT_A_NAME = {
    "the", "and", "for", "with", "from", "figure", "figurine", "statue",
    "relief", "fresco", "scene", "detail", "fragment", "panel", "site",
    "view", "chamber", "ceiling", "motif", "tattoo", "musician", "dancer",
    "burials", "statuettes", "documentation", "manuscripts", "execution",
    "broadside", "terraces", "upper", "lower", "great", "temple", "tomb",
    "cave", "museum", "collection", "photograph", "drawing", "engraving",
    "plate", "cast", "copy", "reconstruction", "map", "century", "early",
    "late", "middle", "north", "south", "east", "west", "building", "art",
    "rock", "silk", "stone", "wall", "painting", "bird", "logs", "wife",
    "spirit", "shaman", "praying", "moon", "code", "penal", "section",
    # Materials and generic labels that survive capitalisation but name
    # nothing. An item keyed only on "terracotta" or "lady" cannot be
    # identified, so it measures nothing and is dropped from the pool.
    "terracotta", "bronze", "marble", "ivory", "gilt", "lady", "portrait",
    "figurines", "satellite", "americas", "america", "sandpainting",
    "excavated", "impression", "erotic", "couple", "old",
}


def proper_keys(title: str) -> tuple[list[str], list[str]]:
    """Split a title into identifying names and mere description.

    Earlier this keyed on every significant word, which produced unmatchable
    keys: a work titled "Burials and statuettes, documentation" can never be
    "identified" by reproducing those words, so every model scored zero on it
    for no reason. Titles capitalise the things that actually name a work, so
    the capitalised tokens become the answer key and the rest becomes partial
    credit.
    """
    tokens = re.findall(r"[^\W\d_]+|\d{4}", title, re.UNICODE)
    names, rest = [], []
    for tok in tokens:
        folded = normalize(tok).strip()
        if not folded:
            continue
        looks_like_name = tok[:1].isupper() or any(c.isupper() for c in tok[1:])
        if tok.isdigit():
            rest.append(folded)
        elif looks_like_name and folded not in NOT_A_NAME and len(folded) >= 3:
            names.append(folded)
        elif len(folded) >= 4:
            rest.append(folded)
    # dedupe, order preserved
    names = list(dict.fromkeys(names))
    rest = [r for r in dict.fromkeys(rest) if r not in names]
    return names[:4], rest[:3]


def build_candidates() -> list[dict]:
    """Every corpus work that carries an identifiable name in its title."""
    data = json.loads(VERIFIED.expanduser().read_text())

    works = []
    for chapter, entries in data.items():
        for w in entries:
            path = IMAGES / w["file"]
            if w.get("verified") and w.get("title") and w.get("provenance") and path.expanduser().exists():
                works.append({"chapter": chapter, **w, "path": str(path)})

    # How common is each name across the whole corpus? A name in many titles
    # ("Venus") cannot separate a real identification from a lucky guess.
    freq = Counter()
    for w in works:
        names, _ = proper_keys(w["title"])
        for term in set(names):
            freq[term] += 1

    candidates, no_name = [], 0
    for w in works:
        names, rest = proper_keys(w["title"])
        if not names:
            no_name += 1
            continue
        distinctive = [k for k in names if freq[k] <= 5]
        if not distinctive:
            continue
        candidates.append({
            **w,
            "keys": names,
            "distinctive": distinctive,
            "context": list(dict.fromkeys(rest + context_terms(w["provenance"])))[:4],
        })
    print(f"corpus={len(works)} well-keyed={len(candidates)} "
          f"(dropped {no_name} whose title names nothing identifiable)")
    return candidates


def build_pool(n: int, seed: int) -> list[dict]:
    candidates = build_candidates()

    rng = random.Random(seed)
    by_ch: dict[str, list] = {}
    for w in candidates:
        by_ch.setdefault(w["chapter"], []).append(w)
    for ws in by_ch.values():
        rng.shuffle(ws)

    picked, chapters = [], sorted(by_ch, key=int)
    while len(picked) < n:
        progressed = False
        for ch in chapters:
            if by_ch[ch] and len(picked) < n:
                picked.append(by_ch[ch].pop())
                progressed = True
        if not progressed:
            break

    print(f"pool={len(picked)} across {len({p['chapter'] for p in picked})} chapters")
    return picked


def screen(pool: list[dict], budget_usd: float) -> list[dict]:
    lane = VisionLane()
    scored = []
    with Client(budget=Budget(limit_usd=budget_usd)) as client:
        for i, w in enumerate(pool, 1):
            task = {
                "id": Path(w["file"]).stem,
                "path": w["path"],
                "title": w["title"],
                "must_include": w["keys"],
                "context_terms": w["context"],
            }
            try:
                t = lane.run_one(client, SCREEN_MODEL, task, 1)
            except Exception as exc:
                print(f"  [{i}/{len(pool)}] {task['id'][:44]:<44} ERROR {exc}")
                continue
            if t.failure_mode in ("api_error", "not_multimodal", "empty_output"):
                print(f"  [{i}/{len(pool)}] {task['id'][:44]:<44} skip ({t.failure_mode})")
                continue
            scored.append({**w, "screen_score": t.score,
                           "screen_mode": t.failure_mode or "identified"})
            print(f"  [{i}/{len(pool)}] {task['id'][:44]:<44} {t.score:.2f} "
                  f"{t.failure_mode or 'identified'}")
    return scored


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", type=int, default=60)
    ap.add_argument("--keep", type=int, default=18)
    ap.add_argument("--mid", type=int, default=4, help="mid-difficulty items to retain")
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--budget", type=float, default=0.50)
    ap.add_argument("--out", default="set_hard.yaml")
    ap.add_argument("--reuse", action="store_true", help="reuse cached screen scores")
    args = ap.parse_args()

    # Cache screening results. Reselecting with different thresholds is a
    # judgement call that should never require paying for the images again.
    cache_path = config.RESULTS / "vision_screen_cache.json"
    if args.reuse and cache_path.exists():
        # Select across everything already screened, not a fresh sample: a
        # resample would only overlap the cache by chance and throw away
        # measurements already paid for.
        cached = {c["file"]: c for c in json.loads(cache_path.read_text())}
        scored = [{**w, **cached[w["file"]]}
                  for w in build_candidates() if w["file"] in cached]
        print(f"\nreusing {len(scored)} of {len(cached)} cached screen results")
    else:
        pool = build_pool(args.pool, args.seed)
        print(f"\nscreening with {SCREEN_MODEL} (budget ${args.budget:.2f})")
        scored = screen(pool, args.budget)
        config.RESULTS.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(
            [{"file": w["file"], "screen_score": w["screen_score"],
              "screen_mode": w["screen_mode"]} for w in scored], indent=2))
    if not scored:
        sys.exit("screening produced nothing")

    scored.sort(key=lambda w: w["screen_score"])

    # One item per subject. The corpus holds several views of the same object,
    # and three slots spent on Lespugue would measure one identification three
    # times while crowding out fourteen other chapters.
    seen_subjects, deduped, dropped_dupes = set(), [], 0
    for w in scored:
        subject = w["distinctive"][0] if w["distinctive"] else w["keys"][0]
        if subject in seen_subjects:
            dropped_dupes += 1
            continue
        seen_subjects.add(subject)
        deduped.append(w)
    scored = deduped
    print(f"deduped {dropped_dupes} additional views of subjects already present")

    mid = [w for w in scored if 0.35 <= w["screen_score"] <= 0.75]
    hard = [w for w in scored if w["screen_score"] < 0.35]

    keep_mid = mid[:args.mid]
    keep_hard = hard[:max(0, args.keep - len(keep_mid))]
    chosen = keep_hard + keep_mid
    if len(chosen) < args.keep:  # top up from whatever is left, easiest last
        rest = [w for w in scored if w not in chosen]
        chosen += rest[:args.keep - len(chosen)]

    items = []
    for w in chosen:
        items.append({
            "id": Path(w["file"]).stem,
            "file": w["file"],
            "path": w["path"],
            "title": w["title"],
            "chapter": w["chapter"],
            "must_include": w["keys"],
            "distinctive_keys": w["distinctive"],
            "context_terms": w["context"],
            "screen_score": round(w["screen_score"], 3),
            "screen_mode": w["screen_mode"],
            "provenance": w["provenance"],
        })

    out = config.TASKS / "vision" / args.out
    out.write_text(yaml.safe_dump({
        "note": ("FROZEN. Difficulty measured, not assumed: screened with "
                 f"{SCREEN_MODEL} and filtered to items it could not identify. "
                 "Regenerate as a new set, never edit in place."),
        "source": str(VERIFIED),
        "screen_model": SCREEN_MODEL,
        "seed": args.seed,
        "items": items,
    }, sort_keys=False, allow_unicode=True))

    print(f"\nkept {len(items)} of {len(scored)} screened -> {out}")
    print(f"  hard (<0.35): {len(keep_hard)}   mid (0.35-0.75): {len(keep_mid)}")
    print(f"  chapters covered: {sorted({i['chapter'] for i in items}, key=int)}")
    for i in items:
        print(f"  {i['screen_score']:.2f}  {i['id'][:46]:<46} {i['distinctive_keys']}")


if __name__ == "__main__":
    main()
