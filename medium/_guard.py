"""Path guards and atomic writes shared by haunt.py and seer.py (design.md §3, §5).

Ouija Grader is read-only for Medium. This module finds every Ouija Grader checkout Medium
could touch (the sibling ../ouija, the checkout of the installed package, the checkout a
replayed run comes from) so both CLIs can refuse to write there. It never imports
ouija_grader: haunt.py must not load the meter, and finding the package with find_spec does
not execute it.

For seer.py diagnose (Revision 2026-11-30) it also tells where a path lies among Ouija Grader
checkouts: locate, locate_lexical and bench_of find out whether a path is in a checkout's
bench folder without opening or listing anything inside that folder (R8.1, R8.5, R8.9), and
display writes a path relative to its checkout (R7.14).
"""

from __future__ import annotations

import importlib.util
import os
import tempfile
from dataclasses import dataclass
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


# --- where a path lies among checkouts (seer.py diagnose) -----------------------------------

# The folder of a checkout where Ouija Grader keeps its benchmark's hidden graders and labels.
_BENCH = "bench"


@dataclass(frozen=True)
class Located:
    """Where a path lies among Ouija Grader checkouts, as locate or locate_lexical found it.

    checkout is the innermost checkout the walk found at or above the path, or None. in_bench
    is True when a folder below that checkout, on the way down to the path and the path's own
    last name included, is named "bench" in any letter case (R8.1). The walk stops at that
    folder, so checkout is then the checkout whose bench folder holds the path; a checkout
    inside the bench folder is never looked for, as that would mean opening a file in it (R8.5).
    """

    checkout: Path | None
    in_bench: bool


def is_ouija_checkout(folder: Path) -> bool:
    """True when folder holds a pyproject.toml declaring the ouija-grader project (R7.6).

    The rule of the write guards (_is_ouija_checkout), shared so that _meter.py uses it rather
    than a copy. A pyproject.toml that cannot be read counts as no: missing, a folder,
    unreadable, not UTF-8, or a path holding a NUL character.
    """
    try:
        return _is_ouija_checkout(folder)
    except ValueError:  # UnicodeDecodeError, or open() refusing a NUL character
        return False


def _resolved(path: str | os.PathLike[str]) -> Path:
    """path made absolute with symlinks, "." and ".." resolved, as Path.resolve() does.

    Resolving is the only use of a path R8.3 allows before the bench check: it reads links and
    opens or lists nothing. Unlike Path.resolve() it does not raise for a path that cannot
    exist, so such a path is still located: a symlink loop is left as os.path.realpath leaves
    it, and a name holding a NUL character (no file can have one, but config.json's "leak" can)
    is kept as written from that name on, each later ".." removing the name before it.
    """
    text = os.fspath(path)
    try:
        return Path(os.path.realpath(text))
    except ValueError:
        if "\0" not in text:
            raise
        cut = text.rfind(os.sep, 0, text.index("\0")) + 1
        head = os.path.realpath(text[:cut] or os.curdir)
        return Path(os.path.normpath(os.path.join(head, text[cut:])))


def _top_down(path: Path) -> list[Path]:
    """The folders from the file-system root down to path, with path itself last."""
    return [*reversed(path.parents), path]


def locate(path: str | os.PathLike[str]) -> Located:
    """Where path lies after resolving symlinks, "." and ".." (R8.1, R7.14).

    The walk goes from the file-system root down to the path, its last name included, so a
    bench folder itself is caught. A folder named "bench" in any letter case below a checkout
    found higher up ends the walk at once, before any file in it is opened (R8.5); every other
    folder on the way is tested for a pyproject.toml declaring ouija-grader, and the innermost
    checkout is kept, so a bench at or above a checkout does not count. Resolving the path and
    reading those pyproject.toml files is all it does: it lists no folder, and the path need
    not exist (R8.3).
    """
    checkout = None
    for folder in _top_down(_resolved(path)):
        if checkout is not None and folder.name.lower() == _BENCH:
            return Located(checkout, True)
        if is_ouija_checkout(folder):
            checkout = folder
    return Located(checkout, False)


def locate_lexical(path: str | os.PathLike[str]) -> Located:
    """Where path lies by its names alone, with no symlink followed (R8.9).

    The path is made absolute and each ".." removes the name before it, so a bench folder that
    is a symlink to a folder outside the checkout still counts as the checkout's bench folder.
    The walk is locate's with one more rule: before a folder's pyproject.toml is tested, locate
    on that folder must not find it in a bench folder, or that result is returned. A symlinked
    folder on the way therefore never makes this walk open a file inside a bench folder (R8.5).
    """
    checkout = None
    for folder in _top_down(Path(os.path.normpath(os.path.abspath(path)))):
        if checkout is not None and folder.name.lower() == _BENCH:
            return Located(checkout, True)
        physical = locate(folder)
        if physical.in_bench:
            return physical
        if is_ouija_checkout(folder):
            checkout = folder
    return Located(checkout, False)


def bench_of(path: str | os.PathLike[str]) -> Located | None:
    """The Located of path when it lies in a bench folder of an Ouija Grader checkout, else None.

    A path lies there by its names (locate_lexical, R8.9) or once resolved (locate, R8.1);
    diagnose refuses such a grader or config.json before it uses the path in any other way
    (R8.3, R8.8). The lexical walk goes first because it stops at a bench folder by its name,
    so a bench folder that is a symlink is never followed, not even to test a pyproject.toml
    in the folder it points to.
    """
    for walk in (locate_lexical, locate):
        found = walk(path)
        if found.in_bench:
            return found
    return None


def display(path: str | os.PathLike[str]) -> str:
    """path as a DIAGNOSIS line writes it: relative to its innermost checkout (R7.14).

    Symlinks, "." and ".." are resolved first. ../ouija/examples/graders/tolerance.py is
    written examples/graders/tolerance.py, the checkout itself "."; a path outside every
    checkout is written absolute.
    """
    resolved = _resolved(path)
    checkout = locate(resolved).checkout
    return str(resolved if checkout is None else resolved.relative_to(checkout))
