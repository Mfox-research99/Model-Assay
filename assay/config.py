"""Paths, credentials, and the candidate roster."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "tasks"
RESULTS = ROOT / "results"
ARTIFACTS = RESULTS / "artifacts"
REACH_IDEAL = ROOT / "tools" / "reach_ideal"

# Held-out reach tasks (2026-12-07). Every task under tasks/ is public, so a model
# trained on this repo could have seen them. A private sibling set lives outside the
# repo and joins a run only when $ASSAY_PRIVATE_TASKS names it. Layout:
#     $ASSAY_PRIVATE_TASKS/reach/<id>.yaml        the task
#     $ASSAY_PRIVATE_TASKS/reach_ideal/<id>.yaml  its scripted ideal agent
# Private files are recorded as "private:reach/<id>.yaml" in task hashes, and a run
# that uses any of them writes results named *.private.*, which .gitignore keeps out.
PRIVATE_PREFIX = "private:"


def private_tasks_dir() -> Path | None:
    raw = os.environ.get("ASSAY_PRIVATE_TASKS", "").strip()
    if not raw:
        return None
    d = Path(raw).expanduser()
    if not d.is_dir():
        raise RuntimeError(f"ASSAY_PRIVATE_TASKS is not a directory: {d}")
    return d


def reach_task_files() -> list[tuple[Path, str]]:
    """(path, recorded name) of every reach task: public first, then private.

    The recorded name is the key used in a run's `task_hashes`. Each file's `id` must equal
    its filename, and an id in both sets is an error, never a silent override."""
    out = [(p, f"tasks/reach/{p.name}") for p in sorted((TASKS / "reach").glob("*.yaml"))]
    priv = private_tasks_dir()
    if priv:
        out += [(p, f"{PRIVATE_PREFIX}reach/{p.name}")
                for p in sorted((priv / "reach").glob("*.yaml"))]
    seen: dict[str, str] = {}
    for p, rel in out:
        tid = (yaml.safe_load(p.read_text()) or {}).get("id")
        if tid != p.stem:
            # The id, not the filename, is what runs and reports use. A mismatch would let a
            # private file run under a public id and be hashed and filed as public.
            raise RuntimeError(f"{rel}: id {tid!r} does not match its filename {p.stem!r}")
        if p.stem in seen:
            raise RuntimeError(f"reach task {p.stem!r} is in both {seen[p.stem]} and {rel}")
        seen[p.stem] = rel
    return out


def reach_task_file(tid: str) -> tuple[Path, str] | None:
    return next(((p, rel) for p, rel in reach_task_files() if p.stem == tid), None)


def reach_ideal_file(tid: str) -> tuple[Path, str]:
    """The scripted ideal agent for a reach task, from the same set as the task."""
    found = reach_task_file(tid)
    if found and found[1].startswith(PRIVATE_PREFIX):
        return private_tasks_dir() / "reach_ideal" / f"{tid}.yaml", f"{PRIVATE_PREFIX}reach_ideal/{tid}.yaml"
    return REACH_IDEAL / f"{tid}.yaml", f"tools/reach_ideal/{tid}.yaml"

OPENROUTER_URL = "https://openrouter.ai/api/v1"

# Cost accounting: assay spend bills to one dedicated key, read from a file, so its
# usage figures stay attributable to the assay. There is deliberately no fallback to
# another key: a missing key file is an error. $OPENROUTER_API_KEY is ignored because a
# stale inherited value silently wins; point ASSAY_OPENROUTER_KEY_FILE at the file instead.
DEFAULT_KEY_FILE = Path.home() / ".config" / "model_assay" / "openrouter_key.txt"


def load_api_key() -> str:
    import re
    path = Path(os.environ.get("ASSAY_OPENROUTER_KEY_FILE") or DEFAULT_KEY_FILE).expanduser()
    if not path.exists():
        raise RuntimeError(f"OpenRouter key file not found: {path} "
                           "(set ASSAY_OPENROUTER_KEY_FILE to a file holding your sk-or- key)")
    m = re.search(r"sk-or-[A-Za-z0-9_\-]+", path.read_text())
    if not m:
        raise RuntimeError(f"no sk-or- key found in {path}")
    return m.group(0)


def load_roster() -> dict:
    """The candidate list. Edit roster.yaml rather than this file."""
    return yaml.safe_load((ROOT / "roster.yaml").read_text())


def roster_models(group: str | None = None) -> list[dict]:
    roster = load_roster()
    out = []
    for entry in roster["models"]:
        if group and group not in entry.get("groups", []):
            continue
        out.append(entry)
    return out


def roster_lane_limits(entries: list[dict]) -> dict[str, list[str]]:
    """Per-model lane restrictions.

    A roster entry may carry `lanes:` to limit what it is tested on. Used for
    baseline models whose writing and design are already known, so paying to
    re-measure them would buy nothing.
    """
    return {e["id"]: e["lanes"] for e in entries if e.get("lanes")}


# Reasoning models return silent empty content below this ceiling
# (feedback_reasoning_model_token_floor).
MAX_TOKENS_FLOOR = 16000

# 16k is a floor, not a working budget. Gemini 3.1 Pro spent 15,357 of 16,000
# tokens reasoning and was cut off before emitting a single line of code,
# scoring 0.67 on a lane it is plainly capable of. A heavy reasoning model
# needs room to think AND answer, so lanes default well above the floor.
# Cost is unaffected by the ceiling: you pay for tokens produced, not allowed.
MAX_TOKENS_DEFAULT = 48000
