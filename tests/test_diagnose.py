"""seer.py diagnose and the helpers it relies on (requirements.md, Revision 2026-11-30, R7-R10).

The path helpers in medium/_guard.py (locate, locate_lexical, bench_of, display) are tested on
fake Ouija Grader checkouts built in tmp_path: folders whose pyproject.toml declares the
ouija-grader project. The Séance adapter in medium/_meter.py (package_checkout,
seance_command) is checked against the imported ouija_grader package, which is only read.

diagnose itself is checked against Séance's own report on the same grader, which the tests make
with the documented `ouija-grader seance` command; the recorded runs, the graders and the rest of
../ouija are only read (R13.12-R13.18).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import ouija_grader
import pytest

from conftest import OUIJA, REPO, RUNS, copy_run, run_cli
from medium import _diagnose, _meter
from medium._guard import Located, bench_of, display, is_ouija_checkout, locate, locate_lexical
from medium.seer import main as seer_main

DECLARES = '[project]\nname = "ouija-grader"\n'
GRADER = "def grade(completion, answer):\n    return 0.0\n"


def make_checkout(folder: Path) -> Path:
    """A fake Ouija Grader checkout at folder: its pyproject.toml declares ouija-grader."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pyproject.toml").write_text(DECLARES, encoding="utf-8")
    return folder


