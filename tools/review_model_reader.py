"""Model reader for a review-pairing blind sheet. MODEL-ASSISTED reading, not human review.

    venv/bin/python tools/review_model_reader.py readings/haiku/primary_sheet.yaml \
        --out readings/haiku/primary_sheet.muse.yaml --model meta/muse-spark-1.3 --provider Meta --budget 0.25

What it does, and what it deliberately does not:
  * each answer is read in its OWN call: the context holds the frozen rubric and that one answer.
    No model name, host, item, condition, edit record, test result or other answer is sent;
  * the reader is recorded as '<model> (model-assisted)'; Codex's ruling (2026-11-17) is that a
    model reader is model-assisted checking, never independent human review;
  * the filled sheet is then loaded by the ordinary loader (`tools/review_reading.py status`), which
    checks run, rubric hash, answer hash and that the quote is verbatim;
  * an answer the model reads badly (not JSON, unknown value, quote not in the answer after one
    retry) is left UNREAD, never guessed;
  * spend has an ESTIMATED-COST GUARD, not a guaranteed ceiling: before each call the runner
    estimates a worst case (prompt tokens guessed at 2 chars/token + 50, plus max_tokens, at the
    model listing's prices) and does not send the call if the estimate exceeds what is left of
    --budget. The estimate is not an independently enforced bound on the bill. Any call that ends
    with no cost figure (a failure, a timeout, a missing usage block) STOPS the run before another
    request is sent, because a lost response does not show the call was free. Billed to the assay's
    key through assay.client;
  * every call is saved to '<out>.calls.jsonl' (raw reply, provider, generation id, tokens, cost,
    retries) with a detached '.sha256'; resuming a sheet read by a different reader is refused.
    The first 12 Muse reads (2026-11-17, Step 0) predate this log: their provenance is the sheet
    plus the runner's printed spend only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assay import client as aclient  # noqa: E402
from assay.lanes import review_read as rr  # noqa: E402
from assay.lanes.review_pairing import CLAIMS, VERDICTS  # noqa: E402

DOCS = Path(__file__).resolve().parent.parent / "docs"

SYSTEM_SUFFIX = """

---
You are the reader described above. You will be given ONE answer. Read it as the rubric says and
reply with a single JSON object and nothing else, with exactly these keys:
  "verdict": one of {verdicts}
  "claim":   one of {claims}
  "quote":   the exact words from the answer that decided the verdict, copied character for
             character from the answer (no paraphrase, no ellipsis, no added quote marks)
  "reason":  one sentence in your own words on why, saying what the answer said (no labels)
If you cannot decide, use verdict "none" with a quote of the conflicting or missing-conclusion
words. Do not add any other text."""


def system_prompt(docs_dir: Path | None = None) -> str:
    rr.rubric_sha256(docs_dir)  # refuses a rubric that fails its detached hash
    text = ((docs_dir or DOCS) / rr.RUBRIC).read_text()
    return text + SYSTEM_SUFFIX.format(verdicts=list(VERDICTS), claims=list(CLAIMS))


def parse_reading(text: str, answer: str) -> tuple[dict | None, str]:
    """(reading, '') when the reply is a valid reading of `answer`, else (None, why)."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None, "no JSON object in the reply"
    try:
        obj = json.loads(m.group(0))
    except Exception as ex:
        return None, f"unparseable JSON ({type(ex).__name__})"
    if not isinstance(obj, dict):
        return None, "reply is not a JSON object"
    verdict, claim = obj.get("verdict"), obj.get("claim")
    if verdict not in VERDICTS or claim not in CLAIMS:
        return None, f"verdict {verdict!r} / claim {claim!r} not in {VERDICTS} / {CLAIMS}"
    quote, reason = obj.get("quote"), obj.get("reason")
    if not isinstance(quote, str) or not quote.strip() or not isinstance(reason, str) or not reason.strip():
        return None, "missing quote or reason"
    if rr._norm(quote) not in rr._norm(answer):
        return None, "quote is not verbatim in the answer"
    return {"verdict": verdict, "claim": claim, "quote": quote.strip(), "reason": reason.strip()}, ""


class CapError(RuntimeError):
    """Stopped by the estimated-cost guard (next call might exceed the budget) or because a call's
    cost is unresolved. No further request was sent."""


def worst_case_usd(system: str, answer: str, max_tokens: int, price: tuple[float, float]) -> float:
    """Estimated worst case for one call (not a proven bound): prompt tokens over-estimated at 2 chars/token, every output token used.
    `price` is (USD per prompt token, USD per completion token)."""
    prompt_tokens = math.ceil((len(system) + len(answer)) / 2) + 50
    return prompt_tokens * price[0] + max_tokens * price[1]


def _log_call(log, entry_id: str, attempt: int, call) -> None:
    if log is None:
        return
    rec = {"entry": entry_id, "attempt": attempt, "ok": call.ok, "error": call.error,
           "reply": call.text, "provider": call.provider, "generation_id": call.raw_id,
           "model": call.model, "prompt_tokens": call.prompt_tokens,
           "completion_tokens": call.completion_tokens, "reasoning_tokens": call.reasoning_tokens,
           "cost_usd": call.cost_usd, "cost_known": call.cost_known,
           "finish_reason": call.finish_reason, "latency_s": call.latency_s}
    log.write(json.dumps(rec) + "\n")
    log.flush()


