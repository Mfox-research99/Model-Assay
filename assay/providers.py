"""Which provider served a call, and what precision it runs, as OpenRouter publishes it.

Added 2026-10-06 (Mike): open-weight models run on many hosts at unknown or differing
precision, and a host can change behaviour (GLM 5.3: 2/48 vs 8/48 on two hosts). The
quantization is OpenRouter's per-endpoint metadata, so it is the HOST'S DECLARATION,
fetched at call time; it is often "unknown", and a provider can list several endpoints
with different precisions, in which case all are recorded. It is not proof of what ran."""
from __future__ import annotations
import json, urllib.request
from . import config

_CACHE: dict[str, dict[str, list[str]]] = {}

def endpoint_quants(model: str) -> dict[str, list[str]]:
    """provider_name -> sorted list of declared quantizations ('unknown' when null)."""
    if model not in _CACHE:
        out: dict[str, list[str]] = {}
        try:
            url = f"{config.OPENROUTER_URL}/models/{model}/endpoints"
            data = json.load(urllib.request.urlopen(url, timeout=20))["data"]["endpoints"]
            for e in data:
                out.setdefault(e["provider_name"], set()).add(e.get("quantization") or "unknown")
            out = {p: sorted(q) for p, q in out.items()}
        except Exception as exc:  # never let a metadata lookup kill a run
            out = {"__lookup_failed__": [f"{type(exc).__name__}"]}
        _CACHE[model] = out
    return _CACHE[model]

def describe(model: str, provider: str) -> str:
    """'fp8', 'fp8/fp4', 'unknown', 'unlisted' (provider not in the endpoint list) or 'lookup_failed'."""
    if not provider:
        return ""
    q = endpoint_quants(model)
    if "__lookup_failed__" in q:
        return "lookup_failed"
    return "/".join(q[provider]) if provider in q else "unlisted"