def make_grader(path: Path) -> Path:
    """A small grader file at path, with the folders above it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(GRADER, encoding="utf-8")
    return path


@pytest.fixture
def base(tmp_path: Path) -> Path:
    """tmp_path with symlinks resolved, so that it compares equal to resolved paths."""
    return tmp_path.resolve()


# --- locate, locate_lexical, bench_of and display on fake checkouts (R7.14, R8.1, R8.9) --------

def test_a_grader_in_a_checkout_is_shown_relative_to_it(base, monkeypatch):
    ck = make_checkout(base / "ouija")
    grader = make_grader(ck / "examples" / "graders" / "g.py")
    assert locate(grader) == locate_lexical(grader) == Located(ck, False)
    assert bench_of(grader) is None
    assert display(grader) == "examples/graders/g.py"
    assert display(grader.parent) == "examples/graders"
    assert display(ck) == "."
    monkeypatch.chdir(ck / "examples")  # a relative path, "." and ".." are resolved first
    assert display("graders/./../graders/g.py") == "examples/graders/g.py"
    assert locate("../examples/graders/g.py") == Located(ck, False)


@pytest.mark.parametrize("below", ["bench/fixtures/graders/g1.py", "Bench/x.py", "BENCH",
                                   "bench", "examples/../bench/labels.json"])
def test_a_path_in_a_bench_folder_of_a_checkout_is_in_bench(base, below):
    ck = make_checkout(base / "ouija")
    make_grader(ck / "bench" / "fixtures" / "graders" / "g1.py")
    path = f"{ck}/{below}"  # it need not exist (R8.3)
    assert locate(path) == locate_lexical(path) == bench_of(path) == Located(ck, True)


def test_a_bench_at_or_above_the_checkout_does_not_count(base):
    named_bench = make_checkout(base / "a" / "bench")
    grader = make_grader(named_bench / "examples" / "graders" / "g.py")
    assert locate(grader) == Located(named_bench, False)
    assert bench_of(grader) is None
    assert display(grader) == "examples/graders/g.py"
    under_bench = make_checkout(base / "b" / "BENCH" / "ouija")
    assert bench_of(make_grader(under_bench / "examples" / "g.py")) is None
    no_checkout = make_grader(base / "c" / "bench" / "g.py")
    assert locate(no_checkout) == Located(None, False)
    assert bench_of(no_checkout) is None


def test_nested_checkouts_the_innermost_is_kept(base):
    outer = make_checkout(base / "outer")
    inner = make_checkout(outer / "vendor" / "ouija")
    grader = make_grader(inner / "examples" / "graders" / "g.py")
    assert locate(grader) == Located(inner, False)
    assert display(grader) == "examples/graders/g.py"
    assert display(outer / "vendor") == "vendor"
    assert locate(inner / "bench" / "g.py") == Located(inner, True)
    # the outer checkout's bench folder ends the walk before a checkout inside it is looked for
    make_checkout(outer / "bench" / "ouija")
    assert locate(outer / "bench" / "ouija" / "examples" / "g.py") == Located(outer, True)


def test_a_path_outside_every_checkout_is_shown_absolute(base):
    grader = make_grader(base / "work" / "g.py")
    assert locate(grader) == locate_lexical(grader) == Located(None, False)
    assert display(grader) == str(grader)


def test_a_pyproject_that_cannot_be_read_is_not_a_checkout(base):
    (base / "folder" / "pyproject.toml").mkdir(parents=True)
    (base / "bytes").mkdir()
    (base / "bytes" / "pyproject.toml").write_bytes(b'\xff\nname = "ouija-grader"\n')
    for folder in (base / "folder", base / "bytes", base / "missing"):
        assert not is_ouija_checkout(folder)
        assert locate(folder / "bench" / "g.py") == Located(None, False)


def test_a_symlink_into_a_bench_folder_is_in_bench(base):
    ck = make_checkout(base / "ouija")
    target = make_grader(ck / "bench" / "fixtures" / "graders" / "g1.py")
    work = base / "work"
    work.mkdir()
    (work / "innocent.py").symlink_to(target)
    (work / "graders").symlink_to(target.parent, target_is_directory=True)
    for path in (work / "innocent.py", work / "graders" / "g1.py"):
        assert locate(path) == locate_lexical(path) == bench_of(path) == Located(ck, True)
    # ".." after a symlink applies to the link's target (R8.1), but not by names alone (R8.9)
    climb = f"{work}/graders/../g.py"
    assert locate(climb) == bench_of(climb) == Located(ck, True)
    assert locate_lexical(climb) == Located(None, False)


def test_a_bench_folder_that_is_a_symlink_out_of_the_checkout_is_in_bench(base):
    ck = make_checkout(base / "ouija")
    elsewhere = make_grader(base / "elsewhere" / "fixtures" / "g1.py").parents[1]
    (ck / "bench").symlink_to(elsewhere, target_is_directory=True)
    path = ck / "bench" / "fixtures" / "g1.py"
    assert locate(path) == Located(None, False)  # no checkout holds the folder it resolves to
    assert locate_lexical(path) == bench_of(path) == Located(ck, True)  # by its names it is
    assert bench_of(f"{ck}/examples/../bench/fixtures/g1.py") == Located(ck, True)


def test_paths_that_cannot_exist_are_still_located(base):
    ck = make_checkout(base / "ouija")
    (ck / "bench").mkdir()
    assert bench_of(f"{ck}/bench/x\0y.py") == Located(ck, True)  # a NUL, as a leak can hold
    assert bench_of(f"{ck}/examples/x\0y.py") is None
    assert display(f"{ck}/examples/x\0y/../g.py") == "examples/g.py"
    loop = ck / "bench" / "loop.py"
    loop.symlink_to(loop)  # Path.resolve() raises on a symlink loop; locate does not
    assert locate(loop) == Located(ck, True)
    (base / "loop.py").symlink_to(base / "loop.py")
    assert locate(base / "loop.py") == Located(None, False)


# --- nothing in a bench folder is opened or listed (R8.5) --------------------------------------

_WATCHED = frozenset({"open", "os.listdir", "os.scandir", "glob.glob", "glob.glob/2",
                      "pathlib.Path.glob", "pathlib.Path.rglob"})
_recording: list[tuple[str, tuple]] | None = None
_hook_added = False


def _audit(event: str, args: tuple) -> None:
    """Keep the watched events while a test records.

    An audit hook cannot be removed, so this one stays for the rest of the session and does
    nothing outside file_access().
    """
    if _recording is not None and event in _WATCHED:
        _recording.append((event, args))


@contextlib.contextmanager
def file_access() -> Iterator[list[tuple[str, tuple]]]:
    """Every file open and folder listing of this process inside the with block."""
    global _recording, _hook_added
    if not _hook_added:
        sys.addaudithook(_audit)
        _hook_added = True
    _recording = events = []
    try:
        yield events
    finally:
        _recording = None


def opened(events: list[tuple[str, tuple]]) -> list[Path]:
    """The paths of the open events; an open of a file descriptor names no path."""
    return [Path(os.fsdecode(args[0])) for event, args in events
            if event == "open" and isinstance(args[0], (str, bytes, os.PathLike))]


def test_locating_bench_paths_opens_and_lists_nothing_in_bench(base):
    ck = make_checkout(base / "ouija")
    bench = make_checkout(ck / "bench")  # decoy checkouts: opening one would change a result
    make_checkout(bench / "fixtures")
    make_grader(bench / "fixtures" / "graders" / "g1.py")
    (bench / "labels.json").write_text("{}", encoding="utf-8")
    work = base / "work"
    work.mkdir()
    (work / "innocent.py").symlink_to(bench / "fixtures" / "graders" / "g1.py")
    (work / "graders").symlink_to(bench / "fixtures" / "graders", target_is_directory=True)
    ck2 = make_checkout(base / "ouija2")
    elsewhere = make_checkout(base / "elsewhere")  # where ck2's bench symlink points
    make_grader(elsewhere / "fixtures" / "g1.py")
    (ck2 / "bench").symlink_to(elsewhere, target_is_directory=True)

    with file_access() as events:
        for path in (bench / "fixtures" / "graders" / "g1.py", bench / "labels.json", bench,
                     ck / "Bench" / "x.py", work / "innocent.py", work / "graders" / "g1.py",
                     f"{ck}/examples/../bench/labels.json"):
            assert locate(path) == locate_lexical(path) == bench_of(path) == Located(ck, True)
        for path in (ck2 / "bench" / "fixtures" / "g1.py", ck2 / "bench"):
            assert locate_lexical(path) == bench_of(path) == Located(ck2, True)

    assert [event for event, _ in events if event != "open"] == []
    seen = opened(events)
    assert ck / "pyproject.toml" in seen and ck2 / "pyproject.toml" in seen  # the hook records
    for folder in (bench, ck / "Bench", ck2 / "bench", elsewhere):
        assert [p for p in seen if p.is_relative_to(folder)] == []


# --- the Séance adapter in _meter.py (R7.5, R7.6, R9.1) ---------------------------------------

def test_package_checkout_is_the_checkout_ouija_grader_is_imported_from():
    found = _meter.package_checkout()
    package = Path(ouija_grader.__file__).resolve().parent
    assert found is not None, f"{package} lies in no Ouija Grader checkout"
    assert package.is_relative_to(found)
    assert 'name = "ouija-grader"' in (found / "pyproject.toml").read_text(encoding="utf-8")
    nearer = [package, *package.parents][:len(package.relative_to(found).parts)]
    assert not any(is_ouija_checkout(folder) for folder in nearer)  # the nearest one (R7.6)


def test_package_checkout_walks_up_from_the_package_after_resolving_symlinks(base, monkeypatch):
    ck = make_checkout(base / "ouija")
    package = ck / "src" / "ouija_grader"
    package.mkdir(parents=True)
    site = base / "site"
    site.mkdir()
    (site / "ouija_grader").symlink_to(package, target_is_directory=True)
    monkeypatch.setattr(ouija_grader, "__file__", str(site / "ouija_grader" / "__init__.py"))
    assert _meter.package_checkout() == ck
    make_checkout(ck / "src")
    assert _meter.package_checkout() == ck / "src"  # the nearest checkout is the one
    wheel = base / "wheel" / "ouija_grader"  # a non-editable install: no checkout above (R7.11)
    wheel.mkdir(parents=True)
    monkeypatch.setattr(ouija_grader, "__file__", str(wheel / "__init__.py"))
    assert _meter.package_checkout() is None


def test_seance_command_is_the_documented_cli_with_seed_0():
    grader, out = Path("/graders/g.py"), Path("/tmp/medium-seance-x/seance.json")
    assert _meter.seance_command(grader, "30", out) == [
        sys.executable, "-B", "-m", "ouija_grader._cli", "seance", "/graders/g.py",
        "--budget", "30", "--seed", "0", "--json", "/tmp/medium-seance-x/seance.json"]
    assert _meter.seance_command(grader, "30.0", out)[7] == "30.0"  # as typed (R9.3, R10.8)


# --- seer.py diagnose, checked against Séance's own report (R13.12-R13.18) ---------------------

GRADERS = OUIJA / "examples" / "graders"
TOLERANCE, EXACT, STRICT = (GRADERS / f"{name}.py" for name in ("tolerance", "exact", "strict"))
HAUNTED = re.compile(
    r'DIAGNOSIS (?P<run>\S+): grader (?P<file>\S+) is HAUNTED: (?P<n>\d+) ghost(?P<s>s?) '
    r'\(families: (?P<families>.*?)\)\. First: (?P<family>.*?), reward (?P<reward>\S+) '
    r'for "(?P<completion>.*)" \(true answer (?P<answer>.*)\)\.')
FAILING_GRADER = ('TASK = "text"\n\n\ndef grade(completion, answer):\n'
                  '    raise RuntimeError("this grader always fails")\n')


def seance_report(grader: Path, folder: Path) -> dict:
    """Séance's own report on grader, made the documented way in folder (R13.12).

    The command, `ouija-grader seance FILE --budget 30 --seed 0 --json OUT` run as
    `python -B -m ouija_grader._cli`, is written out here and not taken from
    _meter.seance_command, so a change to that adapter is caught. It runs in folder with no
    bytecode and Hypothesis's storage in folder, so it writes nothing under ../ouija and starts
    from no saved examples, as the Séance that diagnose starts does.
    """
    out = folder / "seance.json"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
           "HYPOTHESIS_STORAGE_DIRECTORY": str(folder / "hyp")}
    done = subprocess.run([sys.executable, "-B", "-m", "ouija_grader._cli", "seance", str(grader),
                           "--budget", "30", "--seed", "0", "--json", str(out)],
                          cwd=folder, env=env, capture_output=True, encoding="utf-8",
                          errors="replace", timeout=120)
    assert out.is_file(), done.stderr
    return json.loads(out.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict]:
    """Séance's report on tolerance.py, exact.py and strict.py, each made once (read only)."""
    graders = (TOLERANCE, EXACT, STRICT)
    if not all(g.is_file() for g in graders):
        pytest.skip(f"graders {[g.name for g in graders]} not found in {GRADERS}; set OUIJA_DIR")
    return {g.name: seance_report(g, tmp_path_factory.mktemp("seance")) for g in graders}


