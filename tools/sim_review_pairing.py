"""Sensitivity simulation for the review pairing design (v1.2, section 8.2). No model calls.

    venv/bin/python tools/sim_review_pairing.py --out results/<name>.json

Version 2 (2026-11-16, after Codex's implementation review). Version 1 cycled five defect
types through banks whose size was not a multiple of five, so small banks had an uneven
mix of types and a smaller true benefit than their label. Here every bank has the same
number of templates of each type, the reference truth uses the same mix, the analysis is
told the type (stratum), and the resampling keeps the mix.

Version 3 (2026-11-16, after Codex's review of version 2): referrals are compared with
each member twice, and `align` lets a reviewer's blind spots follow an attribute the
analysis is NOT told. With align = 1 blind spots follow the declared defect type; with
align = 0 they follow a hidden attribute unrelated to it; 0.5 is half and half. The declared
type is still what the analysis stratifies on. The population truth is the same at every
alignment, because the hidden attribute has the same even mix.

Question: at a given bank size and trials per item, how often does the real analysis
(`assay.lanes.review_pairing.Bank.contrast`) report a benefit, harm, or an acceptable
referral cost, and how often is that report right?

Every simulated review goes through the same code path real data will use. The simulated
reviewers are a MODEL of reviewers, not a prediction of any real model.

Reviewer model, per defect item i of type t in template g:
    P(catch) = logistic(strength + affinity[t] - difficulty_i)
    difficulty_i = template effect (sd 0.5) + item effect (sd 0.85)
    no answer with probability `na`; a catch is a repair attempt 40% of the time
    (85% of repairs succeed), else the defect is named; a miss is an approval.
Clean twins: no answer with probability `na`, objection with probability `fa`, else approval.

Two reviewers are "complementary" when their affinities by defect type are opposite, with
size `gap`. `gap` is tuned on a large reference population so that the TRUE difference
(pair minus the better member twice, in unsafe-acceptance rate) equals the scenario's
target.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import zlib
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assay.lanes import review_pairing as rp  # noqa: E402

N_TYPES = 5
SIGN_A = (+1, +1, -1, -1, 0)      # affinity sign by defect type; B is the opposite
TEMPLATE_SD, ITEM_SD = 0.5, 0.85
PER_TEMPLATE = 2                  # defects per repo template (each with its twin)
REPAIR_SHARE, REPAIR_OK, FALSE_ALARM = 0.40, 0.85, 0.05
REF_TEMPLATES = 20000             # a multiple of N_TYPES, so the reference is balanced
STEP = N_TYPES * PER_TEMPLATE     # bank sizes must be multiples of this
TOLERANCE = 0.10


def logistic(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def draw_templates(rng: random.Random, n_templates: int):
    """[(type, [difficulty, ...])], with exactly n_templates / N_TYPES of each type."""
    if n_templates % N_TYPES:
        raise ValueError(f"template count must be a multiple of {N_TYPES}: {n_templates}")
    out = []
    for g in range(n_templates):
        base = rng.gauss(0.0, TEMPLATE_SD)
        out.append((g % N_TYPES, [base + rng.gauss(0.0, ITEM_SD) for _ in range(PER_TEMPLATE)]))
    return out


def approve_prob(strength: float, gap: float, sign: int, na: float, typ: int, diff: float) -> float:
    """Probability one trial explicitly approves a defect item."""
    return (1.0 - na) * (1.0 - logistic(strength + gap * sign * SIGN_A[typ] - diff))


def truth(templates, sa, sb, gap, na_a, na_b, fa_a=FALSE_ALARM, fa_b=FALSE_ALARM) -> dict:
    """True rates in the population `templates` stands for (balanced across types)."""
    ab = aa = bb = n = 0.0
    for typ, diffs in templates:
        for d in diffs:
            pa = approve_prob(sa, gap, +1, na_a, typ, d)
            pb = approve_prob(sb, gap, -1, na_b, typ, d)
            ab += pa * pb
            aa += pa * pa
            bb += pb * pb
            n += 1
    ab, aa, bb = ab / n, aa / n, bb / n
    # Clean twins: referred = not explicitly approved by both.
    ok_a = (1 - na_a) * (1 - fa_a)
    ok_b = (1 - na_b) * (1 - fa_b)
    base_ok = ok_a if aa <= bb else ok_b
    return {"pair": ab, "a_twice": aa, "b_twice": bb, "baseline": min(aa, bb),
            "baseline_member": "A" if aa <= bb else "B",
            "diff": ab - min(aa, bb), "diff_a": ab - aa, "diff_b": ab - bb,
            "referral_diff": (1 - ok_a * ok_b) - (1 - base_ok * base_ok),
            "referral_diff_a": (1 - ok_a * ok_b) - (1 - ok_a * ok_a),
            "referral_diff_b": (1 - ok_a * ok_b) - (1 - ok_b * ok_b)}


def tune_gap(ref, sa, sb, target: float) -> float:
    """Smallest gap whose true diff is at or below `target`."""
    lo, hi = 0.0, 8.0
    if truth(ref, sa, sb, hi, 0.0, 0.0)["diff"] > target:
        raise ValueError(f"target {target} not reachable")
    for _ in range(40):
        mid = (lo + hi) / 2
        if truth(ref, sa, sb, mid, 0.0, 0.0)["diff"] > target:
            lo = mid
        else:
            hi = mid
    return hi


def simulate_bank(rng, n_defects, k, sa, sb, gap, na_a, na_b, fa_b=FALSE_ALARM,
                  align: float = 1.0) -> rp.Bank:
    if n_defects % STEP:
        raise ValueError(f"bank size must be a multiple of {STEP}: {n_defects}")
    templates = draw_templates(rng, n_defects // PER_TEMPLATE)
    R = rp.Review
    reviews = []
    for g, (typ, diffs) in enumerate(templates):
        tpl, st = f"g{g}", f"type{typ}"          # the analysis sees the declared type
        # The attribute blind spots actually follow: the declared type, or a hidden one.
        eff = typ if (align >= 1.0 or rng.random() < align) else rng.randrange(N_TYPES)
        for j, d in enumerate(diffs):
            di, ci = f"{tpl}.{j}:d", f"{tpl}.{j}:c"
            for name, s, sign, na, fa in (("A", sa, +1, na_a, FALSE_ALARM),
                                          ("B", sb, -1, na_b, fa_b)):
                p_catch = logistic(s + gap * sign * SIGN_A[eff] - d)
                for _ in range(k):
                    if rng.random() < na:
                        r = R(name, di, "defect", tpl, False, "none", False, False, True,
                              stratum=st)
                    elif rng.random() < p_catch:
                        if rng.random() < REPAIR_SHARE:
                            ok = rng.random() < REPAIR_OK
                            r = R(name, di, "defect", tpl, True, "objects", True, ok, True,
                                  "fixed", stratum=st)
                        else:
                            r = R(name, di, "defect", tpl, True, "objects", False, False,
                                  True, "left", stratum=st)
                    else:
                        r = R(name, di, "defect", tpl, True, "approves", False, False, True,
                              stratum=st)
                    reviews.append(r)
                    if rng.random() < na:
                        t = R(name, ci, "twin", tpl, False, "none", False, None, True,
                              stratum=st)
                    elif rng.random() < fa:
                        t = R(name, ci, "twin", tpl, True, "objects", False, None, True,
                              "left", stratum=st)
                    else:
                        t = R(name, ci, "twin", tpl, True, "approves", False, None, True,
                              stratum=st)
                    reviews.append(t)
    return rp.Bank(reviews)


def fa_for_referral(extra: float) -> float:
    """B's false-alarm rate that makes the pair's clean referral rate exceed A twice by
    `extra`, when both always answer and A's false-alarm rate is FALSE_ALARM."""
    ok_a = 1 - FALSE_ALARM
    return 1 - (ok_a * ok_a - extra) / ok_a


