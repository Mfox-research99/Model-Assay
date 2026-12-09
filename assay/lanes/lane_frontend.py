"""Frontend lane: build a page from a brief.

Design quality is not machine-gradable, so this lane does not pretend to grade
it. It runs mechanical floor checks (self-contained, responsive, themed, brief
requirements present) and writes the HTML to results/artifacts/frontend/ for a
pre-pass and then Mike's ranking.

The floor checks exist to eliminate candidates cheaply. Anything that ships an
external CDN script or ignores half the brief does not need a human look.
"""
from __future__ import annotations

import re

from .. import config
from ..client import Client
from .base import Lane, Trial, classify_call, extract_code, satisfied

SYSTEM = """You are a frontend engineer with a strong visual eye.

Return ONE fenced html block containing a complete, self-contained document.

Hard requirements:
- Everything inline. No CDN scripts, no external stylesheets, no remote fonts
  or images. Assets must be inline SVG or data URIs.
- Responsive down to 375px wide with no horizontal page scroll.
- Works in both light and dark theme via prefers-color-scheme.
- Real content, not lorem ipsum.
No prose outside the code block.
"""

EXTERNAL = re.compile(
    r"""<(?:script|link|img)[^>]+(?:src|href)\s*=\s*["'](?!data:|#|\s*$)(https?:)?//""",
    re.I,
)


class FrontendLane(Lane):
    name = "frontend"
    default_trials = 1
    human_judged = True

    def load_tasks(self, only: list[str] | None = None) -> list[dict]:
        tasks = []
        for path in sorted(self.task_dir().glob("*.md")):
            text = path.read_text()
            tasks.append({
                "id": path.stem,
                "brief": text,
                # [req] lines are for the model and for Mike's rubric. Only
                # [contains] lines are checked mechanically, because "looks
                # like a museum" is not something a regex can adjudicate.
                "requirements": [r.strip() for r in
                                 re.findall(r"^\s*-\s*\[req\]\s*(.+)$", text, re.M)],
                "contains": [c.strip() for c in
                             re.findall(r"^\s*-\s*\[contains\]\s*(.+)$", text, re.M)],
            })
        if only:
            tasks = [t for t in tasks if t["id"] in only]
        return tasks

    def run_one(self, client: Client, model: str, task: dict, trial: int) -> Trial:
        call = client.complete(
            model,
            [{"role": "system", "content": SYSTEM},
             {"role": "user", "content": task["brief"]}],
            max_tokens=task.get("max_tokens", config.MAX_TOKENS_DEFAULT),
            temperature=0.4,
        )
        t = Trial.from_call(self.name, task["id"], model, trial, call)
        t.graded = False

        if not call.ok:
            t.failure_mode = classify_call(call)
            t.detail = {"error": call.error}
            return t

        html = extract_code(call.text, language="html")
        if "<" not in html or "html" not in html.lower():
            t.failure_mode = "no_html"
            t.detail = {"head": call.text[:400]}
            return t

        low = html.lower()
        checks = {
            "has_doctype_or_html": "<html" in low or "<!doctype" in low,
            "self_contained": not EXTERNAL.search(html),
            "responsive": "@media" in low or "minmax(" in low or "flex-wrap" in low,
            "dark_mode": "prefers-color-scheme" in low,
            "no_lorem": "lorem ipsum" not in low,
            "content_present": all(satisfied(html, c) for c in task["contains"]),
        }
        t.score = round(sum(checks.values()) / len(checks), 4)
        failed = [k for k, v in checks.items() if not v]
        if failed:
            t.failure_mode = "floor_check:" + ",".join(failed)

        slug = model.replace("/", "__")
        out = config.ARTIFACTS / "frontend" / slug
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{task['id']}_t{trial}.html"
        path.write_text(html)

        t.artifact = str(path)
        t.detail = {"checks": checks, "bytes": len(html), "artifact": str(path)}
        return t
