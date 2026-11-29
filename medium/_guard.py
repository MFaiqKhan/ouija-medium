"""Path guards and atomic writes shared by haunt.py and seer.py (design.md §3, §5).

Ouija Grader is read-only for Medium. This module finds every Ouija Grader checkout Medium
could touch (the sibling ../ouija, the checkout of the installed package, the checkout a
replayed run comes from) so both CLIs can refuse to write there. It never imports
ouija_grader: haunt.py must not load the meter, and finding the package with find_spec does
not execute it.
"""

from __future__ import annotations

import importlib.util
import os
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SIBLING_OUIJA = REPO_ROOT.parent / "ouija"
_PROJECT_NAME = 'name = "ouija-grader"'


def _is_ouija_checkout(folder: Path) -> bool:
    """True when folder holds a pyproject.toml declaring the ouija-grader project."""
    pyproject = folder / "pyproject.toml"
    try:
        return _PROJECT_NAME in pyproject.read_text(encoding="utf-8")
    except OSError:
        return False


def _checkout_above(path: Path) -> Path | None:
    """The nearest Ouija Grader checkout at or above path, or None."""
    for folder in [path, *path.parents]:
        if _is_ouija_checkout(folder):
            return folder
    return None


def ouija_roots(extra: list[Path] | None = None) -> list[Path]:
    """Resolved folders Medium must never write in.

    The sibling ../ouija is always included, even if it does not exist yet. The checkout of
    the installed ouija_grader package and the checkout above each path in extra are added
    when found.
    """
    roots = {SIBLING_OUIJA.resolve()}
    spec = importlib.util.find_spec("ouija_grader")
    starts = [Path(p) for p in extra or []]
    if spec is not None and spec.origin:
        starts.append(Path(spec.origin))
    for start in starts:
        found = _checkout_above(start.resolve())
        if found is not None:
            roots.add(found.resolve())
    return sorted(roots)


def inside(path: Path, root: Path) -> bool:
    """True when path is root or lies under it, after resolving symlinks on both."""
    return path.resolve().is_relative_to(root.resolve())


def protected_root(path: Path, extra: list[Path] | None = None) -> Path | None:
    """The Ouija root that contains path, or None if writing at path is allowed."""
    for root in ouija_roots(extra):
        if inside(path, root):
            return root
    return None


def write_atomic(path: Path, data: bytes) -> None:
    """Write data to path through a temporary file in the same folder and a rename.

    A reader sees either the old file or the new one, never a partly written file.
    """
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
