"""Every run that feeds the reach report must be named in its Provenance section.

Added 2026-12-09 after review (Codex, r15): provenance iterated only the main-table
configurations, so runs whose trials appear only in the review, prompt-variant or
long-session tables were published, used, and not named. Five shipped runs were
affected (the DeepSeek-on-Morph and Gemini review rows).
"""
from pathlib import Path

from assay import report_reach as rr

ROOT = Path(__file__).resolve().parent.parent
REVIEW_ONLY = ["reach_20261102T164934Z.json", "reach_20261102T164944Z.json",
               "reach_20261102T195846Z.json", "reach_20261103T153718Z.json",
               "reach_20261103T161036Z.json"]


def _provenance(text: str) -> str:
    return text.split("## Provenance", 1)[1]


def test_every_input_run_is_in_provenance():
    paths = sorted((ROOT / "results").glob("reach_*.json"))
    prov = _provenance(rr.render(rr.collect(paths)))
    missing = [p.name for p in paths if f"`{p.name}`" not in prov]
    assert missing == []


def test_review_only_runs_are_named_with_their_section():
    paths = sorted((ROOT / "results").glob("reach_*.json"))
    prov = _provenance(rr.render(rr.collect(paths)))
    for name in REVIEW_ONLY:
        line = next(l for l in prov.splitlines() if f"`{name}`" in l)
        assert "review" in line
