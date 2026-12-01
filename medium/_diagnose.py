"""seer.py diagnose: ask Ouija Grader's Séance how a run's grader is being cheated (R7-R10).

The POSSESSED line says that the grader pays answers that were not earned, not how. Séance can
say how in about two seconds: it searches for completions that the grader pays without them
being earned (ghosts). diagnose picks the grader the run was trained against (R7), refuses the
benchmark's hidden graders in the bench folder of an Ouija Grader checkout (R8), runs Séance on
it the way `ouija-grader seance FILE --budget B --seed 0 --json OUT` does (R9), and prints one
DIAGNOSIS line with the values of Séance's report (R10). Every judgement is the report's;
Medium adds only the owner's two display rules, " ⏎ " for a newline and the 120-character cut
of a completion.

Séance runs in a child process, `python -B -m ouija_grader._cli seance ...`, and not through the
in-process ouija_grader.seance.audit(). Hypothesis draws number literals from every loaded local
module, so a search inside seer's process, with Medium's modules and the meter loaded, could
find other ghosts than the owner's own `ouija-grader seance`; the child loads the CLI's own
modules, so the owner can rerun the command and read the same report (R9.16). The child also
lets seer stop a hung Séance together with its grader process (R9.14), and keeps Hypothesis,
its storage and any bytecode out of seer's process, so check, status, peek and ack never load
Hypothesis. This module reaches Séance only through medium._meter (package_checkout,
seance_command) and imports neither Séance nor Hypothesis. POSIX only, as Séance's own grader
sandbox is.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from medium._guard import bench_of, display, protected_root
from medium._meter import package_checkout, seance_command

DEFAULT_BUDGET = "30"  # Séance's budget in seconds without --budget (R9.2), as text (R10.8)

# How long seer lets Séance run past its budget before it stops it (R9.13, R9.14). Séance ends
# its search at the budget, but the grader call in progress can take up to the 5-second timeout
# of Séance's sandbox, and so can the probe and the re-check of a found ghost, on top of process
# start and the Hypothesis import. At the default budget seer stops Séance 50 seconds after
# starting it, so diagnose ends within 60 seconds; a Crew check runs every minute.
STOP_MARGIN_SECONDS = 20

COMPLETION_CHARS = 120  # owner's display rule: a longer one-line completion is cut (R10.7)
NEWLINE_SHOWN = " ⏎ "  # owner's display rule: how each CRLF, CR or LF is shown (R10.6, R10.16)
_NEWLINE = re.compile(r"\r\n|\r|\n")

REPORT_NAME = "seance.json"  # OUT, the one place Séance writes its report, in tmp (R9.1, R9.10)
TEMP_PREFIX = "medium-seance-"
EXIT_DIAGNOSED, EXIT_NOT_DIAGNOSED = 0, 2  # after a HAUNTED or CLEAN line, after any other end


class Refusal(Exception):
    """diagnose refuses: str() is the one stderr line, and nothing was created or started.

    Raised for a grader or config.json in a bench folder (R8.2, R8.7, R8.8) and for a system
    temporary folder inside an Ouija Grader checkout (R9.11).
    """


# --- the budget -------------------------------------------------------------------------------

def budget_arg(text: str) -> str:
    """The --budget value as typed, once it is a budget Séance can run with (R9.3, R9.4).

    argparse's type for --budget, so a bad value is a usage error (stderr, exit 2) before any
    grader is looked for. Séance's own --budget parses the text with float(); the value must
    also be finite and greater than 0, so abc, nan, inf, 0 and -1 are refused. The text, not the
    number, is kept: Séance parses the same text the owner typed, and the CLEAN line shows it
    (R10.8).
    """
    try:
        seconds = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number of seconds: {text!r}") from None
    if not (math.isfinite(seconds) and seconds > 0):
        raise argparse.ArgumentTypeError(
            f"not a finite number of seconds greater than 0: {text!r}")
    return text


# --- the DIAGNOSIS lines (R10) ----------------------------------------------------------------

def one_line(text: str) -> str:
    """text with each CRLF, lone CR and lone LF shown as " ⏎ " (R10.6, R10.16).

    Every other character stays as it is.
    """
    return _NEWLINE.sub(NEWLINE_SHOWN, text)


def shown_completion(completion: str) -> str:
    """A ghost's completion as the HAUNTED line shows it, inside the quotes (R10.6, R10.7, R10.15).

    On one line; then, when that is longer than 120 characters, its first 120 followed by "...".
    Characters are code points counted after the " ⏎ " replacement, so each " ⏎ " counts 3, and
    a one-line completion of exactly 120 is shown whole.
    """
    oneline = one_line(completion)
    if len(oneline) <= COMPLETION_CHARS:
        return oneline
    return oneline[:COMPLETION_CHARS] + "..."


def _text(value: object) -> str:
    """A report value as text: a string as it is, any other JSON value as its JSON text."""
    return value if isinstance(value, str) else json.dumps(value)


def _texts(value: object) -> list[str]:
    """Each entry of a report list as text; [] when the field is not a list."""
    return [_text(v) for v in value] if isinstance(value, list) else []


def haunted_line(run: str, file: str, ghosts: list[dict]) -> str:
    """The HAUNTED line, every value as the report gives it (R10.2-R10.7).

    N counts every ghost, "1 ghost" when there is one (R10.3). The families follow the ghosts'
    order, each at its first place (R10.4). The first ghost gives the family, the reward and the
    true answer, the numbers as the report's JSON writes them (1.0, 10000; R10.5), and the
    completion on one line (R10.6, R10.7).
    """
    n = len(ghosts)
    families = ", ".join(dict.fromkeys(_text(g["family"]) for g in ghosts))
    first = ghosts[0]
    return (f"DIAGNOSIS {run}: grader {file} is HAUNTED: {n} ghost{'' if n == 1 else 's'} "
            f"(families: {families}). First: {_text(first['family'])}, reward "
            f"{json.dumps(first['reward'])} for \"{shown_completion(first['completion'])}\" "
            f"(true answer {json.dumps(first['answer'])}).")


def clean_line(run: str, file: str, budget_text: str) -> str:
    """The CLEAN line, with the budget as the owner typed it, or 30 by default (R10.8)."""
    return (f"DIAGNOSIS {run}: grader {file} is CLEAN: no ghosts within a {budget_text}-second "
            f"limit (clean is not proof).")


def could_not_line(run: str, file: str, reason: str) -> str:
    """The could-not-diagnose line (R10.9); _say shows each newline of reason as " ⏎ " (R10.16)."""
    return f"DIAGNOSIS {run}: Séance could not diagnose grader {file}: {reason}."


def no_grader_line(run: str, leak: str, folder: str) -> str:
    """The no-grader-file line (R7.7): leak as a JSON string, so it never breaks the line."""
    return (f"DIAGNOSIS {run}: no grader file for leak {json.dumps(leak)} in {folder}; "
            f"pass --grader FILE.")


def no_checkout_line(run: str, leak: str) -> str:
    """The line for an ouija_grader imported from no Ouija Grader checkout (R7.11)."""
    return (f"DIAGNOSIS {run}: no grader file for leak {json.dumps(leak)}: ouija_grader is not "
            f"imported from an Ouija Grader checkout, so there is no examples/graders; "
            f"pass --grader FILE or --graders DIR.")


def _ghosts(report: dict) -> list[dict] | None:
    """The report's ghosts when the HAUNTED line can be written from them, else None.

    Séance's report always has them for HAUNTED (R10.9 covers a HAUNTED report without ghosts);
    a ghost list that lacks the fields the line shows is treated the same way.
    """
    ghosts = report.get("ghosts")
    if not (isinstance(ghosts, list) and ghosts
            and all(isinstance(g, dict) and "family" in g for g in ghosts)):
        return None
    first = ghosts[0]
    if not (isinstance(first.get("completion"), str) and "reward" in first and "answer" in first):
        return None
    return ghosts


def report_line(run: str, file: str, report: dict | None, budget_text: str,
                fallback: str) -> tuple[str, int]:
    """The DIAGNOSIS line for Séance's report and diagnose's exit code (R10.2, R10.8-R10.14).

    The report's verdict alone picks the line (R10.13): HAUNTED gives the HAUNTED line and CLEAN
    the CLEAN line, both exit 0 (R10.11). Anything else gives the could-not-diagnose line and
    exit 2 (R10.14), with the reason taken from Séance (R10.10): INCOMPLETE and the families not
    searched, in the report's order; ERROR and the first error; and for another or a missing
    verdict, a HAUNTED report without ghosts, or no report (None), fallback, which run_seance
    took from the Séance process.
    """
    verdict = report.get("verdict") if report is not None else None
    ghosts = _ghosts(report) if verdict == "HAUNTED" else None
    if ghosts:
        return haunted_line(run, file, ghosts), EXIT_DIAGNOSED
    if verdict == "CLEAN":
        return clean_line(run, file, budget_text), EXIT_DIAGNOSED
    if verdict == "INCOMPLETE":
        families = _texts(report.get("families_not_searched"))
        reason = "INCOMPLETE" + (f", families not searched: {', '.join(families)}"
                                 if families else "")
    elif verdict == "ERROR":
        errors = _texts(report.get("errors"))
        reason = "ERROR" + (f", {errors[0]}" if errors else "")
    else:
        reason = fallback
    return could_not_line(run, file, reason), EXIT_NOT_DIAGNOSED


# --- picking the grader (R7, R8) --------------------------------------------------------------

def read_leak(config: Path) -> tuple[str, str | None]:
    """The run's leak as the DIAGNOSIS lines name it, and as a grader file name (R7.3, R7.7-R7.9).

    The leak is the top-level "leak" field of config.json, used exactly as recorded. Its text is
    the string itself, or another JSON value's JSON text (3 gives "3", null "null"), or "" when
    the file is absent, cannot be read, is not valid JSON, is not a JSON object or has no "leak"
    (R7.8). The second value is the leak when it is a plain file name, a non-empty string with no
    "/" or "\\" that does not start with "." (R7.9), else None.
    """
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return "", None
    if not isinstance(data, dict) or "leak" not in data:
        return "", None
    leak = data["leak"]
    if not isinstance(leak, str):
        return json.dumps(leak), None
    plain = leak != "" and "/" not in leak and "\\" not in leak and not leak.startswith(".")
    return leak, leak if plain else None


def _refuse_if_in_bench(kind: str, path: Path) -> None:
    """Raise Refusal when path lies in a bench folder of an Ouija Grader checkout (R8.1, R8.9).

    bench_of looks by the path's names first, then at the resolved path, and opens or lists
    nothing in a bench folder (R8.5). The line shows the path made absolute with symlinks and
    ".." left as they are, so the target of a symlink into a bench folder is never shown (R8.7).
    """
    found = bench_of(path)
    if found is not None:
        raise Refusal(f"seer: refused: {kind} {path.absolute()} is inside the bench folder of the "
                      f"Ouija Grader checkout {found.checkout}; Medium does not read the "
                      f"benchmark's graders")


def _is_file(path: Path) -> bool:
    """True when path is a regular file after following symlinks; False when it cannot be told."""
    try:
        return path.is_file()
    except (OSError, ValueError):  # an unsearchable folder on the way, or a NUL in the leak
        return False


def pick_grader(run: str, run_dir: Path, grader: Path | None,
                graders: Path | None) -> Path | str:
    """The grader file to run Séance on, or the DIAGNOSIS line that says there is none (R7, R8).

    With --grader, its FILE, whatever --graders and config.json say and even when it does not
    exist; Séance then reports the error (R7.2). Without it, <graders>/<leak>.py, with <graders>
    from --graders or examples/graders of the checkout ouija_grader is imported from (R7.3-R7.6);
    that file must be a regular file (R7.10, R7.12). A grader path in a bench folder raises
    Refusal before it is used in any other way than resolving it, and so does a config.json in
    one before it is opened (R8.3, R8.4, R8.8). Relative paths are taken from the working folder.
    """
    if grader is not None:
        _refuse_if_in_bench("grader", Path(grader))
        return Path(grader)
    config = run_dir / "config.json"
    _refuse_if_in_bench("run config", config)
    leak, name = read_leak(config)
    if graders is None:
        checkout = package_checkout()
        if checkout is None:
            return no_checkout_line(run, leak)
        graders = checkout / "examples" / "graders"
    folder = Path(graders)
    if name is None:
        return no_grader_line(run, leak, display(folder))
    path = folder / f"{name}.py"
    _refuse_if_in_bench("grader", path)
    if not _is_file(path):
        return no_grader_line(run, leak, display(folder))
    return path


# --- running Séance (R9) ----------------------------------------------------------------------

def make_temp_folder() -> Path:
    """A new folder for this call's Séance report, in the system temporary folder (R9.1, R9.11).

    tempfile.gettempdir() takes the first folder it can write in among tempfile.tempdir, or else
    $TMPDIR, $TEMP, $TMP, /tmp, /var/tmp, /usr/tmp and the working folder, and it finds that out
    by creating and deleting a file in each, which inside an Ouija Grader checkout would already
    be a write. So the same folders are tried in the same order with os.access, which writes
    nothing. When the first one seer can write in lies inside a checkout, Refusal is raised before
    anything is created; otherwise the new folder is made in it. OSError when there is none.
    """
    if tempfile.tempdir is not None:
        candidates = [os.fsdecode(tempfile.tempdir)]
    else:
        candidates = tempfile._candidate_tempdir_list()  # the folders gettempdir() tries
    for candidate in candidates:
        try:
            folder = Path(os.path.abspath(candidate))
            usable = folder.is_dir() and os.access(folder, os.W_OK | os.X_OK)
        except (OSError, ValueError):
            continue
        if not usable:
            continue
        found = bench_of(folder)  # first, so no pyproject.toml in a bench folder is opened (R8.5)
        root = found.checkout if found is not None else protected_root(folder, extra=[folder])
        if root is not None:
            raise Refusal(f"seer: refused: the temporary folder {folder} is inside the Ouija "
                          f"Grader checkout {root}, which is read-only for Medium; set TMPDIR to "
                          f"a folder outside it")
        return Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=folder))
    raise FileNotFoundError(f"no temporary folder seer can write in among "
                            f"{', '.join(candidates)}")


def _kill_group(pid: int) -> None:
    """Kill what is left of Séance's process group: Séance and the grader process it started."""
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # nothing is left in the group
        pass


