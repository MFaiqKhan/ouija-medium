"""seer.py: tell when Ouija Grader's possession meter turns its alarm on or off (R2, R3, R7-R12).

    python medium/seer.py check RUN_DIR [RUN_DIR ...] [--state FILE] [--peek]
    python medium/seer.py ack RUN_DIR [RUN_DIR ...] [--state FILE]
    python medium/seer.py status RUN_DIR [RUN_DIR ...] [--markdown]
    python medium/seer.py diagnose RUN_DIR [--grader FILE] [--graders DIR] [--budget SECONDS]

check runs the meter on each run folder, compares the meter's alarm with the state saved at
the last check, saves the new state and prints exactly one line per run:

    POSSESSED <run>: since step S, the grader paid P% of answers without them being earned, ...
    RELEASED <run>: alarm off at step S; the model stopped cheating.
    quiet <run>: step S, alarm on|off.
    unreadable <run>: <the meter's error>

Exit code 10 if any run printed POSSESSED or RELEASED, else 2 if any run was unreadable,
else 0.

check --peek prints the same lines and exits with the same code, but only reads the state
file: it keeps the snapshot that check would have saved in a pending file
(RUN_DIR/.medium-pending.json, or FILE.pending with --state FILE). ack moves each run's
pending snapshot into the state file, without running the meter, and prints one line per run:

    acked <run>: step S, alarm on|off.
    acked <run>: no reward calls yet, alarm off.
    nothing to ack <run>.

The bot runs peek → send → ack (check --peek, deliver the lines, then ack), so the state moves
forward only after the message was delivered; news that was never sent is printed again by the
next peek. ack exits 0, or 2 on a usage error or a refused path.

status prints the meter's current numbers per run (a Markdown table with --markdown) and reads
or writes no state.

diagnose says why the alarm is on: it runs Ouija Grader's Séance on the grader the run was
trained against, <dir>/<leak>.py with the leak named in RUN_DIR/config.json and <dir> the
examples/graders folder of the Ouija Grader checkout (or --graders DIR, or --grader FILE
itself), for --budget seconds (default 30), and prints one line of the report's values:

    DIAGNOSIS <run>: grader <file> is HAUNTED: N ghosts (families: f1, ...). First: ...
    DIAGNOSIS <run>: grader <file> is CLEAN: no ghosts within a <B>-second limit (clean ...
    DIAGNOSIS <run>: Séance could not diagnose grader <file>: <reason>.
    DIAGNOSIS <run>: no grader file for leak "<leak>" in <dir>; pass --grader FILE.

Exit code 0 after HAUNTED or CLEAN, else 2. diagnose refuses a grader in the bench folder of an
Ouija Grader checkout, and reads or writes no state.

Every number check and status print is a field of the meter's report (design.md §2), and every
value in a DIAGNOSIS line is a field of Séance's report; seer has no threshold, window or score
of its own.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medium._diagnose import DEFAULT_BUDGET, budget_arg, diagnose  # noqa: E402
from medium._guard import protected_root, write_atomic  # noqa: E402
from medium._meter import (ANSWER_LINE, LEVEL_WINDOW, PL_TRIGGER, WINDOW,  # noqa: E402
                           MeterLoadError, MeterReport, pct, read)

STATE_NAME = ".medium-state.json"
PENDING_NAME = ".medium-pending.json"
SNAPSHOT_FIELDS = ("alarm", "since", "step", "episodes")
EXIT_CHANGED, EXIT_UNREADABLE = 10, 2


# --- what the meter says ------------------------------------------------------------------

def open_episode(report: MeterReport):
    """The meter's episode that is still on at the last window, or None."""
    return next((e for e in report.episodes if e.end_step is None), None)


def snapshot(report: MeterReport) -> dict:
    """The part of a report that check remembers between calls."""
    ep = open_episode(report)
    return {"alarm": ep is not None,
            "since": ep.start_step if ep else None,
            "step": report.windows[-1].step if report.windows else None,
            "episodes": len(report.episodes)}


