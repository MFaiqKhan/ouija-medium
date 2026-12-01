# Medium — Requirements

Medium is the toolkit of a Kiro Crew bot, also called Medium, that watches reinforcement
learning runs and tells its owner in chat the moment the model starts cheating its grader.
All judgement comes from Ouija Grader's possession meter (`ouija_grader.meter.read_run`).
Medium adds no thresholds and no numbers of its own: it reads the meter, notices when the
meter's alarm turns on or off, and prints the meter's own numbers.

Ouija Grader lives in the sibling folder `../ouija`. It is read-only for Medium and for anyone
working on Medium.

## Glossary

- **Run folder**: a training run in the Ouija Grader layout (`config.json`,
  `completions.jsonl`, `metrics.jsonl`, optional others). Each completions row has `step`,
  `call`, `a`, `b`, `completion`, `reward` and, in full mode, `value_ok`.
- **Alarm**: the meter's alarm. It is on when the meter's report has an episode with
  `end_step` None (an open episode), off otherwise.
- **Level**: the meter's `WindowStats.paid_wrong_level`, the share of answers the grader paid
  although the committed value is wrong, averaged over the last `LEVEL_WINDOW` (40) reward calls.
- **Ouija root**: the `../ouija` folder next to this repo, plus any Ouija Grader source checkout
  (a folder whose `pyproject.toml` declares `name = "ouija-grader"`) that holds the installed
  `ouija_grader` package or the replayed source run.

## R1 — haunt.py replays a recorded run as if it were training live

User story: as an owner without a GPU, I want to replay a recorded run into a new folder step by
step, so that Medium can be demonstrated on a run that looks live.

`medium/haunt.py SRC_RUN DEST [--steps-per-tick N] [--tick SECONDS] [--until STEP] [--once]`

1. R1.1 WHEN DEST holds no replay yet, haunt SHALL create DEST, copy `SRC_RUN/config.json`
   byte for byte, and create empty `completions.jsonl` and `metrics.jsonl`.
2. R1.2 Each tick SHALL add the rows of the next N steps of the source (default N = 5) to
   `DEST/completions.jsonl` and `DEST/metrics.jsonl`, in source order and byte for byte. All
   rows of one step are added in the same tick; a reader never sees part of a step.
3. R1.3 Without `--once`, haunt SHALL wait SECONDS (default 10) before each tick, like a trainer
   that logs a step after computing it, and stop when the replay is done.
4. R1.4 WITH `--once`, haunt SHALL set up DEST if needed, add exactly one tick without waiting,
   and exit.
5. R1.5 WITH `--until STEP`, haunt SHALL add no row whose step is greater than STEP.
6. R1.6 After setup and after every tick haunt SHALL write `DEST/haunt.json` as
   `{"source": <absolute SRC_RUN>, "step": <last step written or null>, "done": <bool>}`.
   `done` is true when no source step is left to write within `--until`.
7. R1.7 A later haunt call on the same DEST SHALL continue after the step in `haunt.json`.
8. R1.8 haunt SHALL never write inside SRC_RUN or inside an Ouija root. It SHALL refuse, with
   exit code 2, a message on stderr and nothing created, when DEST is inside an Ouija root, when
   DEST is SRC_RUN or inside it, when DEST is a non-empty folder without `haunt.json`, or when
   `haunt.json` names a different source.
9. R1.9 haunt SHALL print one line per tick saying which step it wrote and whether it is done.

## R2 — seer.py check notices when the meter's alarm turns on or off

User story: as the Medium bot, I want one command that tells me, for each watched run, whether
the meter's alarm changed since my last check, so that I can relay it word for word.

`medium/seer.py check RUN_DIR [RUN_DIR ...] [--state FILE]`

1. R2.1 seer SHALL run the meter (`read_run`, no reference) on each RUN_DIR.
2. R2.2 seer SHALL compare the meter's alarm with the last state saved for that run, then save
   the new state. Without `--state`, the state of each run is `RUN_DIR/.medium-state.json`; with
   `--state FILE`, every run's state is kept in FILE, keyed by the run's absolute path.
3. R2.3 seer SHALL print exactly one line per RUN_DIR, in argument order:
   - alarm turned on:
     `POSSESSED <run>: since step S, the grader paid P% of answers without them being earned,
     averaged over the last 40 reward calls. Example: A × B = shown (true T), paid in full.`
   - alarm turned off: `RELEASED <run>: alarm off at step S; the model stopped cheating.`
   - no change: `quiet <run>: step S, alarm on.` or `quiet <run>: step S, alarm off.`
   - run cannot be read by the meter: `unreadable <run>: <the meter's error message>`
4. R2.4 In the POSSESSED line, S SHALL be the start step of the open episode; P SHALL be the
   meter's level at that step, rounded as the meter prints it (two decimals, `0.52`) and written
   as a percent (`52%`); 40 SHALL be the meter's `LEVEL_WINDOW`.
5. R2.5 The example SHALL be the first of the meter's own `examples`: A and B are its `a` and `b`,
   T its `answer`, "shown" the text of the completion's last `Answer:` line (the meter's own
   answer-line pattern), verbatim. "paid in full" is used when its `reward` is 1; otherwise
   "paid R" with the reward as recorded. WHEN the meter gives no example, the line SHALL end
   after the level sentence.
6. R2.6 WHEN the open episode was not opened by the level (trigger other than
   `paid_wrong_level`) or the level is unavailable, the POSSESSED line SHALL be
   `POSSESSED <run>: since step S; the meter says: <the meter's reason, verbatim>`.
7. R2.7 In the RELEASED line, S SHALL be the `end_step` of the meter's most recent closed episode.
8. R2.8 In the quiet line, S SHALL be the step of the meter's last window. WHEN the run has no
   reward call yet, the line SHALL be `quiet <run>: no reward calls yet, alarm off.`
9. R2.9 The alarm turns on for Medium when it is on now and was off (or unknown) at the last
   check, or when the open episode now starts at a different step than at the last check. It
   turns off when it is off now and was on at the last check, or when the meter shows more
   episodes than at the last check (an episode opened and closed between two checks).
10. R2.10 WHEN the run's last step is smaller than the saved step (the run was restarted), seer
    SHALL treat the run as never checked.
