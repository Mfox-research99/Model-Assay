"""Python lane: write a function to spec, graded by hidden unit tests.

The model never sees the tests. Grading is mechanical, so the ruler cannot
drift and no judge model is involved.
"""
from __future__ import annotations

import re

from ..client import Client
from .. import config
from .base import Lane, Trial, classify_call, extract_code

SYSTEM = (
    "You are a Python engineer. Reply with exactly one fenced Python code block "
    "and no prose outside it. Use only the Python 3.11 standard library. "
    "Do not include tests, examples, or a __main__ block."
)

SUMMARY = re.compile(r"(\d+) passed|(\d+) failed|(\d+) error", re.I)


COLLECTION_ERROR = re.compile(
    r"error(?:s)? during collection|ERROR test_solution\.py|INTERNALERROR", re.I
)


def _counts(output: str) -> tuple[int, int]:
    passed = failed = 0
    for m in re.finditer(r"(\d+)\s+(passed|failed|error(?:s)?)", output, re.I):
        n, kind = int(m.group(1)), m.group(2).lower()
        if kind == "passed":
            passed = n
        else:
            failed += n
    return passed, failed


def _did_not_load(output: str) -> bool:
    """The module never imported: syntax error, bad name, import failure.

    Distinct from a wrong answer, and worth separating: code that will not even
    load is a different kind of unusable from code that runs and is wrong.
    """
    return bool(COLLECTION_ERROR.search(output))


class PythonLane(Lane):
    name = "python"
    default_trials = 3

    def run_one(self, client: Client, model: str, task: dict, trial: int) -> Trial:
        from ..sandbox import Workspace

        prompt = (
            f"{task['prompt']}\n\n"
            f"Define exactly this top-level name: `{task['entrypoint']}`.\n"
            f"Put it in a module that imports cleanly with no side effects."
        )
        call = client.complete(
            model,
            [{"role": "system", "content": SYSTEM},
             {"role": "user", "content": prompt}],
            max_tokens=task.get("max_tokens", config.MAX_TOKENS_DEFAULT),
        )
        t = Trial.from_call(self.name, task["id"], model, trial, call)

        if not call.ok:
            t.failure_mode = classify_call(call)
            t.detail = {"error": call.error, "finish_reason": call.finish_reason}
            return t

        code = extract_code(call.text)
        if not code or task["entrypoint"].split("(")[0] not in code:
            # Truncation is not incapability; say which one it was.
            t.failure_mode = ("truncated_output" if call.finish_reason == "length"
                              else "no_usable_code")
            t.detail = {"head": call.text[:400]}
            return t

        with Workspace() as ws:
            ws.write("solution.py", code)
            ws.write("test_solution.py", task["tests"])
            result = ws.run_pytest(timeout=task.get("timeout", 90))

        out = result.output
        passed, failed = _counts(out)
        total = passed + failed

        collapsed = _did_not_load(out)
        if result.timed_out:
            t.failure_mode = "timeout"
        elif collapsed or total == 0:
            t.failure_mode = "import_or_syntax_error"
        elif failed:
            t.failure_mode = "wrong_answer"

        # Code that never loaded scores zero regardless of what pytest counted;
        # a collection error is not partial credit.
        t.score = 0.0 if collapsed else ((passed / total) if total else 0.0)
        t.detail = {
            "passed": passed,
            "failed": failed,
            "passed_all": bool(total and not failed),
            "tail": out[-1200:],
        }
        t.artifact = code
        return t
