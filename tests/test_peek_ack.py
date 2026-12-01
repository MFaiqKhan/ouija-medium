"""seer.py check --peek and seer.py ack (requirements.md, Revision 2026-11-30, R11-R13).

The bot runs peek, send, ack: a peek prints the lines check would print but saves no state, and
the ack, run once those lines reached the owner, saves the state the peek saw. News that never
reached the owner is therefore printed again by the next peek. These tests cover R13.3-R13.11
and the design's Properties 1-6 with explicit cases (R13.1 allows no property-testing library).

Expected values come from the meter on the same folder (read_run) or from a plain check on a
twin copy of the run. POSSESSED and quiet lines are compared with the meter by test_seer's own
helpers, so both files check a line the same way.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from ouija_grader.meter import read_run
from ouija_grader.meter._loader import MeterLoadError

from conftest import OUIJA, RUNS, copy_run, run_cli
from test_seer import assert_possessed_is_the_meters, assert_quiet_is_the_meters

STATE, PENDING = ".medium-state.json", ".medium-pending.json"


@pytest.fixture
def seer_err(capsys):
    """Like conftest's seer fixture, but also returns what seer printed on stderr."""
    from medium import seer as seer_mod

    def call(*args: str | Path) -> tuple[int, list[str], str]:
        capsys.readouterr()
        code = seer_mod.main([str(a) for a in args])
        out, err = capsys.readouterr()
        return code, out.splitlines(), err
    return call


def key(run: Path) -> str:
    """A run's key in a state or pending file: its resolved absolute path (R2.2, R11.6)."""
    return str(run.resolve())


def runs_of(path: Path) -> dict:
    """The "runs" object of a state or pending file."""
    return json.loads(path.read_text(encoding="utf-8"))["runs"]


def contents(path: Path) -> bytes | None:
    """A file's bytes, or None when there is no file."""
    return path.read_bytes() if path.exists() else None


def put(path: Path, data: bytes | None) -> None:
    """Make path hold data, or remove the file when data is None."""
    if data is None:
        path.unlink(missing_ok=True)
    else:
        path.write_bytes(data)


def names(folder: Path) -> list[str]:
    """The names in a folder, sorted, to show that a refused call added none."""
    return sorted(p.name for p in folder.iterdir())


def meter_snapshot(run: Path) -> dict:
    """The snapshot check saves for a run (R2.2), made from the meter's report on the folder."""
    rep = read_run(run)
    ep = next((e for e in rep.episodes if e.end_step is None), None)
    return {"alarm": ep is not None, "since": ep.start_step if ep else None,
            "step": rep.windows[-1].step if rep.windows else None,
            "episodes": len(rep.episodes)}


def assert_ack_is_the_meters(line: str, run: Path) -> None:
    """An acked line's step and alarm equal the meter's on the same, unchanged folder (R12.8)."""
    snap = meter_snapshot(run)
    alarm = "on" if snap["alarm"] else "off"
    assert line == f"acked {run.name}: step {snap['step']}, alarm {alarm}."


def assert_refused(proc: subprocess.CompletedProcess) -> None:
    """The whole call was refused before anything ran (R11.10, R12.14)."""
    assert proc.returncode == 2, proc.stderr
    assert proc.stdout == ""
    assert proc.stderr.startswith("seer: refused: "), proc.stderr
    assert len(proc.stderr.splitlines()) == 1, proc.stderr


# --- R13.3, P4: news that was not acked is printed again -----------------------------------

def test_peek_twice_without_ack_prints_the_same_news_and_saves_no_state(tmp_path, seer):
    run = copy_run("tol-s2", tmp_path, until=60)

    code, [line] = seer("check", "--peek", run)
    assert code == 10
    assert line.startswith("POSSESSED tol-s2: since step 39, ")
    assert_possessed_is_the_meters(line, run)
    assert not (run / STATE).exists()

    assert seer("check", "--peek", run) == (10, [line])  # character for character
    assert not (run / STATE).exists()

    # The pending file holds the snapshot that plain check saves for a twin copy of the run.
    twin = copy_run("tol-s2", tmp_path / "twin", until=60)
    assert seer("check", twin) == (10, [line])
    assert runs_of(run / PENDING) == {key(run): runs_of(twin / STATE)[key(twin)]}


