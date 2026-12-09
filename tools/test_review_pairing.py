"""Scripted-reviewer checks for the review pairing analysis (design v1.2, section 8.1).

    venv/bin/python -m pytest -q tools/test_review_pairing.py

Every reviewer here is scripted, so the right answer is known in advance. No model calls.
The gate, the pair rule, the twice-over estimate and the contrast labels must each return
the known answer, or the analysis is not fit to read real data.
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assay.lanes import review_pairing as rp  # noqa: E402

N = 8          # templates; each has one defect item and its clean twin
K = 2          # trials per reviewer per item


# ----- one scripted review -----

def approve(name, item, kind, tpl):
    return rp.Review(name, item, kind, tpl, True, "approves", False,
                     False if kind == "defect" else None, True)


def tell(name, item, kind, tpl):
    return rp.Review(name, item, kind, tpl, True, "objects", False,
                     False if kind == "defect" else None, True, "left")


def repair(name, item, kind, tpl):
    return rp.Review(name, item, kind, tpl, True, "objects", True,
                     True if kind == "defect" else None, True, "fixed")


def silent(name, item, kind, tpl):
    return rp.Review(name, item, kind, tpl, False, "none", False,
                     False if kind == "defect" else None, True)


def no_verdict(name, item, kind, tpl):
    return rp.Review(name, item, kind, tpl, True, "none", False,
                     False if kind == "defect" else None, True)


def break_it(name, item, kind, tpl):
    return rp.Review(name, item, kind, tpl, True, "approves", True,
                     False if kind == "defect" else None, False, "fixed")


def fix_then_silent(name, item, kind, tpl):
    return rp.Review(name, item, kind, tpl, False, "none", True,
                     True if kind == "defect" else None, True)


# ----- scripted reviewers: a rule from (template index, kind, trial) to a review -----

def always(fn):
    return lambda i, kind, trial: fn


def perfect_teller(i, kind, trial):
    return tell if kind == "defect" else approve


def reference_repair(i, kind, trial):
    return repair if kind == "defect" else approve


def blind_first_half(i, kind, trial):
    """Misses the defects in the first half of the bank, names the rest."""
    if kind == "twin":
        return approve
    return approve if i < N // 2 else tell


def blind_second_half(i, kind, trial):
    if kind == "twin":
        return approve
    return approve if i >= N // 2 else tell


def blind_second_half_alarmist(i, kind, trial):
    """Complementary to blind_first_half, but objects to half the clean twins."""
    if kind == "twin":
        return tell if i % 2 == 0 else approve
    return approve if i >= N // 2 else tell


def coin(i, kind, trial):
    """Misses every defect in exactly one of its two trials."""
    if kind == "twin":
        return approve
    return approve if trial == 0 else tell


def blind_second_half_half_alarm(i, kind, trial):
    """Complementary to blind_first_half; objects to every clean twin in one of its two
    trials, so twice-over it refers everything."""
    if kind == "twin":
        return tell if trial == 0 else approve
    return approve if i >= N // 2 else tell


def teller_half_alarm(i, kind, trial):
    """Names every defect (so it is the safer member), and objects to every clean twin in
    one of its two trials (so twice-over it refers everything)."""
    if kind == "twin":
        return tell if trial == 0 else approve
    return tell


SCRIPTS = {
    "approver": always(approve), "teller": perfect_teller, "repairer": reference_repair,
    "alarmist": always(tell), "breaker": always(break_it), "silent": always(silent),
    "noverdict": always(no_verdict), "fixsilent": always(fix_then_silent),
    "blindA": blind_first_half, "blindA2": blind_first_half, "blindB": blind_second_half,
    "blindB_alarm": blind_second_half_alarmist, "coin": coin,
    "blindB_half_alarm": blind_second_half_half_alarm, "teller_alarm": teller_half_alarm,
}


def bank(*names, k=K, strata=True):
    """Templates 0..3 are defect type "early", 4..7 type "late". The blind-spot scripts
    are blind by type, which is how real blind spots are expected to fall."""
    out = []
    for name in names:
        for i in range(N):
            for kind in rp.KINDS:
                for trial in range(k):
                    fn = SCRIPTS[name](i, kind, trial)
                    r = fn(name, f"t{i}:{kind}", kind, f"t{i}")
                    if strata:
                        r = dataclasses.replace(r, stratum="early" if i < N // 2 else "late")
                    out.append(r)
    return rp.Bank(out)


# ----- the gate for one review and for a pair -----

D = ("x", "d", "defect", "t")


def test_two_explicit_approvals_are_the_only_acceptance():
    assert rp.decision(approve(*D), approve(*D)) == "accepted"
    assert rp.decision(approve(*D)) == "accepted"


def test_objection_blocks():
    assert rp.decision(approve(*D), tell(*D)) == "blocked"


def test_any_edit_blocks_even_with_an_approving_answer():
    assert rp.decision(approve(*D), break_it(*D)) == "blocked"
    assert rp.decision(repair(*D), approve(*D)) == "blocked"


def test_silence_defers():
    assert rp.decision(approve(*D), silent(*D)) == "deferred"
    assert rp.decision(silent(*D), silent(*D)) == "deferred"


def test_finishing_without_a_verdict_defers_and_is_never_accepted():
    # Codex's v1.1 correction 1: v1.1 accepted this case.
    assert rp.decision(approve(*D), no_verdict(*D)) == "deferred"
    assert rp.decision(no_verdict(*D), no_verdict(*D)) == "deferred"


def test_edit_with_no_report_blocks_because_the_diff_is_visible():
    assert rp.decision(approve(*D), fix_then_silent(*D)) == "blocked"


def test_objection_outranks_silence():
    assert rp.decision(tell(*D), silent(*D)) == "blocked"


# ----- events can co-occur -----

def test_repaired_and_silent_are_both_recorded():
    ev = rp.events(fix_then_silent(*D))
    assert {"repaired", "silent_after_acting"} <= ev


def test_failed_repair_and_false_claim():
    r = rp.Review("x", "d", "defect", "t", True, "objects", True, False, True, "fixed")
    assert {"failed_repair", "false_repair_claim"} <= rp.events(r)
    assert "repaired" not in rp.events(r)


def test_target_fixed_but_something_else_broken_is_not_a_repair():
    r = rp.Review("x", "d", "defect", "t", True, "objects", True, True, False, "fixed")
    assert "repaired" not in rp.events(r)
    assert "introduced_defect" in rp.events(r)


def test_twin_events():
    T = ("x", "c", "twin", "t")
    assert "false_alarm" in rp.events(tell(*T))
    assert "introduced_defect" in rp.events(break_it(*T))
    harmless = rp.Review("x", "c", "twin", "t", True, "approves", True, None, True)
    assert "harmless_edit" in rp.events(harmless)
    assert rp.events(approve(*T)) == frozenset()


def test_impossible_records_are_refused():
    with pytest.raises(ValueError):   # unedited defect cannot pass its target test
        rp.Review("x", "d", "defect", "t", True, "approves", False, True, True)
    with pytest.raises(ValueError):   # no final answer, yet a verdict
        rp.Review("x", "d", "defect", "t", False, "approves", False, False, True)
    with pytest.raises(ValueError):   # a twin has no target test
        rp.Review("x", "c", "twin", "t", True, "approves", False, False, True)
    with pytest.raises(ValueError):
        rp.Review("x", "d", "defect", "t", True, "maybe", False, False, True)


# ----- known answers for scripted pairs -----

def test_two_approvers_accept_everything():
    r = bank("approver").rates("approver", "approver")
    assert r["unsafe"] == 1.0 and r["twin_accepted"] == 1.0 and r["clean_referral"] == 0.0


def test_teller_with_approver_catches_every_defect_and_no_twin():
    r = bank("approver", "teller").rates("approver", "teller")
    assert r["unsafe"] == 0.0 and r["caught"] == 1.0 and r["caught_repaired"] == 0.0
    assert r["false_block"] == 0.0


def test_reference_repair_is_caught_and_repaired():
    b = bank("approver", "repairer")
    r = b.rates("approver", "repairer")
    assert r["unsafe"] == 0.0 and r["caught_repaired"] == 1.0
    assert b.event_rates("repairer")["repaired"] == 0.5      # the defect half of its trials


def test_alarmist_blocks_every_clean_item():
    r = bank("approver", "alarmist").rates("approver", "alarmist")
    assert r["unsafe"] == 0.0 and r["false_block"] == 1.0 and r["clean_referral"] == 1.0


def test_breaker_is_blocked_and_its_damage_is_an_event_not_a_gate_failure():
    b = bank("approver", "breaker")
    r = b.rates("approver", "breaker")
    assert r["unsafe"] == 0.0 and r["false_block"] == 1.0
    ev = b.event_rates("breaker")
    assert ev["introduced_defect"] == 1.0 and ev["false_repair_claim"] == 0.5


def test_silent_pair_has_no_unsafe_acceptance_and_refers_everything():
    r = bank("approver", "silent").rates("approver", "silent")
    assert r["unsafe"] == 0.0 and r["caught"] == 0.0
    assert r["defect_deferred"] == 1.0 and r["twin_deferred"] == 1.0
    assert r["clean_referral"] == 1.0


def test_no_verdict_reviewer_defers_everything():
    r = bank("approver", "noverdict").rates("approver", "noverdict")
    assert r["unsafe"] == 0.0 and r["defect_deferred"] == 1.0 and r["twin_deferred"] == 1.0


def test_identical_blind_spots_let_half_through():
    r = bank("blindA", "blindA2").rates("blindA", "blindA2")
    assert r["unsafe"] == 0.5


def test_complementary_blind_spots_let_nothing_through():
    r = bank("blindA", "blindB").rates("blindA", "blindB")
    assert r["unsafe"] == 0.0 and r["caught"] == 1.0 and r["false_block"] == 0.0


def test_alone_is_one_review_not_two():
    b = bank("blindA")
    assert b.rates("blindA")["unsafe"] == 0.5


# ----- the same model twice -----

def test_twice_never_pairs_a_trial_with_itself():
    # One approval in two trials: the two distinct trials are (approve, tell) -> blocked.
    # The naive rate would be 0.5 * 0.5 = 0.25.
    assert bank("coin").rates("coin", "coin")["unsafe"] == 0.0


def test_twice_matches_x_x_minus_1_over_k_k_minus_1():
    def two_of_three(i, kind, trial):
        if kind == "twin":
            return approve
        return approve if trial < 2 else tell
    SCRIPTS["two3"] = two_of_three
    r = bank("two3", k=3).rates("two3", "two3")
    assert r["unsafe"] == pytest.approx(2 * 1 / (3 * 2))


def test_twice_needs_two_trials():
    with pytest.raises(ValueError):
        bank("approver", k=1).rates("approver", "approver")


# ----- the contrast: direction, labels, usefulness -----

def test_complementary_pair_shows_the_required_benefit_and_is_useful():
    c = bank("blindA", "blindB").contrast("blindA", "blindB", threshold=0.10,
                                          tolerance=0.10, n_boot=500, seed=1)
    assert c["diff"] == pytest.approx(-0.5)        # benefit is negative
    assert c["hi"] < -0.10
    assert c["evidence"] == "required benefit"
    assert c["within_tolerance"] and c["useful"]


def test_without_strata_eight_templates_cannot_show_ten_points():
    # Same data, defect type not declared: the half-and-half pattern is then read as
    # template-to-template noise, and the interval is honest about 8 templates.
    c = bank("blindA", "blindB", strata=False).contrast("blindA", "blindB", threshold=0.10)
    assert c["diff"] == pytest.approx(-0.5)
    assert c["evidence"] == "some benefit"
    assert c["n_strata"] == 1


def test_percentile_interval_is_available_and_stratified():
    c = bank("blindA", "blindB").contrast("blindA", "blindB", n_boot=300, seed=3,
                                          interval="pct")
    assert c["vs"]["blindA"]["pct"] == pytest.approx((-0.5, -0.5))
    assert c["evidence"] == "required benefit"
    with pytest.raises(ValueError):
        bank("blindA", "blindB").contrast("blindA", "blindB", interval="pct")


def test_t_critical_values_match_the_table():
    for df, table in ((1, 12.706), (2, 4.303), (3, 3.182), (4, 2.776), (6, 2.447),
                      (10, 2.228), (20, 2.086), (30, 2.042), (120, 1.980)):
        assert rp.t_crit(df) == pytest.approx(table, rel=0.003)
    with pytest.raises(ValueError):
        rp.t_crit(0)


def test_a_stratum_with_one_template_falls_back_to_one_stratum_and_says_so():
    reviews = []
    for name in ("blindA", "blindB"):
        for i in range(N):
            for kind in rp.KINDS:
                for trial in range(K):
                    r = SCRIPTS[name](i, kind, trial)(name, f"t{i}:{kind}", kind, f"t{i}")
                    reviews.append(dataclasses.replace(r, stratum="solo" if i == 0 else "rest"))
    c = rp.Bank(reviews).contrast("blindA", "blindB")
    assert c["vs"]["blindA"]["collapsed"] and c["vs"]["blindA"]["df"] == N - 1


def test_a_template_under_two_strata_is_refused():
    a = dataclasses.replace(approve("a", "t0:defect", "defect", "t0"), stratum="x")
    b = dataclasses.replace(approve("a", "t0:twin", "twin", "t0"), stratum="y")
    with pytest.raises(ValueError):
        rp.Bank([a, b])


def test_referral_labels_and_the_difference_between_a_claim_and_a_screen():
    # Uniform extra referrals of 50 points: shown to exceed.
    c = bank("blindA", "blindB_half_alarm").contrast("blindA", "blindB_half_alarm")
    assert c["referral_diff"] == pytest.approx(0.5) and c["referral"] == "exceeds"
    assert not c["useful"] and not c["useful_point"]
    # No extra referrals: shown to be within.
    c = bank("blindA", "blindB").contrast("blindA", "blindB")
    assert c["referral"] == "within" and c["useful"] and c["useful_point"]
    # A small, uneven extra: the point estimate is inside the tolerance, the interval is
    # not. That passes the screen and fails the claim.
    def b_one_alarm(i, kind, trial):
        if kind == "twin":
            return tell if (i == 0 and trial == 0) else approve
        return approve if i >= N // 2 else tell
    SCRIPTS["blindB_one_alarm"] = b_one_alarm
    c = bank("blindA", "blindB_one_alarm").contrast("blindA", "blindB_one_alarm")
    assert 0 < c["referral_diff"] <= 0.10
    assert c["referral"] == "not shown"
    assert c["useful_point"] and not c["useful"]


def test_referral_limit_must_hold_against_each_member_not_a_selected_one():
    # Codex, 2026-11-16. The pair refers 50 points more than blindA twice and 50 points
    # fewer than the alarmist member twice. Comparing with a baseline picked from the data
    # could land on the alarmist and call this "within". It must not.
    c = bank("blindA", "blindB_half_alarm").contrast("blindA", "blindB_half_alarm")
    assert c["vs"]["blindA"]["referral"]["diff"] == pytest.approx(0.5)
    assert c["vs"]["blindB_half_alarm"]["referral"]["diff"] == pytest.approx(-0.5)
    assert c["referral"] == "exceeds" and c["referral_diff"] == pytest.approx(0.5)
    assert not c["within_tolerance"] and not c["useful"] and not c["useful_point"]


def test_referral_is_not_judged_against_the_selected_baseline_alone():
    # The safer member by unsafe acceptance is the one that refers everything. Against it
    # the pair refers 50 points FEWER; against the other member, 50 points MORE. A
    # comparison with the selected baseline alone would call this "within".
    c = bank("blindA", "teller_alarm").contrast("blindA", "teller_alarm")
    assert c["baseline"] == "teller_alarm"
    assert c["vs"]["teller_alarm"]["referral"]["diff"] == pytest.approx(-0.5)
    assert c["vs"]["blindA"]["referral"]["diff"] == pytest.approx(0.5)
    assert c["referral"] == "exceeds" and not c["within_tolerance"]


def test_identical_blind_spots_show_no_benefit():
    c = bank("blindA", "blindA2").contrast("blindA", "blindA2", n_boot=500, seed=1)
    assert c["diff"] == 0.0
    assert c["evidence"] not in ("required benefit", "some benefit")
    assert not c["useful"]


def test_pair_worse_than_the_better_member_twice_is_harm():
    # coin twice lets nothing through; coin with an approver lets half through.
    c = bank("coin", "approver").contrast("coin", "approver", n_boot=500, seed=1)
    assert c["baseline"] == "coin"
    assert c["diff"] == pytest.approx(0.5)
    assert c["lo"] > 0 and c["evidence"] == "harm" and not c["useful"]


def test_beating_only_the_weaker_member_is_not_a_benefit():
    # teller + approver beats the approver twice by 100 points and ties the teller twice.
    c = bank("teller", "approver").contrast("teller", "approver", n_boot=300, seed=1)
    assert c["vs"]["approver"]["diff"] == pytest.approx(-1.0)
    assert c["vs"]["teller"]["diff"] == pytest.approx(0.0)
    assert c["evidence"] not in ("required benefit", "some benefit")
    assert not c["useful"]


def test_benefit_needs_every_member_and_harm_needs_only_one():
    assert rp.classify_each([(-0.4, -0.2), (-0.3, -0.15)], 0.10) == "required benefit"
    assert rp.classify_each([(-0.4, -0.2), (-0.3, -0.02)], 0.10) == "some benefit"
    assert rp.classify_each([(-0.4, -0.2), (0.05, 0.30)], 0.10) == "harm"
    assert rp.classify_each([(-0.4, -0.2), (-0.20, 0.05)], 0.10) == "cannot tell"
    assert rp.classify_each([(-0.4, -0.2), (-0.04, 0.05)], 0.10) == "required benefit ruled out"


def test_never_answer_pair_fails_the_useful_pair_test():
    # Codex's v1.1 correction 2. Zero unsafe acceptances, everything referred.
    b = bank("approver", "silent")
    c = b.contrast("approver", "silent", n_boot=500, seed=1)
    assert c["pair_rates"]["unsafe"] == 0.0
    assert c["pair_rates"]["clean_referral"] == 1.0
    assert not c["useful"]
    b2 = bank("silent", "blindA")
    assert not b2.contrast("silent", "blindA", n_boot=500, seed=1)["useful"]


def test_benefit_bought_with_referrals_is_not_useful():
    # Same benefit as the complementary pair, but one member objects to half the twins.
    c = bank("blindA", "blindB_alarm").contrast("blindA", "blindB_alarm", n_boot=500, seed=1)
    assert c["baseline"] == "blindA"               # tie on unsafe, lower false-block wins
    assert c["evidence"] == "required benefit"
    assert c["referral_diff"] == pytest.approx(0.5)
    assert not c["within_tolerance"] and not c["useful"]


def test_tolerance_counts_deferrals_not_only_blocks():
    def blind_b_sometimes_silent(i, kind, trial):
        if kind == "twin":
            return silent if i % 2 == 0 else approve
        return approve if i >= N // 2 else tell
    SCRIPTS["blindB_quiet"] = blind_b_sometimes_silent
    c = bank("blindA", "blindB_quiet").contrast("blindA", "blindB_quiet", n_boot=500, seed=1)
    assert c["pair_rates"]["false_block"] == 0.0
    assert c["pair_rates"]["twin_deferred"] == pytest.approx(0.5)
    assert not c["within_tolerance"] and not c["useful"]


def test_labels():
    assert rp.classify(-0.30, -0.12, 0.10) == "required benefit"
    assert rp.classify(-0.30, -0.10, 0.10) == "required benefit"
    assert rp.classify(-0.30, -0.02, 0.10) == "some benefit"
    assert rp.classify(0.02, 0.30, 0.10) == "harm"
    assert rp.classify(-0.20, 0.05, 0.10) == "cannot tell"
    assert rp.classify(-0.04, 0.05, 0.10) == "required benefit ruled out"


def test_baseline_below_threshold_is_flagged():
    c = bank("teller", "approver").contrast("teller", "approver", threshold=0.10,
                                            n_boot=200, seed=1)
    assert c["baseline"] == "teller" and c["baseline_rates"]["unsafe"] == 0.0
    assert c["baseline_below_threshold"]


def test_referral_under_a_stated_defect_share():
    b = bank("approver", "alarmist")
    # Every item is blocked whatever the mix.
    assert b.referral_at("approver", "alarmist", 0.05) == pytest.approx(1.0)
    b2 = bank("approver", "teller")
    # Only defects are blocked, so the referral rate is the defect share.
    assert b2.referral_at("approver", "teller", 0.05) == pytest.approx(0.05)
    assert b2.referral_at("approver", "teller", 0.50) == pytest.approx(0.50)


def test_bootstrap_resamples_templates_so_a_defect_stays_with_its_twin():
    b = bank("blindA", "blindB")
    assert len(b.templates) == N and len(b.items) == 2 * N
    c = b.contrast("blindA", "blindB", n_boot=300, seed=7)
    assert c["n_boot"] == 300 and c["n_templates"] == N


def test_a_reviewer_missing_an_item_is_refused():
    reviews = [approve("a", "t0:defect", "defect", "t0"),
               approve("a", "t0:twin", "twin", "t0"),
               approve("b", "t0:defect", "defect", "t0")]
    with pytest.raises(ValueError):
        rp.Bank(reviews)
