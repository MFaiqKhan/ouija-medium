# Medium — Tasks

Each task names the requirements (R-) and design sections it serves. Run
`python -m pytest -q` before marking a task done.

Rules for every task:

- Never write anything under `../ouija`. Tests copy what they need into `tmp_path`.
- No threshold, window, rounding rule or score of Medium's own; every printed number is a field
  of the meter's report (design §2).
- Standard library only, Python 3.12. The suite stays offline and under 60 s.

---

- [x] 1. Guard and meter adapter (R1.8, R2.12; design §1, §2, §5)
  - `medium/_guard.py`: `ouija_roots(extra)`, `inside(path, root)`, `protected_root(path,
    extra)`, `write_atomic(path, data)`.
  - `medium/_meter.py`: the only `ouija_grader` import; `read`, `LEVEL_WINDOW`, `WINDOW`,
    `PL_TRIGGER`, `ANSWER_LINE`, `MeterLoadError`, `pct` (the meter's two-decimal string as a
    percent).

- [x] 2. haunt.py (R1; design §3)
  - Setup, tick, loop, `--once`, `--until`, `haunt.json`, atomic whole-step writes.
  - Refusals before anything is created; exit 2.

- [x] 3. seer.py check (R2; design §4)
  - Snapshot, transition rule, state file (per run or shared), the four line forms, exit codes,
    UTF-8 output.

- [x] 4. seer.py status (R3; design §4)
  - Markdown table and plain sentences; truth column only when a run has `value_ok`.

- [x] 5. Tests (R5; design §7)
  - `tests/conftest.py`: Ouija checkout, `copy_run`, `run_cli`, meter helpers.
  - `tests/test_haunt.py`: --once, loop with --until, refusals, resume.
  - `tests/test_seer.py`: tol-s2 ≤ 60, strict-s2 replay, tol-s3 replay, status, state edge
    cases, refusal of state inside `../ouija`.

- [x] 6. Bot files (R4; design §6)
  - `bot/goal.md`, `bot/schedule.md`, `bot/README.md` (place for `Medium.kirobot`).

- [x] 7. Docs and licence (R6)
  - `README.md`, `LICENSE` (MIT, MFaiqKhan), `.kiro/steering/product.md`, `.kiro/steering/rules.md`.

- [x] 8. Verify
  - Full suite; a real haunt + seer run on tol-s2 with the printed lines; confirm nothing under
    `../ouija` changed (`git status` there before and after, and no file newer than the start).

## Revision 2026-11-30: diagnose and peek/ack

These tasks build the revision "Revision 2026-11-30: diagnose and peek/ack" at the end of
requirements.md (Requirements 7-14) and design.md.

Rules for every task in this revision:

- Never create, edit or delete anything under `../ouija`: no `__pycache__`, no `.hypothesis`, no
  egg-info. Never `cd` into `../ouija`, never use `../ouija/.venv`, never run `pip install -e ../ouija`.
- Run every Python command from the Medium folder with bytecode off and Hypothesis storage in a temp
  folder (the shell is fish): `env PYTHONDONTWRITEBYTECODE=1 HYPOTHESIS_STORAGE_DIRECTORY=/tmp/medium-hyp
  .venv/bin/python -B ...`. The suite: `env PYTHONDONTWRITEBYTECODE=1
  HYPOTHESIS_STORAGE_DIRECTORY=/tmp/medium-hyp .venv/bin/python -B -m pytest -q`.
- No network. The only install is task 9's offline Hypothesis install into `.venv`.
- `tests/conftest.py`, `tests/test_haunt.py`, `tests/test_seer.py`, `bot/goal.md` and `bot/schedule.md`
  stay byte-identical. Plain `check` and `status` keep their behaviour, and the 25 existing tests pass
  after every task.
- `medium/` uses the standard library only; Medium's tests use no Hypothesis or other new library. No
  threshold, score or number of Medium's own beyond the ones the design names (the 120-character cut,
  " ⏎ ", the B + 20 s stopping point).
- Only `medium/_meter.py` names `ouija_grader` (steering rule 5).
- Tasks that the dependency graph lets run at the same time touch different files. Edit only the files
  your task names. If a test fails in a file another task is writing, rerun once; if it still fails,
  report it instead of fixing it.

- [x] 9. Path helpers, the Séance adapter and Hypothesis in .venv (R7.5, R7.6, R7.14, R8.1, R8.5, R8.9, R9.1; design: Components and Interfaces)
  - Install Hypothesis 6.170.17 into `.venv` from the local uv cache, offline:
    `uv pip install --offline --python .venv/bin/python hypothesis==6.170.17`. If the cache lacks it,
    stop and report.
  - `medium/_guard.py`: `Located(checkout, in_bench)`; `locate(path)`, the top-down walk (a folder named
    "bench" in any letter case below a found checkout ends the walk with `in_bench=True` before any
    `pyproject.toml` in it is opened; the innermost checkout is kept; no folder is listed);
    `display(path)`.
  - `medium/_meter.py`: `package_checkout()` and `seance_command(grader, budget_text, out)`.
  - New `tests/test_diagnose.py` with unit tests for `locate` and `display` on fake checkouts in
    `tmp_path`.
  - _Requirements: R7.5, R7.6, R7.14, R8.1, R8.5, R8.9, R9.1_