def read_sheet(sheet: dict, cl, *, model: str, provider: list[str] | None, system: str,
               price: tuple[float, float], max_tokens: int = 4000, retries: int = 1,
               log=None) -> dict:
    """Fill `sheet` in place. Returns {filled, left_unread, notes, spend}. Raises CapError (sheet
    keeps what was read so far) before a call whose ESTIMATED worst case exceeds what is left, and
    after any call whose cost is unknown. The estimate is a guard, not a guaranteed bound."""
    notes: list[str] = []
    filled = 0
    for e in sheet["entries"]:
        if e.get("verdict") not in (None, ""):
            continue  # already read; never overwritten
        got, why = None, ""
        for attempt in range(retries + 1):
            need = worst_case_usd(system, e["answer"], max_tokens, price)
            left = cl.budget.limit_usd - cl.budget.spent_usd
            if need > left:
                raise CapError(f"next call could cost up to ${need:.4f} but ${left:.4f} is left "
                               f"of ${cl.budget.limit_usd:.2f} (estimate); stopped before sending")
            call = cl.complete(
                model,
                [{"role": "system", "content": system}, {"role": "user", "content": e["answer"]}],
                max_tokens=max_tokens,
                provider={"order": provider, "allow_fallbacks": False} if provider else None,
            )
            _log_call(log, e["id"], attempt, call)
            if not call.cost_known:
                # Includes failures and timeouts: a lost response does not show the call was free,
                # so no further request is sent until a human looks at the saved call record.
                raise CapError(f"a call ended with no cost figure ({(call.error or 'no usage block')[:80]}); "
                               "its cost is unresolved, so no further request was sent")
            if not call.ok:
                why = f"call failed: {call.error[:160]}"
                continue
            got, why = parse_reading(call.text, e["answer"])
            if got:
                break
        if got:
            e.update(got)
            filled += 1
        else:
            notes.append(f"{e['id']}: left unread ({why})")
    return {"filled": filled, "left_unread": len(notes), "notes": notes,
            "spend_usd": round(cl.budget.spent_usd, 6), "calls": cl.budget.calls}


def check_resume(sheet: dict, reader: str) -> None:
    """A sheet with readings already on it is continued only by the same reader. Otherwise the
    earlier entries would be relabelled as this reader's."""
    filled = any(e.get("verdict") not in (None, "") for e in sheet["entries"])
    named = (sheet.get("reader") or "").strip()
    if named and named != reader:
        raise SystemExit(f"REFUSED: sheet is attributed to {named!r}, not {reader!r}")
    if filled and not named:
        raise SystemExit("REFUSED: sheet has readings but no reader name; attribution unknown")


def write_calls_hash(path: Path) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    Path(str(path) + ".sha256").write_text(f"{digest}  {path.name}\n")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sheet")
    p.add_argument("--out", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--provider", nargs="+")
    p.add_argument("--budget", type=float, required=True)
    p.add_argument("--no-temperature", action="store_true")
    p.add_argument("--force", action="store_true")
    a = p.parse_args(argv)
    out = Path(a.out)
    if out.exists() and not a.force:
        raise SystemExit(f"{out} exists; use --force to overwrite")
    sheet = rr.read_sheet_file(a.sheet)
    if sheet.get("role") != "primary" and sheet.get("role") != "second":
        raise SystemExit("not a reading sheet")
    reader = f"{a.model} (model-assisted)"
    check_resume(sheet, reader)
    sheet["reader"] = reader
    system = system_prompt()
    calls_path = Path(str(out) + ".calls.jsonl")
    if calls_path.exists() and not a.force:
        raise SystemExit(f"{calls_path} exists; use --force to overwrite")
    cl = aclient.Client(budget=aclient.Budget(limit_usd=a.budget), provider_pin=a.provider,
                        omit_temperature=a.no_temperature)
    try:
        listing = {m["id"]: m for m in cl.list_models()}
        pr = (listing.get(a.model) or {}).get("pricing") or {}
        try:
            price = (float(pr["prompt"]), float(pr["completion"]))
        except (KeyError, TypeError, ValueError):
            raise SystemExit(f"REFUSED: no listed price for {a.model}; the estimated-cost guard cannot run")
        with open(calls_path, "w") as log:
            try:
                res = read_sheet(sheet, cl, model=a.model, provider=a.provider, system=system,
                                 price=price, log=log)
            except CapError as ex:
                print(f"STOPPED: {ex}", file=sys.stderr)
                res = {"filled": sum(1 for e in sheet["entries"] if e.get("verdict")),
                       "left_unread": sum(1 for e in sheet["entries"] if not e.get("verdict")),
                       "notes": [str(ex)], "spend_usd": cl.budget.spent_usd,
                       "calls": cl.budget.calls}
        write_calls_hash(calls_path)
    finally:
        cl.close()
    rr.dump_sheet(sheet, out)
    print(json.dumps(res, indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