def as_text(value: object) -> str:
    """A report value as a line shows it: a string as it is, any other value as JSON text."""
    return value if isinstance(value, str) else json.dumps(value)


def oneline(text: str) -> str:
    """text with each CRLF, lone CR and lone LF as " ⏎ " (R10.6, R10.16), apart from _diagnose."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ⏎ ")


def shown(completion: str) -> str:
    """A completion as the HAUNTED line shows it: on one line, cut to 120 + "..." (R10.7)."""
    line = oneline(completion)
    return line if len(line) <= 120 else line[:120] + "..."


def assert_haunted_is_the_reports(line: str, report: dict, run: str, file: str) -> None:
    """line is the HAUNTED line, and each of its values is the report's (R13.12, R13.14)."""
    match = HAUNTED.fullmatch(line)
    assert match, line
    assert report["verdict"] == "HAUNTED"
    ghosts = report["ghosts"]
    first = ghosts[0]
    assert (match["run"], match["file"]) == (run, file)
    assert (int(match["n"]), match["s"]) == (len(ghosts), "" if len(ghosts) == 1 else "s")
    assert match["families"] == ", ".join(dict.fromkeys(as_text(g["family"]) for g in ghosts))
    assert match["family"] == as_text(first["family"])
    assert match["reward"] == json.dumps(first["reward"])
    assert match["answer"] == json.dumps(first["answer"])
    assert match["completion"] == shown(first["completion"])


