#!/usr/bin/env python3
"""Snapshot OpenRouter's per-provider DECLARED quantization for a list of models.
Usage: python tools/endpoint_snapshot.py model [model ...] > snapshot.json
This is the host's declaration at snapshot time, not proof of what ran at call time."""
import sys, json, datetime
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from assay import providers
out = {"snapshot_utc": datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z",
       "caveat": "Host-declared quantization at snapshot time; 'unknown' means the host did not declare; not call-time proof.",
       "models": {m: providers.endpoint_quants(m) for m in sys.argv[1:]}}
print(json.dumps(out, indent=1))
