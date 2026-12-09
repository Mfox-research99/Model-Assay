"""File-relay client: lets a model that is NOT reachable by API be assayed in-session.

Added 2026-10-15 (Mike) to assay Claude Haiku 5.5 through sub-agents rather than
OpenRouter. The lanes call `client.complete(...)` and grade the text that comes
back, so a client that satisfies that interface lets every lane's own grader
run unchanged. Nothing about grading is re-implemented here.

Mechanism: complete() writes the messages to `req_<id>.md` in a relay directory
and blocks until `resp_<id>.txt` appears. Something outside this process (a
sub-agent, one fresh agent per call, so calls stay stateless like API calls)
reads the request and writes the reply.

What this channel is NOT, and the reports must say so:
  - cost and tokens are NOT MEASURED (cost_known=False), never zero
  - latency is NOT MEASURED (orchestration time would be mixed in)
  - temperature / max_tokens / thinking effort are NOT controllable
  - the responder is an agent with tools, told not to use them; the system prompt
    arrives as file text, not as a true system role
"""
from __future__ import annotations

import base64
import re
import threading
import time
from pathlib import Path

from .client import Call

_MIME_EXT = {"image/jpeg": "jpg", "image/jpg": "jpg", "image/png": "png",
             "image/webp": "webp", "image/gif": "gif"}


class RelayClient:
    def __init__(self, relay_dir: Path, poll_s: float = 2.0, timeout_s: float = 7200.0):
        self.dir = Path(relay_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.poll_s = poll_s
        self.timeout_s = timeout_s
        self._lock = threading.Lock()
        self._n = len(list(self.dir.glob("req_*.md")))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def close(self) -> None:
        pass

    def _next_id(self) -> str:
        with self._lock:
            self._n += 1
            return f"r{self._n:04d}"

    def _render(self, rid: str, messages: list[dict]) -> str:
        parts = [f"# REQUEST {rid}",
                 "Below is a conversation. Produce ONLY the next ASSISTANT reply, "
                 "obeying the SYSTEM section exactly.", ""]
        for m in messages:
            role = m["role"].upper()
            content = m["content"]
            if isinstance(content, list):
                bits = []
                for part in content:
                    if part.get("type") == "text":
                        bits.append(part["text"])
                    elif part.get("type") == "image_url":
                        url = part["image_url"]["url"]
                        mt = re.match(r"data:([^;]+);base64,", url)
                        ext = _MIME_EXT.get(mt.group(1) if mt else "", "jpg")
                        img = self.dir / f"img_{rid}.{ext}"
                        img.write_bytes(base64.b64decode(url.split(",", 1)[1]))
                        bits.append(f"[IMAGE FILE: {img}  (open it with the Read tool)]")
                content = "\n\n".join(bits)
            parts.append(f"## {role}\n\n{content}\n")
        return "\n".join(parts)

    def complete(self, model: str, messages: list[dict], *, max_tokens: int = 0,
                 temperature: float = 0.0, provider=None, extra=None) -> Call:
        rid = self._next_id()
        req = self.dir / f"req_{rid}.md"
        resp = self.dir / f"resp_{rid}.txt"
        tmp = self.dir / f".req_{rid}.tmp"
        tmp.write_text(self._render(rid, messages))
        tmp.rename(req)  # appears atomically, so a poller never sees half a request

        started = time.time()
        while not resp.exists():
            if time.time() - started > self.timeout_s:
                return Call(model=model, ok=False, error=f"relay timeout on {rid}")
            time.sleep(self.poll_s)
        time.sleep(0.3)  # let a writer finish flushing
        text = resp.read_text()
        if not text.strip():
            return Call(model=model, ok=False, error=f"empty relay reply on {rid}")
        return Call(model=model, ok=True, text=text, finish_reason="stop",
                    cost_usd=0.0, cost_known=False, latency_s=0.0, raw_id=rid)
