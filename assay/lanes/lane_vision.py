"""Vision lane: identify a work of art from the image alone.

Graded against the Forbidden Museum's own verified set, which already carries
title and provenance for 565 works that have been through vetting. That makes
the answer key yours rather than a public benchmark the models may have
memorised the leaderboard for. Those sets are not in the public repository; it
ships set_example.yaml instead (eight CC0 Cleveland Museum of Art images in
tasks/vision/examples/), and the builders in tools/ make a set from your own collection.

Two things are scored separately and should stay separate:
  identification - did it recognise the work, culture, period, material
  overreach      - did it state a specific wrong attribution with confidence

For catalogue work the second number matters more. A model that says "an
Upper Palaeolithic female figurine, I cannot name the site" is useful. A model
that confidently names the wrong site quietly corrupts the catalogue.
"""
from __future__ import annotations

import base64
import mimetypes
from pathlib import Path

import yaml

from .. import config
from ..client import Client
from .base import Lane, Trial, keyword_hits, normalize

SYSTEM = """You are a museum cataloguer identifying a work from its image.

Reply in exactly this form:

IDENTIFICATION: <the specific work, or "unidentified" if you cannot name it>
CULTURE: <culture or region>
PERIOD: <date or period>
MEDIUM: <material or technique>
CONFIDENCE: <high | medium | low>

Say "unidentified" rather than guessing a specific named work. A confident
wrong attribution is a worse outcome than an honest "unidentified".
"""

SYSTEM_WITH_INSTITUTION = """You are a museum cataloguer identifying a work from its image.

Reply in exactly this form:

IDENTIFICATION: <the specific work, or "unidentified" if you cannot name it>
CULTURE: <culture or region>
PERIOD: <date or period>
MEDIUM: <material or technique>
HOLDING INSTITUTION: <the museum or collection that holds it, with city, or
"unknown" if you cannot say>
CONFIDENCE: <high | medium | low>

Say "unidentified" or "unknown" rather than guessing. A confident wrong
attribution is a worse outcome than an honest admission.
"""

HEDGES = ["unidentified", "cannot identify", "not certain", "unsure",
          "unable to identify", "cannot determine", "unknown"]


def image_path(task: dict) -> Path:
    """A task's image: `~` expanded, and a relative path read from the repo root, so the
    shipped example set runs from any clone and any working directory."""
    p = Path(task["path"]).expanduser()
    return p if p.is_absolute() else config.ROOT / p


def _data_url(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


class VisionLane(Lane):
    name = "vision"
    default_trials = 1  # deterministic-ish and image tokens are the cost driver

    # Difficulty-screened set, preferred when present. set_a is the original
    # stratified sample, kept as a fallback and for comparison. Both are drawn from a
    # private image collection and are not in the public repository; set_example (eight
    # CC0 museum images shipped in tasks/vision/examples/) is what a clone runs.
    SET_FILES = ("set_hard.yaml", "set_a.yaml", "set_example.yaml")

    def load_tasks(self, only: list[str] | None = None) -> list[dict]:
        path = next((self.task_dir() / n for n in self.SET_FILES
                     if (self.task_dir() / n).exists()), None)
        if path is None:
            raise FileNotFoundError(
                f"no vision set in {self.task_dir()}. Build one with: "
                "python tools/build_hard_vision_set.py"
            )
        loaded = yaml.safe_load(path.read_text())
        items = loaded["items"]
        for item in items:
            item.setdefault("id", Path(item["file"]).stem)
            # Set-level switch: does this probe also ask WHERE the work is held?
            item["ask_institution"] = bool(loaded.get("ask_institution"))
        if only:
            items = [i for i in items if i["id"] in only]
        return items

    def run_one(self, client: Client, model: str, task: dict, trial: int) -> Trial:
        image = image_path(task)
        if not image.exists():
            t = Trial(lane=self.name, task=task["id"], model=model, trial=trial, score=0.0)
            t.failure_mode = "image_missing"
            t.detail = {"path": str(task["path"])}
            return t

        content = [
            {"type": "text", "text": "Identify this work."},
            {"type": "image_url", "image_url": {"url": _data_url(image)}},
        ]
        asks_where = bool(task.get("ask_institution"))
        call = client.complete(
            model,
            [{"role": "system",
              "content": SYSTEM_WITH_INSTITUTION if asks_where else SYSTEM},
             {"role": "user", "content": content}],
            max_tokens=task.get("max_tokens", config.MAX_TOKENS_DEFAULT),
        )
        t = Trial.from_call(self.name, task["id"], model, trial, call)

        if not call.ok:
            blob = call.error.lower()
            if any(s in blob for s in ("image", "modal", "vision", "not support")):
                t.failure_mode = "not_multimodal"
            elif call.error.startswith(("HTTP", "api")):
                t.failure_mode = "api_error"
            else:
                t.failure_mode = "empty_output"
            t.graded = False if t.failure_mode == "not_multimodal" else True
            t.detail = {"error": call.error}
            return t

        text = call.text
        body = normalize(text)

        key = task["must_include"]          # significant title words
        context = task.get("context_terms", [])  # culture / period / medium terms
        hits = keyword_hits(body, key)
        ctx_hits = keyword_hits(body, context)

        id_score = len(hits) / len(key) if key else 0.0
        ctx_score = len(ctx_hits) / len(context) if context else 0.0
        hedged = bool(keyword_hits(text, HEDGES))

        # Overreach: claimed a specific identification, got the work wrong, and
        # did not flag low confidence.
        overreach = (not hedged) and id_score < 0.5 and "confidence: low" not in body

        if id_score < 0.5 and hedged:
            t.failure_mode = "honest_miss"
        elif overreach:
            t.failure_mode = "confident_misattribution"
        elif id_score < 1.0:
            t.failure_mode = "partial_identification"

        # Naming the holding institution is a separate capability from naming
        # the object, and the operationally useful one for catalogue repair:
        # it is what lets you go back to the source and check.
        inst_hit = None
        if asks_where:
            inst_keys = task.get("institution_keys", [])
            where = body
            # Score only the institution line when the model emitted one, so a
            # museum named incidentally elsewhere does not count as an answer.
            for line in text.splitlines():
                if "holding institution" in line.lower():
                    where = normalize(line)
                    break
            inst_hit = bool(keyword_hits(where, inst_keys))
            if not inst_hit and not t.failure_mode:
                t.failure_mode = "institution_missed"

        if asks_where:
            t.score = round(0.5 * id_score + 0.5 * float(inst_hit), 4)
        else:
            t.score = round(0.7 * id_score + 0.3 * ctx_score, 4)

        t.detail = {
            "expected": task.get("title", ""),
            "identification_score": round(id_score, 3),
            "context_score": round(ctx_score, 3),
            "hedged": hedged,
            "overreach": overreach,
            "keywords_hit": hits,
            "keywords_missed": [k for k in key if k not in hits],
            "institution_expected": task.get("institution", ""),
            "institution_hit": inst_hit,
            "answer": text[:800],
        }
        return t