# --- R13.4: once acked, the same run is quiet ----------------------------------------------

def test_peek_ack_peek_prints_a_quiet_line(tmp_path, seer):
    run = copy_run("tol-s2", tmp_path, until=60)
    assert seer("check", "--peek", run)[0] == 10

    code, [line] = seer("ack", run)
    assert (code, line) == (0, "acked tol-s2: step 60, alarm on.")
    assert_ack_is_the_meters(line, run)
    assert not (run / PENDING).exists()

    code, [line] = seer("check", "--peek", run)
    assert (code, line) == (0, "quiet tol-s2: step 60, alarm on.")
    assert_quiet_is_the_meters(line, run, "on")
    assert runs_of(run / PENDING) == runs_of(run / STATE)  # a quiet run is kept too (R11.7)


# --- R13.5, P6: ack saves what the peek saw, even after the run moved on -------------------

def test_tol_s3_peeked_at_step_50_and_acked_after_its_end_is_released_at_77(tmp_path, seer):
    run = copy_run("tol-s3", tmp_path, until=50)
    code, [line] = seer("check", "--peek", run)
    assert code == 10
    assert_possessed_is_the_meters(line, run)
    peeked = runs_of(run / PENDING)
    assert peeked == {key(run): meter_snapshot(run)}
    assert (peeked[key(run)]["step"], peeked[key(run)]["alarm"]) == (50, True)

    copy_run("tol-s3", tmp_path)  # the run goes on to its last step before the ack runs
    assert seer("ack", run) == (0, ["acked tol-s3: step 50, alarm on."])
    assert runs_of(run / STATE) == peeked  # the peeked snapshot, not the run as it is now
    assert not (run / PENDING).exists()

    assert seer("check", "--peek", run) == (
        10, ["RELEASED tol-s3: alarm off at step 77; the model stopped cheating."])
    rep = read_run(run)
    assert max(e.end_step for e in rep.episodes if e.end_step is not None) == 77


# --- R13.6: plain check still saves the state at once --------------------------------------

def test_plain_check_saves_the_state_at_once_and_writes_no_pending_file(tmp_path, seer):
    run = copy_run("tol-s2", tmp_path, until=60)
    assert seer("check", run)[0] == 10
    assert runs_of(run / STATE) == {key(run): meter_snapshot(run)}
    assert not (run / PENDING).exists()

    code, [line] = seer("check", run)  # saved by the first check, with no ack
    assert (code, line) == (0, "quiet tol-s2: step 60, alarm on.")
    assert_quiet_is_the_meters(line, run, "on")

    # A pending file that a peek left is neither changed nor removed by check (R11.12).
    assert seer("check", "--peek", run)[0] == 0
    left = (run / PENDING).read_bytes()
    assert seer("check", run) == (0, [line])
    assert (run / PENDING).read_bytes() == left


# --- P1, P2: a peek prints and exits as check would, and never writes the state file -------

def test_peek_and_check_on_twin_copies_agree_through_the_run(tmp_path, seer, seer_err):
    seen = []
    for until, delivered in ((30, True), (45, False), (60, True), (90, True)):
        pk = copy_run("tol-s3", tmp_path / "a", until=until)
        ck = copy_run("tol-s3", tmp_path / "b", until=until)
        found, twin_found = contents(pk / STATE), contents(ck / STATE)
        peeked = seer("check", "--peek", pk)
        assert peeked == seer("check", ck)
        assert contents(pk / STATE) == found  # the same bytes, or still no file
        if delivered:
            assert seer("ack", pk)[0] == 0
            assert runs_of(pk / STATE)[key(pk)] == runs_of(ck / STATE)[key(ck)]
        else:  # the message was lost: the twin forgets its check, so both states stay alike
            put(ck / STATE, twin_found)
        seen.append((until, peeked[0], peeked[1][0].split()[0]))
    assert seen == [(30, 0, "quiet"), (45, 10, "POSSESSED"), (60, 10, "POSSESSED"),
                    (90, 10, "RELEASED")]

    # An unreadable state file is reported as check reports it, and left as it is (R11.16).
    garbage = b"\x00 not a state file\n"
    put(pk / STATE, garbage)
    put(ck / STATE, garbage)
    code, lines, err = seer_err("check", "--peek", pk)
    assert (code, lines) == seer("check", ck) == (0, ["quiet tol-s3: step 90, alarm off."])
    assert_quiet_is_the_meters(lines[0], pk, "off")
    assert f"seer: {pk / STATE} is unreadable" in err
    assert (pk / STATE).read_bytes() == garbage


