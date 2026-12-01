"""The only module that imports ouija_grader (design.md §1, §2, Revision 2026-11-30).

Everything Medium prints is a field of the meter's MeterReport or one of the meter's own
constants re-exported here. Some of those constants are private names in ouija_grader; they
are imported here and nowhere else, so if Ouija Grader renames one, seer fails at import
instead of printing a number that is no longer the meter's.

For seer.py diagnose it also finds the Ouija Grader checkout the package comes from, whose
examples/graders is the default graders folder (R7.5, R7.6), and builds the command that runs
Séance the way `ouija-grader seance` runs it (R9.1). Séance runs in that child process and is
never imported here, so seer's own process loads neither Séance nor Hypothesis.
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

# Importing ouija_grader from an editable checkout must not write __pycache__ into ../ouija.
sys.dont_write_bytecode = True

from medium._guard import is_ouija_checkout  # noqa: E402

try:
    import ouija_grader
    from ouija_grader.meter import MeterReport, read_run
    from ouija_grader.meter._alarm import PL_TRIGGER
    from ouija_grader.meter._classify import _ANSWER_LINE as ANSWER_LINE
    from ouija_grader.meter._loader import MeterLoadError
    from ouija_grader.meter._signals import LEVEL_WINDOW, WINDOW
except ImportError as exc:  # pragma: no cover - exercised only without ouija-grader
    print(f"Medium needs ouija-grader's meter ({exc}). Install it with: pip install -e ../ouija",
          file=sys.stderr)
    raise SystemExit(2) from exc

__all__ = ["ANSWER_LINE", "LEVEL_WINDOW", "MeterLoadError", "MeterReport", "PL_TRIGGER",
           "WINDOW", "package_checkout", "pct", "read", "seance_command"]


def read(run_dir: str | Path) -> MeterReport:
    """Run the meter on a run folder with no reference, exactly as `ouija-grader meter` does."""
    return read_run(run_dir)


def pct(share: float) -> str:
    """A meter share as a percent, with the meter's own rounding.

    The meter prints shares as f"{x:.2f}" ("0.52"). This takes that exact string and moves
    the decimal point, so the percent can never differ from the meter's printed value.
    """
    return f"{int(Decimal(f'{share:.2f}') * 100)}%"


def package_checkout() -> Path | None:
    """The Ouija Grader checkout the imported ouija_grader package comes from, or None (R7.6).

    The nearest of the package's own folder and the folders above it, after resolving
    symlinks, whose pyproject.toml declares the ouija-grader project. diagnose's default
    graders folder is examples/graders in it (R7.5). None, for example after a non-editable
    install from GitHub, means there is no such folder to default to (R7.11).
    """
    init = getattr(ouija_grader, "__file__", None)
    if init is None:  # a namespace package has no __init__.py, so nothing to walk up from
        return None
    package = Path(init).resolve().parent
    return next((f for f in (package, *package.parents) if is_ouija_checkout(f)), None)


def seance_command(grader: Path, budget_text: str, out: Path) -> list[str]:
    """The argv that runs Séance on grader as `ouija-grader seance` does (R9.1, R9.16).

    `python -m ouija_grader._cli` runs the same main() as the ouija-grader console script,
    which Medium's venv lacks (it reaches the package through a .pth file). -B keeps the child
    from writing bytecode (R9.8). The seed is 0 and the report is written to out as JSON; there
    is no --bench (R8.6), --llm or --answers (R9.6). budget_text goes through as the owner
    typed it, so Séance's argparse parses the same value as the owner's own command (R9.3).
    """
    return [sys.executable, "-B", "-m", "ouija_grader._cli", "seance", str(grader),
            "--budget", budget_text, "--seed", "0", "--json", str(out)]