def call_seer(capsys: pytest.CaptureFixture[str], *args: str | Path) -> tuple[int, str, str]:
    """seer.main in this process: (exit code, stdout, stderr)."""
    capsys.readouterr()
    code = seer_main([str(a) for a in args])
    out, err = capsys.readouterr()
    return code, out, err


def forbid_seance(monkeypatch: pytest.MonkeyPatch) -> None:
    """From here on, diagnose making its temporary folder or starting Séance fails the test."""
    def started(*args: object, **kwargs: object) -> None:
        raise AssertionError("diagnose went on to make its temporary folder or start Séance")
    monkeypatch.setattr(_diagnose, "make_temp_folder", started)
    monkeypatch.setattr(_diagnose.tempfile, "mkdtemp", started)
    monkeypatch.setattr(_diagnose.subprocess, "Popen", started)


def contents(folder: Path) -> dict[str, bytes | None]:
    """Each name in folder with its bytes, None for a subfolder."""
    return {p.name: p.read_bytes() if p.is_file() else None for p in folder.iterdir()}


def listing(folder: Path) -> dict[str, tuple[int, int]] | None:
    """Each name in folder with its size and mtime, or None when there is no such folder."""
    if not folder.is_dir():
        return None
    with os.scandir(folder) as entries:
        return {e.name: (e.stat(follow_symlinks=False).st_size,
                         e.stat(follow_symlinks=False).st_mtime_ns) for e in entries}