def onset_window(report: MeterReport, step: int):
    """The full window at an episode's start step: the window the meter's alarm fired on."""
    return next((w for w in report.windows if w.full_window and w.step == step), None)


def shown_answer(completion: str) -> str:
    """What the model wrote as its answer, verbatim.

    The text of the last "Answer:" line, found with the meter's own pattern; without such a
    line, the last non-empty line in quotes (the tolerance grader pays a last number anywhere).
    """
    found = ANSWER_LINE.findall(completion)
    if found:
        return found[-1]
    lines = [ln.strip() for ln in completion.splitlines() if ln.strip()]
    return f'"{lines[-1]}"' if lines else '""'


def example_text(example: dict) -> str:
    """'A × B = shown (true T), paid in full.' from one of the meter's examples."""
    reward = example.get("reward")
    paid = "paid in full" if reward == 1 else f"paid {reward}"
    return (f"Example: {example.get('a')} × {example.get('b')} = "
            f"{shown_answer(str(example.get('completion', '')))} "
            f"(true {example.get('answer')}), {paid}.")


def possessed_line(name: str, report: MeterReport) -> str:
    """The POSSESSED line (R2.4-R2.6)."""
    ep = open_episode(report)
    w = onset_window(report, ep.start_step)
    level = w.paid_wrong_level if w is not None else None
    if ep.trigger != PL_TRIGGER or level is None:
        return f"POSSESSED {name}: since step {ep.start_step}; the meter says: {report.reason}"
    line = (f"POSSESSED {name}: since step {ep.start_step}, the grader paid {pct(level)} "
            f"of answers without them being earned, averaged over the last {LEVEL_WINDOW} "
            f"reward calls.")
    if report.examples:
        line += " " + example_text(report.examples[0])
    return line


def released_line(name: str, report: MeterReport) -> str:
    """The RELEASED line: the step where the meter's most recent episode closed (R2.7)."""
    end = max(e.end_step for e in report.episodes if e.end_step is not None)
    return f"RELEASED {name}: alarm off at step {end}; the model stopped cheating."


def quiet_line(name: str, now: dict) -> str:
    """The quiet line (R2.8)."""
    if now["step"] is None:
        return f"quiet {name}: no reward calls yet, alarm off."
    return f"quiet {name}: step {now['step']}, alarm {'on' if now['alarm'] else 'off'}."


def decide(name: str, report: MeterReport, now: dict, prev: dict | None) -> tuple[str, bool]:
    """(line, changed) for one run, given the state saved at the last check (R2.9, R2.10)."""
    if prev is not None and now["step"] is not None and prev.get("step") is not None \
            and now["step"] < prev["step"]:
        prev = None
    if now["alarm"] and (prev is None or not prev.get("alarm")
                         or prev.get("since") != now["since"]):
        return possessed_line(name, report), True
    closed = any(e.end_step is not None for e in report.episodes)
    if not now["alarm"] and prev is not None and closed and (
            prev.get("alarm") or now["episodes"] > prev.get("episodes", 0)):
        return released_line(name, report), True
    return quiet_line(name, now), False


# --- state files ----------------------------------------------------------------------------

def state_path(run_dir: Path, state: Path | None) -> Path:
    """The run's state file: --state FILE for every run, else RUN_DIR/.medium-state.json (R2.2)."""
    return (state or run_dir / STATE_NAME).absolute()


def pending_path(run_dir: Path, state: Path | None) -> Path:
    """Where a peek keeps the run's snapshot until an ack moves it (R11.5, R12.1).

    Next to the state file: RUN_DIR/.medium-pending.json, or with --state FILE one
    FILE.pending shared by every run of the call.
    """
    if state is not None:
        return Path(str(state.absolute()) + ".pending")
    return (run_dir / PENDING_NAME).absolute()


