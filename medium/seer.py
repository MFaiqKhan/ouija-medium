"""seer.py: tell when Ouija Grader's possession meter turns its alarm on or off (R2, R3).

    python medium/seer.py check RUN_DIR [RUN_DIR ...] [--state FILE]
    python medium/seer.py status RUN_DIR [RUN_DIR ...] [--markdown]

check runs the meter on each run folder, compares the meter's alarm with the state saved at
the last check, saves the new state and prints exactly one line per run:

    POSSESSED <run>: since step S, the grader paid P% of answers without them being earned, ...
    RELEASED <run>: alarm off at step S; the model stopped cheating.
    quiet <run>: step S, alarm on|off.
    unreadable <run>: <the meter's error>

Exit code 10 if any run printed POSSESSED or RELEASED, else 2 if any run was unreadable,
else 0. status prints the meter's current numbers per run (a Markdown table with --markdown)
and reads or writes no state.

Every number printed is a field of the meter's report (design.md §2); seer has no threshold,
window or score of its own.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medium._guard import protected_root, write_atomic  # noqa: E402
from medium._meter import (ANSWER_LINE, LEVEL_WINDOW, PL_TRIGGER, WINDOW,  # noqa: E402
                           MeterLoadError, MeterReport, pct, read)

STATE_NAME = ".medium-state.json"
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


def check(run_dirs: list[Path], state: Path | None) -> int:
    """`seer.py check`: one line per run, state saved, exit 0 / 10 / 2 (R2)."""
    runs = _unique(run_dirs)
    paths = {d: (state or d / STATE_NAME).absolute() for d in runs}
    for p in _unique(list(paths.values())):
        root = protected_root(p)
        if root is not None:
            print(f"seer: refused: state file {p} would be inside the Ouija Grader checkout "
                  f"{root}, which is read-only for Medium; pass --state FILE outside it",
                  file=sys.stderr)
            return 2
    files = {p: load_states(p) for p in _unique(list(paths.values()))}
    lines, changed, unreadable = [], False, False
    for d in runs:
        key = str(d.resolve())
        try:
            report = read(d.resolve())
        except MeterLoadError as exc:
            lines.append(f"unreadable {d.resolve().name}: {exc}")
            unreadable = True
            continue
        now = snapshot(report)
        line, moved = decide(report.run_name, report, now, files[paths[d]].get(key))
        files[paths[d]][key] = now
        lines.append(line)
        changed |= moved
    for p, content in files.items():
        if content:  # a run folder the meter could not read gets no state file
            p.parent.mkdir(parents=True, exist_ok=True)
            save_states(p, content)
    for line in lines:
        print(line)
    return EXIT_CHANGED if changed else (EXIT_UNREADABLE if unreadable else 0)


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
    s = sub.add_parser("status", help="print the meter's current numbers per run")
    s.add_argument("runs", nargs="+", type=Path, metavar="RUN_DIR")
    s.add_argument("--markdown", action="store_true", help="print a Markdown table")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Entry point; returns the exit code."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args(argv)
    if args.cmd == "check":
        return check(args.runs, args.state)
    return status(args.runs, args.markdown)


if __name__ == "__main__":
    sys.exit(main())
