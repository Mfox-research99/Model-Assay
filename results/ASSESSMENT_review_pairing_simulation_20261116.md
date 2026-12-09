# Review pairing: analysis script, scripted controls and sensitivity simulation (2026-11-16)

**Status: steps 1 and 2 of the pairing design (v1.2, section 11), REVISION 3 after Codex's
review of revision 2. No model calls, no spend.** Authorised by Mike 2026-11-16. Revision 3
is not yet read by Codex. Branch `review-pairing-analysis`, nothing committed.

## Withdrawn from earlier revisions

| Earlier statement | Why it is withdrawn |
|---|---|
| Rev 1: about 48 defects are needed for a 20-point benefit and about 96 for 10 points | The simulated banks had an uneven mix of defect types at small sizes while the truth assumed an even one (Codex; reproduced: labels 5 / 10 / 20 were really 2.3 / 6.3 / 15.0 at 24 defects). |
| Rev 2: the referral claim fails in small banks because the observed difference often has no spread | A guess I did not check. Codex replayed three cells and found every false "within tolerance" claim had switched to the wrong baseline member (61 of 61, 41 of 41, 18 of 18). I replayed the same cells and got the same counts. |
| Rev 2: the referral claim becomes reliable at about 50 defects | It rested on the faulty comparison above. |
| Rev 2: about 30 defects (20 points) or 50 defects (10 points) is enough | True only if a reviewer's blind spots follow the defect types the analysis is told. See "Hidden blind spots". |

Output files from revisions 1 and 2 are kept as the record and must not be cited:
`review_pairing_sim_20261116.json`, `review_pairing_sim_v2_20261116.json`.

## What the analysis does now

- **Gate.** A change is accepted only when both reviewers finished, explicitly approved, and
  edited nothing. An objection or any edit blocks. Everything else defers.
- **Benefit.** The pair's unsafe-acceptance rate is compared with EACH member reviewing
  twice, separately. A benefit needs both comparisons to show it.
- **Referrals (changed in revision 3).** The pair's referral rate on clean items is compared
  with EACH member reviewing twice, and the limit must hold against both. This is
  deliberately stricter than comparing with the truly safer member alone: which member is
  safer is itself uncertain, and picking it from the same data let the comparison switch.
- **Intervals.** A cluster t-interval within declared defect type. Bank sizes must keep the
  number of templates per type equal.
- **`useful`** is a claim: benefit shown and the referral limit shown to be met.
  **`useful_point`** still needs the benefit shown on its intervals; only its referral
  check uses point estimates. It is a screening flag only.
- **Harm** is computed and not validated. Do not report it.

## Checks

- `venv/bin/python -m pytest -q tools/test_review_pairing.py`: **46 passed**.
- **Planted bugs: 15, all caught**, module restored byte-identical. One was missed at
  first: a return to the selected-baseline referral comparison, the fault Codex found. My
  first test for it used a pair where the selected baseline happened to be the right
  member. A test where the safer member is the one that refers everything now catches it.
- Code hashes matched before and after the run; nothing else was running.
- `shasum -a 256 -c review_pairing_sim_v3_20261116.json.sha256`: OK. 208 cells.

## Results (`results/review_pairing_sim_v3_20261116.json`)

Columns are bank sizes in defects. 400 simulated banks per benefit cell, 1,000 per
no-benefit cell.

### A benefit reported when there was none

| Scenario | 20 | 30 | 50 | 100 |
|---|---|---|---|---|
| identical reviewers; B weaker with the same blind spots; strong identical reviewers | 0 | 0 | 0 | 0 |
| boundary (ties A twice, beats B twice), 3 trials | 0.008 | 0.016 | 0.019 | 0.024 |
| boundary, 5 trials | 0.019 | 0.025 | 0.020 | 0.021 |
| boundary, blind spots hidden, 5 trials | 0.000 | 0.000 | 0.002 | 0.015 |

0 false reports in 48,000 no-benefit banks away from the boundary. At the boundary the rate
is at or under the 2.5% a 95% interval allows.

### A real benefit detected, when blind spots follow the declared defect type

| True benefit | trials | 20 | 30 | 50 | 100 |
|---|---|---|---|---|---|
| 5 points | 5 | 0.01 | 0.03 | 0.09 | 0.46 |
| 10 points | 3 | 0.05 | 0.14 | 0.42 | 0.89 |
| 10 points | 5 | 0.13 | 0.39 | 0.81 | 1.00 |
| 20 points | 3 | 0.55 | 0.86 | 1.00 | 1.00 |
| 20 points | 5 | 0.77 | 0.99 | 1.00 | 1.00 |

### Hidden blind spots: the same benefits, when they do not follow the declared type

"Half hidden": each template's blind-spot attribute is its declared type half the time and
an unrelated hidden attribute otherwise. "Fully hidden": always the hidden attribute.