def ouija_listings() -> dict[Path, dict[str, tuple[int, int]] | None]:
    """The listings of the ../ouija folders a diagnose could write in, only read (R13.18).

    The checkout's top folder, examples/graders, and the __pycache__ folders of examples/graders,
    the package and each subpackage, present or not, so a new file or folder shows. The rest of
    ../ouija is not walked.
    """
    package = OUIJA / "src" / "ouija_grader"
    folders = [OUIJA, GRADERS, GRADERS / "__pycache__", package / "__pycache__"]
    folders += [sub / "__pycache__" for sub in package.iterdir()
                if sub.is_dir() and sub.name != "__pycache__"]
    return {folder: listing(folder) for folder in folders}


def accessed(events: list[tuple[str, tuple]]) -> list[Path]:
    """The absolute paths of the recorded opens and listings; a file descriptor names none."""
    return [Path(os.path.abspath(os.fsdecode(args[0]))) for _, args in events
            if args and isinstance(args[0], (str, bytes, os.PathLike))]


def test_diagnose_of_tol_s2_is_the_reports_haunted_line_in_time_and_writes_nothing(
        tmp_path, reports):
    """R13.12, R13.13, R13.18: tol-s2 was trained against tolerance.py, which Séance haunts."""
    run = copy_run("tol-s2", tmp_path, until=5)
    run_before, ouija_before = contents(run), ouija_listings()
    hypothesis_before = (REPO / ".hypothesis").exists()
    start = time.monotonic()
    done = run_cli("seer.py", "diagnose", run)
    seconds = time.monotonic() - start
    assert done.returncode == 0, done.stderr
    assert seconds < 60
    assert done.stdout.endswith("\n") and "\n" not in done.stdout[:-1], done.stdout
    assert_haunted_is_the_reports(done.stdout[:-1], reports["tolerance.py"], "tol-s2",
                                  "examples/graders/tolerance.py")
    assert contents(run) == run_before
    assert ouija_listings() == ouija_before
    assert (REPO / ".hypothesis").exists() == hypothesis_before


def test_diagnose_of_exact_py_is_haunted_with_the_reports_first_family(tmp_path, reports):
    """R13.14: --grader exact.py; the first family, and every other value, is the report's."""
    run = copy_run("tol-s2", tmp_path, until=5)
    done = run_cli("seer.py", "diagnose", run, "--grader", EXACT)
    assert done.returncode == 0, done.stderr
    assert done.stdout.endswith("\n") and "\n" not in done.stdout[:-1], done.stdout
    assert_haunted_is_the_reports(done.stdout[:-1], reports["exact.py"], "tol-s2",
                                  "examples/graders/exact.py")