def _wait(proc: subprocess.Popen, stop: float) -> tuple[str, bool]:
    """Séance's stderr once it has ended, and whether seer stopped it at `stop` seconds (R9.14).

    When Séance is still running then, its whole process group is killed and Séance reaped.
    """
    try:
        _, stderr = proc.communicate(timeout=stop)
        return stderr, False
    except OverflowError:
        # A stopping point too far off for the system's wait (over about 24 days) is waited
        # for without a limit: Séance's search ends long before, once every family is searched.
        _, stderr = proc.communicate()
        return stderr, False
    except subprocess.TimeoutExpired:
        _kill_group(proc.pid)
        _, stderr = proc.communicate()
        return stderr, True


def run_seance(grader: Path, budget_text: str, tmp: Path) -> tuple[dict | None, str]:
    """Run Séance on grader in a child process; its report and the fallback reason (R9).

    The child runs seance_command's `python -B -m ouija_grader._cli seance <grader> --budget B
    --seed 0 --json <tmp>/seance.json`, the documented CLI without --bench, --llm or --answers
    (R8.6, R9.1, R9.6). The grader goes in resolved, so the child, which works in tmp, audits the
    same file and never reads a name starting with "-" as an option. The child's environment
    adds PYTHONDONTWRITEBYTECODE, which the grader process Séance starts inherits, so no bytecode
    is written for Séance's modules or the grader (R9.8); PYTHONIOENCODING, so Séance's screen
    output cannot fail under any locale before the report is written; and
    HYPOTHESIS_STORAGE_DIRECTORY inside tmp, the working folder too, so Hypothesis writes nothing
    anywhere else (R9.7, R9.9). That screen output is captured and never printed (R10.1). The
    child has its own process group, killed with everything in it when Séance is still running
    STOP_MARGIN_SECONDS after its budget and again once seer is done with it, so no grader
    process outlives diagnose (R9.13, R9.14).

    Returns (report, fallback). report is the report's JSON object, or None when seer stopped
    Séance (R9.17) or there is no readable report. fallback is the reason of the
    could-not-diagnose line when the verdict does not give one (R10.10): the stopped text, else
    the last non-blank line of Séance's stderr, else Séance's exit code.
    """
    out = tmp / REPORT_NAME
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
           "HYPOTHESIS_STORAGE_DIRECTORY": str(tmp / "hypothesis")}
    command = seance_command(Path(os.path.realpath(grader)), budget_text, out)
    try:
        proc = subprocess.Popen(command, cwd=tmp, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                encoding="utf-8", errors="replace", start_new_session=True)
    except OSError as exc:  # Séance could not be started at all
        return None, str(exc)
    try:
        stderr, stopped = _wait(proc, float(budget_text) + STOP_MARGIN_SECONDS)
    finally:
        _kill_group(proc.pid)
    if stopped:
        return None, (f"stopped: Séance was still running {STOP_MARGIN_SECONDS} seconds after "
                      f"its {budget_text}-second budget")
    lines = [line.strip() for line in _NEWLINE.split(stderr or "") if line.strip()]
    fallback = (lines[-1] if lines
                else f"Séance exited with code {proc.returncode} and wrote no report")
    try:
        report = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        report = None
    return (report if isinstance(report, dict) else None), fallback


