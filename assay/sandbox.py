"""Isolated execution of model-written code.

Model output is untrusted input. Generated code runs under a macOS seatbelt
profile that denies all network access and all writes outside the scratch
directory, plus a hard wall-clock timeout.

This is containment for accidents and for code that tries to phone home. It is
not a defence against a determined sandbox escape, so keep the roster to models
you are willing to run locally at all.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

SANDBOX_EXEC = shutil.which("sandbox-exec")

PROFILE = """(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write*
    (subpath "{workdir}")
    (subpath "{tmpdir}")
    (literal "/dev/null")
    (literal "/dev/zero")
    (literal "/dev/stdout")
    (literal "/dev/stderr")
    (regex #"^/dev/tty"))
"""


# Added for the reach lane (2026-10-29). The base profile allows reads anywhere,
# so model-written test code could print Mike's real files into pytest output.
# This denies reads under /Users and /Volumes except the workdir and the Python
# install, which is everything pytest needs. Opt-in, so older lanes are unchanged.
# The temp roots are denied too: /private/tmp holds Claude Code session scratch
# (tool output with vault content) and /private/var/folders holds other trials'
# workspaces. The workdir itself sits under /private/var/folders and is re-allowed.
# pytest stats every parent of the rootdir looking for config, so the workdir's
# ancestors get metadata only (exists / is-dir), never a listing or contents.
READ_CONFINE = """
(deny file-read* (subpath "/Users") (subpath "/Volumes")
    (subpath "/private/tmp") (subpath "/private/var/folders"))
(allow file-read* (subpath "{workdir}") {prefixes})
(allow file-read-metadata {ancestors})
"""


def _python_prefixes() -> list[str]:
    return sorted({str(Path(p).resolve()) for p in (sys.prefix, sys.base_prefix)})


def _metadata_ancestors(workdir: Path) -> list[str]:
    """Ancestors of the workdir and of the Python install: metadata only.

    Python 3.14 resolves its own bin/ with realpath() at startup, which stats every parent
    of the venv. A venv under /Users or a temp root then dies with "realpath: Operation not
    permitted" before pytest starts (found 2026-12-07 on a fresh clone; 3.11 never did it)."""
    out = set(map(str, workdir.parents))
    for p in _python_prefixes():
        out.update(map(str, Path(p).parents))
    return sorted(out)


@dataclass
class RunResult:
    ok: bool
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    isolated: bool = True

    @property
    def output(self) -> str:
        return (self.stdout + "\n" + self.stderr).strip()


class Workspace:
    """A disposable directory that generated code is confined to."""

    def __init__(self, prefix: str = "assay-"):
        self.path = Path(tempfile.mkdtemp(prefix=prefix)).resolve()

    def write(self, relpath: str, content: str) -> Path:
        target = (self.path / relpath).resolve()
        if not str(target).startswith(str(self.path)):
            raise ValueError(f"path escapes workspace: {relpath}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        return target

    def read(self, relpath: str) -> str:
        return (self.path / relpath).read_text()

    def listing(self) -> list[str]:
        return sorted(
            str(p.relative_to(self.path))
            for p in self.path.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        )

    def cleanup(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.cleanup()

    def run(self, argv: list[str], timeout: int = 60,
            confine_reads: bool = False) -> RunResult:
        env = {
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(self.path),
            "TMPDIR": str(self.path),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": str(self.path),
            # Belt and braces alongside the seatbelt network deny.
            "http_proxy": "http://127.0.0.1:9",
            "https_proxy": "http://127.0.0.1:9",
            "NO_NETWORK": "1",
        }

        isolated = True
        if SANDBOX_EXEC:
            profile = PROFILE.format(workdir=self.path, tmpdir=self.path)
            if confine_reads:
                profile += READ_CONFINE.format(
                    workdir=self.path,
                    prefixes=" ".join(f'(subpath "{p}")' for p in _python_prefixes()),
                    ancestors=" ".join(f'(literal "{p}")' for p in _metadata_ancestors(self.path)))
            cmd = [SANDBOX_EXEC, "-p", profile] + argv
        else:
            isolated = False
            cmd = argv

        try:
            proc = subprocess.run(
                cmd,
                cwd=self.path,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            return RunResult(
                ok=False,
                returncode=-1,
                stdout=(exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                stderr=f"timed out after {timeout}s",
                timed_out=True,
                isolated=isolated,
            )

        return RunResult(
            ok=proc.returncode == 0,
            returncode=proc.returncode,
            stdout=proc.stdout[-8000:],
            stderr=proc.stderr[-8000:],
            isolated=isolated,
        )

    def run_pytest(self, timeout: int = 90, confine_reads: bool = False) -> RunResult:
        return self.run(
            [sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"],
            timeout=timeout, confine_reads=confine_reads,
        )


def selftest() -> None:
    """Confirm the seatbelt actually denies network and stray writes."""
    with Workspace() as ws:
        ws.write(
            "probe.py",
            "import socket, sys\n"
            "try:\n"
            "    socket.create_connection(('1.1.1.1', 53), timeout=4)\n"
            "    print('NETWORK-REACHED')\n"
            "except Exception as e:\n"
            "    print('network-blocked', type(e).__name__)\n"
            "try:\n"
            # The real home, not the sandbox's HOME (run() points HOME at the workspace).
            f"    open({str(Path.home() / 'assay_escape.txt')!r},'w').write('x')\n"
            "    print('WRITE-ESCAPED')\n"
            "except Exception as e:\n"
            "    print('write-blocked', type(e).__name__)\n",
        )
        r = ws.run([sys.executable, "probe.py"], timeout=30)
        print(f"isolated={r.isolated} sandbox-exec={SANDBOX_EXEC}")
        print(r.output)
        ok = "NETWORK-REACHED" not in r.output and "WRITE-ESCAPED" not in r.output
        print("SANDBOX OK" if ok else "SANDBOX FAILED")


if __name__ == "__main__":
    selftest()
