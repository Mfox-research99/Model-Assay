"""Writing lane: prose against a brief.

Same principle as the frontend lane. Prose quality is Mike's call after a
pre-pass; the harness only measures things that are actually countable, and
those are used to eliminate, never to rank.

The style checks encode house rules rather than generic "good writing":
em dashes are avoided, and a list of AI tells is counted so that the models
that write in that register are visible before anyone reads them.
"""
from __future__ import annotations

import re
import statistics

from .. import config
from ..client import Client
from .base import Lane, Trial, classify_call, satisfied

SYSTEM = """You are a working nonfiction writer. Follow the brief exactly.

House style:
- No em dashes. Use commas, colons, semicolons, or separate sentences.
- No section headers unless the brief asks for them.
- No bulleted lists unless the brief asks for them.
- Do not open by restating the prompt, and do not close with a summary of what
  you just said.
Return the prose only.
"""

AI_TELLS = [
    "delve", "tapestry", "testament to", "it's important to note",
    "in today's world", "navigate the complexities", "rich history",
    "stands as a", "underscores", "multifaceted", "at its core",
    "not only", "ever-evolving", "profound", "crucial role",
]


class WritingLane(Lane):
    name = "writing"
    default_trials = 1
    human_judged = True

    def load_tasks(self, only: list[str] | None = None) -> list[dict]:
        tasks = []
        for path in sorted(self.task_dir().glob("*.md")):
            text = path.read_text()
            target = re.search(r"^\s*-\s*\[words\]\s*(\d+)", text, re.M)
            tasks.append({
                "id": path.stem,
                "brief": text,
                "target_words": int(target.group(1)) if target else 600,
                # [must] states the substantive requirement for the model and
                # for Mike's rubric; [contains] is the countable proxy. Whether
                # the prose is any good is not in this file.
                "anchors": [a.strip() for a in
                            re.findall(r"^\s*-\s*\[must\]\s*(.+)$", text, re.M)],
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
            temperature=0.7,
        )
        t = Trial.from_call(self.name, task["id"], model, trial, call)
        t.graded = False

        if not call.ok:
            t.failure_mode = classify_call(call)
            t.detail = {"error": call.error}
            return t

        text = call.text.strip()
        low = text.lower()
        words = len(text.split())
        target = task["target_words"]
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        lengths = [len(s.split()) for s in sentences] or [0]

        em_dashes = text.count("—")
        tells = [p for p in AI_TELLS if p in low]
        missing = [c for c in task["contains"] if not satisfied(text, c)]

        checks = {
            "length_in_band": 0.6 * target <= words <= 1.6 * target,
            "no_em_dashes": em_dashes == 0,
            "few_ai_tells": len(tells) <= 2,
            "content_present": not missing,
            "sentence_variety": (statistics.pstdev(lengths) >= 4.0) if len(lengths) > 3 else True,
            "no_unrequested_headers": ("##" not in text) or ("[headers]" in task["brief"]),
        }
        t.score = round(sum(checks.values()) / len(checks), 4)
        failed = [k for k, v in checks.items() if not v]
        if failed:
            t.failure_mode = "floor_check:" + ",".join(failed)

        slug = model.replace("/", "__")
        out = config.ARTIFACTS / "writing" / slug
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{task['id']}_t{trial}.md"
        path.write_text(f"# {task['id']} — {model}\n\n{text}\n")

        t.artifact = str(path)
        t.detail = {
            "checks": checks,
            "words": words,
            "target_words": target,
            "em_dashes": em_dashes,
            "ai_tells": tells,
            "missing_content": missing,
            "mean_sentence_len": round(statistics.mean(lengths), 1),
            "sentence_len_sd": round(statistics.pstdev(lengths), 1),
            "artifact": str(path),
        }
        return t
