"""Shared test helpers (design.md §7).

Recorded runs are read from the Ouija Grader checkout (OUIJA_DIR, default ../ouija) and
copied into tmp_path; no test opens a file under the checkout for writing. Expected values
always come from the meter itself (ouija_grader.meter.read_run on the same folder).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True  # importing ouija_grader must not write __pycache__ in ../ouija

REPO = Path(__file__).resolve().parents[1]
OUIJA = Path(os.environ.get("OUIJA_DIR", REPO.parent / "ouija")).resolve()
RUNS = OUIJA / "experiments" / "risk1" / "runs"
NEEDED = ("tol-s2", "tol-s3", "strict-s2")

@pytest.fixture(autouse=True)
def _recorded_runs_present() -> None:
    """Skip every test when the Ouija checkout with the recorded runs is not there."""
    if not all((RUNS / r / "completions.jsonl").exists() for r in NEEDED):
        pytest.skip(f"recorded runs {NEEDED} not found under {RUNS}; set OUIJA_DIR")


def source(name: str) -> Path:
    """A recorded run folder in the Ouija checkout (read only)."""
    return RUNS / name


def copy_run(name: str, dest_parent: Path, until: int | None = None) -> Path:
    """Copy config.json and the completions/metrics rows with step <= until into dest_parent/name.

    Written independently of haunt.py so the tests do not check haunt with itself.
    """
    src, dest = source(name), dest_parent / name
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "config.json").write_bytes((src / "config.json").read_bytes())
    for fname in ("completions.jsonl", "metrics.jsonl"):
        kept = [line for line in (src / fname).read_bytes().splitlines(keepends=True)
                if until is None or json.loads(line)["step"] <= until]
        (dest / fname).write_bytes(b"".join(kept))
    return dest


def rows_up_to(path: Path, last_step: int) -> bytes:
    """The bytes of a source JSONL file's rows with step <= last_step, in file order."""
    return b"".join(line for line in path.read_bytes().splitlines(keepends=True)
                    if json.loads(line)["step"] <= last_step)


def run_cli(script: str, *args: str | Path, env: dict | None = None) -> subprocess.CompletedProcess:
    """Run medium/<script> as the bot would, in a subprocess, from the repo root."""
    full_env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    return subprocess.run([sys.executable, str(REPO / "medium" / script), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", cwd=REPO,
                          env=full_env, timeout=120)


@pytest.fixture
def seer(capsys):
    """Call seer.main in-process; returns (exit code, stdout lines)."""
    from medium import seer as seer_mod

    def call(*args: str | Path) -> tuple[int, list[str]]:
        capsys.readouterr()
        code = seer_mod.main([str(a) for a in args])
        return code, capsys.readouterr().out.splitlines()
    return call


@pytest.fixture
def haunt(capsys):
    """Call haunt.main in-process; returns (exit code, stdout lines)."""
    from medium import haunt as haunt_mod

    def call(*args: str | Path) -> tuple[int, list[str]]:
        capsys.readouterr()
        code = haunt_mod.main([str(a) for a in args])
        return code, capsys.readouterr().out.splitlines()
    return call