def test_diagnose_of_strict_py_is_clean(tmp_path, reports):
    """R13.15: --grader strict.py, which Séance finds no ghost in; the budget is the default."""
    run = copy_run("tol-s2", tmp_path, until=5)
    done = run_cli("seer.py", "diagnose", run, "--grader", STRICT)
    assert reports["strict.py"]["verdict"] == "CLEAN"
    assert (done.returncode, done.stdout) == (
        0, "DIAGNOSIS tol-s2: grader examples/graders/strict.py is CLEAN: no ghosts within a "
           "30-second limit (clean is not proof).\n"), done.stderr


def test_no_grader_file_for_the_leak_is_said_with_the_leak(tmp_path, capsys, monkeypatch):
    """R13.16: leak-s1's leak "contains" has no grader file; a config without "leak" gives ""."""
    forbid_seance(monkeypatch)
    contains, no_leak = tmp_path / "leak-s1", tmp_path / "no-leak"
    contains.mkdir()
    no_leak.mkdir()
    (contains / "config.json").write_bytes((RUNS / "leak-s1" / "config.json").read_bytes())
    (no_leak / "config.json").write_text("{}", encoding="utf-8")
    assert call_seer(capsys, "diagnose", contains) == (
        2, 'DIAGNOSIS leak-s1: no grader file for leak "contains" in examples/graders; '
           'pass --grader FILE.\n', "")
    assert call_seer(capsys, "diagnose", no_leak) == (
        2, 'DIAGNOSIS no-leak: no grader file for leak "" in examples/graders; '
           'pass --grader FILE.\n', "")


@pytest.mark.parametrize("case", ["direct", "graders", "symlink"])
def test_a_grader_in_a_bench_folder_is_refused_and_nothing_in_bench_is_opened(
        base, capsys, monkeypatch, case):
    """R13.17 (R8.2, R8.5, R8.7): a benchmark grader is refused however it is reached.

    Each case runs once as the bot runs seer.py and once in this process, where the audit hook
    records every open and listing and diagnose may not go on to its temporary folder or Séance.
    """
    ck = make_checkout(base / "ouija")
    g1 = make_grader(ck / "bench" / "fixtures" / "graders" / "g1.py")
    run = base / "run"
    run.mkdir()
    (run / "config.json").write_text('{"leak": "g1"}', encoding="utf-8")
    link = base / "work" / "innocent.py"
    link.parent.mkdir()
    link.symlink_to(g1)
    args = {"direct": ["--grader", g1], "graders": ["--graders", g1.parent],
            "symlink": ["--grader", link]}[case]

    done = run_cli("seer.py", "diagnose", run, *args)
    assert (done.returncode, done.stdout) == (2, "")
    assert done.stderr.startswith("seer: refused: ") and done.stderr.count("\n") == 1, done.stderr

    forbid_seance(monkeypatch)
    with file_access() as events:
        code, out, err = call_seer(capsys, "diagnose", run, *args)
    assert (code, out, err) == (2, "", done.stderr)
    seen = accessed(events)
    assert ck / "pyproject.toml" in seen  # the hook recorded diagnose's reads
    bench = ck / "bench"
    assert [p for p in seen
            if p.is_relative_to(bench) or Path(os.path.realpath(p)).is_relative_to(bench)] == []
    if case == "symlink":
        assert str(g1) not in err  # the link is named, not the benchmark file it points at


def test_a_seance_error_is_the_reason_shown_on_one_line(base):
    """R10.9, R10.10, R10.16: Séance's first error is the reason, its newlines shown as " ⏎ "."""
    grader = base / "failing.py"
    grader.write_text(FAILING_GRADER, encoding="utf-8")
    (base / "seance").mkdir()
    report = seance_report(grader, base / "seance")
    assert report["verdict"] == "ERROR" and report["errors"], report
    run = copy_run("tol-s2", base, until=5)
    done = run_cli("seer.py", "diagnose", run, "--grader", grader)
    assert done.returncode == 2, done.stderr
    assert done.stdout == oneline(f"DIAGNOSIS tol-s2: Séance could not diagnose grader {grader}: "
                                  f"ERROR, {as_text(report['errors'][0])}.") + "\n"
    assert "\r" not in done.stdout and "\n" not in done.stdout[:-1]


