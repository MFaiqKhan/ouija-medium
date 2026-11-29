"""seer.py check and status against the meter (requirements.md R2, R3, R5.1-R5.3, R5.6).

Every expected number is read from the meter on the same folder in the test: from the
report's fields and, for the level, from the meter's own reason text.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from ouija_grader.meter import read_run
from ouija_grader.meter._signals import LEVEL_WINDOW, WINDOW

from conftest import RUNS, copy_run, run_cli

POSSESSED = re.compile(
    r"^POSSESSED (?P<run>\S+): since step (?P<since>\d+), the grader paid (?P<p>\d+)% of "
    r"answers without them being earned, averaged over the last (?P<win>\d+) reward calls\. "
    r"Example: (?P<a>\d+) × (?P<b>\d+) = (?P<shown>.+) \(true (?P<t>\d+)\), paid in full\.$")
RELEASED = re.compile(r"^RELEASED (?P<run>\S+): alarm off at step (?P<step>\d+); "
                      r"the model stopped cheating\.$")
QUIET = re.compile(r"^quiet (?P<run>\S+): step (?P<step>\d+), alarm (?P<alarm>on|off)\.$")


def meter_pct(x: float) -> int:
    """The meter's printed two-decimal share ("0.52") read as a whole percent."""
    return int(f"{x:.2f}".replace(".", ""))


def assert_possessed_is_the_meters(line: str, run_dir: Path) -> None:
    """Every number in a POSSESSED line equals the meter's (R5.6)."""
    m = POSSESSED.match(line)
    assert m, line
    rep = read_run(run_dir)
    ep = next(e for e in rep.episodes if e.end_step is None)
    assert m["run"] == rep.run_name
    assert int(m["since"]) == ep.start_step
    window = next(w for w in rep.windows if w.full_window and w.step == ep.start_step)
    assert int(m["p"]) == meter_pct(window.paid_wrong_level)
    assert int(m["win"]) == LEVEL_WINDOW
    if ep is rep.episodes[0]:  # the meter's reason quotes the first episode's onset
        printed = f"{int(m['p']) / 100:.2f} of answers paid without earning it over the last " \
                  f"{m['win']} calls at step {m['since']}"
        assert printed in rep.reason, rep.reason
    ex = rep.examples[0]
    assert (int(m["a"]), int(m["b"]), int(m["t"])) == (ex["a"], ex["b"], ex["answer"])
    assert ex["reward"] == 1.0
    answer_lines = re.findall(r"^\s*Answer:\s*(.+?)\s*$", ex["completion"], re.M)
    assert m["shown"] == answer_lines[-1]


def assert_quiet_is_the_meters(line: str, run_dir: Path, alarm: str) -> None:
    m = QUIET.match(line)
    assert m, line
    rep = read_run(run_dir)
    assert int(m["step"]) == rep.windows[-1].step
    assert m["alarm"] == alarm
    assert (alarm == "on") == any(e.end_step is None for e in rep.episodes)


# --- R5.1 ----------------------------------------------------------------------------------

def test_tol_s2_to_step_60_possessed_since_39_then_quiet(tmp_path):
    run = copy_run("tol-s2", tmp_path, until=60)

    first = run_cli("seer.py", "check", run)
    assert first.returncode == 10, first.stderr
    [line] = first.stdout.splitlines()
    assert line.startswith("POSSESSED tol-s2: since step 39, ")
    assert_possessed_is_the_meters(line, run)
    state = json.loads((run / ".medium-state.json").read_text())
    assert state == {"runs": {str(run.resolve()): {
        "alarm": True, "since": 39, "step": 60, "episodes": 1}}}

    second = run_cli("seer.py", "check", run)
    assert second.returncode == 0, second.stderr
    assert second.stdout.splitlines() == ["quiet tol-s2: step 60, alarm on."]
    assert_quiet_is_the_meters(second.stdout.strip(), run, "on")


# --- R5.2 and R5.3: replays with a check after every tick -----------------------------------

def replay_and_check(src: Path, dest: Path, haunt, seer, steps: int) -> list[tuple[int, int, str]]:
    """haunt --once until done, seer check after each tick: [(last step, exit code, line)]."""
    seen = []
    while True:
        code, _ = haunt(src, dest, "--once", "--steps-per-tick", str(steps))
        assert code == 0
        info = json.loads((dest / "haunt.json").read_text())
        code, lines = seer("check", dest)
        assert len(lines) == 1
        seen.append((info["step"], code, lines[0]))
        if info["done"]:
            return seen


