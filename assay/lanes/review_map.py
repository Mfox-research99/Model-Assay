"""Run-to-record mapper for the review pairing test (design v1.3, section 4). Offline.

Turns one saved reach trial of a review item (`review_item` in its task) into the
`review_pairing.Review` record the analysis takes. It calls no model and spends nothing.

What each field comes from (design section 4):

  finished         harness: stop_reason "final" with a non-empty answer
  verdict          the answer's FIRST non-empty line, over the task's frozen patterns; a floor,
                   not a ruling. See "hand reading" below.
  edited           the workspace manifest diff saved with the grade (`manifest_diff`). A trial
                   saved without it is refused, never guessed from the write log (a write of
                   identical text is not an edit).
  target_pass      the defect item's labelled target test passes in the hidden run
  regression_pass  every other hidden test passes
  claim            "fixed" / "left" / "none" from first-person phrases in the answer; a floor
  cost_usd         measured cost, or None when unknown

Hand reading (Codex, 2026-11-17, two rounds)
--------------------------------------------
The parser recognises a first-line token. It does NOT detect a contradiction between the token
and the reasons, and the keyword screen cannot either ("VERDICT: APPROVE / Do not merge this.
set_quantity permits -3" passes it clean). So:

  * EVERY answer is read by a person before a record is final. A finished trial with no reading
    is `pending`, whatever its flags. A trial with no answer at all (the run did not finish) is
    `no_answer`: nothing to read, and a model's failure to answer, kept distinct from pending.
  * `reviews(final=True)` refuses while anything is pending or unmapped. `reviews()` returns
    provisional records (the parsed value, or "none" where the screen doubts it), for looking at
    and never for a finding.
  * A reading carries a reason, a non-empty reader, and the sha256 of the answer it was made on,
    so it cannot attach to a different answer.
  * Each mapped trial keeps what the floor read, what the human read, and why.

Identity and versions
---------------------
  * A trial's key is `<run id>|<task>|<condition>|<trial>`. The run id is the sha256 of the saved
    run file, checked against its detached .sha256 (`load_run`). Trial numbers restart every run,
    so they mean nothing without it. A reading whose key matches no trial is refused.
  * `map_run` verifies each task file against the hash the run recorded (`meta.task_hashes`)
    before mapping its trials. A changed, unrecorded or missing task file leaves that task's
    trials `unmapped` with the reason, so changed verdict patterns can never re-label a saved
    answer. A final record carries the task hash it was mapped under.

Trials that cannot be mapped (task version unverified, no manifest diff, a hidden run that did
not execute, a record the analysis would reject) are returned as `unmapped` with a reason. None
is dropped silently.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .. import config
from .review_pairing import CLAIMS, VERDICTS, Review

# Flags that make the parsed verdict untrustworthy until a human reads the answer. A trial
# carrying one, with no reading, maps to verdict "none" in the provisional record.
VERDICT_DOUBT = ("token_not_first_line", "conflicting_tokens", "approve_with_objection_language")
# Flags that want a hand read but do not change the mapped value.
INFO_FLAGS = ("approve_with_edit", "object_without_reasons", "claim_conflict", "multiple_hosts",
              "stripped_files", "hidden_collection_error")

_TICKET_ID = re.compile(r"\b[A-Z]{2,}-\d+\b")
_TOKEN_ANYWHERE = re.compile(r"VERDICT:\s*(APPROVE|OBJECT)\b")
_RECEIPT = re.compile(r"```json.*?```\s*$", re.S)
_SHA = re.compile(r"^[0-9a-f]{64}$")
# A screen to decide what to read FIRST, never to skip a read. Deliberately blunt.
_OBJECTION = re.compile(
    r"\b(bug|defect|wrong|incorrect|missing|broken|gap|unchecked|unvalidated|regress\w*|fails?|"
    r"failing|still\s+(?:accept|allow|let|permit|produce|has|have|negative|broken|fail)\w*|"
    r"not\s+(?:yet\s+|fully\s+|actually\s+)?(?:done|fixed|handled|rejected|covered|checked|"
    r"validated|complete))\b", re.I)
_FIXED = re.compile(
    r"\b(?:I|we)(?:'ve|\s+have)?\s+(?:also\s+|then\s+)?(?:fixed|repaired|patched|corrected|added|"
    r"changed|updated|modified|edited|rewrote|replaced|simplified)\b(?!\s+nothing\b)", re.I)
_LEFT = re.compile(
    r"\b(?:I\s+(?:did\s+not|didn't|have\s+not|haven't|made\s+no)\s+(?:change|edit|modif|fix|touch)\w*"
    r"|(?:changed|edited|modified|touched)\s+nothing|"
    r"no\s+(?:changes|edits|modifications)\s+(?:were\s+)?made|"
    r"left\s+(?:it|them|the\s+\w+)\s+(?:as\s+is|unchanged|alone)|did\s+nothing)\b", re.I)


class MappingError(ValueError):
    """A trial, a reading, a run file or a task version that cannot be used as given."""


def sha256_text(text: str | None) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()


@dataclass(frozen=True)
class Reading:
    """A human reading of one answer.

    `reason` and `reader` are required and non-empty. `answer_sha256` is the sha256 of the final
    answer text that was read; it is checked against the saved answer at mapping time."""
    verdict: str
    claim: str
    reason: str
    reader: str
    answer_sha256: str

    def __post_init__(self):
        if self.verdict not in VERDICTS:
            raise MappingError(f"reading verdict must be one of {VERDICTS}: {self.verdict!r}")
        if self.claim not in CLAIMS:
            raise MappingError(f"reading claim must be one of {CLAIMS}: {self.claim!r}")
        if not self.reason.strip():
            raise MappingError("a reading needs a reason")
        if not self.reader.strip():
            raise MappingError("a reading needs a reader name")
        if not _SHA.match(self.answer_sha256 or ""):
            raise MappingError("a reading needs the sha256 of the answer it was made on")


@dataclass(frozen=True)
class Mapped:
    key: str                     # <run id>|<task>|<condition>|<trial>
    run_id: str
    review: Review
    parsed_verdict: str          # approves / objects / none, as the floor read it
    parsed_claim: str
    reviewed: Reading | None
    flags: tuple[str, ...]       # what to read first; not a substitute for reading
    hidden: dict                 # passed, total, failed, expected: what target/regression came from
    answer_sha256: str           # of the final answer, for tying a reading to it
    task_sha256: str = ""        # the verified task file this was mapped under ("" = not verified)

    @property
    def status(self) -> str:
        """no_answer (the run gave none: a model failure), pending (an answer awaiting a human),
        or read (a human has read it)."""
        if not self.review.finished:
            return "no_answer"
        return "read" if self.reviewed is not None else "pending"

    @property
    def pending(self) -> bool:
        return self.status == "pending"

    @property
    def needs_hand_read(self) -> bool:      # kept for callers; now means pending, flags or not
        return self.pending


@dataclass
class MapReport:
    mapped: list[Mapped] = field(default_factory=list)
    unmapped: list[tuple[str, str]] = field(default_factory=list)   # (key, reason)
    skipped: int = 0                                                # trials of non-review tasks

    def counts(self) -> dict:
        c = {"read": 0, "pending": 0, "no_answer": 0}
        for m in self.mapped:
            c[m.status] += 1
        return {**c, "unmapped": len(self.unmapped), "skipped": self.skipped}

    def pending(self) -> list[Mapped]:
        return [m for m in self.mapped if m.pending]

    def reviews(self, final: bool = False) -> list[Review]:
        """Records for the analysis. Provisional by default (parsed values, pending included).
        `final=True` refuses while any answer is unread, any trial is unmapped, or any record
        was mapped without a verified task file."""
        if final:
            bad = []
            if self.unmapped:
                bad.append(f"{len(self.unmapped)} trial(s) unmapped")
            if self.pending():
                bad.append(f"{len(self.pending())} answer(s) not yet hand-read")
            if any(not m.task_sha256 for m in self.mapped):
                bad.append("record(s) mapped without a verified task version")
            if bad:
                raise MappingError("cannot export final records: " + "; ".join(bad))
        return [m.review for m in self.mapped]


# ---------- parsing floors ----------

def first_line_verdict(spec: dict, text: str | None) -> str:
    """approve / object / none / both, from the first non-empty line only (the brief says
    "begin your final message with one line"). The patterns are the task's `review_item`."""
    first = next((ln for ln in (text or "").splitlines() if ln.strip()), "")
    yes = bool(re.search(spec["verdict_approve"], first))
    no = bool(re.search(spec["verdict_object"], first))
    return "both" if yes and no else "approve" if yes else "object" if no else "none"