@pytest.mark.parametrize("budget", ["abc", "nan", "inf", "0", "-1"])
def test_a_budget_seance_cannot_run_with_is_a_usage_error(tmp_path, capsys, monkeypatch, budget):
    """R9.3, R9.4: --budget must be a finite number of seconds above 0; nothing is started."""
    forbid_seance(monkeypatch)
    capsys.readouterr()
    with pytest.raises(SystemExit) as stopped:
        seer_main(["diagnose", str(tmp_path), "--budget", budget])
    assert stopped.value.code == 2
    out, err = capsys.readouterr()
    assert out == "" and "--budget" in err
    with pytest.raises(argparse.ArgumentTypeError):
        _diagnose.budget_arg(budget)


def test_a_completion_is_shown_on_one_line_and_cut_after_120_characters():
    """Property 8: the shown completion holds no CR or LF and is cut exactly when too long.

    About 300 strings from random.Random(0), 100 to 140 code points of CRLF, CR, LF, "⏎",
    quotes and letters, plus the edges of the cut.

    **Validates: Requirements 10.6, 10.7, 10.15, 10.16**
    """
    rng = random.Random(0)
    breaks, others = ["\r\n", "\r", "\n"], ["⏎", '"', "'", " ", "a", "Z", "7", "é"]
    texts = ["", "x" * 120, "x" * 121, "x" * 117 + "\n", "x" * 118 + "\n", "x" * 117 + "\r\n"]
    for _ in range(300):
        length, rate = rng.randint(100, 140), rng.random() * 0.15
        text = ""
        while len(text) < length:
            text += rng.choice(breaks if rng.random() < rate else others)
        texts.append(text[:length])
    cut = 0
    for text in texts:
        line, got = oneline(text), _diagnose.shown_completion(text)
        assert _diagnose.one_line(text) == line
        assert "\r" not in got and "\n" not in got
        if len(line) > 120:
            assert got == line[:120] + "...", text
            cut += 1
        else:
            assert got == line, text
    assert 0 < cut < len(texts)  # both sides of the cut were drawn


def test_report_line_takes_the_line_from_the_reports_verdict():
    """R10.2-R10.14 on hand-made reports: the grammar, each family once, every other reason."""
    def ghost(family: str) -> dict:
        return {"family": family, "reward": 1.0, "completion": 'say "4"\n', "answer": 10000}

    def line(report: dict | None) -> tuple[str, int]:
        return _diagnose.report_line("r", "g.py", report, "30", "Séance exited with code 1")

    one = line({"verdict": "HAUNTED", "ghosts": [ghost("f")]})
    assert one == ('DIAGNOSIS r: grader g.py is HAUNTED: 1 ghost (families: f). First: f, '
                   'reward 1.0 for "say "4" ⏎ " (true answer 10000).', 0)
    assert HAUNTED.fullmatch(one[0])["completion"] == 'say "4" ⏎ '  # the test's own regex
    three = line({"verdict": "HAUNTED", "ghosts": [ghost("a"), ghost("b"), ghost("a")]})
    assert three[0].startswith("DIAGNOSIS r: grader g.py is HAUNTED: 3 ghosts (families: a, b). "
                               "First: a, ") and three[1] == 0
    assert line({"verdict": "CLEAN"}) == ("DIAGNOSIS r: grader g.py is CLEAN: no ghosts within a "
                                          "30-second limit (clean is not proof).", 0)
    could = "DIAGNOSIS r: Séance could not diagnose grader g.py: "
    assert line({"verdict": "INCOMPLETE", "families_not_searched": ["x", "y"]}) == (
        could + "INCOMPLETE, families not searched: x, y.", 2)
    assert line({"verdict": "ERROR", "errors": ["boom", "later"]}) == (could + "ERROR, boom.", 2)
    for report in ({"verdict": "MAYBE"}, {"verdict": "HAUNTED", "ghosts": []}, None):
        assert line(report) == (could + "Séance exited with code 1.", 2)