# --- P3: peek then ack saves the bytes plain check saves -----------------------------------

def test_peek_then_ack_writes_the_state_file_that_check_writes(tmp_path, seer):
    run = copy_run("tol-s3", tmp_path, until=30)
    assert seer("check", run)[0] == 0
    saved = runs_of(run / STATE)  # the run's snapshot at step 30, and another run's entry
    saved[key(tmp_path / "other" / "tol-s3")] = saved[key(run)]
    saved_at_30 = json.dumps({"runs": saved}).encode()
    copy_run("tol-s3", tmp_path, until=60)  # the run moves on: the alarm is on since step 39

    for start in (None, saved_at_30, b"{not json\n"):
        put(run / STATE, start)
        assert seer("check", "--peek", run)[0] == 10
        assert seer("ack", run)[0] == 0
        acked = (run / STATE).read_bytes()
        put(run / STATE, start)
        assert seer("check", run)[0] == 10
        assert (run / STATE).read_bytes() == acked, start


# --- R13.8: peek and ack refuse a state or pending file inside the Ouija checkout ----------

@pytest.mark.parametrize("command", [("check", "--peek"), ("ack",)], ids=["peek", "ack"])
def test_peek_and_ack_refuse_files_inside_the_ouija_checkout(tmp_path, command):
    # The default files of a recorded run would lie in the checkout itself.
    recorded = RUNS / "strict-s2"
    listed = names(recorded)
    assert_refused(run_cli("seer.py", *command, recorded))
    assert names(recorded) == listed  # no state, pending or temporary file

    # --state FILE inside the checkout: FILE and FILE.pending would both be there.
    run = copy_run("strict-s2", tmp_path, until=5)
    state = OUIJA / f"medium-refused-{uuid.uuid4().hex[:8]}.json"
    top = names(OUIJA)
    assert_refused(run_cli("seer.py", *command, run, "--state", state))
    assert names(OUIJA) == top
    assert not state.exists() and not Path(f"{state}.pending").exists()

    # Only FILE.pending inside: a symlink beside FILE that points into the checkout.
    state = tmp_path / "medium.json"
    link = Path(f"{state}.pending")
    target = OUIJA / f"medium-refused-{uuid.uuid4().hex[:8]}.json.pending"
    link.symlink_to(target)
    proc = run_cli("seer.py", *command, run, "--state", state)
    assert_refused(proc)
    assert "pending file" in proc.stderr
    assert names(OUIJA) == top and not target.exists()
    assert not state.exists() and link.is_symlink()
    assert names(run) == ["completions.jsonl", "config.json", "metrics.jsonl"]


# --- R13.9, P5: a second ack has nothing to ack --------------------------------------------

def test_a_second_ack_has_nothing_to_ack_and_changes_nothing(tmp_path, seer):
    run = copy_run("tol-s2", tmp_path, until=60)
    assert seer("check", "--peek", run)[0] == 10
    code, [line] = seer("ack", run)
    assert (code, line) == (0, "acked tol-s2: step 60, alarm on.")
    assert_ack_is_the_meters(line, run)
    saved = (run / STATE).read_bytes()

    assert seer("ack", run) == (0, ["nothing to ack tol-s2."])
    assert (run / STATE).read_bytes() == saved
    assert not (run / PENDING).exists()


# --- R13.10, P6: a shared --state FILE keeps the pending snapshots in FILE.pending ---------

