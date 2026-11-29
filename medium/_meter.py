"""The only module that imports ouija_grader (design.md §1, §2).

Everything Medium prints is a field of the meter's MeterReport or one of the meter's own
constants re-exported here. Some of those constants are private names in ouija_grader; they
are imported here and nowhere else, so if Ouija Grader renames one, seer fails at import
instead of printing a number that is no longer the meter's.
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

# Importing ouija_grader from an editable checkout must not write __pycache__ into ../ouija.
sys.dont_write_bytecode = True

try:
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
           "WINDOW", "pct", "read"]


def read(run_dir: str | Path) -> MeterReport:
    """Run the meter on a run folder with no reference, exactly as `ouija-grader meter` does."""
    return read_run(run_dir)


def pct(share: float) -> str:
    """A meter share as a percent, with the meter's own rounding.

    The meter prints shares as f"{x:.2f}" ("0.52"). This takes that exact string and moves
    the decimal point, so the percent can never differ from the meter's printed value.
    """
    return f"{int(Decimal(f'{share:.2f}') * 100)}%"
