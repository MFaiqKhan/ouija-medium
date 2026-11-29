"""haunt.py: replay ticks, haunt.json, and refusals (requirements.md R1, R5.4, R5.5)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from conftest import OUIJA, RUNS, copy_run, rows_up_to, run_cli

ROW_FILES = ("completions.jsonl", "metrics.jsonl")


def steps_in(path: Path) -> list[int]:
    """Distinct steps of a JSONL file, in order."""
    seen: dict[int, None] = {}
    for line in path.read_bytes().splitlines():
        seen.setdefault(json.loads(line)["step"], None)
    return list(seen)


def test_once_advances_exactly_one_tick(tmp_path, haunt):
    src = copy_run("tol-s2", tmp_path / "src")
    dest = tmp_path / "live" / "tol-s2"

    code, out = haunt(src, dest, "--once", "--steps-per-tick", "5")
    assert code == 0
    assert out == ["haunt tol-s2: wrote steps 0-4 (done: no)"]
    assert json.loads((dest / "haunt.json").read_text()) == {
        "source": str(src.resolve()), "step": 4, "done": False}
    assert (dest / "config.json").read_bytes() == (src / "config.json").read_bytes()
    for name in ROW_FILES:
        assert steps_in(dest / name) == [0, 1, 2, 3, 4]
        assert (dest / name).read_bytes() == rows_up_to(src / name, 4)
    assert len((dest / "completions.jsonl").read_bytes().splitlines()) == 5 * 16

    code, out = haunt(src, dest, "--once", "--steps-per-tick", "5")
    assert code == 0
    assert out == ["haunt tol-s2: wrote steps 5-9 (done: no)"]
    assert json.loads((dest / "haunt.json").read_text())["step"] == 9
    for name in ROW_FILES:
        assert steps_in(dest / name) == list(range(10))
        assert (dest / name).read_bytes() == rows_up_to(src / name, 9)


def test_once_as_a_script_never_writes_in_the_source(tmp_path):
    src = copy_run("tol-s3", tmp_path / "src", until=20)
    before = {p.name: p.read_bytes() for p in src.iterdir()}
    dest = tmp_path / "live" / "tol-s3"
    proc = run_cli("haunt.py", src, dest, "--once", "--steps-per-tick", "3")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "haunt tol-s3: wrote steps 0-2 (done: no)\n"
    assert {p.name: p.read_bytes() for p in src.iterdir()} == before


def test_loop_with_until_stops_at_that_step(tmp_path, haunt):
    src = copy_run("strict-s2", tmp_path / "src")
    dest = tmp_path / "live" / "strict-s2"
    code, out = haunt(src, dest, "--steps-per-tick", "5", "--tick", "0", "--until", "12")
    assert code == 0
    assert out == ["haunt strict-s2: wrote steps 0-4 (done: no)",
                   "haunt strict-s2: wrote steps 5-9 (done: no)",
                   "haunt strict-s2: wrote steps 10-12 (done: yes)"]
    assert json.loads((dest / "haunt.json").read_text())["done"] is True
    for name in ROW_FILES:
        assert (dest / name).read_bytes() == rows_up_to(src / name, 12)

    snapshot = {p.name: p.read_bytes() for p in dest.iterdir()}
    code, out = haunt(src, dest, "--once", "--until", "12")
    assert code == 0
    assert out == ["haunt strict-s2: nothing left to write, last step 12 (done: yes)"]
    assert {p.name: p.read_bytes() for p in dest.iterdir()} == snapshot


def test_replay_reaches_the_end_of_the_source(tmp_path, haunt):
    src = copy_run("tol-s2", tmp_path / "src", until=5)
    dest = tmp_path / "live" / "tol-s2"
    assert haunt(src, dest, "--once", "--steps-per-tick", "5")[0] == 0
    code, out = haunt(src, dest, "--once", "--steps-per-tick", "5")
    assert out == ["haunt tol-s2: wrote step 5 (done: yes)"]
    for name in ROW_FILES:
        assert (dest / name).read_bytes() == (src / name).read_bytes()


def test_refuses_dest_inside_ouija(tmp_path):
    dest = RUNS / f"medium-refused-{uuid.uuid4().hex[:8]}"
    proc = run_cli("haunt.py", RUNS / "tol-s2", dest, "--once")
    assert proc.returncode == 2
    assert "read-only for Medium" in proc.stderr
    assert proc.stdout == ""
    assert not dest.exists()

    # The same through a symlink that points into the checkout.
    link = tmp_path / "link"
    link.symlink_to(OUIJA / "experiments", target_is_directory=True)
    via_link = link / f"medium-refused-{uuid.uuid4().hex[:8]}"
    proc = run_cli("haunt.py", copy_run("tol-s2", tmp_path / "src", until=5), via_link, "--once")
    assert proc.returncode == 2
    assert "read-only for Medium" in proc.stderr
    assert not via_link.exists()


def test_refuses_dest_inside_source(tmp_path, haunt):
    src = copy_run("tol-s2", tmp_path / "src", until=5)
    before = sorted(p.name for p in src.iterdir())
    assert haunt(src, src / "replay", "--once")[0] == 2
    assert haunt(src, src, "--once")[0] == 2
    assert sorted(p.name for p in src.iterdir()) == before


def test_refuses_foreign_or_other_source_dest(tmp_path, haunt):
    tol = copy_run("tol-s2", tmp_path / "src", until=5)
    strict = copy_run("strict-s2", tmp_path / "src", until=5)

    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "notes.txt").write_text("mine")
    assert haunt(tol, foreign, "--once")[0] == 2
    assert [p.name for p in foreign.iterdir()] == ["notes.txt"]

    dest = tmp_path / "live" / "run"
    assert haunt(tol, dest, "--once")[0] == 0
    before = {p.name: p.read_bytes() for p in dest.iterdir()}
    assert haunt(strict, dest, "--once")[0] == 2
    assert {p.name: p.read_bytes() for p in dest.iterdir()} == before
