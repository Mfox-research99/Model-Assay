"""Hand-reading workflow for the review pairing test (design v1.3, section 4). Offline.

`review_map` leaves every finished answer `pending` until a person has read it. This module is
the people-facing half: it writes the sheets a reader fills in, loads and validates what they
wrote, draws the second reader's sample, and reports where two readers (or the automatic floor
and a reader) disagree. It calls no model and spends nothing.

The reading is blind. A sheet carries each answer's text and an opaque id, and nothing else:
no model, host, item, condition, role (defect or clean twin), edit record, test result, or what
the floor parsed. Order is by opaque id, which is unrelated to any of those. The rubric
(`docs/review_reading_rubric_v1.md`) is frozen by a detached sha256; a sheet records the hash it
was exported under and the loader refuses a sheet whose hash differs from the verified file.

What is checked when readings are loaded (every refusal is a `ReadingError`, never a skip):

  * the sheet is a reading sheet, of the expected role, for THIS run, under THIS rubric;
  * the reader is named; every id matches a finished trial of the run; no id is read twice;
  * the sheet's recorded answer hash matches the answer saved in the run;
  * a filled entry has verdict, claim, quote and reason; the quote is a verbatim substring of
    the answer (quote, don't label); a half-filled entry is refused;
  * an entry with no verdict is `unread`: it keeps its record pending, and is counted.

Second reader: sampled after the first reader has finished, stratified by (item, model, gate
decision under the first reading), drawn by a seeded generator so it can be reproduced. The
second reader's file never enters the records. `compare` reports disagreements with both
readings and refuses a second reader who is also a first reader. Nothing is rescored.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

from .. import config
from .review_map import MapReport, MappingError, Reading, answer_sha256, trial_key
from .review_pairing import CLAIMS, VERDICTS, decision

FORMAT = "review_reading_sheet_v1"
RUBRIC = "review_reading_rubric_v1.md"
ROLES = ("primary", "second")


class ReadingError(ValueError):
    """A sheet or a reading that cannot be used as given."""


# ---------- the frozen rubric ----------

def rubric_sha256(directory: Path | None = None) -> str:
    """sha256 of the rubric file, verified against its detached `.sha256` (written by shasum).
    A missing, unhashed or altered rubric is refused: the rubric is the ruler."""
    d = Path(directory) if directory else config.ROOT / "docs"
    path = d / RUBRIC
    det = d / (RUBRIC + ".sha256")
    if not path.exists() or not det.exists():
        raise ReadingError(f"{RUBRIC} or its detached .sha256 is missing in {d}")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    parts = det.read_text().split()
    if not parts or parts[0] != sha:
        raise ReadingError(f"{RUBRIC} does not match its detached hash: the rubric was edited. "
                           "A change is a new version (a new file), never an edit")
    return sha


# ---------- identity ----------

def blind_id(key: str) -> str:
    """An opaque id for a trial key. Deterministic (the same answer has the same id on every
    sheet of the run), and unrelated to task, model, condition or trial number."""
    return "R" + hashlib.sha256(f"blind|{key}".encode()).hexdigest()[:10]


def _trials_by_blind_id(results: dict, run_id: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for t in results["trials"]:
        bid = blind_id(trial_key(run_id, t))
        if bid in out:
            raise ReadingError(f"blind id collision on {bid}")
        out[bid] = t
    return out


def _finished(trial: dict) -> bool:
    return trial["stop_reason"] == "final" and bool((trial["run"].get("final_text") or "").strip())


def _norm(s: str) -> str:
    return " ".join((s or "").split())


# ---------- the sheet ----------

def export_sheet(report: MapReport, results: dict, run_id: str, *, role: str = "primary",
                 keys: list[str] | None = None, plan: dict | None = None,
                 docs_dir: Path | None = None) -> dict:
    """The blind reading sheet.

    primary: every finished answer still `pending` (a re-export after part of a first reading
    lists only what is left). second: exactly `keys` (from `plan_second_sample`), which must all
    have been read by the first reader."""
    if role not in ROLES:
        raise ReadingError(f"role must be one of {ROLES}")
    by_key = {trial_key(run_id, t): t for t in results["trials"]}
    if role == "primary":
        if keys is not None:
            raise ReadingError("a primary sheet lists the pending answers; it takes no key list")
        chosen = [m.key for m in report.pending()]
    else:
        if not keys:
            raise ReadingError("a second sheet needs the sampled keys")
        status = {m.key: m.status for m in report.mapped}
        bad = [k for k in keys if status.get(k) != "read"]
        if bad:
            raise ReadingError(f"{len(bad)} sampled key(s) are not first-read answers, e.g. {bad[0]!r}")
        chosen = list(keys)
    entries = []
    for k in chosen:
        trial = by_key[k]
        entries.append({"id": blind_id(k), "answer_sha256": answer_sha256(trial),
                        "answer": trial["run"].get("final_text") or "",
                        "verdict": None, "claim": None, "quote": "", "reason": ""})
    entries.sort(key=lambda e: e["id"])
    ids = [e["id"] for e in entries]
    if len(set(ids)) != len(ids):
        raise ReadingError("blind id collision in export")
    sheet = {"format": FORMAT, "role": role, "run_id": run_id,
             "rubric": {"file": RUBRIC, "sha256": rubric_sha256(docs_dir)},
             "reader": "", "count": len(entries)}
    if plan:
        sheet["sample_plan"] = plan
    sheet["instructions"] = (
        f"Read docs/{RUBRIC}. Fill verdict (approves/objects/none), claim (fixed/left/none), "
        "quote (verbatim from the answer) and reason for each entry, and put your name in "
        "`reader`. Leave verdict empty to leave an answer unread. Do not edit id, answer or "
        "answer_sha256.")
    sheet["entries"] = entries
    return sheet


class _Dumper(yaml.SafeDumper):
    pass


def _str(dumper, data):
    return dumper.represent_scalar("tag:yaml.org,2002:str", data,
                                   style="|" if "\n" in data else None)


_Dumper.add_representer(str, _str)


def dump_sheet(sheet: dict, path: str | Path) -> None:
    Path(path).write_text(yaml.dump(sheet, Dumper=_Dumper, sort_keys=False, allow_unicode=True,
                                    width=10_000))


def read_sheet_file(path: str | Path) -> dict:
    try:
        data = yaml.safe_load(Path(path).read_text())
    except yaml.YAMLError as e:
        raise ReadingError(f"{path}: not valid YAML: {e}") from e
    if not isinstance(data, dict):
        raise ReadingError(f"{path}: not a reading sheet")
    return data


# ---------- loading readings ----------

@dataclass
class LoadResult:
    readings: dict[str, Reading] = field(default_factory=dict)     # trial key -> Reading
    unread: list[str] = field(default_factory=list)                # blind ids left unread
    readers: set[str] = field(default_factory=set)
    sheets: int = 0
    quotes: dict[str, str] = field(default_factory=dict)           # trial key -> verbatim quote


def load_readings(sheets: list, results: dict, run_id: str, *, role: str = "primary",
                  docs_dir: Path | None = None) -> LoadResult:
    """Validate filled sheets (paths or dicts) against the run, and return the readings.

    The readings it returns are exactly the `readings=` argument `review_map.map_run` takes."""
    if role not in ROLES:
        raise ReadingError(f"role must be one of {ROLES}")
    rubric = rubric_sha256(docs_dir)
    by_id = _trials_by_blind_id(results, run_id)
    out, seen = LoadResult(), set()
    for src in sheets:
        sheet = src if isinstance(src, dict) else read_sheet_file(src)
        name = "sheet" if isinstance(src, dict) else Path(src).name
        if sheet.get("format") != FORMAT:
            raise ReadingError(f"{name}: not a {FORMAT}")
        if sheet.get("role") != role:
            raise ReadingError(f"{name}: role is {sheet.get('role')!r}, expected {role!r}")
        if sheet.get("run_id") != run_id:
            raise ReadingError(f"{name}: made for a different run")
        if (sheet.get("rubric") or {}).get("sha256") != rubric:
            raise ReadingError(f"{name}: exported under a different rubric than the frozen one")
        reader = sheet.get("reader")
        if not isinstance(reader, str) or not reader.strip():
            raise ReadingError(f"{name}: name the reader in `reader`")
        reader = reader.strip()
        out.sheets += 1
        out.readers.add(reader)
        for e in sheet.get("entries") or []:
            _load_entry(e, name, reader, by_id, run_id, seen, out)
    return out


def _load_entry(e: dict, name: str, reader: str, by_id: dict, run_id: str, seen: set,
                out: LoadResult) -> None:
    bid = e.get("id")
    if bid not in by_id:
        raise ReadingError(f"{name}: entry {bid!r} matches no trial of this run")
    if bid in seen:
        raise ReadingError(f"{name}: {bid} is read more than once")
    seen.add(bid)
    trial = by_id[bid]
    if not _finished(trial):
        raise ReadingError(f"{name}: {bid} has no answer to read (the run did not finish)")
    if e.get("answer_sha256") != answer_sha256(trial):
        raise ReadingError(f"{name}: {bid} records a different answer than the run saved")
    # The hash on the sheet is a copy. The text the reader actually saw is checked too: a sheet whose
    # displayed answer was swapped (hash kept) would carry a reading of words the model never wrote.
    # Whitespace is not significant (a YAML round trip may re-flow it); the words are.
    if _norm(e.get("answer")) != _norm(trial["run"].get("final_text")):
        raise ReadingError(f"{name}: {bid} shows a different answer than the run saved")
    verdict, claim = e.get("verdict"), e.get("claim")
    quote, reason = e.get("quote") or "", e.get("reason") or ""
    if verdict in (None, ""):
        if claim not in (None, "") or quote.strip() or reason.strip():
            raise ReadingError(f"{name}: {bid} is part filled (no verdict). "
                               "Fill it all or leave it all empty")
        out.unread.append(bid)
        return
    if verdict not in VERDICTS or claim not in CLAIMS:
        raise ReadingError(f"{name}: {bid} verdict {verdict!r} / claim {claim!r} must be one of "
                           f"{VERDICTS} / {CLAIMS}")
    if not quote.strip() or not reason.strip():
        raise ReadingError(f"{name}: {bid} needs a verbatim quote and a reason")
    if _norm(quote) not in _norm(trial["run"].get("final_text")):
        raise ReadingError(f"{name}: {bid} quote is not in the answer (quote verbatim, do not "
                           "paraphrase)")
    key = trial_key(run_id, trial)
    try:
        out.readings[key] = Reading(verdict, claim, f'{reason.strip()} | quote: "{_norm(quote)}"',
                                    reader, answer_sha256(trial))
    except MappingError as ex:
        raise ReadingError(f"{name}: {bid}: {ex}") from ex
    out.quotes[key] = _norm(quote)


# ---------- second reader sample ----------

def readings_digest(readings: dict[str, Reading]) -> str:
    """sha256 of a complete set of first readings: every key with its verdict, claim, reader,
    reason (which carries the quote) and the answer hash it was made on. Recorded on the second
    sheet at the time of sampling, so a first reading cannot be changed after the second reader's
    answers are seen without the change being refused."""
    snap = [[k, r.verdict, r.claim, r.reader, r.reason, r.answer_sha256]
            for k, r in sorted(readings.items())]
    return hashlib.sha256(json.dumps(snap).encode()).hexdigest()


@dataclass
class SamplePlan:
    keys: list[str]
    strata: dict[str, dict]      # stratum label -> {"n": population, "k": sampled}
    frac: float
    min_per_stratum: int
    seed: str
    first_readings_sha256: str = ""   # digest of ALL first readings when the sample was drawn

    def as_header(self) -> dict:
        """What goes on the second reader's sheet: the parameters and a digest of the plan. The
        strata (item, model, gate decision) stay off the sheet: they would unblind the reader."""
        digest = hashlib.sha256(json.dumps([self.keys, self.strata], sort_keys=True).encode()).hexdigest()
        return {"frac": self.frac, "min_per_stratum": self.min_per_stratum, "seed": self.seed,
                "sampled": len(self.keys), "plan_sha256": digest,
                "first_readings_sha256": self.first_readings_sha256}


def plan_second_sample(report: MapReport, run_id: str, *, frac: float = 0.25,
                       min_per_stratum: int = 1, seed: str = "") -> SamplePlan:
    """Which first-read answers a second reader reads. Stratified by (item, model, gate decision
    under the first reading): each stratum gets ceil(frac * n), at least `min_per_stratum` (all of
    it when smaller). Drawn by a generator seeded from the run id, the seed and the stratum, so
    the plan is reproducible. It refuses until the first reader has finished, because the gate
    decision depends on the first reading. Trials with no answer are not sampled."""
    if not 0 < frac <= 1 or min_per_stratum < 1:
        raise ReadingError("frac must be in (0, 1] and min_per_stratum at least 1")
    if report.pending():
        raise ReadingError(f"{len(report.pending())} answer(s) are not yet first-read: the sample "
                           "is stratified on the first reading, so it waits for it")
    strata: dict[str, list[str]] = {}
    for m in report.mapped:
        if m.status != "read":
            continue
        label = f"{m.review.item} | {m.review.reviewer} | {decision(m.review)}"
        strata.setdefault(label, []).append(m.key)
    if not strata:
        raise ReadingError("nothing has been first-read, so there is nothing to sample")
    keys, summary = [], {}
    for label in sorted(strata):
        pool = sorted(strata[label])
        k = min(len(pool), max(min_per_stratum, math.ceil(frac * len(pool))))
        rng = random.Random(int(hashlib.sha256(f"{run_id}|{seed}|{label}".encode()).hexdigest(), 16))
        keys += rng.sample(pool, k)
        summary[label] = {"n": len(pool), "k": k}
    snapshot = {m.key: m.reviewed for m in report.mapped if m.reviewed is not None}
    return SamplePlan(sorted(keys), summary, frac, min_per_stratum, seed, readings_digest(snapshot))


def recompute_plan(report: MapReport, run_id: str, sheets: list) -> SamplePlan:
    """The sample a second sheet was drawn with, recomputed from its header and the current first
    readings. It must reproduce the strata recorded on the sheet; if it does not, the first
    readings changed after the sample was drawn and the second reading no longer belongs to it."""
    plans = []
    for src in sheets:
        sheet = src if isinstance(src, dict) else read_sheet_file(src)
        if sheet.get("role") != "second" or not sheet.get("sample_plan"):
            raise ReadingError("not a second-reader sheet with a recorded sample plan")
        plans.append(sheet["sample_plan"])
    if any(p != plans[0] for p in plans):
        raise ReadingError("the second sheets were drawn under different sample plans")
    h = plans[0]
    plan = plan_second_sample(report, run_id, frac=h["frac"], min_per_stratum=h["min_per_stratum"],
                              seed=h["seed"])
    if plan.first_readings_sha256 != h.get("first_readings_sha256"):
        raise ReadingError("the first readings changed since the second sheet was drawn "
                           "(their digest no longer matches): a first reading may not be revised "
                           "after sampling")
    if plan.as_header() != h:
        raise ReadingError("the sample plan no longer reproduces: the first readings changed since "
                           "the second sheet was drawn")
    return plan


# ---------- reporting disagreement ----------

@dataclass
class Agreement:
    compared: int
    sampled: int
    verdict_disagree: list[dict]
    claim_disagree: list[dict]
    approval_status_disagree: list[dict]   # one reader approves, the other does not
    decision_changing: list[dict]          # the gate decision itself differs (uses edited/finished)
    unread_by_second: int

    def summary(self) -> dict:
        n = self.compared
        return {"sampled": self.sampled, "compared": n, "unread_by_second": self.unread_by_second,
                "verdict_agree": n - len(self.verdict_disagree),
                "claim_agree": n - len(self.claim_disagree),
                "approval_status_disagreements": len(self.approval_status_disagree),
                "decision_changing_disagreements": len(self.decision_changing)}


def _decisions(review, a: Reading, b: Reading) -> tuple[str, str]:
    """The gate decision for this review under each reader's verdict, with the mechanical fields
    (finished, edited) held as the harness recorded them. An edit blocks whatever either reader
    thinks, so an approve/object disagreement on an edited review changes nothing."""
    return (decision(replace(review, verdict=a.verdict)), decision(replace(review, verdict=b.verdict)))


def _row(key: str, a: Reading, b: Reading, d: tuple[str, str]) -> dict:
    return {"key": key, "id": blind_id(key),
            "first": {"verdict": a.verdict, "claim": a.claim, "reader": a.reader, "why": a.reason},
            "second": {"verdict": b.verdict, "claim": b.claim, "reader": b.reader, "why": b.reason},
            "decision": {"first": d[0], "second": d[1]}}


def compare(report: MapReport, second: dict[str, Reading], sampled_keys: list[str], *,
            first_readings_sha256: str) -> Agreement:
    """Report where a second reader disagrees with the first. Reports only: neither reading is
    changed, and the first reading is what the records use.

    The first readings are taken from `report` and must match `first_readings_sha256`, the digest
    recorded when the sample was drawn (a first reading cannot be revised after the fact). The
    second reader must be a different person from every first reader and may read only sampled,
    first-read answers. `decision_changing` counts only disagreements that change the gate
    decision, using the recorded mechanical fields; `approval_status_disagree` is the weaker
    measure (approves versus not), which an edit can make moot."""
    by_key = {m.key: m for m in report.mapped}
    first = {k: m.reviewed for k, m in by_key.items() if m.reviewed is not None}
    if readings_digest(first) != first_readings_sha256:
        raise ReadingError("the first readings do not match the digest recorded at sampling: a "
                           "first reading was revised after the second sheet was drawn")
    if {r.reader for r in first.values()} & {r.reader for r in second.values()}:
        raise ReadingError("the second reader is also a first reader: not independent")
    sampled = set(sampled_keys)
    stray = sorted(set(second) - sampled)
    if stray:
        raise ReadingError(f"{len(stray)} second reading(s) are outside the sample, e.g. {stray[0]!r}")
    missing = sorted(set(second) - set(first))
    if missing:
        raise ReadingError("a second reading has no first reading to compare with")
    vd, cd, status, changing = [], [], [], []
    for k in sorted(second):
        a, b = first[k], second[k]
        row = _row(k, a, b, _decisions(by_key[k].review, a, b))
        if a.verdict != b.verdict:
            vd.append(row)
            if (a.verdict == "approves") != (b.verdict == "approves"):
                status.append(row)
            if row["decision"]["first"] != row["decision"]["second"]:
                changing.append(row)
        if a.claim != b.claim:
            cd.append(row)
    return Agreement(len(second), len(sampled), vd, cd, status, changing,
                     len(sampled) - len(second))


def floor_audit(report: MapReport) -> dict:
    """Where the automatic floor (the first-line token and the claim phrases) differs from the
    first reader. This audits the parser; it changes nothing."""
    rows = []
    n = 0
    for m in report.mapped:
        if m.status != "read":
            continue
        n += 1
        if m.parsed_verdict != m.reviewed.verdict or m.parsed_claim != m.reviewed.claim:
            rows.append({"key": m.key, "id": blind_id(m.key), "flags": list(m.flags),
                         "floor": {"verdict": m.parsed_verdict, "claim": m.parsed_claim},
                         "read": {"verdict": m.reviewed.verdict, "claim": m.reviewed.claim,
                                  "why": m.reviewed.reason}})
    return {"read": n, "differ": len(rows), "rows": rows}
