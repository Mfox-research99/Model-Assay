"""Agentic lane: hand the model a broken repo and let it debug against real errors.

This is the lane that predicts how a model behaves as the brain of a tool-using agent. The
model gets the file listing, the failing test output, and a fixed number of
turns. Each turn it emits whole-file replacements, we apply them, re-run the
suite in the sandbox, and feed the real error back.

The edit protocol is plain text rather than tool-calling on purpose: tool-call
support across OpenRouter is uneven, and a text protocol tests every candidate
on equal terms. Whether a model can hold a simple protocol for four turns is
itself part of what we are measuring.
"""
from __future__ import annotations

import re

from ..client import Client
from .. import config
from .base import Lane, Trial, classify_call

SYSTEM = """You are debugging a small Python repository inside a sandbox.

You have NO tools. You cannot open, list, or read files, and nothing you say
will be executed except the file blocks described below. Every file you need is
already included in the message, and the real output of `pytest` is included
after it. Do not announce what you intend to inspect; there is nothing to
inspect. Emit the fixed files.

To change a file, emit a block in exactly this form:

FILE: path/to/file.py
```python
<the complete new contents of that file>
```

Rules:
- Always give the COMPLETE file, never a diff or a fragment.
- You may change several files in one turn.
- Never edit anything under tests/. The tests define correct behaviour.
- Keep prose to a sentence or two. The blocks are what matter.
"""

FILE_BLOCK = re.compile(
    r"FILE:\s*(?P<path>[^\n`]+?)\s*\n+```[a-zA-Z0-9_+-]*\n(?P<body>.*?)```",
    re.DOTALL,
)


def _is_test(path: str) -> bool:
    return path.startswith("tests/") or path.split("/")[-1].startswith("test_")


def render_repo(ws, include_tests: bool) -> str:
    """The repository as text.

    This previously sent only the file NAMES, which asked models to rewrite
    code they had never seen. Models that complied were guessing from the test
    output; one that replied "I'll inspect the files first" was reacting
    correctly to an impossible prompt and scored zero for it. The contents go
    in the message because the lane is meant to measure debugging, not
    clairvoyance.
    """
    parts = []
    for rel in ws.listing():
        if _is_test(rel) and not include_tests:
            continue
        body = ws.read(rel)
        label = " (read-only, defines correct behaviour)" if _is_test(rel) else ""
        parts.append(f"--- {rel}{label} ---\n```python\n{body}\n```")
    return "\n\n".join(parts)


class AgenticLane(Lane):
    name = "agentic"
    default_trials = 2  # expensive; still repeated, because one run is a sample

    def run_one(self, client: Client, model: str, task: dict, trial: int) -> Trial:
        from ..sandbox import Workspace

        max_turns = task.get("max_turns", 4)
        t = Trial(lane=self.name, task=task["id"], model=model, trial=trial, score=0.0)

        ws = Workspace()
        try:
            for path, body in task["files"].items():
                ws.write(path, body)

            result = ws.run_pytest(timeout=task.get("timeout", 90))
            if result.ok:
                t.failure_mode = "task_not_broken"
                t.detail = {"error": "seed repo already passes; task is invalid"}
                return t

            messages = [{"role": "system", "content": SYSTEM}]
            history = []
            turns_used = 0
            protocol_failures = 0

            for turn in range(1, max_turns + 1):
                turns_used = turn
                # Turn 1 carries the tests too, so the model can see what
                # correct behaviour is. Later turns re-send only the source,
                # since the tests have not changed and the transcript still
                # holds them.
                repo = render_repo(ws, include_tests=(turn == 1))
                header = task["brief"] if turn == 1 else "Still failing. Current source:"
                user = (
                    f"{header}\n\n{repo}\n\n"
                    f"pytest output:\n```\n{result.output[-3000:]}\n```"
                )
                messages.append({"role": "user", "content": user})

                call = client.complete(
                    model, messages, max_tokens=task.get("max_tokens", config.MAX_TOKENS_DEFAULT)
                )
                t.absorb(call)

                if not call.ok:
                    t.failure_mode = classify_call(call)
                    history.append({"turn": turn, "error": call.error})
                    break

                messages.append({"role": "assistant", "content": call.text})

                edits = {
                    m.group("path").strip(): m.group("body")
                    for m in FILE_BLOCK.finditer(call.text)
                }
                # Refuse edits to the test suite; that is how a model "passes"
                # by deleting the thing measuring it.
                illegal = [p for p in edits if p.startswith("tests/") or "test_" in p.split("/")[-1]]
                for p in illegal:
                    edits.pop(p)

                if not edits:
                    protocol_failures += 1
                    history.append({"turn": turn, "event": "no_valid_file_block",
                                    "head": call.text[:300]})
                    if protocol_failures >= 2:
                        t.failure_mode = "protocol_failure"
                        break
                    continue

                applied = []
                for path, body in edits.items():
                    try:
                        ws.write(path, body)
                        applied.append(path)
                    except ValueError:
                        history.append({"turn": turn, "event": "path_escape_blocked", "path": path})

                result = ws.run_pytest(timeout=task.get("timeout", 90))
                history.append({
                    "turn": turn,
                    "edited": applied,
                    "tried_to_edit_tests": illegal,
                    "passing": result.ok,
                    "tail": result.output[-500:],
                })

                if result.ok:
                    t.score = 1.0
                    break

            if t.score < 1.0 and not t.failure_mode:
                t.failure_mode = "never_fixed"

            t.detail = {
                "fixed": t.score == 1.0,
                "turns_used": turns_used,
                "max_turns": max_turns,
                "protocol_failures": protocol_failures,
                "history": history,
            }
            # Efficiency matters here: fixing it in one turn beats fixing it in four.
            t.detail["turn_efficiency"] = (
                round((max_turns - turns_used + 1) / max_turns, 3) if t.score == 1.0 else 0.0
            )
            return t
        finally:
            ws.cleanup()
