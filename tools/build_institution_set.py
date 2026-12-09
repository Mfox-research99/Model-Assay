"""Build a vision set that also asks WHERE the work is held.

Mike's operational point: the value of the cheap Qwen vision check, when it was
right, was naming the museum or source an image came from. That is the property
worth testing before swapping the substrate, and it is separate from "what is
this object".

Honest scope note. The answer key is the *holding institution* recorded in the
Forbidden Museum provenance field. That is close to, but not identical with,
"where the image file was found". A work held by the Hermitage may be
photographed and hosted anywhere. This measures whether a model knows where the
object lives, which is the useful half for catalogue work, and it is the half
we have ground truth for.

    python tools/build_institution_set.py --keep 15
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml

from assay import config
from assay.build_vision_set import IMAGES, VERIFIED
from assay.lanes.base import normalize
from tools.build_hard_vision_set import proper_keys

KEYWORDS = (
    "museum", "musée", "musee", "museo", "museen", "gallery", "galleria",
    "galerie", "institute", "institut", "collection", "library",
    "bibliothèque", "hermitage", "louvre", "rijksmuseum", "uffizi", "prado",
    "kunsthistorisches", "metropolitan", "smithsonian",
)

# Words that appear in institution names without identifying one.
GENERIC = {
    "museum", "musee", "museo", "museen", "gallery", "galleria", "galerie",
    "institute", "institut", "collection", "library", "bibliotheque", "the",
    "of", "de", "del", "der", "du", "di", "and", "national", "state", "royal",
    "archaeological", "archaeology", "art", "history", "natural", "fine",
    "arts", "city", "new", "center", "centre", "foundation", "trust",
    # Countries are too coarse to identify a holding institution: "Germany"
    # does not distinguish Museum Ulm from Blaubeuren.
    "germany", "france", "italy", "england", "britain", "japan", "china",
    "turkey", "austria", "russia", "greece", "egypt", "india", "spain",
    "netherlands", "belgium", "sweden", "denmark", "norway", "usa",
    # Sentence-leading noise that survives capitalisation.
    "examples", "found", "held", "housed", "figure", "shelter", "displayed",
    "excavated", "recovered", "now", "today", "currently", "several",
}

# A clause about who dug it up is not a clause about who holds it.
EXCAVATION = re.compile(
    r"\bexcavat\w+\s+(?:from|in|by)\b|\bdug\b|\bdiscovered by\b|\bfound by\b", re.I
)


def institution_of(provenance: str) -> str | None:
    """Pull the clause naming the holding institution."""
    # Provenance is a run-on of facts; the institution lives in one clause.
    for chunk in re.split(r"[.;]\s+", provenance):
        low = chunk.lower()
        if not any(k in low for k in KEYWORDS):
            continue
        # "Excavated from 1995 by Klaus Schmidt for the German Archaeological
        # Institute" names the excavator, not the holder. Different fact.
        if EXCAVATION.search(chunk):
            continue
        # Drop a leading date/measurement fragment ("c. 38,000 BCE, 6 cm tall,")
        parts = [p.strip() for p in chunk.split(",")]
        keep = []
        for p in parts:
            if any(k in p.lower() for k in KEYWORDS) or keep:
                keep.append(p)
        clause = ", ".join(keep).strip(" .,")
        # Strip a stray leading era token left over from the split.
        clause = re.sub(r"^(?:BCE|CE|BC|AD)\b[\s.,]*", "", clause).strip()
        # A clean holder fact is short ("British Museum, London"). A long
        # clause is listing several works across several collections, which
        # has no single right answer.
        if 4 <= len(clause) <= 55 and _names_an_institution(clause):
            return clause
    return None


def _names_an_institution(clause: str) -> bool:
    """A keyword alone is not a name.

    "from different collections" contains a keyword and names nothing; a real
    institution has a capitalised proper noun sitting next to the keyword, as
    in "Museum Ulm" or "Vatican Museums".
    """
    tokens = re.findall(r"[^\W\d_]+", clause, re.UNICODE)
    for i, tok in enumerate(tokens):
        if tok.lower() not in KEYWORDS:
            continue
        for near in tokens[max(0, i - 2): i + 3]:
            if near is tok:
                continue
            if near[:1].isupper() and normalize(near).strip() not in GENERIC:
                return True
    return False


def keys_for(institution: str) -> list[str]:
    """Distinctive tokens: the name minus the words every museum shares.

    Length is not the filter, genericness is. "Ulm" is three letters and
    identifies the institution; "Germany" is seven and does not.
    """
    names, _ = proper_keys(institution)
    return [n for n in names if n not in GENERIC and len(n) >= 3][:3]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=15)
    ap.add_argument("--per-chapter", type=int, default=2)
    ap.add_argument("--out", default="set_inst.yaml")
    args = ap.parse_args()

    data = json.loads(VERIFIED.expanduser().read_text())
    candidates = []
    for chapter, works in data.items():
        for w in works:
            path = IMAGES / w["file"]
            if not (w.get("verified") and w.get("title") and w.get("provenance")
                    and path.expanduser().exists()):
                continue
            inst = institution_of(w["provenance"])
            if not inst:
                continue
            ikeys = keys_for(inst)
            okeys, _ = proper_keys(w["title"])
            if not ikeys or not okeys:
                continue
            candidates.append({
                "id": Path(w["file"]).stem,
                "file": w["file"],
                "path": str(path),
                "title": w["title"],
                "chapter": chapter,
                "must_include": okeys,
                "context_terms": [],
                "institution": inst,
                "institution_keys": ikeys,
                "provenance": w["provenance"],
            })

    # One work per institution, so the set measures breadth of institutional
    # knowledge rather than asking about Museum Ulm six times.
    seen, per_chapter, picked = set(), {}, []
    for c in sorted(candidates, key=lambda c: int(c["chapter"])):
        sig = c["institution_keys"][0]
        ch = c["chapter"]
        if sig in seen or per_chapter.get(ch, 0) >= args.per_chapter:
            continue
        seen.add(sig)
        per_chapter[ch] = per_chapter.get(ch, 0) + 1
        picked.append(c)
        if len(picked) >= args.keep:
            break

    out = config.TASKS / "vision" / args.out
    out.write_text(yaml.safe_dump({
        "note": ("FROZEN. Asks for the HOLDING INSTITUTION as well as the object. "
                 "Answer key is the Forbidden Museum provenance field, i.e. where "
                 "the object lives, not necessarily where the image file was found."),
        "ask_institution": True,
        "source": str(VERIFIED),
        "items": picked,
    }, sort_keys=False, allow_unicode=True))

    print(f"candidates with a named institution: {len(candidates)}  "
          f"distinct institutions kept: {len(picked)} -> {out}")
    for p in picked:
        print(f"  ch{p['chapter']:>2} {p['title'][:30]:<32} {p['institution'][:44]:<46} keys={p['institution_keys']}")


if __name__ == "__main__":
    main()