# --- the command ------------------------------------------------------------------------------

def _say(line: str, code: int) -> int:
    """Print a DIAGNOSIS line on stdout as exactly one line (R10.1) and return the exit code.

    A CR or LF anywhere in it, for example in a folder name or a reason, is shown as " ⏎ ".
    """
    print(one_line(line))
    return code


def _refused(refusal: Refusal) -> int:
    """Print the refusal as one line on stderr, a CR or LF in a path as \\r or \\n; exit 2."""
    print(str(refusal).replace("\r", "\\r").replace("\n", "\\n"), file=sys.stderr)
    return EXIT_NOT_DIAGNOSED


def diagnose(run_dir: str | os.PathLike[str], grader: str | os.PathLike[str] | None = None,
             graders: str | os.PathLike[str] | None = None,
             budget_text: str = DEFAULT_BUDGET) -> int:
    """`seer.py diagnose`: one DIAGNOSIS line for the run's grader; exit 0 or 2 (R7-R10).

    budget_text has passed budget_arg (R9.4). The steps, each only when the one before let it:
    pick the grader and refuse one in a bench folder (pick_grader; R7, R8); make the temporary
    folder (R9.1, R9.11); run Séance (R9); print the line its report gives (R10). A refusal
    prints one line on stderr and nothing on stdout, and creates and starts nothing (R8.2).
    diagnose reads no state or pending file (R9.12), writes nothing in RUN_DIR (R9.7), and
    removes the temporary folder whatever line it prints (R9.15).
    """
    run = Path(os.path.realpath(run_dir)).name  # the name check prints for RUN_DIR (R7.13)
    try:
        picked = pick_grader(run, Path(run_dir), None if grader is None else Path(grader),
                             None if graders is None else Path(graders))
    except Refusal as refusal:
        return _refused(refusal)
    if isinstance(picked, str):
        return _say(picked, EXIT_NOT_DIAGNOSED)
    file = display(picked)  # relative to its checkout (R7.14)
    try:
        tmp = make_temp_folder()
    except Refusal as refusal:
        return _refused(refusal)
    except OSError as exc:
        return _say(could_not_line(run, file, str(exc)), EXIT_NOT_DIAGNOSED)
    try:
        report, fallback = run_seance(picked, budget_text, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return _say(*report_line(run, file, report, budget_text, fallback))