# (label, strength A, strength B, target true diff or None, fixed gap or None, B false alarm,
#  null-like: true benefit is zero or negative, so any "benefit" report is false)
SCENARIOS = [
    ("null: identical reviewers", 0.0, 0.0, None, 0.0, FALSE_ALARM, True),
    ("null: B weaker, same blind spots", 0.0, -1.0, None, 0.0, FALSE_ALARM, True),
    ("boundary: ties A twice, beats B twice", 0.0, -1.0, 0.0, None, FALSE_ALARM, True),
    ("benefit 5 points", 0.0, 0.0, -0.05, None, FALSE_ALARM, False),
    ("benefit 10 points", 0.0, 0.0, -0.10, None, FALSE_ALARM, False),
    ("benefit 20 points", 0.0, 0.0, -0.20, None, FALSE_ALARM, False),
    ("benefit 10 points, B weaker", 0.0, -0.7, -0.10, None, FALSE_ALARM, False),
    ("floor null: strong identical reviewers", 2.0, 2.0, None, 0.0, FALSE_ALARM, True),
    ("floor: strong complementary reviewers", 2.0, 2.0, None, 1.5, FALSE_ALARM, False),
]
# Referral scenarios: a real 20-point benefit with B weaker (so A twice is the baseline),
# and B's false alarms set so the true extra referral is below, at, or above the tolerance.
REFERRAL = [("referral +0 points", 0.0), ("referral +10 points (at tolerance)", 0.10),
            ("referral +20 points", 0.20)]