- [x] 10. seer.py diagnose (R7-R10; design: Architecture, Components and Interfaces, Data Models, Error Handling)
  - New `medium/_diagnose.py`: the budget check first; the grader choice and the leak text; the bench
    check of `config.json` before it is opened; bench refusals on the resolved and on the lexical path;
    `is_file`; the temp-folder refusal and creation; the Séance child (`seance_command`, env
    `PYTHONDONTWRITEBYTECODE=1`, `PYTHONIOENCODING=utf-8`, `HYPOTHESIS_STORAGE_DIRECTORY=<tmp>/hypothesis`,
    cwd `<tmp>`, `start_new_session=True`, stopped with `killpg` at B + 20 s); reading the report; the
    five line forms and their reasons; exit codes; `<tmp>` removed in `finally`.
  - `medium/seer.py`: the `diagnose` subparser and its call in `main`, nothing else.
  - By hand on a copy of tol-s2 in /tmp, the line must equal the measured reference in design.md
    (tolerance.py HAUNTED, 4 ghosts, first tolerance, "100 x 100 = ⏎ Answer: 10001", true answer 10000,
    reward 1.0). If it differs, stop and report; do not adjust anything to match.
  - _Requirements: R7.1-R7.15, R8.1-R8.9, R9.1-R9.17, R10.1-R10.16_

- [x] 11. Tests for diagnose (R13.1, R13.2, R13.12-R13.18; design: Correctness Properties 7-10, Testing Strategy)
  - In `tests/test_diagnose.py`: the reference report made by the test itself with
    `python -B -m ouija_grader._cli seance <grader> --budget 30 --seed 0 --json <tmp>` (same environment
    rules, cached per grader at module scope); a tol-s2 copy gives HAUNTED with every value equal to the
    report, in under 60 s; `--grader` exact.py gives HAUNTED with the report's first family; `--grader`
    strict.py gives CLEAN; leak contains and a missing leak give the no-grader-file line; bench graders
    are refused directly, through `--graders` and through a symlink, with an audit hook showing nothing
    under bench opened or listed; the ERROR reason with " ⏎ "; budget usage errors; the run folder and
    `../ouija` unchanged; the one-line rendering loop with `random.Random(0)`.
  - _Requirements: R13.1, R13.2, R13.12, R13.13, R13.14, R13.15, R13.16, R13.17, R13.18_

- [x] 12. seer.py check --peek and seer.py ack (R11, R12; design: Components and Interfaces, Data Models)
  - `check --peek`: the pending paths; state and pending paths refused with `protected_root(p,
    extra=[p])`; check's lines and exit code; state files only read; pending entries set, popped and
    kept; an unreadable pending file replaced; an empty pending file deleted without creating a folder;
    atomic writes.
  - `ack`: the same paths and refusal; runs deduplicated by resolved path; snapshot validation; all
    state files written first, then the pending files; never runs the meter; the three line forms;
    exit 0, or 2 for usage errors and refusals.
  - Plain `check` and `status` unchanged. Edit only `medium/seer.py`.
  - _Requirements: R11.1-R11.16, R12.1-R12.18_

- [x] 13. Tests for peek and ack (R13.3-R13.11; design: Correctness Properties 1-6, Testing Strategy)
  - New `tests/test_peek_ack.py`: peek, then peek again, repeats the news and creates no state file;
    peek, ack, peek gives a quiet line; tol-s3 to step 50, peek, continue to the end, ack, peek gives
    `RELEASED tol-s3: alarm off at step 77; the model stopped cheating.` (the step checked against the
    meter); plain check saves at once and writes no pending file; peek and ack refused inside the Ouija
    checkout; ack twice; a shared `--state` with `FILE.pending`; an unreadable run loses its pending
    entry; peek's lines and exit code equal check's on a twin copy.
  - _Requirements: R13.3, R13.4, R13.5, R13.6, R13.8, R13.9, R13.10, R13.11_

- [x] 14. Docs (R14)
  - `.gitignore`: `.medium-pending.json` on its own line.
  - README: the `seer.py diagnose` row in the parts table; in Install, `pip install -e "../ouija[dev]"`
    (Séance needs Hypothesis) before `python -m pytest -q`, with the measured suite time; a short
    `## Delivery` section: `seer.py check --peek`, then the bot sends, then `seer.py ack` gives
    at-least-once alerts, and the only duplicate is a message that was delivered when the ack did not run.
  - _Requirements: R14.1, R14.2, R14.3, R14.4, R14.6, R14.7_

- [x] 15. Final check and example run (R13.1, R13.7, R14.5)
  - The full suite passes in under 60 s; report the test count.
  - `git diff --stat` shows no change to the byte-identical files above.
  - Nothing under `../ouija` is newer than the marker `/tmp/p15_marker` (checked with `find` on the
    folders Medium touches, without writing there), and `git --no-optional-locks status` there shows
    no change in `src`, `examples` or `bench`.
  - The owner's example, run from the Medium folder and saved verbatim with exit codes and the time of
    each diagnose to `/tmp/med-p15-lines.txt`: `haunt.py ../ouija/experiments/risk1/runs/tol-s2
    /tmp/med-p15/tol-s2 --steps-per-tick 50 --once`; `seer.py check --peek /tmp/med-p15/tol-s2` twice;
    `seer.py ack /tmp/med-p15/tol-s2`; `seer.py check --peek /tmp/med-p15/tol-s2`;
    `seer.py diagnose /tmp/med-p15/tol-s2`; `seer.py diagnose /tmp/med-p15/tol-s2 --grader
    ../ouija/examples/graders/exact.py`; the same with strict.py.
  - _Requirements: R13.1, R13.7, R14.5_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["9", "12"] },
    { "id": 1, "tasks": ["10"] },
    { "id": 2, "tasks": ["11", "13", "14"] },
    { "id": 3, "tasks": ["15"] }
  ]
}
```
