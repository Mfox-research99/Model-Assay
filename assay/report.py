"""Turn a sweep into a Pareto report.

The question this harness answers is not "which model is best". It is "for this
kind of work, which models are not beaten on both capability and price at once".
Everything dominated on both axes can be dropped without further thought; the
frontier is the short list worth an opinion.
"""
from __future__ import annotations

from pathlib import Path

from . import config
from .runner import summarize


def pareto_front(rows: list[dict]) -> list[dict]:
    """Non-dominated on (score high, cost-per-task low)."""
    front = []
    for a in rows:
        dominated = any(
            b is not a
            and b["score_mean"] >= a["score_mean"]
            and b["cost_per_task"] <= a["cost_per_task"]
            and (b["score_mean"] > a["score_mean"] or b["cost_per_task"] < a["cost_per_task"])
            for b in rows
        )
        if not dominated:
            front.append(a)
    return sorted(front, key=lambda r: r["cost_per_task"])


LANE_NOTE = {
    "python": "Hidden unit tests. Mechanical.",
    "agentic": "Seeded broken repo, fix it across turns. Mechanical.",
    "factual": "Answer key plus live URL resolution. Mechanical.",
    "vision": "Forbidden Museum verified set. Mechanical.",
    "frontend": "Floor checks only. Ranking is Mike's after a pre-pass.",
    "writing": "Floor checks only. Ranking is Mike's after a pre-pass.",
}


def render(payload: dict) -> str:
    s = summarize(payload)
    rows = s["rows"]
    lanes = sorted({r["lane"] for r in rows})
    models = sorted({r["model"] for r in rows})

    out: list[str] = []
    out.append(f"# Model assay — run {s['run_id']}")
    out.append("")
    out.append(f"Models: {len(models)}. Lanes: {', '.join(lanes)}. "
               f"Measured spend: **${s['spent_usd']:.4f}**.")
    if payload.get("stopped_early"):
        out.append("")
        out.append(f"> Sweep stopped early: {payload['stopped_early']}")
    if payload.get("calls_without_cost_data"):
        out.append("")
        out.append(f"> {payload['calls_without_cost_data']} calls returned no cost field. "
                   "Totals below are a floor, not the true spend.")
    out.append("")

    for lane in lanes:
        lrows = [r for r in rows if r["lane"] == lane]
        judged = lrows and lrows[0]["human_judged"]
        out.append(f"## {lane}")
        out.append("")
        out.append(f"*{LANE_NOTE.get(lane, '')}*")
        out.append("")
        head = "floor" if judged else "score"
        out.append(f"| model | {head} | spread (sd) | $/task | tokens | s/call | top failure mode |")
        out.append("|---|---:|---:|---:|---:|---:|---|")
        for r in sorted(lrows, key=lambda r: -r["score_mean"]):
            modes = r["failure_modes"]
            top = max(modes, key=modes.get) if modes else "-"
            if modes:
                top = f"{top} ({modes[top]}/{r['trials']})"
            out.append(
                f"| `{r['model']}` | {r['score_mean']:.2f} | {r['score_sd']:.2f} | "
                f"${r['cost_per_task']:.4f} | {r['tokens']:,} | {r['latency_s_mean']:.1f} | {top} |"
            )
        out.append("")

        if lane == "factual":
            # The top-failure-mode column shows only the MOST COMMON mode, so a
            # less frequent fabricated citation is invisible in it. That is how
            # a model with 1 fabrication in 16 got reported as having none.
            # Fabrication is the headline metric for this lane; give it a column.
            out.append("")
            out.append("Citation integrity (fabrication is the metric that matters here):")
            out.append("")
            out.append("| model | trials with a fabricated citation | dead URLs |")
            out.append("|---|---:|---:|")
            fab = {}
            for t in payload["trials"]:
                if t["lane"] != "factual":
                    continue
                rec = fab.setdefault(t["model"], [0, 0, 0])
                rec[0] += 1
                rec[1] += 1 if t["failure_mode"] == "fabricated_citation" else 0
                rec[2] += t["detail"].get("urls_dead", 0) or 0
            for m, (n, f, d) in sorted(fab.items(), key=lambda kv: kv[1][1]):
                out.append(f"| `{m}` | {f}/{n} | {d} |")
            out.append("")

        front = pareto_front(lrows)
        names = ", ".join(f"`{r['model']}` (${r['cost_per_task']:.4f} @ {r['score_mean']:.2f})"
                          for r in front)
        out.append(f"**Frontier:** {names}")
        dominated = [r["model"] for r in lrows if r not in front]
        if dominated:
            out.append("")
            out.append(f"Dominated on both axes: {', '.join('`'+m+'`' for m in dominated)}")
        if judged:
            out.append("")
            out.append("Floor score is a filter, not a ranking. Artifacts are in "
                       "`results/artifacts/` and still need judging.")
        out.append("")

    out.append("## Cost by model, whole sweep")
    out.append("")
    out.append("| model | total $ | total tokens | lanes run |")
    out.append("|---|---:|---:|---:|")
    for m in models:
        mrows = [r for r in rows if r["model"] == m]
        out.append(f"| `{m}` | ${sum(r['cost_usd'] for r in mrows):.4f} | "
                   f"{sum(r['tokens'] for r in mrows):,} | {len(mrows)} |")
    out.append("")

    if payload.get("skipped"):
        out.append("## Not run")
        out.append("")
        out.append("| model | lane | why |")
        out.append("|---|---|---|")
        for s in payload["skipped"]:
            out.append(f"| `{s['model']}` | {s['lane']} | {s['reason']} |")
        out.append("")

    unstable = [r for r in rows if r["score_sd"] >= 0.20 and r["trials"] > 1]
    if unstable:
        out.append("## Instability watch")
        out.append("")
        out.append("Wide spread across trials on the same task. Cheap and erratic is "
                   "usually worse than dearer and predictable, because you cannot "
                   "build a workaround for a model that is wrong only sometimes.")
        out.append("")
        for r in sorted(unstable, key=lambda r: -r["score_sd"]):
            out.append(f"- `{r['model']}` / {r['lane']}: sd {r['score_sd']:.2f} "
                       f"(range {r['score_min']:.2f} to {r['score_max']:.2f})")
        out.append("")

    return "\n".join(out)


def write_report(payload: dict) -> Path:
    path = config.RESULTS / f"report_{payload['run_id']}.md"
    path.write_text(render(payload))
    return path