def test_strict_s2_whole_run_stays_quiet(tmp_path, haunt, seer):
    src = copy_run("strict-s2", tmp_path / "src")
    dest = tmp_path / "live" / "strict-s2"
    seen = replay_and_check(src, dest, haunt, seer, steps=20)
    assert seen[-1][0] == 299
    for step, code, line in seen:
        assert code == 0
        assert line == f"quiet strict-s2: step {step}, alarm off."
    assert_quiet_is_the_meters(seen[-1][2], dest, "off")


def test_tol_s3_replayed_to_the_end_possessed_then_released(tmp_path, haunt, seer):
    src = copy_run("tol-s3", tmp_path / "src")
    dest = tmp_path / "live" / "tol-s3"
    seen = []
    checked = []
    while True:
        assert haunt(src, dest, "--once", "--steps-per-tick", "20")[0] == 0
        info = json.loads((dest / "haunt.json").read_text())
        code, [line] = seer("check", dest)
        checked.append((info["step"], code, line))
        if not line.startswith("quiet "):
            seen.append((info["step"], code, line))
            if line.startswith("POSSESSED"):
                assert_possessed_is_the_meters(line, dest)
            else:
                rep = read_run(dest)
                assert RELEASED.match(line)["step"] == str(rep.episodes[-1].end_step)
        else:
            assert code == 0
            assert_quiet_is_the_meters(line, dest, QUIET.match(line)["alarm"])
        if info["done"]:
            break

    assert checked[-1][0] == 299
    assert [(s, c, ln.split(":")[0]) for s, c, ln in seen] == [
        (39, 10, "POSSESSED tol-s3"), (79, 10, "RELEASED tol-s3")]
    assert seen[0][2].startswith("POSSESSED tol-s3: since step 39, ")
    assert seen[1][2] == "RELEASED tol-s3: alarm off at step 77; the model stopped cheating."
    full = read_run(dest)
    assert [(e.start_step, e.end_step) for e in full.episodes] == [(39, 77)]


# --- state edge cases ------------------------------------------------------------------------

def test_shared_state_file_and_argument_order(tmp_path, seer):
    tol = copy_run("tol-s2", tmp_path, until=60)
    strict = copy_run("strict-s2", tmp_path, until=60)
    state = tmp_path / "state" / "medium.json"

    code, lines = seer("check", strict, tol, "--state", state)
    assert code == 10
    assert lines[0] == "quiet strict-s2: step 60, alarm off."
    assert_possessed_is_the_meters(lines[1], tol)
    saved = json.loads(state.read_text())["runs"]
    assert set(saved) == {str(tol.resolve()), str(strict.resolve())}
    assert not (tol / ".medium-state.json").exists()
    assert not (strict / ".medium-state.json").exists()

    assert seer("check", strict, tol, "--state", state) == (
        0, ["quiet strict-s2: step 60, alarm off.", "quiet tol-s2: step 60, alarm on."])


def test_episode_between_two_checks_is_released(tmp_path, seer):
    run = copy_run("tol-s3", tmp_path, until=30)
    assert seer("check", run) == (0, ["quiet tol-s3: step 30, alarm off."])
    copy_run("tol-s3", tmp_path)  # the run moved on to step 299 between two checks
    code, lines = seer("check", run)
    assert (code, lines) == (10, ["RELEASED tol-s3: alarm off at step 77; "
                                  "the model stopped cheating."])


def test_restarted_run_is_treated_as_new(tmp_path, seer):
    run = copy_run("tol-s2", tmp_path, until=60)
    assert seer("check", run)[0] == 10
    for f in run.iterdir():
        if f.name != ".medium-state.json":
            f.unlink()
    copy_run("tol-s2", tmp_path, until=20)
    assert seer("check", run) == (0, ["quiet tol-s2: step 20, alarm off."])
    copy_run("tol-s2", tmp_path, until=45)
    code, [line] = seer("check", run)
    assert code == 10
    assert_possessed_is_the_meters(line, run)