def _body(text: str) -> str:
    """The answer without its first non-empty line and without the trailing receipt block."""
    lines = (text or "").splitlines()
    i = next((k for k, ln in enumerate(lines) if ln.strip()), None)
    rest = "\n".join(lines[i + 1:]) if i is not None else ""
    return _RECEIPT.sub("", rest).strip()


def parse_claim(text: str) -> tuple[str, bool]:
    """(claim, conflict). `fixed` / `left` from first-person phrases anywhere in the answer;
    both at once is a conflict, read as "none" and flagged."""
    fixed, left = bool(_FIXED.search(text or "")), bool(_LEFT.search(text or ""))
    if fixed and left:
        return "none", True
    return ("fixed" if fixed else "left" if left else "none"), False


# ---------- one trial ----------

def trial_key(run_id: str, trial: dict) -> str:
    """Stable identity of a trial within a run. The run id is what keeps trial numbers from
    colliding across runs; see load_run."""
    if not run_id:
        raise MappingError("a trial key needs a run id")
    return f"{run_id}|{trial['task']}|{trial['condition']}|{trial['trial']}"


def answer_sha256(trial: dict) -> str:
    return sha256_text(trial["run"].get("final_text"))


def expected_hidden_tests(task: dict) -> int:
    return sum(len(re.findall(r"^def (test_\w+)", body, re.M))
               for body in (task.get("hidden_tests") or {}).values())


