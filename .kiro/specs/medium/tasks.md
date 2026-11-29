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
