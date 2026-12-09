"""Shared lane machinery.

A lane is one capability under test. Each lane turns a task plus a model into a
Trial: a 0..1 score, the tokens and dollars it took, and a failure mode when it
went wrong. Recording the failure *mode* matters as much as the score, because
"0/4, and here are the four different ways it broke" is the diagnostic that a
bare pass rate throws away.
"""
from __future__ import annotations

import ast
import re
import unicodedata
from dataclasses import dataclass, field, asdict
from pathlib import Path

import yaml

from .. import config
from ..client import Call, Client
from .. import providers


@dataclass
class Trial:
    lane: str
    task: str
    model: str
    trial: int
    score: float           # 0..1
    graded: bool = True    # False when a human still has to judge it
    failure_mode: str = ""
    detail: dict = field(default_factory=dict)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0
    cost_known: bool = True
    latency_s: float = 0.0
    artifact: str = ""
    provider: str = ""      # host that served the call(s); 'A+B' if a multi-turn trial hit several
    quantization: str = ""  # the host's DECLARED precision (assay/providers.py); not proof of what ran

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_call(cls, lane: str, task: str, model: str, trial: int,
                  call: Call, **kw) -> "Trial":
        t = cls(lane=lane, task=task, model=model, trial=trial, score=0.0, **kw)
        t.absorb(call)
        return t

    def absorb(self, call: Call) -> None:
        """Add one call's cost to this trial. Multi-turn lanes call this repeatedly."""
        self.prompt_tokens += call.prompt_tokens
        self.completion_tokens += call.completion_tokens
        self.reasoning_tokens += call.reasoning_tokens
        self.cost_usd += call.cost_usd
        self.cost_known = self.cost_known and call.cost_known
        self.latency_s += call.latency_s
        if call.provider:
            prov = set(filter(None, self.provider.split("+"))) | {call.provider}
            self.provider = "+".join(sorted(prov))
            qs = {providers.describe(call.model, p) for p in prov}
            self.quantization = "+".join(sorted(qs))

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class Lane:
    name = "base"
    # Trials per task. Lanes whose output is judged by a human stay at 1;
    # mechanically graded lanes repeat, because one run is a sample, not a
    # measurement.
    default_trials = 3
    # A lane that produces something Mike has to read and rank.
    human_judged = False

    def task_dir(self) -> Path:
        return config.TASKS / self.name

    def load_tasks(self, only: list[str] | None = None) -> list[dict]:
        out = []
        for path in sorted(self.task_dir().glob("*.yaml")):
            task = yaml.safe_load(path.read_text())
            task.setdefault("id", path.stem)
            if only and task["id"] not in only:
                continue
            out.append(task)
        return out

    def run_one(self, client: Client, model: str, task: dict, trial: int) -> Trial:
        raise NotImplementedError


# ---------------------------------------------------------------- helpers

FENCE = re.compile(r"```(?:[a-zA-Z0-9_+-]*)\n(.*?)```", re.DOTALL)


def extract_code(text: str, language: str = "python") -> str:
    """Pull the code out of a reply, tolerating fences inside the code itself.

    A naive "first fence to next fence" match truncates any solution that
    contains a literal ``` in a string, which is exactly what a task about
    parsing markdown provokes. That produced identical syntax errors across
    every model on one task: a harness artefact masquerading as a finding.

    So several candidate extractions are tried and the first one that actually
    parses wins. This cannot launder broken code into a pass, because a
    candidate is only preferred when it compiles.
    """
    text = text or ""
    blocks = FENCE.findall(text)
    candidates: list[str] = []

    if blocks:
        candidates.append(max(blocks, key=len).strip())

    # Outermost span: first opening fence to the last closing fence.
    first = text.find("```")
    last = text.rfind("```")
    if first != -1 and last > first:
        span = text[first + 3:last]
        span = re.sub(r"^[a-zA-Z0-9_+-]*\n", "", span, count=1)
        candidates.append(span.strip())

    candidates.append(text.strip())

    if language == "python":
        for candidate in candidates:
            if not candidate:
                continue
            try:
                ast.parse(candidate)
                return candidate
            except SyntaxError:
                continue

    return next((c for c in candidates if c), "")


def classify_call(call) -> str:
    """Why did a call fail to give us something usable?

    Truncation is called out separately from incapability. A reasoning model
    that exhausts its token budget mid-thought has not failed the task, it has
    failed to finish, and scoring that as "cannot write the code" is how a
    harness ends up libelling a model.
    """
    if call.finish_reason == "length":
        return "truncated_output"
    if call.error.startswith(("HTTP", "api")):
        return "api_error"
    return "empty_output"


def extract_all_blocks(text: str) -> list[str]:
    return [b.strip() for b in FENCE.findall(text or "")]


def satisfied(text: str, spec: str) -> bool:
    """Is a `[contains]` requirement met?

    Alternatives are separated by `|` and any one of them satisfies the check,
    so a brief can accept "38,000" or "forty thousand" without pretending there
    is one right spelling. Matching is accent- and case-insensitive.
    """
    haystack = normalize(text)
    return any(normalize(alt).strip() in haystack
               for alt in spec.split("|") if alt.strip())


def keyword_hits(text: str, terms: list[str]) -> list[str]:
    low = (text or "").lower()
    return [t for t in terms if t.lower() in low]


# Letters NFKD cannot decompose because they are distinct codepoints rather
# than a base plus a mark. Without these, "Balıklıgöl" folded to "bal kl gol"
# and could never match a model writing "Balikligol".
TRANSLIT = str.maketrans({
    "ı": "i", "İ": "i", "ł": "l", "Ł": "l", "ø": "o", "Ø": "o",
    "đ": "d", "Đ": "d", "ð": "d", "Ð": "d", "þ": "th", "Þ": "th",
    "ß": "ss", "æ": "ae", "Æ": "ae", "œ": "oe", "Œ": "oe",
})


def normalize(text: str) -> str:
    """Lowercase and fold diacritics, so "Cori" matches "Çori"."""
    text = (text or "").translate(TRANSLIT)
    folded = "".join(
        c for c in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9 ]+", " ", folded.lower())