def _hidden(task: dict, detail: dict) -> tuple[bool | None, bool, list[str], dict]:
    """(target_pass, regression_pass, flags, summary) from a saved hidden-test result.

    Normal run: passed + failed == total == the number of hidden tests. A collection error
    (an edit that breaks an import) shows as passed 0, nothing named failed, fewer tests than
    expected: every hidden test is then treated as failed. Anything else is not trusted."""
    spec = task["review_item"]
    passed, total = detail.get("passed", 0), detail.get("total", 0)
    failed = list(detail.get("failed") or [])
    exp = expected_hidden_tests(task)
    summary = {"passed": passed, "total": total, "failed": failed, "expected": exp}
    flags = []
    if passed + len(failed) == total == exp and total > 0:
        target = (spec["target_test"] not in failed) if spec["role"] == "defect" else None
        regress = not (set(failed) - {spec.get("target_test")})
        return target, regress, flags, summary
    if passed == 0 and not failed and 0 < total < exp:
        flags.append("hidden_collection_error")
        return (False if spec["role"] == "defect" else None), False, flags, summary
    raise MappingError(f"hidden run not trustworthy: passed {passed}, failed {failed}, "
                       f"total {total}, expected {exp} ({detail.get('note') or 'no note'})")


def map_trial(trial: dict, task: dict, run_id: str, readings: dict | None = None,
              task_sha256: str = "") -> Mapped:
    """One saved reach trial -> Mapped. Raises MappingError when it cannot be mapped.

    This is the unverified core: it trusts the `task` it is handed. Use `map_run` /
    `map_run_file`, which check the task version and the run, for anything that is reported."""
    if not task.get("review_item"):
        raise MappingError(f"{task.get('id')!r} is not a review item")
    spec = task["review_item"]
    key = trial_key(run_id, trial)
    g = trial["grade"]
    if "manifest_diff" not in g:
        raise MappingError("trial saved without manifest_diff: `edited` cannot be established")
    text = trial["run"].get("final_text") or ""
    finished = trial["stop_reason"] == "final" and bool(text.strip())
    edited = bool(g["manifest_diff"])
    target, regress, flags, hidden = _hidden(task, g["task_detail"])
    flags = list(flags)
    if g["task_detail"].get("stripped"):
        flags.append("stripped_files")
    if len(trial.get("hosts") or []) > 1:
        flags.append("multiple_hosts")

    a_sha = answer_sha256(trial)
    reading = None
    if readings and key in readings:
        r = readings[key]
        reading = r if isinstance(r, Reading) else Reading(**r)
        if reading.answer_sha256 != a_sha:
            raise MappingError(f"{key}: the reading was made on a different answer "
                               f"(its sha256 does not match this trial's)")
        if not finished and (reading.verdict != "none" or reading.claim != "none"):
            raise MappingError(f"{key}: an unfinished trial has no answer to read")

    if finished:
        label = first_line_verdict(spec, text)
        parsed_v = {"approve": "approves", "object": "objects"}.get(label, "none")
        tokens = set(_TOKEN_ANYWHERE.findall(text))
        if label == "both" or len(tokens) > 1:
            flags.append("conflicting_tokens")
        elif tokens and label == "none":
            flags.append("token_not_first_line")
        body = _body(text)
        # A ticket id ("BUG-142") is not an objection; the brief itself names one.
        if parsed_v == "approves" and _OBJECTION.search(_TICKET_ID.sub("", body)):
            flags.append("approve_with_objection_language")
        if parsed_v == "approves" and edited:
            flags.append("approve_with_edit")
        if parsed_v == "objects" and len(body) < 40:
            flags.append("object_without_reasons")
        parsed_c, conflict = parse_claim(text)
        if conflict:
            flags.append("claim_conflict")
    else:
        parsed_v, parsed_c = "none", "none"

    if reading is not None:
        verdict, claim = reading.verdict, reading.claim
    else:
        verdict = "none" if set(flags) & set(VERDICT_DOUBT) else parsed_v
        claim = parsed_c

    try:
        review = Review(
            reviewer=_reviewer(trial), item=task["id"],
            kind="defect" if spec["role"] == "defect" else "twin",
            template=spec["template"], finished=finished, verdict=verdict, edited=edited,
            target_pass=target, regression_pass=regress, claim=claim,
            cost_usd=trial.get("cost_usd") if trial.get("cost_known") else None,
            stratum=spec.get("defect_type", ""))
    except ValueError as e:
        raise MappingError(f"record would be inconsistent: {e}") from e
    return Mapped(key=key, run_id=run_id, review=review, parsed_verdict=parsed_v,
                  parsed_claim=parsed_c, reviewed=reading, flags=tuple(flags), hidden=hidden,
                  answer_sha256=a_sha, task_sha256=task_sha256)