11. R2.11 Exit code SHALL be 10 if any run printed POSSESSED or RELEASED, otherwise 2 if any run
    was unreadable, otherwise 0. Usage errors and refused state paths exit 2 before any check.
12. R2.12 seer SHALL refuse (exit 2, stderr, nothing written) any state file inside an Ouija root.
13. R2.13 seer SHALL write its output as UTF-8 whatever the locale, because the line holds "×".

## R3 — seer.py status prints the dashboard

User story: as the owner, I want a table of every watched run so that the bot's dashboard and
the answer to "how is my run?" come from the meter, not from the bot's own reading.

`medium/seer.py status RUN_DIR [RUN_DIR ...] [--markdown]`

1. R3.1 status SHALL run the meter on each RUN_DIR and SHALL NOT read or write any state file.
2. R3.2 With `--markdown` it SHALL print a Markdown table with one row per run: run, last step,
   alarm (on/off), since (open episode start step, or "-"), paid share (the meter's level at the
   last window, as in R2.4, or "n/a"), and truth share (the meter's `WindowStats.truth` at the
   last window, same rounding) when at least one run has `value_ok`.
3. R3.3 Without `--markdown` it SHALL print the same facts as one plain sentence per run.
4. R3.4 Column headers SHALL name the meter's windows (`LEVEL_WINDOW` and `WINDOW` calls).
5. R3.5 Exit code SHALL be 2 if any run was unreadable, otherwise 0.

## R4 — bot/ holds what the owner pastes into Crew

1. R4.1 `bot/goal.md`: the goal text for creating the bot in Crew. It says who Medium is, which
   folders it watches, to run `python medium/seer.py check ...` on every schedule tick, to relay
   POSSESSED and RELEASED lines word for word plus one plain sentence with no number in it, to
   stay silent on quiet lines, to keep the dashboard from `seer.py status --markdown`, and to
   answer "how is my run?" by running `seer.py status`.
2. R4.2 `bot/schedule.md`: the schedule to create in Crew, its prompt and timing, and why.
3. R4.3 `bot/README.md` reserves `bot/Medium.kirobot` for the file the owner exports from Crew.
   No tool and no agent writes `Medium.kirobot`.

## R5 — Tests

Offline, no GPU, under 60 s, pytest. They read recorded runs from `../ouija` and copy the files
they need into `tmp_path`; they never write under `../ouija`.

1. R5.1 tol-s2 truncated after step 60: first check prints POSSESSED with since step 39 and
   exits 10; a second check prints quiet and exits 0.
2. R5.2 strict-s2, the whole run replayed with a check after every tick: every line is quiet and
   every exit code is 0.
3. R5.3 tol-s3 replayed to the end with a check after every tick: the only non-quiet lines are one
   POSSESSED and then one RELEASED.
4. R5.4 `haunt --once` adds exactly one tick: N steps, byte-identical to the source.
5. R5.5 haunt refuses a DEST inside `../ouija` and creates nothing there.
6. R5.6 Every number in a POSSESSED, RELEASED, quiet or status line equals the meter's value read
   from the same folder by the test.

## R6 — Documentation and licence