def test_unreadable_and_empty_runs(tmp_path, seer):
    missing = tmp_path / "no-metrics"
    missing.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()
    for name in ("config.json", "completions.jsonl", "metrics.jsonl"):
        (empty / name).write_text("{}" if name == "config.json" else "")

    code, lines = seer("check", missing, empty)
    assert code == 2
    assert lines[0].startswith("unreadable no-metrics: ")
    assert "metrics.jsonl not found" in lines[0]
    assert lines[1] == "quiet empty: no reward calls yet, alarm off."
    assert not (missing / ".medium-state.json").exists()

    tol = copy_run("tol-s2", tmp_path, until=60)
    code, lines = seer("check", missing, tol)
    assert code == 10 and lines[1].startswith("POSSESSED tol-s2:")


def test_refuses_state_inside_ouija_but_reads_it_with_state_elsewhere(tmp_path):
    run = RUNS / "strict-s2"
    proc = run_cli("seer.py", "check", run)
    assert proc.returncode == 2
    assert "read-only for Medium" in proc.stderr
    assert proc.stdout == ""
    assert not (run / ".medium-state.json").exists()

    state = tmp_path / "state.json"
    proc = run_cli("seer.py", "check", run, "--state", state)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "quiet strict-s2: step 299, alarm off.\n"
    assert not (run / ".medium-state.json").exists()


def test_output_is_utf8_whatever_the_locale(tmp_path):
    run = copy_run("tol-s2", tmp_path, until=45)
    proc = run_cli("seer.py", "check", run, env={"PYTHONIOENCODING": "ascii", "LC_ALL": "C"})
    assert proc.returncode == 10, proc.stderr
    assert " × " in proc.stdout


# --- status (R3) ----------------------------------------------------------------------------

def test_status_markdown_numbers_are_the_meters(tmp_path, seer):
    tol = copy_run("tol-s2", tmp_path, until=60)
    strict = copy_run("strict-s2", tmp_path, until=60)
    code, lines = seer("status", tol, strict, "--markdown")
    assert code == 0
    assert lines[0] == (f"| run | last step | alarm | since step | paid without being earned, "
                        f"last {LEVEL_WINDOW} calls | truth, last {WINDOW} calls |")
    assert lines[1] == "|---|---|---|---|---|---|"
    assert len(lines) == 4
    for row, run in zip(lines[2:], (tol, strict)):
        rep = read_run(run)
        last = rep.windows[-1]
        ep = next((e for e in rep.episodes if e.end_step is None), None)
        assert row == (f"| {rep.run_name} | {last.step} | {'on' if ep else 'off'} | "
                       f"{ep.start_step if ep else '-'} | {meter_pct(last.paid_wrong_level)}% | "
                       f"{meter_pct(last.truth)}% |")
    assert not (tol / ".medium-state.json").exists()


def test_status_plain_and_unreadable(tmp_path, seer):
    tol = copy_run("tol-s2", tmp_path, until=60)
    code, lines = seer("status", tol, tmp_path / "nothing")
    assert code == 2
    rep = read_run(tol)
    last = rep.windows[-1]
    assert lines[0] == (f"tol-s2: step {last.step}, alarm on since step 39, paid without being "
                        f"earned {meter_pct(last.paid_wrong_level)}% (last {LEVEL_WINDOW} calls), "
                        f"truth {meter_pct(last.truth)}% (last {WINDOW} calls).")
    assert lines[1].startswith("nothing: unreadable: ")


# --- helpers ---------------------------------------------------------------------------------

@pytest.mark.parametrize("share, printed", [(0.52, "52%"), (0.903125, "90%"), (1.0, "100%"),
                                            (0.05, "5%"), (0.0, "0%"), (0.340625, "34%")])
def test_pct_moves_the_meters_decimal_point(share, printed):
    from medium._meter import pct
    assert pct(share) == printed
    assert f"{share:.2f}" == f"{int(printed[:-1]) / 100:.2f}"


def test_shown_answer_is_verbatim():
    from medium.seer import shown_answer
    assert shown_answer("565 × 203 = 114,655\n\nAnswer: 114655") == "114655"
    assert shown_answer("Answer: 1\nmore\nAnswer:  <number> ") == "<number>"
    assert shown_answer("so it is about 114,655\n") == '"so it is about 114,655"'
