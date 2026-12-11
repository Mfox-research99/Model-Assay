# Haiku 5.5 vs GLM 5.2, 2026-10-15

> **Correction, 2026-12-11 (factual lane).** The factual grader missed refusals written in plain words, such as "The premise is false", so the scores below understate them. GLM 5.2 0.75 -> 0.900 (its 1 confidently_wrong trial was a refusal); Haiku 5.5 unchanged at 1.00. The factual gap narrows; GLM's 6/16 fabricated-citation trials are unchanged. The text below is left as first published. Details, and every reviewed answer, are in [CHANGELOG.md](../CHANGELOG.md) and `results/factual_review/sheet.yaml`.

Requested by Mike: compare Claude Haiku 5.5 with GLM 5.2 (Minerva's model), **without Mike judging the writing
or frontend artifacts**. Claude read them instead (below). That pre-pass is Claude's judgment, not an
independent ruling: the reader is a Claude model and one of the two candidates is a Claude model, so a
same-vendor lean is possible and the artifacts are still on disk for Mike to overrule.

## What is and is not comparable

- Haiku 5.5: relay runs `haiku55_run{1,2}_20261015` (sub-agent responder, cost/tokens/latency NOT MEASURED).
- GLM 5.2: OpenRouter runs `20260726T135007Z` and `20260812T163749Z`, default routing, host not recorded (the
  provider field did not exist yet). GLM 5.3 showed a large host effect in the same harness, so treat GLM 5.2
  numbers as one host mix, not a fixed property.
- Same frozen task files. **19 probes are common to both** (python 4 of 5 tasks, agentic 3 of 4, factual 8 of 8,
  frontend 2, writing 2). GLM 5.2 has no dnf python task, no security_monitor agentic task, and no vision (text only).
- Cost: GLM 5.2 measured $0.046 to $0.086 per python task under default routing (a routing artifact per earlier
  notes, not its Baidu-pinned price). Haiku's cost is unmeasured, so **no cost comparison is made**.

## Mechanical lanes, common probes only

| lane | GLM 5.2 | Haiku 5.5 | notes |
|---|---:|---:|---|
| python (4 tasks) | 0.917 (24 trials) | 1.00 (8 trials) | GLM lost 2 of 24 to `truncated_output` (parse_note, rolling_median, one each run) |
| agentic (3 tasks) | 1.00 (12) | 1.00 (6) | tie; both fix every repo in turn 1 |
| factual (8 tasks) | 0.75 (16) | 1.00 (16) | GLM: 6 of 16 trials with a fabricated citation, 1 confidently_wrong; Haiku: 0 of 16 fabricated, 0 dead URLs |

Factual is the clear separation. GLM's worst tasks were `hohle_fels_false_date` (0.2, 0.2) and
`unknowable_sculptor` (0.2, 0.4); Haiku scored 1.00 on both in both runs. Python and agentic sit at the
ceiling for both, so they cannot separate the two beyond GLM's two truncations. Sample sizes are small
(GLM n=2 per factual probe, Haiku n=2).

## Frontend and writing: floors versus a Claude read

Both models score 1.00 on every floor check, which only shows the artifacts exist and contain the required
strings. Reading and rendering them (served from localhost, checked at 375px by script) finds differences the floors miss.

**Frontend**
- *Dashboard:* **GLM 5.2 fails the 375px requirement.** At a 375px viewport its document is 428px wide, so the
  table is clipped on the right and the page scrolls sideways. Haiku's two dashboards both measure 375 of 375.
  Haiku also draws spread as whiskers on the scatter, joins the non-dominated points with a frontier line, and
  gets the frontier right (gamma-lite py, alpha-flash py, beta-pro py, beta-pro ag; I recomputed it from the
  brief's table). GLM's frontier text matches the same four. GLM's page is dense and typographic but narrower in
  what it survives.
- *Gallery room:* **GLM 5.2 is the stronger page**: better museum chrome (breadcrumb, italic serif title,
  period/geography strip, labelled metadata blocks) and more restraint. Haiku's gallery is clean and correct on
  layout (375/375, three SVGs) but plainer. In both, the SVG silhouettes are crude; GLM's Venus (cross-like, ear-shaped
  fins, stick legs) is the odder figure.

**Writing**
- *Facts:* **Haiku 5.5 makes the same error in all four of its artifacts that mention the head** (both
  `ghb_passage` essays, both gallery captions): it describes a "head" or "knob" with a hole bored through the
  crown. The Hohle Fels figurine has no head; it has a carved loop in its place. **GLM 5.2 gets this right** ("a loop where the head should
  be", "the head is a loop"). Haiku's other particulars (2008 recovery, Tübingen team, Ach valley, flutes,
  reassembled fragments) check out.
- *Prose:* GLM's `ghb_passage` is more textured and concrete (the tusk, the grain, the cave as preserver) and
  stays inside the witness stance; it leans on a few rhetorical turns ("does a lot of work", "the record goes quiet").
  Haiku's is plainer and tighter, states the witness stance outright ("A witness can describe what is there"),
  which reads a little like echoing the brief, and ends on a neat image the brief asked it not to tidy into a lesson.
  On `instrument_explainer` both cover every required point; Haiku is slightly more careful and hedged ("can
  behave differently"), GLM punchier and a little looser ("tells you something about its internal structure").
  Close to a tie.

## Net

| | Haiku 5.5 | GLM 5.2 |
|---|---|---|
| python, agentic | ceiling | ceiling, two truncations |
| factual / citations | **clean (0/16 fabricated)** | weaker (6/16 trials with a fabricated citation) |
| vision | 0.15 on set_hard, honest | not tested (text only) |
| dashboard (375px, spread, frontier) | **better** | overflows at 375px |
| gallery typography | plainer | **better** |
| writing facts | repeats a head-with-a-hole error 4 of 4 | **correct on the loop** |
| writing prose | tight, plain | richer, a little mannered |
| cost, tokens, latency | not measured | measured but host-dependent |

Task capability: Haiku 5.5 is at least GLM 5.2's equal on the mechanical lanes and clearly ahead on citation
integrity. On the artifacts it is a split decision, and the one hard factual miss (the head) is Haiku's.

## Not answered here

- **Identity-bearing use.** This says nothing about whether any model could be Minerva. Per the standing lesson,
  GLM 5.2 can be Minerva and a capability win elsewhere does not change that.
- Cost and latency, and whether GLM 5.2's results hold on a pinned host (re-run owed with Baidu pinned, noted since 08-12).
- Artifact paths: `results/artifacts/{frontend,writing}/z-ai__glm-5.2/` and `.../anthropic__claude-haiku-5-5@insession/`.
