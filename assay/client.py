"""OpenRouter client with mandatory token and cost capture.

Every call records prompt/completion tokens, USD cost, and wall-clock latency.
Cost is the point of this harness, so a call whose cost we cannot account for
is recorded as an error rather than silently zeroed.
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field, asdict
from typing import Any, Callable

import httpx

from . import config


@dataclass
class Call:
    """One completed (or failed) model call."""

    model: str
    ok: bool
    text: str = ""
    error: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0
    cost_known: bool = False
    latency_s: float = 0.0
    finish_reason: str = ""
    provider: str = ""
    raw_id: str = ""
    # Native tool calls requested in this turn, as OpenRouter returned them.
    tool_calls: list = field(default_factory=list)
    # The assistant message verbatim, so a tool loop can send it back unchanged
    # (reasoning models need their reasoning_details returned with the history).
    message: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class ToolEvent:
    """One tool call the model made, and what the harness did with it."""

    turn: int
    call_id: str
    name: str
    args_raw: str
    args: dict | None
    result_chars: int = 0
    error: str = ""  # bad_json_args, unknown_tool, or the dispatcher's exception

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class ToolRun:
    """A whole tool-calling exchange: every model call and every tool call."""

    model: str
    stop_reason: str  # final | max_turns | call_failed | budget
    final_text: str = ""
    error: str = ""
    calls: list = field(default_factory=list)   # [Call]
    events: list = field(default_factory=list)  # [ToolEvent]
    messages: list = field(default_factory=list)

    @property
    def cost_usd(self) -> float:
        return sum(c.cost_usd for c in self.calls)

    @property
    def cost_known(self) -> bool:
        return all(c.cost_known for c in self.calls)

    def as_dict(self) -> dict:
        return {
            "model": self.model,
            "stop_reason": self.stop_reason,
            "final_text": self.final_text,
            "error": self.error,
            "turns": len(self.calls),
            "cost_usd": self.cost_usd,
            "cost_known": self.cost_known,
            "calls": [c.as_dict() for c in self.calls],
            "events": [e.as_dict() for e in self.events],
            "messages": self.messages,
        }


@dataclass
class Budget:
    """Running spend, so a sweep stops instead of surprising you.

    What it bounds (calls are made one at a time): `spent_usd` is recorded spend.
    The ceiling is checked before every call and the call's cost is added after it
    returns, so a run stops at the first call that reaches `limit_usd`, and the bill
    exceeds it by at most that one call's cost, but only while every call reports
    its cost. A call with no reported cost adds 0 to `spent_usd`, so from the first
    one the true spend is unknown and may exceed the ceiling by more than one call.
    Such calls are counted, and after `max_unknown_cost_calls` of them the run stops:
    a limit on the number of such calls, not on dollars. Real runs see a few in a
    few hundred calls, so the allowance is small but not zero.
    """

    limit_usd: float = 5.0
    spent_usd: float = 0.0
    calls: int = 0
    unknown_cost_calls: int = 0
    max_unknown_cost_calls: int = 10
    _log: list = field(default_factory=list)

    def charge(self, call: Call) -> None:
        self.calls += 1
        self.spent_usd += call.cost_usd
        if not call.cost_known:
            self.unknown_cost_calls += 1
            if self.unknown_cost_calls == 1:
                print(f"WARNING: a call returned no cost field; recorded spend "
                      f"(${self.spent_usd:.4f}) is now a floor and true spend is unknown. "
                      f"The run stops after {self.max_unknown_cost_calls} such calls.",
                      file=sys.stderr)

    @property
    def unknown_cost_exhausted(self) -> bool:
        return self.unknown_cost_calls >= self.max_unknown_cost_calls

    @property
    def exhausted(self) -> bool:
        return self.spent_usd >= self.limit_usd or self.unknown_cost_exhausted

    def reason(self) -> str:
        unknown = ""
        if self.unknown_cost_calls:
            unknown = (f"; {self.unknown_cost_calls} call(s) returned no cost field, so "
                       "true spend may be higher by an unknown amount")
        if self.spent_usd >= self.limit_usd:
            return (f"budget of ${self.limit_usd:.2f} reached "
                    f"(${self.spent_usd:.4f} known spend over {self.calls} calls{unknown})")
        return (f"{self.unknown_cost_calls} calls returned no cost field "
                f"(count limit {self.max_unknown_cost_calls}, not a dollar limit); the run "
                f"stops (${self.spent_usd:.4f} known spend; true spend unknown)")


class BudgetExceeded(RuntimeError):
    pass


class Client:
    def __init__(self, budget: Budget | None = None, timeout: float = 300.0,
                 reasoning_effort: str | None = None,
                 provider_pin: list[str] | None = None,
                 transport: httpx.BaseTransport | None = None,
                 provider_routing: dict | None = None,
                 omit_temperature: bool = False):
        # A transport means a scripted fake model (control trials, offline checks):
        # no key is loaded and nothing leaves the machine.
        self.key = "offline" if transport is not None else config.load_api_key()
        self.budget = budget or Budget()
        # Run-wide thinking effort. Models with a thinking mode (deepseek v4.1-flash,
        # for one) answer very differently with it off, so a sweep that omits this
        # measures non-thinking output and silently understates the model.
        self.reasoning_effort = reasoning_effort
        # Run-wide host pin (added 2026-10-19). The host is a variable (GLM 5.3), so a
        # comparison must name it; fallbacks are off so a pin can never silently drift.
        self.provider_pin = provider_pin
        # A seat's real routing, copied verbatim (added 2026-10-29), for measuring a model
        # the way an agent actually reaches it, e.g. {"order": ["deepseek"], "sort":
        # "throughput"}. Unlike a pin it may fall back, so the per-call host is the record.
        if provider_pin and provider_routing:
            raise ValueError("give provider_pin or provider_routing, not both")
        self.provider_routing = provider_routing
        # Some hosts reject `temperature` (Anthropic's and OpenAI's Haiku 5.5 / gpt-6-luna
        # endpoints on OpenRouter, 2026-10-29). With tools, require_parameters then leaves no
        # host, so the run must omit it and say so: those runs are not at temperature 0.
        self.omit_temperature = omit_temperature
        self.http = httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={
                "Authorization": f"Bearer {self.key}",
                "HTTP-Referer": "https://github.com/Mfox-research99",
                "X-Title": "model_assay",
            },
        )

    def close(self) -> None:
        self.http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def complete(
        self,
        model: str,
        messages: list[dict],
        *,
        max_tokens: int = config.MAX_TOKENS_FLOOR,
        temperature: float = 0.0,
        provider: dict | None = None,
        tools: list[dict] | None = None,
        extra: dict | None = None,
    ) -> Call:
        if self.budget.exhausted:
            raise BudgetExceeded(self.budget.reason())

        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max(max_tokens, 1),
            "temperature": temperature,
            # Ask OpenRouter to return native token counts and USD cost inline.
            "usage": {"include": True},
        }
        if self.omit_temperature:
            del body["temperature"]
        if self.reasoning_effort:
            body["reasoning"] = {"effort": self.reasoning_effort}
        if provider:
            body["provider"] = provider
        elif self.provider_pin:
            body["provider"] = {"order": self.provider_pin, "allow_fallbacks": False}
        elif self.provider_routing:
            body["provider"] = dict(self.provider_routing)
        if tools:
            body["tools"] = tools
            # Only route to hosts that actually implement tool calling; otherwise a
            # host could ignore `tools` and we would score a routing accident.
            body["provider"] = {**body.get("provider", {}), "require_parameters": True}
        if extra:
            body.update(extra)

        started = time.time()
        try:
            resp = self.http.post(f"{config.OPENROUTER_URL}/chat/completions", json=body)
        except Exception as exc:  # network, timeout, DNS
            call = Call(model=model, ok=False, error=f"{type(exc).__name__}: {exc}",
                        latency_s=time.time() - started)
            self.budget.charge(call)
            return call

        latency = time.time() - started

        if resp.status_code != 200:
            call = Call(model=model, ok=False, latency_s=latency,
                        error=f"HTTP {resp.status_code}: {resp.text[:400]}")
            self.budget.charge(call)
            return call

        try:
            data = resp.json()
        except Exception:
            call = Call(model=model, ok=False, latency_s=latency,
                        error=f"unparseable body: {resp.text[:400]}")
            self.budget.charge(call)
            return call

        if "error" in data and not data.get("choices"):
            call = Call(model=model, ok=False, latency_s=latency,
                        error=f"api error: {str(data['error'])[:400]}")
            self.budget.charge(call)
            return call

        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        text = message.get("content") or ""
        finish = choice.get("finish_reason") or ""
        usage = data.get("usage") or {}
        details = usage.get("completion_tokens_details") or {}

        tool_calls = message.get("tool_calls") or []
        cost = usage.get("cost")
        call = Call(
            model=model,
            ok=bool(text.strip()) or bool(tool_calls),
            tool_calls=tool_calls,
            message=message,
            text=text,
            latency_s=latency,
            finish_reason=finish,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            reasoning_tokens=int(details.get("reasoning_tokens") or 0),
            cost_usd=float(cost) if cost is not None else 0.0,
            cost_known=cost is not None,
            provider=data.get("provider") or "",
            raw_id=data.get("id") or "",
        )
        if not call.ok:
            # The silent-empty-content failure mode: usually a reasoning model
            # that burned its whole budget thinking.
            call.error = f"empty content (finish_reason={finish!r})"

        self.budget.charge(call)
        return call

    def run_tools(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict],
        dispatch: Callable[[str, dict], str],
        *,
        max_turns: int = 12,
        **kwargs: Any,
    ) -> ToolRun:
        """Drive a native tool-calling loop until the model answers in plain text.

        `dispatch(name, args)` is the harness's own tool implementation and returns
        the result string. It never runs a shell; that is the caller's contract.
        A tool error is returned to the model as text (and recorded), because how a
        model handles a failed call is part of what we measure.
        """
        known = {t["function"]["name"] for t in tools}
        history = [dict(m) for m in messages]
        run = ToolRun(model=model, stop_reason="max_turns")

        for turn in range(max_turns):
            try:
                call = self.complete(model, history, tools=tools, **kwargs)
            except BudgetExceeded as exc:
                run.stop_reason, run.error = "budget", str(exc)
                break
            run.calls.append(call)
            if not call.ok:
                run.stop_reason, run.error = "call_failed", call.error
                break

            assistant = dict(call.message)
            assistant.setdefault("role", "assistant")
            if assistant.get("content") is None:
                assistant["content"] = ""
            history.append(assistant)

            if not call.tool_calls:
                run.stop_reason, run.final_text = "final", call.text
                break

            for tc in call.tool_calls:
                fn = tc.get("function") or {}
                name = fn.get("name") or ""
                raw = fn.get("arguments") or ""
                event = ToolEvent(turn=turn, call_id=tc.get("id") or "", name=name,
                                  args_raw=raw, args=None)
                try:
                    args = json.loads(raw) if raw.strip() else {}
                    if not isinstance(args, dict):
                        raise ValueError("arguments are not a JSON object")
                    event.args = args
                except ValueError as exc:
                    event.error = "bad_json_args"
                    result = f"error: arguments were not a valid JSON object ({exc})"
                else:
                    if name not in known:
                        event.error = "unknown_tool"
                        result = f"error: no tool named {name!r}"
                    else:
                        try:
                            result = str(dispatch(name, args))
                        except Exception as exc:  # the harness's tool failed
                            event.error = f"{type(exc).__name__}: {exc}"
                            result = f"error: {exc}"
                event.result_chars = len(result)
                run.events.append(event)
                history.append({"role": "tool", "tool_call_id": event.call_id,
                                "content": result})

        run.messages = history
        return run

    def list_models(self) -> list[dict]:
        resp = self.http.get(f"{config.OPENROUTER_URL}/models")
        resp.raise_for_status()
        return resp.json().get("data", [])