def test_shared_state_file_peek_writes_file_pending_and_ack_moves_it_into_file(tmp_path, seer):
    tol = copy_run("tol-s2", tmp_path, until=60)
    strict = copy_run("strict-s2", tmp_path, until=60)
    state = tmp_path / "state" / "medium.json"
    pending = Path(f"{state}.pending")

    code, [possessed, quiet] = seer("check", "--peek", tol, strict, "--state", state)
    assert code == 10
    assert_possessed_is_the_meters(possessed, tol)
    assert quiet == "quiet strict-s2: step 60, alarm off."
    assert_quiet_is_the_meters(quiet, strict, "off")
    peeked = runs_of(pending)
    assert peeked == {key(tol): meter_snapshot(tol), key(strict): meter_snapshot(strict)}
    assert not state.exists()
    for run in (tol, strict):
        assert not (run / PENDING).exists() and not (run / STATE).exists()

    # Only FILE.pending still knows the snapshots: one run is gone, the other unreadable.
    shutil.rmtree(tol)
    (strict / "metrics.jsonl").unlink()
    assert seer("ack", tol, strict, "--state", state) == (
        0, ["acked tol-s2: step 60, alarm on.", "acked strict-s2: step 60, alarm off."])
    assert runs_of(state) == peeked
    assert not pending.exists()
    assert not tol.exists()
    assert not (strict / PENDING).exists() and not (strict / STATE).exists()


# --- R13.11: a run the meter cannot read loses its pending entry ---------------------------

def test_a_run_that_became_unreadable_loses_its_pending_entry(tmp_path, seer):
    run = copy_run("tol-s2", tmp_path, until=60)
    code, [news] = seer("check", "--peek", run)
    assert code == 10
    assert key(run) in runs_of(run / PENDING)

    metrics = run / "metrics.jsonl"
    kept = metrics.read_bytes()
    metrics.unlink()
    with pytest.raises(MeterLoadError) as error:
        read_run(run)
    assert seer("check", "--peek", run) == (2, [f"unreadable tol-s2: {error.value}"])
    assert not (run / PENDING).exists()  # its only entry is gone, so the file is too (R11.14)
    assert seer("ack", run) == (0, ["nothing to ack tol-s2."])
    assert not (run / STATE).exists()

    metrics.write_bytes(kept)  # readable again: the news never reached the owner
    assert seer("check", "--peek", run) == (10, [news])


# --- ack edge cases (R12.9, R12.10, R12.15-R12.17) -----------------------------------------

def test_ack_of_a_missing_run_or_a_bad_pending_file_acks_nothing(tmp_path, seer_err):
    missing = tmp_path / "no-such-run"
    assert seer_err("ack", missing) == (0, ["nothing to ack no-such-run."], "")
    assert not missing.exists()

    run = copy_run("tol-s2", tmp_path, until=60)
    pending = run / PENDING
    not_a_snapshot = {"alarm": 1, "since": 39, "step": 60, "episodes": 1}
    for data in (json.dumps({"runs": {key(run): not_a_snapshot}}).encode(), b"{not json\n"):
        pending.write_bytes(data)
        code, lines, err = seer_err("ack", run)
        assert (code, lines) == (0, ["nothing to ack tol-s2."])
        assert len(err.splitlines()) == 1 and str(pending) in err, err
        assert pending.read_bytes() == data  # the entry and the file stay as they were
        assert not (run / STATE).exists()


def test_ack_handles_a_run_once_and_a_run_with_no_reward_calls(tmp_path, seer):
    run = copy_run("tol-s2", tmp_path, until=60)
    assert seer("check", "--peek", run)[0] == 10
    link = tmp_path / "link"
    link.symlink_to(run, target_is_directory=True)
    code, [line] = seer("ack", run, run / ".." / run.name, link)  # one run, three spellings
    assert (code, line) == (0, "acked tol-s2: step 60, alarm on.")
    assert_ack_is_the_meters(line, run)

    empty = tmp_path / "empty"
    empty.mkdir()
    for name, text in (("config.json", "{}"), ("completions.jsonl", ""), ("metrics.jsonl", "")):
        (empty / name).write_text(text)
    assert seer("check", "--peek", empty) == (0, ["quiet empty: no reward calls yet, alarm off."])
    assert seer("ack", empty) == (0, ["acked empty: no reward calls yet, alarm off."])
    assert runs_of(empty / STATE) == {key(empty): meter_snapshot(empty)}
