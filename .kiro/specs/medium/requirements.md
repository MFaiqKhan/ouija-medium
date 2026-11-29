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
