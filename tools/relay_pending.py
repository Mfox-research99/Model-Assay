"""List relay requests that have no reply yet and are not already claimed; mark them claimed.
    venv/bin/python tools/relay_pending.py <relay_dir> [max]
"""
import sys
from pathlib import Path
d = Path(sys.argv[1]); cap = int(sys.argv[2]) if len(sys.argv) > 2 else 24
out = []
for req in sorted(d.glob("req_*.md")):
    rid = req.stem[4:]
    if (d / f"resp_{rid}.txt").exists() or (d / f"claimed_{rid}").exists():
        continue
    (d / f"claimed_{rid}").touch()
    out.append(rid)
    if len(out) >= cap:
        break
print(" ".join(out) if out else "NONE")
unanswered = [p.stem[4:] for p in d.glob("req_*.md") if not (d / f"resp_{p.stem[4:]}.txt").exists()]
print(f"outstanding(unanswered, incl. claimed)={len(unanswered)}", file=sys.stderr)