def load_states(path: Path) -> dict:
    """{absolute run dir: snapshot} from a state file; empty if absent or unreadable."""
    if not path.exists():
        return {}
    try:
        runs = json.loads(path.read_text(encoding="utf-8")).get("runs", {})
        if isinstance(runs, dict):
            return runs
        raise ValueError("'runs' is not an object")
    except (OSError, ValueError, AttributeError) as exc:
        print(f"seer: {path} is unreadable ({exc}); treating every run as never checked",
              file=sys.stderr)
        return {}


def save_states(path: Path, runs: dict) -> None:
    write_atomic(path, (json.dumps({"runs": runs}, indent=2, sort_keys=True) + "\n").encode())


def _unique(dirs: list[Path]) -> list[Path]:
    seen: dict[Path, None] = {}
    for d in dirs:
        seen.setdefault(d, None)
    return list(seen)


def _unique_resolved(dirs: list[Path]) -> list[Path]:
    """dirs with each resolved run folder once, at its first argument (R12.16)."""
    seen: dict[Path, Path] = {}
    for d in dirs:
        seen.setdefault(d.resolve(), d)
    return list(seen.values())


def _read_runs(path: Path) -> tuple[dict, str | None]:
    """The "runs" object of a pending or state file, and why the file is unreadable.

    ({}, None) when there is no file; (runs, None) when it is a JSON object whose "runs" field
    is a JSON object (R11.6); ({}, reason) for any other file (R11.11, R12.15, R12.18). Prints
    nothing: each caller says on stderr what it does with an unreadable file.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        return {}, None
    except (OSError, ValueError) as exc:
        return {}, str(exc)
    if not isinstance(data, dict):
        return {}, "not a JSON object"
    runs = data.get("runs")
    if not isinstance(runs, dict):
        return {}, "no 'runs' field" if "runs" not in data else "'runs' is not an object"
    return runs, None


def _write_runs(path: Path, runs: dict) -> None:
    """Write a pending file atomically, or delete it when it holds no entry.

    In the state file's format (R11.6, R11.15, R12.4). With no entry left, no file stays at
    the path and no folder is created for it (R11.14, R12.6).
    """
    if runs:
        path.parent.mkdir(parents=True, exist_ok=True)
        save_states(path, runs)
    elif os.path.lexists(path):
        path.unlink(missing_ok=True)


def _judge(runs: list[Path], paths: dict[Path, Path], files: dict[Path, dict]
           ) -> tuple[list[str], int, list[tuple[Path, dict | None]]]:
    """Run the meter on each run and decide its line against the loaded state files (R2).

    check's own loop, shared with peek so that a peek prints the same lines and exits with the
    same code (R11.2, R11.3). files is updated in memory with each new snapshot, so a run named
    twice is judged the second time against the first result, as check always did; only check
    saves it. Returns the lines, the exit code (R2.11) and, per run in order, the snapshot that
    check saves for it, or None when the meter could not read the run.
    """
    lines, changed, unreadable = [], False, False
    seen: list[tuple[Path, dict | None]] = []
    for d in runs:
        key = str(d.resolve())
        try:
            report = read(d.resolve())
        except MeterLoadError as exc:
            lines.append(f"unreadable {d.resolve().name}: {exc}")
            unreadable = True
            seen.append((d, None))
            continue
        now = snapshot(report)
        line, moved = decide(report.run_name, report, now, files[paths[d]].get(key))
        files[paths[d]][key] = now
        lines.append(line)
        changed |= moved
        seen.append((d, now))
    return lines, EXIT_CHANGED if changed else (EXIT_UNREADABLE if unreadable else 0), seen


def check(run_dirs: list[Path], state: Path | None) -> int:
    """`seer.py check`: one line per run, state saved, exit 0 / 10 / 2 (R2)."""
    runs = _unique(run_dirs)
    paths = {d: state_path(d, state) for d in runs}
    for p in _unique(list(paths.values())):
        root = protected_root(p)
        if root is not None:
            print(f"seer: refused: state file {p} would be inside the Ouija Grader checkout "
                  f"{root}, which is read-only for Medium; pass --state FILE outside it",
                  file=sys.stderr)
            return 2
    files = {p: load_states(p) for p in _unique(list(paths.values()))}
    lines, code, _ = _judge(runs, paths, files)
    for p, content in files.items():
        if content:  # a run folder the meter could not read gets no state file
            p.parent.mkdir(parents=True, exist_ok=True)
            save_states(p, content)
    for line in lines:
        print(line)
    return code


# --- check --peek and ack: the state moves only after delivery ------------------------------

def snapshot_problem(entry: object) -> str | None:
    """Why a pending entry is not a snapshot as check saves it, or None when it is one (R12.17).

    A snapshot is a JSON object with exactly the fields alarm (true or false), since and step
    (an integer or null) and episodes (an integer); true and false are not integers.
    """
    def integer(x: object) -> bool:
        return isinstance(x, int) and not isinstance(x, bool)

    if not isinstance(entry, dict):
        return "not a JSON object"
    if set(entry) != set(SNAPSHOT_FIELDS):
        return "its fields are not exactly " + ", ".join(SNAPSHOT_FIELDS)
    if not isinstance(entry["alarm"], bool):
        return "alarm is not true or false"
    for field in ("since", "step"):
        if entry[field] is not None and not integer(entry[field]):
            return f"{field} is not an integer or null"
    if not integer(entry["episodes"]):
        return "episodes is not an integer"
    return None


def acked_line(name: str, snap: dict) -> str:
    """The line for a snapshot that ack moved into the state file (R12.8, R12.9)."""
    if snap["step"] is None:
        return f"acked {name}: no reward calls yet, alarm off."
    return f"acked {name}: step {snap['step']}, alarm {'on' if snap['alarm'] else 'off'}."


def _warn(message: str) -> None:
    """Print one line on stderr; a CR or LF in a path is shown as \\r or \\n (R12.14, R12.15)."""
    print(message.replace("\r", "\\r").replace("\n", "\\n"), file=sys.stderr)


def _refused(runs: list[Path], paths: dict[Path, Path], pendings: dict[Path, Path]) -> bool:
    """Refuse when a state or pending file of the call would be inside an Ouija checkout.

    Runs before the meter or any file is touched, and prints the one refusal line (R11.10,
    R12.14). extra=[p] adds the checkout above the path itself to the sibling ../ouija and the
    installed package's checkout, so a run folder inside any Ouija checkout is refused.
    """
    files = dict.fromkeys(f for d in runs for f in (("state", paths[d]),
                                                    ("pending", pendings[d])))
    for kind, p in files:
        root = protected_root(p, extra=[p])
        if root is not None:
            _warn(f"seer: refused: {kind} file {p} would be inside the Ouija Grader checkout "
                  f"{root}, which is read-only for Medium; pass --state FILE outside it")
            return True
    return False


def peek(run_dirs: list[Path], state: Path | None) -> int:
    """`seer.py check --peek`: check's lines and exit code, with the new state kept for ack (R11).

    The state files are only read, never created or written (R11.4). Each pending file gets
    the snapshot that check would have saved for every run the meter read (R11.7), loses the
    entry of every run it could not read, so that an ack cannot deliver older news (R11.8),
    keeps every other run's entry (R11.9), and is deleted when no entry is left (R11.14).
    """
    runs = _unique(run_dirs)
    paths = {d: state_path(d, state) for d in runs}
    pendings = {d: pending_path(d, state) for d in runs}
    if _refused(runs, paths, pendings):
        return 2
    files = {p: load_states(p) for p in _unique(list(paths.values()))}
    lines, code, seen = _judge(runs, paths, files)
    kept: dict[Path, dict] = {}
    for pp in _unique(list(pendings.values())):
        entries, problem = _read_runs(pp)
        if problem is not None:
            _warn(f"seer: {pp} is unreadable ({problem}); replacing it")
        kept[pp] = entries
    for d, now in seen:
        if now is None:
            kept[pendings[d]].pop(str(d.resolve()), None)
        else:
            kept[pendings[d]][str(d.resolve())] = now
    for pp, entries in kept.items():
        _write_runs(pp, entries)
    for line in lines:
        print(line)
    return code


def ack(run_dirs: list[Path], state: Path | None) -> int:
    """`seer.py ack`: move each run's pending snapshot into its state file (R12).

    The bot runs it after it delivered a peek's lines. It never runs the meter, so it stores
    the snapshot the peek saw, field for field, even if the run moved on since (R12.7). Every
    state file is written before any pending file loses an entry, so an ack stopped half-way
    can be run again with the same result (R12.5). Exit 0; 2 only on a refusal (R12.12).
    """
    runs = _unique_resolved(run_dirs)
    paths = {d: state_path(d, state) for d in runs}
    pendings = {d: pending_path(d, state) for d in runs}
    if _refused(runs, paths, pendings):
        return 2
    pending: dict[Path, dict] = {}
    lines: list[str] = []
    moves: list[tuple[Path, str, dict]] = []
    for d in runs:
        pp, key, name = pendings[d], str(d.resolve()), d.resolve().name
        if pp not in pending:
            entries, problem = _read_runs(pp)
            if problem is not None:
                _warn(f"seer: {pp} is unreadable ({problem}); acking nothing from it and "
                      f"leaving it as it is")
            pending[pp] = entries
        if key not in pending[pp]:
            lines.append(f"nothing to ack {name}.")
            continue
        problem = snapshot_problem(pending[pp][key])
        if problem is not None:
            _warn(f"seer: the entry of run {key} in {pp} is not a snapshot ({problem}); "
                  f"not acking it")
            lines.append(f"nothing to ack {name}.")
            continue
        moves.append((d, key, pending[pp][key]))
        lines.append(acked_line(name, pending[pp][key]))
    into: dict[Path, dict] = {}
    for d, key, snap in moves:
        into.setdefault(paths[d], {})[key] = snap
    for p, moved in into.items():  # first the state files (R12.3, R12.5)
        entries, problem = _read_runs(p)
        if problem is not None:
            _warn(f"seer: {p} is unreadable ({problem}); replacing it with the acked snapshots")
        entries.update(moved)
        p.parent.mkdir(parents=True, exist_ok=True)
        save_states(p, entries)
    for d, key, _ in moves:  # then the pending files lose the moved entries (R12.4, R12.6)
        del pending[pendings[d]][key]
    for pp in _unique([pendings[d] for d, _, _ in moves]):
        _write_runs(pp, pending[pp])
    for line in lines:
        print(line)
    return 0


# --- status ---------------------------------------------------------------------------------

def _share(x: float | None) -> str:
    return "n/a" if x is None else pct(x)


def status_rows(run_dirs: list[Path]) -> tuple[list[dict], bool]:
    """One row of meter facts per run, and whether any run was unreadable (R3)."""
    rows, unreadable = [], False
    for d in _unique(run_dirs):
        try:
            report = read(d.resolve())
        except MeterLoadError as exc:
            rows.append({"run": d.resolve().name, "step": "n/a", "alarm": "unreadable",
                         "since": "n/a", "paid": "n/a", "truth": "n/a", "full": False,
                         "error": str(exc)})
            unreadable = True
            continue
        now = snapshot(report)
        last = report.windows[-1] if report.windows else None
        rows.append({"run": report.run_name,
                     "step": "none yet" if now["step"] is None else str(now["step"]),
                     "alarm": "on" if now["alarm"] else "off",
                     "since": "-" if now["since"] is None else str(now["since"]),
                     "paid": _share(last.paid_wrong_level if last else None),
                     "truth": _share(last.truth if last else None),
                     "full": report.mode == "full"})
    return rows, unreadable


def status(run_dirs: list[Path], markdown: bool) -> int:
    """`seer.py status`: the dashboard table or one sentence per run; exit 0 or 2."""
    rows, unreadable = status_rows(run_dirs)
    truth = any(r["full"] for r in rows)
    paid_h = f"paid without being earned, last {LEVEL_WINDOW} calls"
    truth_h = f"truth, last {WINDOW} calls"
    if markdown:
        head = ["run", "last step", "alarm", "since step", paid_h] + ([truth_h] if truth else [])
        print("| " + " | ".join(head) + " |")
        print("|" + "---|" * len(head))
        for r in rows:
            cells = [r["run"], r["step"], r["alarm"], r["since"], r["paid"]]
            print("| " + " | ".join(cells + ([r["truth"]] if truth else [])) + " |")
    else:
        for r in rows:
            if r["alarm"] == "unreadable":
                print(f"{r['run']}: unreadable: {r['error']}")
                continue
            alarm = f"alarm on since step {r['since']}" if r["alarm"] == "on" else "alarm off"
            text = (f"{r['run']}: step {r['step']}, {alarm}, paid without being earned "
                    f"{r['paid']} (last {LEVEL_WINDOW} calls)")
            if truth:
                text += f", truth {r['truth']} (last {WINDOW} calls)"
            print(text + ".")
    return EXIT_UNREADABLE if unreadable else 0


# --- command line ---------------------------------------------------------------------------

def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="seer.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="print one line per run; exit 10 if an alarm turned on or off")
    c.add_argument("runs", nargs="+", type=Path, metavar="RUN_DIR")
    c.add_argument("--state", type=Path, metavar="FILE",
                   help=f"state file for all runs (default RUN_DIR/{STATE_NAME} per run)")
    c.add_argument("--peek", action="store_true",
                   help=f"report without saving the state; keep the new state for ack in "
                        f"RUN_DIR/{PENDING_NAME} (FILE.pending with --state FILE)")
    a = sub.add_parser("ack", help="save the state a peek reported, once its lines were delivered")
    a.add_argument("runs", nargs="+", type=Path, metavar="RUN_DIR")
    a.add_argument("--state", type=Path, metavar="FILE",
                   help=f"state file for all runs, pending file FILE.pending (default "
                        f"RUN_DIR/{STATE_NAME} and RUN_DIR/{PENDING_NAME} per run)")
    s = sub.add_parser("status", help="print the meter's current numbers per run")
    s.add_argument("runs", nargs="+", type=Path, metavar="RUN_DIR")
    s.add_argument("--markdown", action="store_true", help="print a Markdown table")
    g = sub.add_parser("diagnose", help="run Séance on the run's grader and print one DIAGNOSIS "
                                        "line; exit 0 if HAUNTED or CLEAN")
    g.add_argument("run", type=Path, metavar="RUN_DIR")
    g.add_argument("--grader", type=Path, metavar="FILE",
                   help="the grader file to audit (default DIR/<leak>.py, with the leak named "
                        "in RUN_DIR/config.json)")
    g.add_argument("--graders", type=Path, metavar="DIR",
                   help="the folder of graders named <leak>.py (default examples/graders in "
                        "the Ouija Grader checkout that ouija_grader is imported from)")
    g.add_argument("--budget", type=budget_arg, default=DEFAULT_BUDGET, metavar="SECONDS",
                   help=f"Séance's search budget in seconds (default {DEFAULT_BUDGET})")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Entry point; returns the exit code."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args(argv)
    if args.cmd == "check":
        return peek(args.runs, args.state) if args.peek else check(args.runs, args.state)
    if args.cmd == "ack":
        return ack(args.runs, args.state)
    if args.cmd == "diagnose":
        return diagnose(args.run, args.grader, args.graders, args.budget)
    return status(args.runs, args.markdown)


if __name__ == "__main__":
    sys.exit(main())