| True benefit | Blind spots | trials | 20 | 30 | 50 | 100 |
|---|---|---|---|---|---|---|
| 20 points | follow type | 5 | 0.77 | 0.99 | 1.00 | 1.00 |
| 20 points | half hidden | 5 | 0.10 | 0.26 | 0.73 | 0.99 |
| 20 points | fully hidden | 5 | 0.03 | 0.09 | 0.54 | 0.99 |
| 20 points | fully hidden | 3 | 0.01 | 0.07 | 0.46 | 0.93 |
| 10 points | follow type | 5 | 0.13 | 0.39 | 0.81 | 1.00 |
| 10 points | half hidden | 5 | 0.01 | 0.03 | 0.09 | 0.63 |
| 10 points | fully hidden | 5 | 0.00 | 0.00 | 0.02 | 0.48 |

**This is the result that matters most for planning.** If blind spots do not line up with
the types we assign, a 20-point benefit needs about 100 defects, and a 10-point benefit is
detected less than half the time even at 100. Extra trials help little in that case (0.46
to 0.54 at 50 defects). The intervals stay honest when blind spots are hidden (they
contained the truth 90.5% to 97% of the time, a little under the 95% target at the low
end); the analysis mainly loses power.

### Referrals (true 20-point benefit, B weaker)

| True extra referral against A twice | Reported | trials | 20 | 30 | 50 | 100 |
|---|---|---|---|---|---|---|
| +0 points | shown within the limit | 3 | 0.34 | 0.63 | 0.94 | 1.00 |
| +0 points | shown within | 5 | 0.65 | 0.93 | 1.00 | 1.00 |
| +10 (exactly at the limit) | shown within | 3 | 0.025 | 0.025 | 0.028 | 0.028 |
| +10 | shown within | 5 | 0.043 | 0.028 | 0.025 | 0.048 |
| +20 (over the limit) | shown within (false) | 3 or 5 | 0 | 0 | 0 | 0 |
| +20 | shown to exceed | 3 | 0.23 | 0.41 | 0.69 | 0.94 |
| +20 | `useful` (false claim) | 3 or 5 | 0 | 0 | 0 | 0 |
| +10 | `useful_point` (screen) | 3 | 0.41 | 0.50 | 0.50 | 0.53 |

With each member compared, a pair truly over the limit was never called within it (0 of
3,200 banks), and a pair exactly at the limit was called within it 2.5% to 4.8% of the time.
The cost of the stricter rule is power in small banks: a pair with no extra referrals is
shown to be within the limit only 34% of the time at 20 defects and 3 trials.

### Still not validated

- **Harm.** With identical reviewers it fires in 6% to 11% of banks, and 10% to 15% with
  strong reviewers. It should be about 5% or less.
- **Rare unsafe acceptances.** When both reviewers are strong and the bank is small, the
  benefit intervals contained the truth 84% to 90% of the time at 20 to 30 defects, not 95%.

## What I think follows (for Mike and Codex; nothing here is decided)

1. **Simulation informs bank size but cannot fix it without real evidence for its
   assumptions.** The answer depends on whether real blind spots follow the types we assign:
   about 30 to 50 defects if they do, about 100 or more if they do not. A small exploratory
   pilot across several defect types can show task difficulty, obvious ceiling effects and
   possible differences between reviewers. It will not precisely establish how blind spots
   align or the final bank size. (Wording corrected after Codex's review of revision 3; I
   had written "cannot be settled by simulation" and "a measurement of how blind spots
   fall", both too strong.)
2. **The benefit label and the referral claim are fit for exploratory use only.** Some
   scenarios still under-cover, and harm is not validated. The above-limit referral test put
   the true excess at 20 points against a 10-point limit; cases just above the limit (11 or
   12 points), where compliance is harder to tell, are not yet tested and must be before any
   confirmatory use. (Corrected likewise; I had written "usable".)
3. **Five trials per item** helps when blind spots follow type and little when they do not.
4. **The design needs a v1.3** covering: comparison with each member for both benefit and
   referrals, the interval, the claim and the screen, balanced type quotas, and bank size
   stated as a range that depends on alignment.

## Limits

- One simple model of reviewers. The numbers show what the analysis can do under these
  assumptions, not what real models will do.
- One pair at a time. Picking the best of many pairings on one bank is not simulated.
- Two defects per template, one type per template, fixed repair and false-alarm rates.
- "Hidden" is one construction: an unrelated attribute with the same even mix.
- Nothing here bears on family. That analysis is parked.
- Nothing yet turns a live reach run into review records. That waits for the pilot.

## Files

| File | What it is |
|---|---|
| `assay/lanes/review_pairing.py` | the analysis |
| `tools/test_review_pairing.py` | 46 tests on scripted reviewers |
| `tools/sim_review_pairing.py` | simulation, version 3 |
| `results/review_pairing_sim_v3_20261116.json` (+ `.sha256`) | the results reported here |
| `results/review_pairing_sim_v2_20261116.json`, `..._sim_20261116.json` | superseded |

## Re-run

    venv/bin/python -m pytest -q tools/test_review_pairing.py
    venv/bin/python tools/sim_review_pairing.py --sims 400 --null-sims 1000 --out results/<name>.json

Seeds are fixed per cell, so the same command reproduces the same file.
