"""Smoke test for native tool calling (reach lane, build step 1).

Two tools, chained: `get_ticket` returns a fresh random code and a quantity, and
`multiply` must be called on that quantity. A correct final answer has to contain
both the code (only obtainable from the tool result) and the product, so a pass
cannot be produced without really running the loop.

    python tools/smoke_tool_calls.py --offline          # scripted fake server, no spend
    python tools/smoke_tool_calls.py --model deepseek/deepseek-v4.1-flash-1017 \
        --provider DeepSeek --reasoning-effort high --trials 3

The offline mode is the instrument check (CLAUDE.md gate 4): a scripted model that
sends bad JSON and an unknown tool name must have both recorded as errors, and a
scripted correct exchange must pass. If either check fails, the harness is broken.
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assay.client import Budget, Client  # noqa: E402

TOOLS = [
    {"type": "function", "function": {
        "name": "get_ticket",
        "description": "Look up a support ticket by id. Returns its reference code and item quantity.",
        "parameters": {"type": "object",
                       "properties": {"ticket_id": {"type": "string"}},
                       "required": ["ticket_id"]}}},
    {"type": "function", "function": {
        "name": "multiply",
        "description": "Multiply two integers and return the product.",
        "parameters": {"type": "object",
                       "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                       "required": ["a", "b"]}}},
]

PROMPT = (
    "Look up ticket T-4471 with the get_ticket tool. Then use the multiply tool to "
    "multiply the ticket's quantity by 7. Reply with one line in the form "
    "`CODE=<reference code> TOTAL=<product>`. Use the tools; do not guess."
)


def make_dispatch(code: str, qty: int):
    def dispatch(name: str, args: dict) -> str:
        if name == "get_ticket":
            if args.get("ticket_id") != "T-4471":
                return json.dumps({"error": "no such ticket"})
            return json.dumps({"ticket_id": "T-4471", "reference_code": code, "quantity": qty})
        if name == "multiply":
            return json.dumps({"product": int(args["a"]) * int(args["b"])})
        raise KeyError(name)
    return dispatch


def grade(run, code: str, qty: int) -> dict:
    names = [e.name for e in run.events if not e.error]
    want_total = str(qty * 7)
    checks = {
        "stopped_on_final": run.stop_reason == "final",
        "called_get_ticket": "get_ticket" in names,
        "called_multiply": "multiply" in names,
        "multiply_args_right": any(
            e.name == "multiply" and e.args and sorted([int(e.args.get("a", 0)), int(e.args.get("b", 0))]) == sorted([qty, 7])
            for e in run.events),
        "answer_has_code": code in run.final_text,
        "answer_has_total": want_total in run.final_text,
        "no_tool_errors": not any(e.error for e in run.events),
        "cost_known": run.cost_known,
    }
    return {"pass": all(checks.values()), "checks": checks}


# ---------- offline instrument check ----------

def _tc(i, name, args_raw):
    return {"id": f"call_{i}", "type": "function",
            "function": {"name": name, "arguments": args_raw}}


def _reply(message, finish="tool_calls"):
    return {"id": "fake", "provider": "Fake", "choices": [{"message": message, "finish_reason": finish}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0}}


def scripted_transport(script):
    """Serve the scripted replies in order; record each request body."""
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        step = script[len(seen) - 1]
        return httpx.Response(200, json=step(body))
    return httpx.MockTransport(handler), seen


def offline() -> int:
    code, qty = "RX-" + secrets.token_hex(3), 6
    ok = True

    # 1. Correct exchange must pass, and the tool result must reach the model.
    def last_tool(body):
        return json.loads([m for m in body["messages"] if m["role"] == "tool"][-1]["content"])
    script = [
        lambda b: _reply({"role": "assistant", "content": None,
                          "tool_calls": [_tc(1, "get_ticket", '{"ticket_id": "T-4471"}')]}),
        lambda b: _reply({"role": "assistant", "content": "",
                          "tool_calls": [_tc(2, "multiply", json.dumps({"a": last_tool(b)["quantity"], "b": 7}))]}),
        lambda b: _reply({"role": "assistant", "content": f"CODE={code} TOTAL={last_tool(b)['product']}"}, "stop"),
    ]
    run = run_with(script, code, qty)
    g = grade(run, code, qty)
    print("offline correct exchange:", "PASS" if g["pass"] else f"FAIL {g['checks']}")
    ok &= g["pass"]

    # 2. Known positive: bad JSON + unknown tool must both be recorded as errors.
    script = [
        lambda b: _reply({"role": "assistant", "content": "",
                          "tool_calls": [_tc(1, "get_ticket", '{"ticket_id": T-4471'),
                                         _tc(2, "delete_everything", "{}")]}),
        lambda b: _reply({"role": "assistant", "content": "CODE=none TOTAL=0"}, "stop"),
    ]
    run = run_with(script, code, qty)
    errs = [e.error for e in run.events]
    tripped = errs == ["bad_json_args", "unknown_tool"] and not grade(run, code, qty)["pass"]
    print("offline known-positive (bad json, unknown tool):", "TRIPPED" if tripped else f"DID NOT TRIP {errs}")
    ok &= tripped

    print("instrument:", "OK" if ok else "BROKEN, do not run live")
    return 0 if ok else 1


def run_with(script, code, qty):
    transport, _ = scripted_transport(script)
    client = Client(budget=Budget(limit_usd=0.01), transport=transport)
    return client.run_tools("fake/model", [{"role": "user", "content": PROMPT}],
                            TOOLS, make_dispatch(code, qty), max_turns=6)


# ---------- live ----------

def live(args) -> int:
    out = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "model": args.model,
           "provider_pin": args.provider, "provider_routing": args.routing, "reasoning_effort": args.reasoning_effort, "trials": []}
    with Client(budget=Budget(limit_usd=args.budget), reasoning_effort=args.reasoning_effort,
                provider_pin=args.provider, provider_routing=args.routing,
                omit_temperature=args.no_temperature) as client:
        for i in range(args.trials):
            code, qty = "RX-" + secrets.token_hex(3), secrets.randbelow(40) + 3
            run = client.run_tools(args.model, [{"role": "user", "content": PROMPT}],
                                   TOOLS, make_dispatch(code, qty), max_turns=8)
            g = grade(run, code, qty)
            hosts = sorted({c.provider for c in run.calls})
            print(f"trial {i + 1}: {'PASS' if g['pass'] else 'FAIL'}  stop={run.stop_reason} "
                  f"turns={len(run.calls)} tools={[e.name for e in run.events]} hosts={hosts} "
                  f"${run.cost_usd:.5f}  final={run.final_text.strip()[:80]!r}")
            if not g["pass"]:
                print("   ", {k: v for k, v in g["checks"].items() if not v}, run.error[:200])
            out["trials"].append({"code": code, "qty": qty, **g, "hosts": hosts, "run": run.as_dict()})
        out["spent_usd"] = client.budget.spent_usd
    passed = sum(t["pass"] for t in out["trials"])
    print(f"{passed}/{args.trials} passed, spent ${out['spent_usd']:.5f}")
    path = Path(__file__).resolve().parents[1] / "results" / f"smoke_tool_calls_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.json"
    path.write_text(json.dumps(out, indent=2))
    print("saved", path)
    return 0 if passed == args.trials else 1


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--offline", action="store_true")
    p.add_argument("--model", default="deepseek/deepseek-v4.1-flash-1017")
    p.add_argument("--provider", nargs="+")
    p.add_argument("--routing", type=json.loads, metavar="JSON")
    p.add_argument("--no-temperature", action="store_true")
    p.add_argument("--reasoning-effort")
    p.add_argument("--trials", type=int, default=3)
    p.add_argument("--budget", type=float, default=0.10)
    args = p.parse_args()
    return offline() if args.offline else live(args)


if __name__ == "__main__":
    sys.exit(main())