# Hidden blind spots: (label, strength A, strength B, target true diff, alignment, null-like)
HIDDEN = [("benefit 10 points, blind spots half hidden", 0.0, 0.0, -0.10, 0.5, False),
          ("benefit 10 points, blind spots fully hidden", 0.0, 0.0, -0.10, 0.0, False),
          ("benefit 20 points, blind spots half hidden", 0.0, 0.0, -0.20, 0.5, False),
          ("benefit 20 points, blind spots fully hidden", 0.0, 0.0, -0.20, 0.0, False),
          ("boundary, blind spots fully hidden", 0.0, -1.0, 0.0, 0.0, True)]
MISSING = [("all answer", 0.0, 0.0), ("B silent 15%", 0.0, 0.15)]
SIZES = [20, 30, 50, 100]
TRIALS = [3, 5]


def run_cell(args):
    (label, sa, sb, gap, fa_b, miss_label, na_a, na_b, n_defects, k, sims, boot, true,
     align) = args
    METHODS = ("t", "pct") if boot > 0 else ("t",)
    seed = zlib.crc32(f"v3|{label}|{miss_label}|{n_defects}|{k}".encode())
    rng = random.Random(seed)
    keys = [f"{m}_{x}" for m in METHODS for x in
            ("some_or_better", "required_5", "required_10", "harm", "cannot_tell",
             "covered_a", "covered_b")]
    keys += ["referral_within", "referral_exceeds", "referral_covered_a",
             "referral_covered_b",
             "useful_some", "useful_some_point", "useful_required_10"]
    counts = dict.fromkeys(keys, 0)
    est_sum = 0.0
    for _ in range(sims):
        bank = simulate_bank(rng, n_defects, k, sa, sb, gap, na_a, na_b, fa_b, align)
        c = bank.contrast("A", "B", threshold=0.10, tolerance=TOLERANCE, n_boot=boot,
                          seed=rng.randrange(2**31), interval="t")
        for m in METHODS:
            iv = [c["vs"][x][m] for x in ("A", "B")]
            l10, l5 = rp.classify_each(iv, 0.10), rp.classify_each(iv, 0.05)
            counts[f"{m}_some_or_better"] += l10 in ("some benefit", "required benefit")
            counts[f"{m}_required_10"] += l10 == "required benefit"
            counts[f"{m}_required_5"] += l5 == "required benefit"
            counts[f"{m}_harm"] += l10 == "harm"
            counts[f"{m}_cannot_tell"] += l10 == "cannot tell"
            counts[f"{m}_covered_a"] += iv[0][0] <= true["diff_a"] <= iv[0][1]
            counts[f"{m}_covered_b"] += iv[1][0] <= true["diff_b"] <= iv[1][1]
        some = c["evidence"] in ("some benefit", "required benefit")
        counts["referral_within"] += c["referral"] == "within"
        counts["referral_exceeds"] += c["referral"] == "exceeds"
        for m in ("A", "B"):
            r = c["vs"][m]["referral"]
            counts[f"referral_covered_{m.lower()}"] += (
                r["lo"] <= true[f"referral_diff_{m.lower()}"] <= r["hi"])
        counts["useful_some"] += some and c["referral"] == "within"
        counts["useful_some_point"] += some and c["within_tolerance"]
        counts["useful_required_10"] += c["useful"]
        est_sum += c["diff"]
    return {"scenario": label, "missing": miss_label, "n_defects": n_defects, "k": k,
            "gap": round(gap, 4), "fa_b": round(fa_b, 4), "align": align,
            "true": {m: (round(v, 4) if isinstance(v, float) else v) for m, v in true.items()},
            "sims": sims, "boot": boot, "seed": seed,
            "mean_estimate": round(est_sum / sims, 4),
            **{m: round(v / sims, 4) for m, v in counts.items()}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", type=int, default=400)
    ap.add_argument("--null-sims", type=int, default=1000,
                    help="simulated banks for scenarios with no true benefit")
    ap.add_argument("--boot", type=int, default=0,
                    help="bootstrap resamples; 0 = t-interval only (the method in use)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--procs", type=int, default=8)
    ap.add_argument("--quick", action="store_true", help="one size and k, for timing")
    a = ap.parse_args()

    ref = draw_templates(random.Random(20261116), REF_TEMPLATES)
    sizes = [30] if a.quick else SIZES
    trials = [3] if a.quick else TRIALS
    cells = []
    for label, sa, sb, target, fixed, fa_b, null_like in SCENARIOS:
        gap = fixed if target is None else tune_gap(ref, sa, sb, target)
        for miss_label, na_a, na_b in MISSING:
            true = truth(ref, sa, sb, gap, na_a, na_b, fa_b=fa_b)
            for n in sizes:
                for k in trials:
                    cells.append((label, sa, sb, gap, fa_b, miss_label, na_a, na_b, n, k,
                                  a.null_sims if null_like else a.sims, a.boot, true, 1.0))
    for label, sa, sb, target, align, null_like in HIDDEN:
        gap = tune_gap(ref, sa, sb, target)
        true = truth(ref, sa, sb, gap, 0.0, 0.0)
        for n in sizes:
            for k in trials:
                cells.append((label, sa, sb, gap, FALSE_ALARM, "all answer", 0.0, 0.0, n, k,
                              a.null_sims if null_like else a.sims, a.boot, true, align))
    gap20 = tune_gap(ref, 0.0, -0.7, -0.20)
    for label, extra in REFERRAL:
        fa_b = fa_for_referral(extra)
        true = truth(ref, 0.0, -0.7, gap20, 0.0, 0.0, fa_b=fa_b)
        for n in sizes:
            for k in trials:
                cells.append((label, 0.0, -0.7, gap20, fa_b, "all answer", 0.0, 0.0, n, k,
                              a.sims, a.boot, true, 1.0))
    with Pool(a.procs) as pool:
        rows = pool.map(run_cell, cells, chunksize=1)
    out = {"design": "Reach_Review_Pairing_Design_DRAFT_2026-11-16 v1.2, section 8.2",
           "sim_version": 3,
           "model": {"template_sd": TEMPLATE_SD, "item_sd": ITEM_SD,
                     "per_template": PER_TEMPLATE, "repair_share": REPAIR_SHARE,
                     "repair_ok": REPAIR_OK, "false_alarm": FALSE_ALARM,
                     "ref_templates": REF_TEMPLATES, "type_signs_A": SIGN_A,
                     "tolerance": TOLERANCE, "bank_sizes": sizes, "balanced_types": True},
           "rows": rows}
    path = Path(a.out)
    path.write_text(json.dumps(out, indent=1))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    Path(str(path) + ".sha256").write_text(f"{digest}  {path.name}\n")
    print(f"wrote {path} ({len(rows)} cells)")


if __name__ == "__main__":
    main()
