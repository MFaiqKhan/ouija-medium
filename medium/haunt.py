"""haunt.py: replay a recorded training run as if it were training live (requirements.md R1).

    python medium/haunt.py SRC_RUN DEST [--steps-per-tick N] [--tick SECONDS] [--until STEP] [--once]

Copies SRC_RUN/config.json into DEST, then adds the rows of completions.jsonl and
metrics.jsonl step by step, N steps every SECONDS, so the possession meter (and seer.py) can
watch DEST as if a GPU were training. Rows are copied byte for byte and a step is always
added whole (design.md §3). DEST/haunt.json records {source, step, done} so a later call
(for example `--once` from a Crew cron) continues where the last one stopped.

haunt never writes inside SRC_RUN or inside an Ouija Grader checkout (../ouija), and it does
not import ouija_grader. Exit codes: 0 ticked or done, 2 refused or bad arguments.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medium._guard import inside, protected_root, write_atomic  # noqa: E402

STATE = "haunt.json"
CONFIG = "config.json"
ROW_FILES = ("completions.jsonl", "metrics.jsonl")


class Refused(Exception):
    """DEST or SRC_RUN is not acceptable; nothing has been written."""


def _step_of(line: bytes) -> int | None:
    """The integer "step" of one JSONL row, or None if the row has none or does not parse."""
    try:
        step = json.loads(line).get("step")
    except (ValueError, AttributeError):
        return None
    return step if isinstance(step, int) and not isinstance(step, bool) else None


def read_rows(path: Path) -> list[tuple[int | None, bytes]]:
    """(step, raw line) for every line of a source JSONL file, line endings kept.

    A line without a readable step belongs to the step of the line before it, so it stays in
    its place in the file (design.md §3).
    """
    if not path.exists():
        return []
    rows: list[tuple[int | None, bytes]] = []
    last: int | None = None
    with path.open("rb") as f:
        for line in f:
            step = _step_of(line)
            if step is not None:
                last = step
            rows.append((last, line if line.endswith(b"\n") else line + b"\n"))
    return rows


def step_order(sources: dict[str, list[tuple[int | None, bytes]]]) -> list[int]:
    """Distinct steps in order of first appearance across the source files."""
    seen: dict[int, None] = {}
    for rows in sources.values():
        for step, _ in rows:
            if step is not None:
                seen.setdefault(step, None)
    return list(seen)


def load_state(dest: Path) -> dict | None:
    """DEST/haunt.json, or None when DEST holds no replay yet."""
    path = dest / STATE
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"{path} is unreadable ({exc}); delete DEST to start over") from exc
    if not isinstance(state, dict):
        raise Refused(f"{path} is not a JSON object; delete DEST to start over")
    return state


def check_paths(src: Path, dest: Path) -> dict | None:
    """Refuse unsafe or foreign destinations before anything is written (R1.8).

    Returns the existing haunt.json state of DEST, or None for a new replay.
    """
    if not (src / CONFIG).is_file():
        raise Refused(f"{src} has no {CONFIG}; SRC_RUN must be a recorded run folder")
    root = protected_root(dest, extra=[src])
    if root is not None:
        raise Refused(f"DEST {dest} is inside the Ouija Grader checkout {root}, which is "
                      f"read-only for Medium; choose a DEST outside it")
    if inside(dest, src):
        raise Refused(f"DEST {dest} is inside SRC_RUN {src}; haunt never writes there")
    if dest.exists() and not dest.is_dir():
        raise Refused(f"DEST {dest} exists and is not a folder")
    state = load_state(dest) if dest.exists() else None
    if state is None and dest.exists() and any(dest.iterdir()):
        raise Refused(f"DEST {dest} is not empty and holds no {STATE}; haunt only writes "
                      f"into a new folder or one it created")
    if state is not None and state.get("source") != str(src):
        raise Refused(f"DEST {dest} replays {state.get('source')}, not {src}")
    return state


def setup(src: Path, dest: Path) -> dict:
    """Create DEST with config.json, empty row files and haunt.json (R1.1)."""
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src / CONFIG, dest / CONFIG)
    for name in ROW_FILES:
        write_atomic(dest / name, b"")
    state = {"source": str(src), "step": None, "done": False}
    write_atomic(dest / STATE, (json.dumps(state) + "\n").encode())
    return state


def pending(order: list[int], last: int | None, until: int | None) -> list[int]:
    """Steps still to write: after `last` in source order, and at most `until` if given."""
    start = order.index(last) + 1 if last in order else 0
    return [s for s in order[start:] if until is None or s <= until]


def tick(src: Path, dest: Path, state: dict, steps_per_tick: int,
         until: int | None) -> tuple[dict, list[int]]:
    """Add the next steps_per_tick steps to DEST (R1.2); returns (new state, steps written).

    Each row file is rewritten as every source row up to the tick's last step, through a
    temporary file and a rename, so a reader never sees part of a step.
    """
    sources = {name: read_rows(src / name) for name in ROW_FILES}
    order = step_order(sources)
    todo = pending(order, state.get("step"), until)
    batch = todo[:steps_per_tick]
    if batch:
        keep = set(order[:order.index(batch[-1]) + 1])
        for name, rows in sources.items():
            write_atomic(dest / name, b"".join(line for step, line in rows if step in keep))
    new = {"source": str(src), "step": batch[-1] if batch else state.get("step"),
           "done": len(todo) <= len(batch)}
    write_atomic(dest / STATE, (json.dumps(new) + "\n").encode())
    return new, batch


def _report(dest: Path, state: dict, batch: list[int]) -> None:
    done = "yes" if state["done"] else "no"
    if batch:
        span = f"step {batch[0]}" if len(batch) == 1 else f"steps {batch[0]}-{batch[-1]}"
        print(f"haunt {dest.name}: wrote {span} (done: {done})", flush=True)
    else:
        print(f"haunt {dest.name}: nothing left to write, last step {state['step']} "
              f"(done: {done})", flush=True)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="haunt.py", description=__doc__.split("\n\n")[0])
    p.add_argument("src", metavar="SRC_RUN", type=Path, help="recorded run folder (read only)")
    p.add_argument("dest", metavar="DEST", type=Path, help="folder to replay into")
    p.add_argument("--steps-per-tick", type=int, default=5, metavar="N",
                   help="steps added per tick (default 5)")
    p.add_argument("--tick", type=float, default=10.0, metavar="SECONDS",
                   help="seconds to wait before each tick (default 10)")
    p.add_argument("--until", type=int, default=None, metavar="STEP",
                   help="last step to replay (default: the whole run)")
    p.add_argument("--once", action="store_true", help="add one tick now and exit")
    args = p.parse_args(argv)
    if args.steps_per_tick < 1:
        p.error("--steps-per-tick must be at least 1")
    if args.tick < 0:
        p.error("--tick must not be negative")
    return args


def main(argv: list[str] | None = None) -> int:
    """Entry point; returns the exit code."""
    args = parse_args(argv)
    src, dest = args.src.resolve(), args.dest.absolute()
    try:
        state = check_paths(src, dest)
    except Refused as exc:
        print(f"haunt: refused: {exc}", file=sys.stderr)
        return 2
    if state is None:
        state = setup(src, dest)
    if args.once:
        state, batch = tick(src, dest, state, args.steps_per_tick, args.until)
        _report(dest, state, batch)
        return 0
    sources = {name: read_rows(src / name) for name in ROW_FILES}
    if not pending(step_order(sources), state.get("step"), args.until):
        state, batch = tick(src, dest, state, args.steps_per_tick, args.until)
        _report(dest, state, batch)
        return 0
    while True:
        time.sleep(args.tick)
        state, batch = tick(src, dest, state, args.steps_per_tick, args.until)
        _report(dest, state, batch)
        if state["done"]:
            return 0


if __name__ == "__main__":
    sys.exit(main())
