"""The roster is what `assay run` starts from, so it has to resolve on its own.

`assay run` defaults to `--group screen`, and a group that holds nothing exits with
"no models in roster". These tests fail if the published roster stops being a working
starting point, without making a single billed call.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assay import cli, config  # noqa: E402
from assay.lanes import LANES  # noqa: E402


def _run_args(**overrides):
    """The arguments `assay run` gets when it is called with no model selection."""
    base = {"models": None, "group": ["screen"], "lanes": None}
    base.update(overrides)
    return argparse.Namespace(**base)


def test_default_group_resolves_to_models():
    ids, lane_limits = cli._resolve_models(_run_args())
    assert ids, "the default group resolved to no models; `assay run` would exit"
    assert len(ids) == len(set(ids)), "a model is listed twice in the default group"
    assert isinstance(lane_limits, dict)


def test_every_entry_carries_what_the_harness_reads():
    entries = config.roster_models()
    assert entries, "roster.yaml holds no models"
    for entry in entries:
        assert entry.get("id"), f"entry without an id: {entry!r}"
        price = entry.get("price") or []
        assert len(price) == 2, f"{entry['id']} needs [in, out] pricing"
        assert all(isinstance(p, (int, float)) for p in price)
        assert entry.get("groups"), f"{entry['id']} belongs to no group"


# `reach` is run by its own tooling (tools/run_reach.py, assay reach-report), not by
# the sweep in assay.lanes, so it is a valid roster restriction without being in LANES.
KNOWN_LANES = set(LANES) | {"reach"}


def test_groups_and_lanes_are_ones_the_code_knows():
    for entry in config.roster_models():
        for lane in entry.get("lanes") or []:
            assert lane in KNOWN_LANES, f"{entry['id']} names lane {lane!r}, which does not exist"


def test_roster_carries_no_private_commentary():
    """`note:` used to carry internal deliberation. Findings live in results/*.md."""
    offenders = [e["id"] for e in config.roster_models() if "note" in e]
    assert not offenders, f"roster notes belong in results/*.md, not here: {offenders}"


def test_screen_group_is_the_cheap_one():
    """The default group should be the cheapest paid models, so a first run costs cents.

    Zero-price models are excluded on purpose: a free endpoint can be rate-limited or
    withdrawn without notice, so it is a poor thing to make the default first run.
    """
    screen = config.roster_models(group="screen")
    paid = [e for e in config.roster_models() if sum(e["price"]) > 0]
    cheapest = sorted(paid, key=lambda e: sum(e["price"]))[: len(screen)]
    assert {e["id"] for e in screen} == {e["id"] for e in cheapest}, (
        "the screen group is no longer the cheapest paid set in the roster: "
        f"{sorted(e['id'] for e in screen)} vs {sorted(e['id'] for e in cheapest)}"
    )