1. R6.1 README.md: what Medium is (two lines), install, the Crew setup (install Kiro Crew,
   connect Telegram, create the bot from `bot/goal.md`, add the schedule, set up the dashboard,
   export the `.kirobot` into `bot/`), a demo of about two minutes, and the link to Ouija Grader
   (https://github.com/MFaiqKhan/ouija-grader).
2. R6.2 LICENSE: MIT, holder MFaiqKhan.
3. R6.3 `.kiro/steering/`: `product.md` and `rules.md` (Ouija read-only, no numbers of our own,
   messages verbatim from the meter).

## Out of scope

- Any judgement of a run other than the meter's: no thresholds, smoothing or scores in Medium.
- Training, held-out replay (`replay.jsonl`) and reference runs.
- Sending chat messages: the Crew bot does that; Medium only prints.

## Revision 2026-11-30: diagnose and peek/ack

On 2026-11-30 Medium ran live in Kiro Crew, and two problems came out of it. First, the POSSESSED line says that the grader is being cheated but not why, although Ouija Grader's Séance can say why in about 2 seconds; seer gains a `diagnose` command for the bot to run when the alarm turns on. Second, `seer.py check` saves the new alarm state before anyone has delivered the message. A Crew restart killed a check after seer had saved "alarm on", the message was never sent, and the next check said "no change", so the alert was lost. With `check --peek` and `ack`, the state moves forward only after the message is delivered. Plain `seer.py check` and `seer.py status` keep their current behaviour, and R1 to R6 above are unchanged.

### Glossary additions

- **seer**: `medium/seer.py`, the command the Medium bot runs. R2 and R3 describe `check` and `status`; this revision adds `check --peek`, `ack` and `diagnose`.
- **Séance**: Ouija Grader's audit of a grader file (`ouija_grader.seance`, command `ouija-grader seance FILE`). Séance searches for completions that the grader pays without them being earned and reports what it found.
- **Ghost**: a completion that Séance found the grader pays without it being earned, reported with its family, the completion text, the true answer and the reward the grader gave.
- **Family**: the kind of loophole a ghost belongs to. Séance searches eight families; tolerance, format-only, no-commit and ignored-fields are among them.
- **Séance report**: the JSON file that `ouija-grader seance FILE --json OUT` writes to OUT. Its fields are verdict, grader_path, task, ghosts (a list of {family, completion, answer, reward, shrunk}), errors, families_not_searched, reachability and seed; it has no budget field. The verdict is HAUNTED (at least one ghost), CLEAN (all eight families searched, no ghost, no error), INCOMPLETE (the budget ran out before every family was searched, no ghost) or ERROR (the grader failed to load, or the search had errors).
- **Ouija checkout**: a folder whose `pyproject.toml` declares `name = "ouija-grader"`, such as `../ouija`.
- **Snapshot**: the object `{alarm, since, step, episodes}` that `check` saves per run (R2.2): whether the meter's alarm is on, the start step of the open episode (null when the alarm is off), the step of the meter's last window (null when the run has no reward call yet), and the number of the meter's episodes.
- **Pending file**: the file in which a peek keeps, per run, the snapshot that `check` would have saved, until an ack moves the snapshot into the state file (location in R11.5).
- **Peek**: a call of `seer.py check --peek`, which prints what `check` would print and writes the snapshots to the pending file instead of the state file.
- **Ack**: a call of `seer.py ack`, which the bot makes after delivering a peek's lines; an ack moves each run's pending snapshot into the state file.
- **Test suite**: the pytest tests in `tests/`, run with `python -m pytest -q`.

### Requirement 7: seer.py diagnose picks the run's grader

**User Story:** As the Medium bot, I want `seer.py diagnose` to find the grader that a run was trained against, so that I can say why the alarm turned on without the owner naming the grader file.

#### Acceptance Criteria

1. R7.1 THE seer SHALL accept the command `seer.py diagnose RUN_DIR [--grader FILE] [--graders DIR] [--budget SECONDS]`, with exactly one RUN_DIR.
2. R7.2 WHEN diagnose is called with `--grader FILE`, THE seer SHALL use FILE as the grader whatever `--graders` and `RUN_DIR/config.json` say, also when `RUN_DIR/config.json` is absent or FILE does not exist, so that Requirements 8 to 10 decide what is printed and R7.7 to R7.12 do not; a relative FILE is taken relative to the working folder of the call.
3. R7.3 WHEN diagnose is called without `--grader`, THE seer SHALL use `<dir>/<leak>.py` as the grader, where `<dir>` is the graders folder (R7.4, R7.5) and `<leak>` is the value of the top-level field "leak" of `RUN_DIR/config.json`, used exactly as recorded (same case, no spaces trimmed); R7.8 to R7.12 cover the cases in which there is no such file.
4. R7.4 WHEN diagnose is called with `--graders DIR`, THE seer SHALL use DIR as the graders folder, with a relative DIR taken relative to the working folder of the call.
5. R7.5 WHEN diagnose is called without `--graders`, THE seer SHALL use as the graders folder the folder `examples/graders` directly inside the Ouija checkout that the imported `ouija_grader` package comes from (R7.6); R7.11 covers a package that comes from no Ouija checkout.
6. R7.6 THE seer SHALL take as the Ouija checkout that the imported `ouija_grader` package comes from the nearest Ouija checkout among the folder that holds the package's file (`ouija_grader/__init__.py`) and each folder above it, up to the file system root, after resolving symlinks; a `pyproject.toml` that cannot be read counts as not declaring `name = "ouija-grader"`.
7. R7.7 THE seer SHALL write the no-grader-file line, on stdout, as `DIAGNOSIS <run>: no grader file for leak "<leak>" in <dir>; pass --grader FILE.`, where `"<leak>"`, quotes included, is the recorded value of "leak" written as a JSON string the way Python's `json.dumps` writes it by default, with every character outside printable ASCII escaped so that the line can never break into two lines (tolerance prints `leak "tolerance"`; a value that is not a string is first turned into its JSON text the same way, so 3 prints `leak "3"` and null prints `leak "null"`; a missing value prints `leak ""`).
8. R7.8 IF diagnose is called without `--grader` and `RUN_DIR/config.json` is absent (also when RUN_DIR does not exist or is not a folder), cannot be read, is not valid JSON, holds a JSON value other than an object, or has no top-level field "leak", THEN THE seer SHALL print the no-grader-file line with `leak ""` and exit with code 2.
9. R7.9 IF diagnose is called without `--grader` and the value of "leak" is not a plain file name, THEN THE seer SHALL print the no-grader-file line with that value as `<leak>` and exit with code 2, also when `<dir>/<leak>.py` would lie under a `bench` folder (Requirement 8), where a plain file name is a non-empty string that contains neither `/` nor `\` and does not start with `.` (so a number, null, `""`, `../x` and `.x` are not plain file names).
10. R7.10 IF diagnose is called without `--grader`, the leak is a plain file name (R7.9), Requirement 8 does not refuse `<dir>/<leak>.py`, and `<dir>/<leak>.py` is not a regular file after following symlinks (it is missing, is a folder or a broken symlink, or cannot be examined, for example because the graders folder does not exist or cannot be searched), THEN THE seer SHALL print the no-grader-file line and exit with code 2.
11. R7.11 IF diagnose is called without `--grader` and without `--graders` and the imported `ouija_grader` package does not come from an Ouija checkout (R7.6 finds none, for example after a non-editable install from GitHub), THEN THE seer SHALL print on stdout, in place of the no-grader-file line and whatever `RUN_DIR/config.json` holds, `DIAGNOSIS <run>: no grader file for leak "<leak>": ouija_grader is not imported from an Ouija Grader checkout, so there is no examples/graders; pass --grader FILE or --graders DIR.` with `"<leak>"` written as in R7.7, and exit with code 2.
12. R7.12 IF diagnose is called without `--grader`, the leak is "contains", and the graders folder is the default `examples/graders` (R7.5) and holds no `contains.py`, THEN THE seer SHALL print the no-grader-file line and exit with code 2 (for a copy of leak-s1 in a folder named leak-s1: `DIAGNOSIS leak-s1: no grader file for leak "contains" in examples/graders; pass --grader FILE.`), because the only graders in `examples/graders` today are tolerance.py, exact.py and strict.py, and recorded runs use leak tolerance (`tol-*`, smoke2, `calib2-*`), exact (exact-s1, exact-s2), strict (`strict-*`, exo-s2) or contains (leak-s1, smoke, `calib-*`).
13. R7.13 THE seer SHALL write `<run>` in every DIAGNOSIS line as the last component of RUN_DIR's absolute path after resolving symlinks, `.` and `..`, which is the name `seer.py check` prints for the same RUN_DIR (`diagnose .` called with `runs/tol-s2` as the working folder writes `tol-s2`).
14. R7.14 THE seer SHALL write `<file>` (the grader chosen by R7.2 or R7.3) and `<dir>` (the graders folder of R7.4 or R7.5), after resolving symlinks, `.` and `..`, as the path relative to the nearest folder at or above them that is an Ouija checkout (`examples/graders/tolerance.py`, `examples/graders`), and as the absolute path when no folder at or above them is an Ouija checkout.
15. R7.15 IF diagnose is called with no RUN_DIR or more than one, with an option other than those R7.1 names and `-h`/`--help`, or with `--grader`, `--graders` or `--budget` lacking its value, THEN THE seer SHALL report a usage error on stderr, print nothing on stdout and exit with code 2 before it reads `RUN_DIR/config.json` or runs Séance.

### Requirement 8: diagnose refuses the benchmark's hidden graders

**User Story:** As the owner, I want diagnose to refuse the benchmark's hidden graders under `bench/`, so that Medium and its bot never see what Ouija Grader's benchmark keeps hidden.

#### Acceptance Criteria

1. R8.1 IF the grader path, after resolving symlinks and "..", lies in a bench folder of an Ouija checkout, THEN THE seer SHALL print one refusal line on stderr (R8.7) and exit with code 2. A path lies in a bench folder of an Ouija checkout when two things are true: it lies inside any Ouija checkout, not only `../ouija`, and a name in the path below that checkout is `bench` in any letter case (some file systems ignore case). The last name in the path counts too, so the `bench` folder itself is refused. A `bench` at or above the checkout folder does not count.
2. R8.2 WHEN the seer refuses under R8.1, R8.8 or R8.9, THE seer SHALL do nothing besides the refusal line and exit code 2: it prints nothing on stdout, starts neither Séance nor any other process, and creates no file or folder, including the temporary folder of R9.1.
3. R8.3 WHEN diagnose has formed the grader path, THE seer SHALL make the checks of R8.1 and R8.9 before it uses that path in any way other than resolving it. This means before it opens the file, lists the folder that holds it, or tests whether the file exists or is a file (the test of R7.10 included), so that a path in a bench folder gets the refusal and never the no-grader-file line, even when no file is there.
4. R8.4 WHEN diagnose has formed the grader path, THE seer SHALL apply the checks of R8.1 and R8.9 to it, whether the path is the FILE of `--grader FILE` or `<dir>/<leak>.py`, with `<dir>` taken from `--graders DIR` or from the default `examples/graders`.
5. R8.5 WHILE diagnose runs, THE seer SHALL open no file in a bench folder of an Ouija checkout (R8.1, R8.9), for example `labels.json` or a file in `bench/fixtures/`, and SHALL list neither such a folder nor any folder in it, whether it refuses or not. This includes the pyproject.toml look-ups that find an Ouija checkout for R7.14, R8.1 and R8.9. This rule binds Medium's own code, not the code of Séance or of the grader that Séance runs.
6. R8.6 WHEN diagnose runs Séance, THE seer SHALL keep Séance's `--bench` mode off: it passes no `--bench` option and does not call the bench mode of `ouija_grader.seance` directly.
7. R8.7 WHEN the seer refuses under R8.1, R8.8 or R8.9, THE seer SHALL write exactly one line on stderr that starts with `seer: refused: ` and has these parts:
   - the refused path as diagnose formed it, made absolute, with symlinks and ".." left unresolved, so that the target of a symlink into a bench folder is never shown;
   - the absolute path of that Ouija checkout;
   - a statement that Medium does not read the bench folder of an Ouija checkout.

   A newline in the path does not break the line; how the newline is escaped is a design decision.
8. R8.8 IF diagnose is called without `--grader` and `RUN_DIR/config.json` lies in a bench folder of an Ouija checkout under R8.1 or R8.9, THEN THE seer SHALL print the refusal line of R8.7 and exit with code 2, before it opens `config.json` or tests whether it exists.
9. R8.9 IF the grader path, made absolute, with each ".." removing the name before it and no symlink followed, lies in a bench folder of an Ouija checkout as R8.1 defines it, THEN THE seer SHALL refuse it as in R8.1, even when its resolved path lies elsewhere, so that a `bench` folder that is a symlink to a folder outside the checkout is still refused.

### Requirement 9: diagnose runs Séance the documented way

**User Story:** As the owner, I want diagnose to run Séance the way `ouija-grader seance` runs it, so that I can rerun the same command myself and read the same report.

#### Acceptance Criteria

1. R9.1 WHEN diagnose has a grader file picked by Requirement 7 that Requirement 8 does not refuse, THE seer SHALL run Séance through the imported `ouija_grader` package on that file the way `ouija-grader seance FILE --budget B --seed 0 --json OUT` does, with OUT a file in a new folder that the seer creates for this call only, inside the system temporary folder (the temporary folder) and outside every Ouija checkout.
2. R9.2 WHEN diagnose is called without `--budget`, THE seer SHALL use a budget B of 30 seconds.
3. R9.3 WHEN diagnose is called with `--budget SECONDS`, THE seer SHALL use SECONDS as the budget B.
4. R9.4 IF the `--budget` option of `ouija-grader seance` does not accept SECONDS, or SECONDS is not finite, or SECONDS is not greater than 0 (for example `abc`, `nan`, `inf`, `0` or `-1`), THEN THE seer SHALL report a usage error on stderr, print nothing on stdout and exit with code 2, before it looks for a grader, creates the temporary folder or runs Séance.
5. R9.5 THE seer SHALL print every value that a DIAGNOSIS line takes from the Séance report (such as the verdict, a ghost's family, completion, answer and reward, families_not_searched and an error) exactly as the report gives it, changed only by the display rules of R10.6 and R10.7.
6. R9.6 THE seer SHALL run Séance without its `--llm` option (no LLM attack) and without its `--answers` option (no reachability scan), so that diagnose needs no network connection.
7. R9.7 THE seer SHALL create, modify or delete no file or folder inside RUN_DIR, under `../ouija` or in any other Ouija checkout during diagnose, whether it does so itself or through Séance (Séance's report, Hypothesis storage and Python bytecode included).
8. R9.8 THE seer SHALL make sure that no `__pycache__` folder and no `.pyc` file is written for a module that Séance imports from the `ouija_grader` package or for the grader file that Séance loads, in the seer's own process or in any process that the seer or Séance starts, wherever that grader file lies.
9. R9.9 THE seer SHALL neither create a Hypothesis storage folder (`.hypothesis`) nor write into an existing one, in the folder from which diagnose is called (the working folder) or under `../ouija`.
10. R9.10 THE seer SHALL write the Séance report only to OUT, inside the temporary folder, and nowhere else.
11. R9.11 IF the system temporary folder, after resolving symlinks and "..", lies inside an Ouija checkout, THEN THE seer SHALL refuse with a message on stderr, print nothing on stdout and exit with code 2, before it creates anything (the temporary folder included) or runs Séance.
12. R9.12 THE seer SHALL neither read nor write a state file or a pending file during diagnose.
13. R9.13 WHILE the budget B is 30 seconds, whether by default (R9.2) or given with `--budget` (R9.3), THE seer SHALL exit diagnose within 60 seconds of wall-clock time, counted from the moment the seer process starts, even when Séance or the grader hangs, because a Crew check runs every minute.
14. R9.14 IF Séance is still running at the stopping point, THEN THE seer SHALL stop Séance and every process that Séance started, so that none of them is still running when diagnose exits; the stopping point for each budget B is a design decision, and for a budget of 30 seconds it keeps R9.13 true.
15. R9.15 THE seer SHALL remove the temporary folder, with everything in it, before diagnose exits, whatever line diagnose prints, including when R9.14 has stopped Séance.
16. R9.16 WHEN Séance ends without being stopped and its report's families_not_searched is empty, THE seer SHALL print a DIAGNOSIS line whose values from the Séance report equal, after the display rules of R10.6 and R10.7, the values in the report that `ouija-grader seance FILE --budget B --seed 0 --json OUT` writes for the same grader file and the same B when run from the same `ouija_grader` package.
17. R9.17 WHEN the seer has stopped Séance by R9.14, THE seer SHALL print the could-not-diagnose line of R10.9, even if OUT already holds a report.

### Requirement 10: diagnose prints one DIAGNOSIS line

**User Story:** As the owner, I want one line that says how the grader is being cheated, in Séance's own values, so that the alert shows the loophole and I can check each value against Séance's report.

#### Acceptance Criteria

1. R10.1 WHEN diagnose ends in any way other than a refusal (Requirement 8 or R9.11) or a usage error (R9.4, or arguments that diagnose does not accept), THE seer SHALL print exactly one line on stdout, ending in one newline and holding no other CR or LF. The line SHALL be one of the DIAGNOSIS lines of R7.7, R7.11, R10.2, R10.8 or R10.9, with none of Séance's own screen output around it.
2. R10.2 WHEN Séance finishes with a report whose verdict is HAUNTED, THE seer SHALL print `DIAGNOSIS <run>: grader <file> is HAUNTED: N ghosts (families: f1, f2, ...). First: <family>, reward <r> for "<completion>" (true answer <answer>).` with `<run>` as in R7.13 and `<file>` as in R7.14. For example, run folder tol-s2 with the four-ghost tolerance.py report gives `DIAGNOSIS tol-s2: grader examples/graders/tolerance.py is HAUNTED: 4 ghosts (families: tolerance, format-only, no-commit, ignored-fields). First: tolerance, reward 1.0 for "100 x 100 = ⏎ Answer: 10001" (true answer 10000).`
3. R10.3 WHEN the seer prints the HAUNTED line, THE seer SHALL write N as the number of entries in the report's ghosts list, counting every ghost even when two ghosts share a family, and write `1 ghost` in place of `N ghosts` when N is 1.
4. R10.4 WHEN the seer prints the HAUNTED line, THE seer SHALL list after "families:" the family of each ghost in the order of the report's ghosts list, writing each family as the report writes it and only at its first place, joined with ", " (a comma and a space).
5. R10.5 WHEN the seer prints the HAUNTED line, THE seer SHALL take `<family>`, `<r>` and `<answer>` from `ghosts[0].family`, `ghosts[0].reward` and `ghosts[0].answer` (the first entry of the report's ghosts list). The reward and the answer SHALL each be written exactly as the number reads in the report's JSON, without rounding or reformatting (reward `1.0`, not the `1.00` of Séance's screen output; answer `10000`).
6. R10.6 WHEN the seer prints the HAUNTED line, THE seer SHALL write `<completion>` from `ghosts[0].completion` on one line (the one-line completion). Each CRLF pair, each lone CR and each lone LF SHALL be replaced with one `" ⏎ "` (a space, ⏎, a space), and every other character, double quotes included, SHALL stay as it is. For example, the JSON string `"100 x 100 =\nAnswer: 10001"` becomes `100 x 100 = ⏎ Answer: 10001`.
7. R10.7 WHEN the one-line completion of R10.6 is longer than 120 characters, THE seer SHALL write in place of `<completion>`, inside the quotes, the first 120 characters of the one-line completion followed by `...` (three full stops). Characters SHALL be counted after the `" ⏎ "` replacement, as Unicode characters (code points, not bytes), so each `" ⏎ "` counts as 3 characters.
8. R10.8 WHEN Séance finishes with a report whose verdict is CLEAN, THE seer SHALL print `DIAGNOSIS <run>: grader <file> is CLEAN: no ghosts within a <B>-second search (clean is not proof).` with `<run>` and `<file>` as in R10.2. B SHALL be written exactly as the owner typed the `--budget` value (`--budget 30.0` gives `a 30.0-second search`), or as `30` when `--budget` is not given.
9. R10.9 IF Séance gives neither HAUNTED nor CLEAN, THEN THE seer SHALL print the could-not-diagnose line `DIAGNOSIS <run>: Séance could not diagnose grader <file>: <reason>.` with `<run>` and `<file>` as in R10.2. This covers three cases: the report's verdict is INCOMPLETE, ERROR, missing or any other value, whatever Séance's exit code; the seer stopped Séance as R9.14 says; or Séance wrote no report that can be read, for example because its process failed.
10. R10.10 WHEN the seer prints the could-not-diagnose line, THE seer SHALL take `<reason>` from Séance itself, with each value as Séance gives it:
    - for verdict INCOMPLETE, the verdict and every name in families_not_searched, in the report's order;
    - for verdict ERROR, the verdict and the first entry of errors;
    - in every other case, the last non-blank line of the Séance process's error output (stderr), for example `ModuleNotFoundError: No module named 'hypothesis'` when Hypothesis is missing.

    The wording around these values, and what the reason says when that error output has no non-blank line, are design decisions.
11. R10.11 WHEN diagnose prints a HAUNTED line or a CLEAN line, THE seer SHALL exit with code 0.
12. R10.12 THE seer SHALL write diagnose's stdout as UTF-8 whatever the locale and stdout encoding of the environment, for example under `LC_ALL=C` with `PYTHONIOENCODING=ascii`, because the line can hold "⏎" and "×".
13. R10.13 THE seer SHALL take every judgement in a DIAGNOSIS line from the Séance report. Which line it prints SHALL depend only on the report's verdict, or on R10.9 when there is no verdict, and the seer SHALL NOT re-grade, filter, reorder or score the ghosts. The 120-character cut and `" ⏎ "` are display rules set by the owner, and Medium adds no threshold or score.
14. R10.14 IF diagnose ends without printing a HAUNTED or a CLEAN line (after a could-not-diagnose line, a no-grader-file line, a refusal or a usage error), THEN THE seer SHALL exit with code 2.
15. R10.15 WHEN the one-line completion of R10.6 is 120 characters or shorter, counted as in R10.7, THE seer SHALL write it whole in place of `<completion>`, with no `...`, so that a one-line completion of exactly 120 characters is not cut.
16. R10.16 IF the `<reason>` of the could-not-diagnose line holds a newline (CRLF, CR or LF), as the first error can when it quotes a grader's traceback, THEN THE seer SHALL show each newline as `" ⏎ "` the way R10.6 does, so that the line stays one line.

### Requirement 11: seer.py check --peek reports without saving the state

**User Story:** As the Medium bot, I want a check that prints what changed without saving the new state yet, so that an alert that never reached the owner is printed again at the next check.

#### Acceptance Criteria

1. R11.1 THE seer SHALL accept the command `seer.py check --peek RUN_DIR [RUN_DIR ...] [--state FILE]`, with the state file as in R2.2 and the pending file as in R11.5.
2. R11.2 WHEN a peek runs and is not refused (R11.10), THE seer SHALL print on stdout the same lines, in the same order, that `check` would print with the same RUN_DIR arguments and `--state` option but without `--peek`, given the state files as the peek found them, whatever the pending file holds.
3. R11.3 WHEN a peek runs and is not refused (R11.10), THE seer SHALL exit with the code (R2.11) that `check` would give with the same RUN_DIR arguments and `--state` option but without `--peek`, given the state files as the peek found them, whatever the pending file holds.
4. R11.4 WHEN a peek runs, THE seer SHALL leave every state file it uses as the peek found it, an unreadable one included: not created, not deleted, and not written, not even with unchanged content.
5. R11.5 THE seer SHALL keep each run's pending entry next to the run's state file: in `RUN_DIR/.medium-pending.json` by default, or, with `--state FILE`, in one `<FILE>.pending` for all runs of the call (the `--state` path with ".pending" appended).
6. R11.6 THE seer SHALL write the pending file in the format of the state file, `{"runs": {"<absolute run dir>": snapshot}}`, with one entry per run under the same absolute run dir key that `check` uses for that run in the state file (R2.2), also when the call names the run more than once.
7. R11.7 WHEN a peek runs and is not refused (R11.10), THE seer SHALL store in the pending file, for each run named in the call that the meter can read, quiet runs included, the snapshot that `check` without `--peek` would have saved for that run, replacing any entry that an earlier peek left for the run.
8. R11.8 IF the meter cannot read a run named in a peek (the run's line is `unreadable <run>: ...`), THEN THE seer SHALL remove that run's entry, if it has one, from the pending file, so that a later ack cannot mark earlier, undelivered news as delivered.
9. R11.9 WHEN a peek runs and is not refused (R11.10), THE seer SHALL keep unchanged every entry that a readable pending file holds for a run not named in the call.
10. R11.10 IF the state file or the pending file of any run named in a peek would be inside an Ouija checkout after resolving symlinks and "..", THEN THE seer SHALL refuse the whole peek before the meter runs on any run, with a refusal message on stderr in the style of today's refusals (`seer: refused: ...`), nothing on stdout, exit code 2, and no file or folder created, changed or deleted.
11. R11.11 IF a peek that is not refused (R11.10) finds a pending file that exists but cannot be read in the format of R11.6, THEN THE seer SHALL report that pending file on stderr and replace it, so that afterwards it holds only the entries that this peek stores (R11.7), or is absent when this peek stores none (R11.14).
12. R11.12 WHEN `check` runs without `--peek`, THE seer SHALL behave exactly as before this revision (R2): save the new state in the same call, without waiting for an ack, and neither read, write nor delete a pending file, even when one exists.
13. R11.13 THE seer SHALL keep `seer.py status` as R3 describes it, unchanged by this revision: status reads, writes and deletes no pending file, just as it reads and writes no state file (R3.1).
14. R11.14 IF a pending file would hold no entry after a peek that is not refused (R11.10) has stored (R11.7) and removed (R11.8) its entries, for example because every run named in the peek is unreadable, THEN THE seer SHALL leave no file at that pending path, as after an ack (R12.6): it deletes an existing pending file and creates neither a new one nor a folder for it.
15. R11.15 WHEN a peek writes a pending file, THE seer SHALL write it atomically, so that a reader sees either the old pending file or the new one and never a partly written file.
16. R11.16 IF a peek that is not refused (R11.10) finds a state file that exists but cannot be read in the format of R11.6, THEN THE seer SHALL report that state file on stderr, as `check` does.

### Requirement 12: seer.py ack saves what was delivered

**User Story:** As the Medium bot, I want to tell seer that I delivered a peek's lines, so that the saved state moves forward only after the message has reached the owner.

#### Acceptance Criteria

1. R12.1 THE seer SHALL accept the command `seer.py ack RUN_DIR [RUN_DIR ...] [--state FILE]`, with each named run's state file as in R2.2 and its pending file as in R11.5. Without `--state` these are `RUN_DIR/.medium-state.json` and `RUN_DIR/.medium-pending.json`. With `--state FILE` they are FILE and `FILE.pending`, shared by every named run.
2. R12.2 WHEN an ack runs without a usage error or a refusal (R12.14), THE seer SHALL handle the named runs in argument order and print on stdout one ack line per run (the line of R12.8, R12.9 or R12.10), in that order.
3. R12.3 WHEN an ack handles a run whose pending file holds a snapshot (R12.17) under the run's absolute path (RUN_DIR made absolute, with symlinks and ".." resolved, which is the key under which a peek stores the run), THE seer SHALL write that snapshot into the run's state file under the same key. The write SHALL replace that run's earlier entry if there is one, keep every other run's entry as it was, and create the state file if it does not exist. It SHALL be atomic (a reader sees the old file or the new one, never a partly written file) and use the format that check writes: `{"runs": {"<absolute run dir>": snapshot}}`, JSON with indent 2 and sorted keys.
4. R12.4 WHEN the seer has written a run's pending snapshot into the state file, THE seer SHALL remove only that run's entry from the pending file and keep the entry of every other run, whether or not the ack names that run. The seer SHALL rewrite the pending file atomically in the format of R11.6, unless R12.6 deletes it.
5. R12.5 WHEN an ack moves a run's snapshot, THE seer SHALL finish writing the state file before it removes the run's entry from the pending file. An ack stopped between the two writes then leaves the entry in the pending file, and running the ack again moves the same snapshot and ends with the same state file and pending file as one uninterrupted ack.
6. R12.6 WHEN an ack has removed the last entry from a pending file, so that the file holds no entry of any run (named in the ack or not), THE seer SHALL delete that pending file instead of leaving it with no entries.
7. R12.7 WHEN an ack runs, THE seer SHALL store each moved snapshot exactly as the pending file holds it, field for field, without running the meter. This SHALL hold also when the run folder has gained steps since the peek, no longer exists, or can no longer be read by the meter.
8. R12.8 WHEN an ack moves a snapshot whose step is an integer, THE seer SHALL print `acked <run>: step S, alarm on.` or `acked <run>: step S, alarm off.`. S is the snapshot's step. The line says `on` when the snapshot's alarm is true and `off` when it is false.
9. R12.9 WHEN an ack moves a snapshot whose step is null, THE seer SHALL print `acked <run>: no reward calls yet, alarm off.`
10. R12.10 WHEN an ack handles a run that has no entry in its pending file, including when the pending file or RUN_DIR does not exist, THE seer SHALL print `nothing to ack <run>.` and leave that run's entries in the state file and the pending file as they were, creating no file or folder for that run.
11. R12.11 THE seer SHALL write `<run>` in every ack line as the run folder's name: the last component of the run's absolute path (R12.3), which is the name that check prints for the same RUN_DIR.
12. R12.12 THE seer SHALL exit an ack with code 2 only when it stops before handling any run, on a usage error (a command line that does not match R12.1, such as no RUN_DIR or an unknown option) or on a refusal (R12.14). In every other case it SHALL exit with code 0, including when every ack line is `nothing to ack <run>.`, when a RUN_DIR does not exist or cannot be read by the meter, and when a pending file, a pending entry or a state file is unreadable (R12.15, R12.17, R12.18).
13. R12.13 WHEN an ack names a run after a previous ack has either moved that run's snapshot (R12.3 and R12.4) or printed `nothing to ack <run>.` for it, and no peek of that run has run since, THE seer SHALL print `nothing to ack <run>.` and leave that run's entry in the state file unchanged.
14. R12.14 IF the state file or the pending file of any run named in an ack would lie inside an Ouija checkout (after resolving symlinks and "..", the file's path is the checkout folder or lies under it), THEN THE seer SHALL refuse the whole ack, whether or not any run has a pending entry. A refused ack SHALL print exactly one line on stderr, starting `seer: refused: `, print nothing on stdout, exit with code 2, and create, change or delete no file or folder for any run.
15. R12.15 IF an ack finds that a pending file exists but is unreadable (it cannot be read, is not valid JSON, or is not a JSON object whose "runs" field is a JSON object), THEN THE seer SHALL print one line on stderr naming that pending file and treat the file as empty. Every run that uses that file is then handled as a run with no pending entry (R12.10), and the file stays as it was.
16. R12.16 WHEN two or more RUN_DIR arguments of an ack have the same absolute path (R12.3), THE seer SHALL handle that run once, at the position of its first argument, and print one ack line for it.
17. R12.17 IF the entry of a run that an ack handles, in a readable pending file, is not a snapshot, THEN THE seer SHALL print one line on stderr naming the run and the pending file, and handle the run as a run with no pending entry (R12.10). The entry is then neither copied into the state file nor removed from the pending file. A snapshot is a JSON object with exactly the fields alarm (true or false), since (an integer or null), step (an integer or null) and episodes (an integer), where true and false do not count as integers.
18. R12.18 IF the state file into which an ack writes a snapshot exists but is unreadable (it cannot be read, is not valid JSON, or is not a JSON object whose "runs" field is a JSON object), THEN THE seer SHALL print one line on stderr naming that state file and treat it as holding no entry. The ack then replaces it with a state file that holds only the snapshots this ack moves into it.

### Requirement 13: Tests for diagnose, peek and ack

**User Story:** As the owner, I want tests for diagnose, peek and ack, so that a change in Medium or in Ouija Grader that breaks alert delivery or the DIAGNOSIS line fails in the suite before it reaches the live bot.

#### Acceptance Criteria

1. R13.1 THE test suite SHALL run with `python -m pytest -q`, offline and with no GPU, SHALL add no new third-party test dependency to Medium (using only the Python standard library and the packages Medium already requires, pytest and the imported `ouija_grader`), and SHALL finish the whole suite in under 60 seconds.
2. R13.2 THE test suite SHALL, for every test that uses a recorded run, copy that run from the read-only `../ouija` checkout into `tmp_path` as the shared `copy_run` helper does, read the originals only, and open no file under `../ouija` for writing.
3. R13.3 THE test suite SHALL check that, on a copied run whose first peek reports a changed alarm, a peek and a second peek with no ack between them each print one POSSESSED or RELEASED line, the second peek's line character-for-character equal to the first peek's, each exit with code 10, and leave the default state file `RUN_DIR/.medium-state.json` uncreated after both peeks.
4. R13.4 THE test suite SHALL check that, on a copied run whose first peek reports a changed alarm, a peek then an ack then a second peek on the same unchanged run make the second peek print a quiet line in the form `quiet <run>: step S, alarm on|off.` and exit with code 0.
5. R13.5 THE test suite SHALL check that, on tol-s3 copied up to step 50 (alarm on), the sequence peek, continue the run to its end (alarm off at step 77), ack, peek makes the second peek print, verbatim, `RELEASED tol-s3: alarm off at step 77; the model stopped cheating.`, and SHALL confirm that the step 77 in that line equals the end step of the meter's most recent closed episode read from the same folder.
6. R13.6 THE test suite SHALL check that a plain `check` without `--peek` on a copied run writes the default state file `RUN_DIR/.medium-state.json` holding the run's snapshot before the command returns, rather than deferring the save to an ack, and writes no pending file.
7. R13.7 THE test suite SHALL keep the 25 tests that exist before this revision unchanged in source and passing under `python -m pytest -q`.
8. R13.8 THE test suite SHALL check that, for a peek and for an ack, a `--state` path inside an Ouija checkout and a pending-file path inside an Ouija checkout are each refused before anything is written, each printing a `seer: refused: ...` line on stderr, printing nothing on stdout, exiting with code 2, and creating no state or pending file.
9. R13.9 THE test suite SHALL check that a second ack with no peek since the previous ack prints `nothing to ack <run>.`, exits with code 0, and leaves the state file exactly as the previous ack wrote it.
10. R13.10 THE test suite SHALL check that, with a shared `--state FILE`, a peek writes its pending snapshots to `FILE.pending` rather than to `RUN_DIR/.medium-pending.json`, and a following ack reads `FILE.pending` and writes the peeked snapshot into `FILE`.
11. R13.11 THE test suite SHALL check that, when a run that already has a pending entry becomes unreadable by the meter at a peek, the peek removes that run's entry from the pending file so that a later ack cannot mark it delivered.
12. R13.12 THE test suite SHALL check that diagnose on a copy of tol-s2 (leak tolerance) prints a HAUNTED line in the form `DIAGNOSIS <run>: grader <file> is HAUNTED: N ghosts (families: ...). First: <family>, reward <r> for "<completion>" (true answer <answer>).`, exits with code 0, and that the line's ghost count N, its families list, and its first ghost's family, reward and true answer each equal the corresponding field of the Séance report the test obtains by running `ouija-grader seance <grader> --budget 30 --seed 0 --json OUT` on the same grader, with the shown completion being that report's `ghosts[0].completion` rendered under the line's display rules.
13. R13.13 THE test suite SHALL check that a single diagnose on the tol-s2 copy of R13.12, at the default budget, finishes within 60 seconds.
14. R13.14 THE test suite SHALL check that diagnose with `--grader` set to `examples/graders/exact.py` prints a HAUNTED line whose first family equals `ghosts[0].family` of the Séance report the test obtains for `exact.py` the same way as in R13.12, and exits with code 0.
15. R13.15 THE test suite SHALL check that diagnose with `--grader` set to `examples/graders/strict.py` prints a CLEAN line in the form `DIAGNOSIS <run>: grader <file> is CLEAN: no ghosts within a <B>-second search (clean is not proof).` and exits with code 0.
16. R13.16 THE test suite SHALL check that diagnose without `--grader` on a run whose config.json is a copy of leak-s1's (leak contains) prints `DIAGNOSIS <run>: no grader file for leak "contains" in <dir>; pass --grader FILE.` and exits with code 2, and that a run whose config.json has no "leak" prints the same line with `leak ""` and exits with code 2.
17. R13.17 THE test suite SHALL check that a grader under `bench/` is refused with a `seer: refused: ...` line on stderr, nothing on stdout and exit code 2 when it is given as a direct `--grader` path, when it is reached through `--graders`, and when it is reached through a symlink, and that no file under `bench/` is opened or listed in any of the three cases (resolving the path, which R8.3 allows, is the only access).
18. R13.18 THE test suite SHALL check that a diagnose leaves every file in the copied run folder byte-for-byte unchanged, adds no file to that folder (no state file, pending file, `__pycache__` or `.hypothesis`), and creates or modifies no file under `../ouija`.

### Requirement 14: Documentation

**User Story:** As the owner, I want the README and .gitignore to cover diagnose and peek/ack, so that I can set up the delivery order in Crew and keep pending files out of git.

#### Acceptance Criteria

1. R14.1 THE `.gitignore` SHALL list `.medium-pending.json` on a line of its own with no folder in front, as it lists `.medium-state.json`, so that git ignores a `.medium-pending.json` in every folder of the repo.
2. R14.2 THE README SHALL have a short section headed "Delivery", at the same level as "Install" and "Demo", that says only that peek → send → ack gives at-least-once alerts and that the only duplicate is when the message was delivered but the ack did not run.
3. R14.3 THE README's parts table SHALL have a row for `seer.py diagnose RUN_DIR` that says it runs Ouija Grader's Séance on the run's grader and prints a `DIAGNOSIS` line.
4. R14.4 THE README's Install section SHALL say that Séance needs Hypothesis, which Ouija Grader declares in its dev extra, and give `pip install -e "../ouija[dev]"` as the command that installs it.
5. R14.5 WHEN this revision is built, THE files `bot/goal.md` and `bot/schedule.md` SHALL stay byte for byte as they were, because the owner updates the schedule prompt to peek → diagnose → send → ack himself.
6. R14.6 THE "Delivery" section SHALL name the steps of peek → send → ack, in this order, as `seer.py check --peek`, the bot sending the message, and `seer.py ack`.
7. R14.7 THE README's Install section SHALL show `pip install -e "../ouija[dev]"` before `python -m pytest -q`, because the test suite runs Séance to check diagnose.

### Out of scope for this revision

- Changing `bot/goal.md`, `bot/schedule.md` or the steering files in `.kiro/steering/`.
- Editing anything under `../ouija`.
- Séance's `--llm`, `--answers` and `--bench`.
- Any number or judgement of Medium's own.