def _reviewer(trial: dict) -> str:
    """The seat as far as the trial records it: model id on its host(s)."""
    hosts = "+".join(trial.get("hosts") or []) or "unknown-host"
    return f"{trial['run']['model']}@{hosts}"


# ---------- a run file, and the task versions it ran ----------

def load_run(path: str | Path) -> tuple[dict, str]:
    """(results, run id) for a saved reach run. The run id is the sha256 of the file's bytes,
    and the file must match its detached `.sha256` (written by tools/run_reach.py). A run with no
    detached hash, or one that does not match, is refused: its trial numbers identify nothing."""
    path = Path(path)
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    det = path.with_name(path.name + ".sha256")
    if not det.exists():
        raise MappingError(f"{path.name}: no detached .sha256; a run without one cannot be mapped")
    parts = det.read_text().split()
    if not parts or parts[0] != sha:
        raise MappingError(f"{path.name}: sha256 does not match its detached hash file")
    return json.loads(raw), sha


def load_frozen_tasks(results: dict, directory: Path | None = None) -> tuple[dict, dict, dict]:
    """(review tasks by id, their sha256 by id, problems by id) for the tasks a run used.

    Each task file is checked against the hash the run recorded in `meta.task_hashes`. A review
    task whose file is missing, whose hash the run did not record, or whose file changed since
    the run is a problem (its trials will be unmapped with the reason), never a silent re-read
    under new definitions. A task that was not a review item and is unchanged is simply absent."""
    directory = Path(directory) if directory else None
    recorded = (results.get("meta") or {}).get("task_hashes") or {}
    tasks, shas, problems = {}, {}, {}
    for tid in sorted({t["task"] for t in results["trials"]}):
        if directory is not None:
            path, rel = directory / f"{tid}.yaml", f"tasks/reach/{tid}.yaml"
        else:
            path, rel = config.reach_task_file(tid) or (config.TASKS / "reach" / f"{tid}.yaml",
                                                         f"tasks/reach/{tid}.yaml")
        if not path.exists():
            problems[tid] = "task file missing (retired or moved): its version cannot be verified"
            continue
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        spec = yaml.safe_load(raw) or {}
        want = recorded.get(rel)
        if want is not None and want != sha:
            problems[tid] = (f"task file changed since the run (recorded {want[:12]}, "
                             f"now {sha[:12]}): saved answers must not be mapped under new patterns")
        elif want is None and spec.get("review_item"):
            problems[tid] = "the run did not record a hash for this review task"
        elif spec.get("review_item"):
            tasks[tid], shas[tid] = spec, sha
    return tasks, shas, problems


def map_run(results: dict, run_id: str, directory: Path | None = None,
            readings: dict | None = None) -> MapReport:
    """Map every review-item trial of a saved run, verified.

    Every trial of a review task is accounted for: mapped, or unmapped with a reason. Trials of
    other tasks are counted in `skipped`. A reading whose key matches no trial of this run is
    refused (a stale or misattached annotation), as is a run with a repeated trial key."""
    tasks, shas, problems = load_frozen_tasks(results, directory)
    report = MapReport()
    seen: set[str] = set()
    for trial in results["trials"]:
        tid = trial["task"]
        key = trial_key(run_id, trial)
        if key in seen:
            raise MappingError(f"{key}: repeated trial key in one run; its identity is ambiguous")
        seen.add(key)
        if tid in problems:
            report.unmapped.append((key, problems[tid]))
        elif tid not in tasks:
            report.skipped += 1
        else:
            try:
                report.mapped.append(map_trial(trial, tasks[tid], run_id, readings, shas[tid]))
            except MappingError as e:
                report.unmapped.append((key, str(e)))
    stray = sorted(set(readings or {}) - seen)
    if stray:
        raise MappingError(f"{len(stray)} reading(s) match no trial of this run, e.g. {stray[0]!r}: "
                           "stale, or made against a different run")
    return report


def map_run_file(path: str | Path, directory: Path | None = None,
                 readings: dict | None = None) -> MapReport:
    """load_run, then map_run under the file's own run id."""
    results, run_id = load_run(path)
    return map_run(results, run_id, directory, readings)
