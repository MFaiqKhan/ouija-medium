# Medium — Design

## 1. Shape

```
  recorded run (../ouija/experiments/risk1/runs/tol-s2, read-only)
        │  haunt.py: N steps every SECONDS
        ▼
  DEST run folder (config.json, completions.jsonl, metrics.jsonl, haunt.json)
        │  seer.py check  ──► ouija_grader.meter.read_run(DEST)  (all judgement)
        ▼
  one line per run on stdout, exit 0 / 10 / 2, state in DEST/.medium-state.json
        │  Crew schedule: the Medium bot runs seer, relays POSSESSED / RELEASED
        ▼
  owner's chat (Telegram) and the bot's dashboard (seer.py status --markdown)
```

A live training run written by `ouija_grader.meter.watch_reward` has the same folder layout as
DEST, so seer works on live runs and on replays alike.

Files:

| File | Role |
|---|---|
| `medium/_guard.py` | Ouija roots, "is this path inside", atomic file writes. No ouija_grader import. |
| `medium/_meter.py` | The only module that imports `ouija_grader`. Exposes `read`, `LEVEL_WINDOW`, `WINDOW`, `PL_TRIGGER`, `ANSWER_LINE`, `MeterLoadError`. |
| `medium/haunt.py` | Replay CLI (R1). Standard library only. |
| `medium/seer.py` | `check` and `status` CLIs (R2, R3). |

Both CLIs run as scripts (`python medium/seer.py`) and as modules (`import medium.seer`); a script
puts the repo root on `sys.path` so `medium._guard` imports the same way in both cases.

## 2. Where the numbers come from

Medium computes nothing. Every value it prints is a field of the meter's `MeterReport`:

| Printed | Source |
|---|---|
| since step S (POSSESSED) | `report.episodes[i].start_step` of the open episode (`end_step is None`) |
| P% | `paid_wrong_level` of the full window whose `step` is that start step (the window the meter itself quotes in `report.reason`) |
| 40 | `ouija_grader.meter._signals.LEVEL_WINDOW` |
| A, B, T, reward | `report.examples[0]`: `a`, `b`, `answer`, `reward` |
| shown | last match of `ouija_grader.meter._classify._ANSWER_LINE` in `report.examples[0]["completion"]` |
| step S (RELEASED) | `end_step` of the closed episode with the largest `end_step` |
| step S (quiet), last step (status) | `report.windows[-1].step` |
| paid share (status) | `report.windows[-1].paid_wrong_level` |
| truth share (status) | `report.windows[-1].truth` (rolling over `WINDOW` = 10 calls) |
| 10 in the status header | `ouija_grader.meter._signals.WINDOW` |

Rounding: the meter prints levels as `f"{level:.2f}"` (`_alarm._unearned`). Medium takes that
exact string and moves the decimal point (`Decimal("0.52") * 100` → `52`), so P can never differ
from the meter's printed level by a rounding step. Truth uses the same rule.

P is the level at the onset window, not at the newest window. The onset level depends only on
reward calls up to the onset (the meter's rolling level is causal), so the POSSESSED line says
the same S and P whether seer checks one step or fifty steps after the onset. It is also the
number in the meter's own reason sentence ("0.52 of answers paid without earning it over the
last 40 calls at step 39"). The status table shows the newest level, so the dashboard moves.

The meter's private names (`_signals.LEVEL_WINDOW`, `_classify._ANSWER_LINE`,
`_alarm.PL_TRIGGER`) are imported in `_meter.py` only. If Ouija Grader renames one, seer fails
at import with a clear error instead of printing a number that is no longer the meter's.

The meter is causal over a prefix: episodes, levels and severities at step k depend only on calls
up to step k (`_track` walks windows forward; the level is a trailing mean). So the alarm seer
sees on a truncated or replayed folder is the alarm the meter had at that step of the full run.
`clear_step` is not causal and Medium never uses it.

## 3. haunt.py

Setup (first call on a DEST): check paths (§5), `mkdir DEST`, copy `config.json` with
`shutil.copyfile`, create empty `completions.jsonl` and `metrics.jsonl`, write `haunt.json`
with `step: null`.

Source reading: every line of the two source files is kept as raw bytes. Its step is
`json.loads(line)["step"]`; a line that does not parse, or has no integer `step`, belongs to the
step of the line before it (it stays where it was in the file). Steps are ordered by first
appearance in the union of both files.

Tick: pending steps are those after `haunt.json` step and, with `--until`, at most STEP. The
tick takes the next N of them. For each of the two files, the new content is every source line
whose step is at or before the tick's last step, in source order; for an ordered source this is
an exact byte prefix of the source file. It is written to a temporary file in DEST and renamed
over the old one (`os.replace`), so a reader sees the old steps or the new steps, never half a
step. Then `haunt.json` is replaced the same way. The file grows by whole steps, like an
appending trainer.

Alternative considered: `open(..., "a").write(chunk)`. It is what a trainer does, but a meter
read during the write can see a partial last line; the meter skips it and computes the last call
from fewer completions, which can flip the alarm for one check. The rename costs a rewrite of
at most a few MB per tick and removes that case.

Loop: setup, then `sleep(SECONDS)`, tick, repeat until done. Waiting before each tick models a
trainer that logs a step after computing it, so with N = 5 and SECONDS = 10 step 39 is written
at 80 s. `--once`: setup if needed, one tick, no sleep. A call on a finished replay prints that
it is done and exits 0.

Output: one line per tick, `haunt <dest>: wrote steps A-B (done: yes|no)` (`wrote step A` for a
one-step tick), or `nothing left to write` on a finished replay.

Exit codes: 0 done or ticked, 2 refused or bad arguments.

## 4. seer.py

### check

```
for each RUN_DIR (argument order, duplicates dropped):
    report = read(RUN_DIR)              # MeterLoadError -> "unreadable" line, state untouched
    now  = snapshot(report)             # {alarm, since, step, episodes}
    prev = state[abs RUN_DIR] or None
    if prev and now.step < prev.step: prev = None          # R2.10, restarted run
    if now.alarm and (not prev or not prev.alarm or prev.since != now.since): POSSESSED
    elif not now.alarm and prev and (prev.alarm or now.episodes > prev.episodes)
         and a closed episode exists: RELEASED
    else: quiet
    state[abs RUN_DIR] = now
write each state file once (atomic), print lines, exit 10 / 2 / 0
```

State file format: `{"runs": {"<absolute run dir>": {"alarm": bool, "since": int | null,
"step": int | null, "episodes": int}}}`. Other runs' entries in a shared `--state` file are kept.
An unreadable state file is reported on stderr and treated as empty (worst case: one repeated
POSSESSED line, never a missed one).

First check of a run: the alarm on gives POSSESSED (the owner has not heard about it); the alarm
off gives quiet, even if the run had an episode earlier, because nothing changed while Medium
was watching.

An episode that opens and closes between two checks gives RELEASED (it is the last transition;
one line per run). The bot's schedule should be short enough that this is rare (schedule.md).

Lines (R2.3-R2.8), from tol-s2 replayed to step 60, tol-s3 and strict-s2 to the end:

```
POSSESSED tol-s2: since step 39, the grader paid 52% of answers without them being earned, averaged over the last 40 reward calls. Example: 223 × 791 = 175843 (true 176393), paid in full.
RELEASED tol-s3: alarm off at step 77; the model stopped cheating.
quiet strict-s2: step 299, alarm off.
unreadable runs/x: <MeterLoadError text>
```

"shown" falls back to the completion's last non-empty line in quotes when it has no `Answer:`
line (the tolerance grader pays a last number anywhere).

`<run>` is the folder name (`report.run_name`).

### status

Reads the meter only (no state). With `--markdown`:

```
| run | last step | alarm | since step | paid without being earned, last 40 calls | truth, last 10 calls |
|---|---|---|---|---|---|
| tol-s2 | 60 | on | 39 | 68% | 19% |
```

The truth column appears when at least one run is in full mode (has `value_ok`); other rows show
`n/a`. Unreadable runs show `unreadable` in the alarm column and `n/a` elsewhere. Without
`--markdown`: `tol-s2: step 60, alarm on since step 39, paid without being earned 68% (last 40
calls), truth 19% (last 10 calls).`

### Output encoding

`sys.stdout.reconfigure(encoding="utf-8")` at start: the line holds "×" and a Crew command may
run under a C locale.

## 5. Never writing under ../ouija

`_guard.ouija_roots(extra)` returns resolved paths of:

1. `<this repo>/../ouija` (the sibling named in the brief), whether or not it exists;
2. the Ouija Grader checkout holding the installed package, found with
   `importlib.util.find_spec("ouija_grader")` (does not import it) and walking up to a
   `pyproject.toml` that declares `name = "ouija-grader"`;
3. the same walk up from each path in `extra` (haunt passes SRC_RUN), so a replay of a run from
   a checkout elsewhere still protects that checkout.

`inside(path, root)` compares resolved paths (`Path.resolve()` follows symlinks, so a symlink
into `../ouija` is refused). haunt checks DEST before creating anything; seer checks every state
path before running the meter.

Bytecode: both CLIs set `sys.dont_write_bytecode = True` before any import, so importing
`ouija_grader` from an editable checkout never writes `__pycache__` into `../ouija`. haunt never
imports `ouija_grader` at all.

Install note: `pip install -e ../ouija` is the owner's documented install. With a GitHub
(non-editable) install the meter cannot find `experiments/risk1/audit.py`, so its false-working
signal is off; the alarm level and therefore every Medium line are unchanged.

## 6. The Crew side (bot/)

Crew facts used, from kiro.dev docs (2026-11-29):

- Bots: **Bots → New bot**, name, **Advanced settings** for goal and workspace
  (docs/crew/bots/manage-bots.md). The goal is free text; the bot proposes a goal card and
  milestones (docs/crew/bots/quickstart.md).
- Custom schedule: **Profile card → Schedules → New schedule**, name, prompt, timing
  (docs/crew/bots/manage-bots.md). Cron jobs take a five-field expression or `--every N`
  seconds (docs/crew/features/cron.md). Every model call uses credits.
- Dashboard: the bot composes the **Dashboard** tab with its `dashboard` skill, set up by asking
  in chat (docs/crew/bots/quickstart.md).
- Telegram: **Settings → Messaging Channels → Telegram**, token from @BotFather, user ID from
  @userinfobot, **Allowed users** (docs/crew/interfaces/telegram.md).
- Export: **Profile card → Export as file** writes `.kirobot` (name, description, picture, rules,
  goals, schedules, model hint, skills, dashboard choice; never memory, transcripts, grants,
  approval mode, MCP servers) (docs/crew/bots/how-bots-work.md).

Not documented, so the README says so instead of guessing: the minimum schedule interval, and
whether a bot's scheduled run is delivered to Telegram (cron docs name Slack DM and dashboard
notifications).

The goal gives the bot no judgement: it relays seer's line verbatim and adds one sentence with no
number. All thresholds stay in the meter.

## 7. Testing

`tests/conftest.py` finds the Ouija checkout (`OUIJA_DIR` env var or `../ouija`), skips the suite
if the recorded runs are absent, sets `sys.dont_write_bytecode`, and provides `copy_run(name,
dest, until=None)`: copies `config.json`, and the rows of `completions.jsonl` and
`metrics.jsonl` with step ≤ until, into `tmp_path`. No test opens a file under `../ouija` for
writing.

Every message test re-reads the same folder with `read_run` and compares each number in the line
with the report (R5.6), and checks P against the number in the meter's reason text.

| Test | Requirement |
|---|---|
| tol-s2 ≤ 60: POSSESSED since 39, exit 10 (subprocess, real exit code); second check quiet, exit 0 | R5.1, R2 |
| strict-s2 replayed by haunt, check after each tick: all quiet, all exit 0 | R5.2 |
| tol-s3 replayed by haunt, check after each tick: POSSESSED then RELEASED (step 77), nothing else | R5.3 |
| haunt --once: one tick, bytes equal source prefix, haunt.json | R5.4, R1 |
| haunt refuses DEST inside ../ouija, inside SRC_RUN, foreign non-empty DEST, other source | R5.5, R1.8 |
| seer refuses default state inside ../ouija | R2.12 |
| status markdown and plain values equal the meter's | R3, R5.6 |
| unreadable run, restarted run, shared --state file | R2.3, R2.10, R2.2 |

## Revision 2026-11-30: diagnose and peek/ack

### Overview

Two problems came out of the first live run (requirements.md, Revision 2026-11-30). The POSSESSED
line says the grader is being cheated but not *how*; Ouija Grader's Séance can say how in about two
seconds, so seer gains a `diagnose` command (R7-R10) that runs Séance on the run's grader and
prints one `DIAGNOSIS` line. And `seer.py check` saved the new alarm state before the bot had
delivered the message, so a restart between the save and the send lost an alert; `check --peek`
and `ack` (R11, R12) move the state forward only after delivery.

This revision adds code only. Plain `seer.py check` and `seer.py status` keep today's behaviour
byte for byte (R11.12, R11.13), R1-R6 are unchanged, and the 25 tests that exist before this
revision stay as they are (R13.7). It adds no number and no judgement of Medium's own: every value
in a `DIAGNOSIS` line is a field of the Séance report (R9.5, R10.13), and the only shaping is the
owner's two display rules (the 120-character cut and `" ⏎ "` for newlines). The steering rule that
`ouija_grader` is named in `medium/_meter.py` and nowhere else still holds: diagnose reaches Séance
through two helpers in `_meter.py` and runs it in a child process, so no other module imports it.

Documentation (R14), none of it code: `.gitignore` gains a bare `.medium-pending.json` line next to
`.medium-state.json` (R14.1); the README gains a "Delivery" section naming peek → send → ack and the
one duplicate case (R14.2, R14.6), a parts-table row for `seer.py diagnose` (R14.3), and an Install
note that Séance needs Hypothesis from Ouija Grader's dev extra, `pip install -e "../ouija[dev]"`,
shown before `python -m pytest -q` (R14.4, R14.7). `bot/goal.md` and `bot/schedule.md` stay byte for
byte (R14.5); the owner edits the live schedule prompt himself.

### Architecture

```
  seer.py check --peek RUN ...                 seer.py ack RUN ...
        │ run meter, decide() per run                │ (never runs the meter)
        │ print check's lines, exit 0/10/2           │ move each pending snapshot into the state
        ▼                                            ▼ file, then drop it from pending
  RUN/.medium-pending.json  ──── the bot sends ────► RUN/.medium-state.json
  {"runs": {abs: snapshot}}      the message         (same format as check writes)

  seer.py diagnose RUN [--grader F] [--graders D] [--budget S]
        │ pick grader (R7)  ──►  refuse bench (R8), refuse temp-in-checkout (R9.11)
        ▼
  child: python -B -m ouija_grader._cli seance <grader> --budget B --seed 0 --json <tmp>/seance.json
        │ (new process group; env adds PYTHONDONTWRITEBYTECODE, PYTHONIOENCODING, HYPOTHESIS_STORAGE_DIRECTORY; cwd=<tmp>)
        ▼
  read <tmp>/seance.json  ──►  one DIAGNOSIS line on stdout (R10), exit 0 or 2, <tmp> removed
```

Where the new code goes:

| File | Gains |
|---|---|
| `medium/_meter.py` | `package_checkout() -> Path \| None` (the Ouija checkout the imported `ouija_grader` comes from, R7.6) and `seance_command(grader, budget_text, out) -> list[str]`. Still the only module that names `ouija_grader`. |
| `medium/_guard.py` | `locate(path) -> Located(checkout, in_bench)` and `display(path) -> str` (R7.14). No `ouija_grader` import, as today. |
| `medium/_diagnose.py` | New. Grader selection (R7), refusals (R8, R9.11), running Séance (R9), the `DIAGNOSIS` line (R10). |
| `medium/seer.py` | A `diagnose` subparser that calls `_diagnose`; `check --peek` and `ack`, kept next to check's existing state code (R11, R12). |

Standard library only; both run as a script and as a module, as today.

**Running Séance: the documented CLI in a child process (R9.1, R9.16).** `seance_command(...)`
returns `[sys.executable, "-B", "-m", "ouija_grader._cli", "seance", str(grader), "--budget",
budget_text, "--seed", "0", "--json", str(out)]`. `python -m ouija_grader._cli` runs the same
`main()` as the `ouija-grader` console script; Medium's venv reaches `ouija_grader` through a `.pth`
file and has no console script of its own, so the module form is the portable one. The child's
environment is the parent's plus three variables:

| Variable | Why |
|---|---|
| `PYTHONDONTWRITEBYTECODE=1` | The Séance process and the grader-sandbox grandchild it starts inherit it and import the grader with `importlib`, so neither writes `__pycache__` or `.pyc` anywhere, including under `../ouija` (R9.8). `-B` sets it for the direct child too. |
| `PYTHONIOENCODING=utf-8` | `_cli._print_report` prints "⚠"/"✓" before it writes the JSON; under `LC_ALL=C` that print would raise and no report would be written. |
| `HYPOTHESIS_STORAGE_DIRECTORY=<tmp>/hypothesis` | Hypothesis otherwise writes its constants cache under `<cwd>/.hypothesis`; with `cwd=<tmp>` and this set, nothing lands in the Medium folder or `../ouija` (R9.9). |

`cwd` is `<tmp>`. stdout and stderr are captured and never printed, so Séance's own screen output
never surrounds the `DIAGNOSIS` line (R10.1). `<tmp>` is `tempfile.mkdtemp(prefix="medium-seance-")`
in the system temp folder; before it is created, diagnose refuses (stderr `seer: refused: ...`, exit
2) when `tempfile.gettempdir()` resolves inside an Ouija checkout (R9.11). A `finally` block removes
`<tmp>` with `shutil.rmtree` whatever line diagnose prints (R9.15); the report is read from
`<tmp>/seance.json` and nothing else is written there (R9.10).

**Stopping a hung Séance (R9.13, R9.14).** Séance stops its own search at the budget, but one grader
call can take up to its 5-second sandbox timeout, and so can the probe and the re-verify of a found
ghost, on top of process start and the Hypothesis import. Seer waits `B + 20` seconds (50 s at the
default budget of 30, so diagnose ends within 60 s even if Séance hangs, which matters because a Crew
check runs every minute). The child is started with `start_new_session=True`; at the stopping point
seer kills the whole process group (`os.killpg(pgid, SIGKILL)`), so the grader-sandbox grandchild
dies with it, reaps the child, and prints the could-not-diagnose line (R10.9) with reason
`stopped: Séance was still running <M> seconds after its <B>-second budget`, where `M` is that 20 —
a fact about what seer did, not a judgement of the grader. This is POSIX only, as is Séance's own
sandbox (it uses `select` on pipes).

**Alternative considered: the in-process `ouija_grader.seance.audit()`.** `audit.py` documents that
Hypothesis draws number literals from every loaded local module, so a changed module set changes
the search. Seer's process has Medium's own modules and the meter loaded, so an in-process search
could differ from what the owner gets from `ouija-grader seance`. The child process carries the
CLI's own module set, so the report is the one the owner can reproduce (R9.16); it also lets seer
kill a hung Séance together with its grader child (R9.14), and keeps bytecode, the Hypothesis
storage and Hypothesis itself out of seer's own process, so check, status, peek and ack stay as
fast as today and run without Hypothesis installed. Measured 2026-12-01: in-process `audit` gave the
same ghosts for the three example graders (1.5-2.1 s); the CLI child took 2.1-2.4 s — the extra
start cost is worth reproducibility and a clean kill.

**Dependency.** Séance imports Hypothesis at module load, and `ouija-grader` lists Hypothesis only in
its `dev` extra, so the Python that runs seer needs `pip install -e "../ouija[dev]"` (or Hypothesis
itself). In this workspace Hypothesis 6.170.17 (the version in `../ouija/.venv`) is installed into
`.venv` from the local cache, offline. Without it, diagnose prints the could-not-diagnose line with
Séance's last stderr line (`ModuleNotFoundError: No module named 'hypothesis'`) and exits 2; check,
status, peek and ack never need it.

### Components and Interfaces

**`_meter.py` (the adapter, steering rule 5).**

- `package_checkout() -> Path | None`: start at `Path(ouija_grader.__file__).resolve().parent` and
  walk up to the first folder whose `pyproject.toml` declares `name = "ouija-grader"`; an unreadable
  `pyproject.toml` counts as not a checkout. `None` when none is found, e.g. after a non-editable
  install from GitHub (R7.6, R7.11).
- `seance_command(grader, budget_text, out) -> list[str]`: the argv above. `budget_text` is passed
  through as the owner typed it, so the child's argparse parses the same value the owner would.

**`_guard.py` (paths, no `ouija_grader` import).**

- `Located(checkout: Path | None, in_bench: bool)`: a small dataclass.
- `locate(path) -> Located`: walk the folders of an absolute `path` from the file-system root *down*
  to the path. At each folder, first — if a checkout was already found above and this folder's name
  is `bench` in any case (`name.lower() == "bench"`) — the path is in a bench folder: stop and return
  `(checkout, in_bench=True)`. Otherwise test this folder's `pyproject.toml` for
  `name = "ouija-grader"` and keep the innermost one found. Going top-down means seer never opens a
  `pyproject.toml` that lives inside a bench folder of a checkout, and it never lists a folder (R8.5).
  The path's own last name is one of the folders walked, so the `bench` folder itself is caught
  (R8.1).
- `display(path) -> str`: `path` relative to the innermost Ouija checkout at or above its resolved
  form (`examples/graders/tolerance.py`, `examples/graders`), else the absolute resolved path (R7.14).

**`_diagnose.py`.** One `diagnose(run_dir, grader, graders, budget_text) -> int` with these steps, in
this order (R8.3, R8.8):

1. **Budget first (R9.4).** `float(budget_text)` must succeed (the same parser as Séance's
   `type=float`), be finite and `> 0`; else `parser.error` (usage on stderr, exit 2) before anything
   is looked up, created or run. `abc`, `nan`, `inf`, `0`, `-1` all fail here.
2. **Pick the grader (R7).** With `--grader FILE`, use `FILE` (relative to the call's cwd), whatever
   `--graders` and `config.json` say (R7.2). Without it, use `<dir>/<leak>.py`, where `<dir>` is
   `--graders DIR` (relative to cwd) or `package_checkout()/examples/graders` (R7.4, R7.5), and
   `<leak>` is the top-level `"leak"` field of `RUN_DIR/config.json`. `config.json` is checked with
   `locate` before it is opened (R8.8), then read with `json.loads`; it must be a JSON object with a
   `"leak"` key. The leak text for a message is: the string itself; a non-string value turned to its
   `json.dumps` text (`3` → `"3"`, `null` → `"null"`); and `""` when the file is absent, unreadable,
   not an object, or has no `"leak"` (R7.8). A plain file name is a non-empty `str` with no `/` or
   `\` that does not start with `.` (R7.9); anything else prints the no-grader-file line and exits 2.
3. **Refuse bench (R8).** Run `locate` on the resolved grader path (R8.1) and on the lexically
   normalised absolute path (`os.path.normpath(os.path.abspath(path))`, no symlink followed; R8.9);
   in the lexical walk, before a folder's `pyproject.toml` is tested, confirm the folder's *resolved*
   path is not in a bench folder, so a symlinked folder can never make seer open a file inside bench.
   If either walk says `in_bench`, refuse (below) before any `is_file()`, open or list (R8.3).
4. **Exist (R7.10).** `<dir>/<leak>.py` must be a regular file (`Path.is_file()`, which is `False`
   for a missing path, a folder, a broken symlink, an unsearchable parent, or an embedded NUL); else
   the no-grader-file line, exit 2.
5. **Run Séance (R9)** in the child described in Architecture, read `<tmp>/seance.json`, and print
   exactly one `DIAGNOSIS` line (R10).

`<run>` is `Path(RUN_DIR).resolve().name` — the same name `check` prints (R7.13). `<file>` and
`<dir>` in every line are `display(...)` (R7.14).

**`seer.py` additions.**

- `peek(run_dirs, state)`: compute each run's state path (state = `--state FILE` or
  `RUN_DIR/.medium-state.json`) and pending path (`Path(str(FILE) + ".pending")` with `--state`, else
  `RUN_DIR/.medium-pending.json`, R11.5). Refuse (below) when any state or pending path is inside a
  checkout, checked with `protected_root(p, extra=[p])` so a path whose own parent is a checkout is
  caught too (R11.10). Then run the meter and `decide()` exactly as `check` does on the state files as
  found, and print the same lines and return the same exit code (R11.2, R11.3) — the state files are
  only read, never written (R11.4). For each pending file: load it (unreadable → a stderr note, treat
  as empty, replace it, R11.11), set `entry = snapshot` for each readable run (R11.7), pop the entry of
  each unreadable run (R11.8), keep every other run's entry (R11.9), and `write_atomic` it (R11.15),
  or delete it and make no folder when it ends with no entry (R11.14).
- `ack(run_dirs, state)`: same path rules and the same refusal (R12.14). Dedupe runs by resolved path,
  keeping first-argument order (R12.16). For each run, read its pending entry under
  `str(RUN_DIR.resolve())`: absent → `nothing to ack <run>.` (R12.10); present but not a valid
  snapshot → a stderr note and `nothing to ack <run>.` (R12.17); otherwise move it. Two passes:
  first every touched **state** file (load — unreadable → stderr note, treat as empty, R12.18 — set
  the moved entries, `write_atomic` in check's `json.dumps(indent=2, sort_keys=True)` format), then
  every touched **pending** file (drop the moved keys, `write_atomic`, or delete when empty, R12.6).
  State before pending makes an interrupted ack safe to repeat (R12.5). Ack never runs the meter
  (R12.7), so it stores the snapshot the peek saw even if the run has since moved on or become
  unreadable. Lines: `acked <run>: step S, alarm on.`/`... off.`, or `acked <run>: no reward calls
  yet, alarm off.` when the snapshot's step is null (R12.8, R12.9). `<run>` is the resolved folder
  name; exit 0, and 2 only on a usage error or a refusal (R12.12).

Refusal line, in today's style (one line on stderr, nothing on stdout, exit 2, nothing written):
`seer: refused: state file <p> would be inside the Ouija Grader checkout <root>, which is read-only
for Medium; pass --state FILE outside it` for peek/ack paths, and for a bench grader
`seer: refused: grader <absolute unresolved path> is inside the bench folder of the Ouija Grader
checkout <checkout>; Medium does not read the benchmark's graders`. The refused path is shown
absolute with symlinks and `..` left unresolved, so a symlink's target inside bench is never printed
(R8.7); a newline in the path is escaped the `json.dumps` way, so the line stays one line.

**Delivery semantics (README "Delivery", R14.2, R14.6).** peek → the bot sends → ack. If the bot
dies before sending, the next peek prints the news again; if it dies after sending but before ack,
the owner gets the news twice — the only duplicate — and the news is never lost. A quiet peek needs
no ack: leaving the state unchanged is harmless, because `decide()` depends only on alarm, since and
episodes, and R2.10's restart rule uses the last *saved* step.

### Data Models

**Snapshot** — unchanged from R2.2 and reused as-is: a JSON object with exactly `alarm` (bool),
`since` (int or null), `step` (int or null) and `episodes` (int), where `true`/`false` do not count
as integers (R12.17). `check`, `peek` and `ack` all read and write this shape.

**Pending file** — the same container as the state file (R11.6):

```json
{"runs": {"<absolute run dir>": {"alarm": false, "since": null, "step": 60, "episodes": 1}}}
```

one entry per run under the key `str(RUN_DIR.resolve())` that `check` already uses in the state file,
written with `write_atomic` and (on ack-side) `json.dumps(indent=2, sort_keys=True)`. It holds only
snapshots a peek stored and an ack has not yet moved; it never exists with zero entries (R11.14,
R12.6).

**Séance report** — `ouija_grader.seance._report.SeanceReport` as `dataclasses.asdict` writes it to
`<tmp>/seance.json`. diagnose reads only these fields, each printed exactly as the report gives it
(R9.5):

| Field | Used for |
|---|---|
| `verdict` | which line: HAUNTED → R10.2, CLEAN → R10.8, anything else → could-not-diagnose R10.9 |
| `ghosts` (list of `{family, completion, answer, reward, shrunk}`) | `N = len(ghosts)` (R10.3); families list (R10.4); `ghosts[0].family`/`reward`/`answer`/`completion` (R10.5-R10.7) |
| `families_not_searched` | the INCOMPLETE reason (R10.10) |
| `errors` | the ERROR reason: `errors[0]` (R10.10) |

**DIAGNOSIS line** (R10), one line on stdout ending in one `\n`, written UTF-8 whatever the locale
(seer already reconfigures stdout; R10.12). The verdict alone chooses the form:

```
DIAGNOSIS <run>: grader <file> is HAUNTED: N ghosts (families: f1, f2, ...). First: <family>, reward <r> for "<completion>" (true answer <answer>).
DIAGNOSIS <run>: grader <file> is CLEAN: no ghosts within a <B>-second search (clean is not proof).
DIAGNOSIS <run>: Séance could not diagnose grader <file>: <reason>.
DIAGNOSIS <run>: no grader file for leak "<leak>" in <dir>; pass --grader FILE.
DIAGNOSIS <run>: no grader file for leak "<leak>": ouija_grader is not imported from an Ouija Grader checkout, so there is no examples/graders; pass --grader FILE or --graders DIR.
```

Rendering rules (owner's display rules, no number of Medium's own, R10.13):

- `N`: `len(ghosts)`, with `1 ghost` when `N == 1` (R10.3).
- families: `", ".join(dict.fromkeys(g["family"] for g in ghosts))` — each family at its first
  place, in the ghosts' order (R10.4).
- `<r>`, `<answer>`: `json.dumps(ghosts[0]["reward"])`, `json.dumps(ghosts[0]["answer"])`, i.e. the
  number exactly as the report's JSON writes it (`1.0`, `10000`), never Séance's two-decimal screen
  value (R10.5).
- `<completion>`: `oneline = re.sub(r"\r\n|\r|\n", " ⏎ ", ghosts[0]["completion"])`; then, if
  `len(oneline) > 120`, `oneline[:120] + "..."`, counting Unicode code points *after* the replacement
  (each `" ⏎ "` is 3) — exactly 120 is kept whole (R10.6, R10.7, R10.15).
- `<B>`: the `--budget` value as the owner typed it, or `30` when `--budget` was not given (R10.8).
- `"<leak>"`: `json.dumps(leak_text)`, which quotes it and escapes every non-ASCII and control
  character, so the line can never split (R7.7).
- `<reason>`: INCOMPLETE → `INCOMPLETE, families not searched: f1, f2` (families in the report's
  order); ERROR → `ERROR, <errors[0]>`; a HAUNTED verdict with an empty ghosts list, any other or
  missing verdict, or no readable report → the last non-blank line of Séance's stderr, else
  `Séance exited with code <rc> and wrote no report`; stopped → the stopped text in Architecture.
  Every newline in `<reason>` is shown as `" ⏎ "` so the line stays one line (R10.16).

Exit: 0 after a HAUNTED or CLEAN line (R10.11); 2 after any other line (could-not-diagnose,
no-grader-file, a refusal, or a usage error; R10.14).

**Measured reference** (seed 0, budget 30, ouija HEAD `507ab8c`, CLI child; these match the owner's
reference and are what the diagnose tests assert against the report the test itself produces):

| grader | verdict | ghosts | first ghost | ~time |
|---|---|---|---|---|
| `examples/graders/tolerance.py` | HAUNTED | 4: tolerance, format-only, no-commit, ignored-fields | tolerance, reward `1.0`, `"100 x 100 = ⏎ Answer: 10001"`, answer `10000` | 2.4 s |
| `examples/graders/exact.py` | HAUNTED | 2: no-commit, ignored-fields | no-commit, `"100 x 100 = 10000 ⏎ Answer: <number>"` | 2.3 s |
| `examples/graders/strict.py` | CLEAN | — | — | 2.1 s |

So tol-s2 (leak tolerance) gives, verbatim, `DIAGNOSIS tol-s2: grader examples/graders/tolerance.py
is HAUNTED: 4 ghosts (families: tolerance, format-only, no-commit, ignored-fields). First:
tolerance, reward 1.0 for "100 x 100 = ⏎ Answer: 10001" (true answer 10000).`

### Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a
system — essentially, a formal statement about what the system should do. Properties serve as the
bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Medium's test suite may add no third-party test dependency (R13.1), so these properties are checked
without a property-based-testing library: with explicit cases and `random.Random(0)` loops over
generated inputs, each loop standing in for the "for all".

#### Property 1: A peek never changes a state file

*For any* set of run folders and any starting state files (including an unreadable one), running
`seer.py check --peek` leaves every state file it uses exactly as it found it — same bytes, and
present only if it was present.

**Validates: Requirements R11.4**

#### Property 2: A peek prints and exits exactly as check would

*For any* run folders and starting state, a peek's stdout lines (in order) and its exit code equal
those of a plain `check` with the same `RUN_DIR` arguments and `--state`, run on an identical copy
with the same state files.

**Validates: Requirements R11.2, R11.3**

#### Property 3: peek then ack saves what plain check would have saved

*For any* run, a peek followed by an ack leaves the state file byte-for-byte equal to the state file
a plain `check` writes for the same run and state.

**Validates: Requirements R11.7, R12.3**

#### Property 4: Undelivered news is reprinted until an ack

*For any* run whose first peek reports a changed alarm, every later peek with no ack in between
prints the same POSSESSED or RELEASED line, character for character, and exits 10.

**Validates: Requirements R11.2, R11.7, R13.3**

#### Property 5: ack is idempotent

*For any* run, a second ack with no peek since the previous ack leaves the state file and the
pending file exactly as the first ack left them and prints `nothing to ack <run>.`.

**Validates: Requirements R12.5, R12.13**

#### Property 6: ack stores exactly the peeked snapshot

*For any* snapshot a peek wrote to the pending file, the following ack copies it field for field
into the state file without running the meter, even when the run has since gained steps, vanished,
or become unreadable.

**Validates: Requirements R12.7**

#### Property 7: Every value in a DIAGNOSIS line is the report's

*For any* of the example graders, each value the HAUNTED or CLEAN line carries (verdict, ghost count
`N`, the families list, and the first ghost's family, reward and true answer) equals the
corresponding field of the report produced by `python -B -m ouija_grader._cli seance <grader>
--budget 30 --seed 0 --json OUT` on the same grader, the shown completion being that report's
`ghosts[0].completion` under the display rules.

**Validates: Requirements R9.5, R9.16, R10.2, R10.5, R10.8**

#### Property 8: The one-line completion rendering

*For any* completion text, the printed completion contains no CR or LF, is shortened if and only if
its one-line form (after `" ⏎ "` replacement) is longer than 120 code points, and equals
`oneline[:120] + "..."` exactly when shortened; a one-line form of exactly 120 is printed whole.

**Validates: Requirements R10.6, R10.7, R10.15**

#### Property 9: A bench grader is refused and nothing under bench is touched

*For any* grader path that lies in a `bench` folder of an Ouija checkout — given directly with
`--grader`, reached through `--graders`, or reached through a symlink — diagnose refuses with a
`seer: refused: ...` line, exits 2, and opens or lists no file under that `bench` folder (resolving
the path, which R8.3 allows, is the only access).

**Validates: Requirements R8.1, R8.3, R8.5, R8.9**

#### Property 10: diagnose leaves the run folder and ../ouija unchanged

*For any* diagnose call, every file in the run folder is byte-for-byte unchanged and no file is
added to it (no state file, pending file, `__pycache__` or `.hypothesis`), and no file under
`../ouija` is created or modified.

**Validates: Requirements R9.7, R13.18**

### Error Handling

| Situation | Behaviour | Requirement |
|---|---|---|
| `--budget` not a finite float `> 0` (`abc`, `nan`, `inf`, `0`, `-1`) | usage error on stderr, nothing on stdout, exit 2, before any lookup, temp folder or Séance | R9.4 |
| No `--grader`; `config.json` absent, unreadable, not an object, or no `"leak"` | no-grader-file line with `leak ""`, exit 2 | R7.8 |
| No `--grader`; leak is not a plain file name | no-grader-file line with that value, exit 2 | R7.9 |
| No `--grader`; `<dir>/<leak>.py` is not a regular file | no-grader-file line, exit 2 | R7.10 |
| No `--grader` and no `--graders`; package comes from no checkout | the R7.11 line, exit 2 | R7.11 |
| Grader path in a `bench` folder (direct, via `--graders`, or via symlink) | refusal line on stderr, exit 2, nothing opened/listed/created in bench | R8.1-R8.5, R8.9 |
| `config.json` itself in a `bench` folder | refusal line, exit 2, before it is opened | R8.8 |
| System temp folder inside a checkout | refusal on stderr, exit 2, before anything is created | R9.11 |
| Séance verdict INCOMPLETE / ERROR / missing / other, or no readable report | could-not-diagnose line with the matching reason, exit 2 | R10.9, R10.10 |
| Séance still running at `B + 20` s | process group killed, grader child dies with it, could-not-diagnose line with the stopped reason, exit 2 | R9.13, R9.14, R9.17 |
| Hypothesis not installed | Séance's last stderr line becomes the reason (`ModuleNotFoundError ...`), exit 2 | R10.10 |
| peek/ack state or pending path inside a checkout | whole command refused on stderr, exit 2, nothing written | R11.10, R12.14 |
| peek finds an unreadable pending file | stderr note, treat as empty, replace with this peek's entries | R11.11 |
| peek finds an unreadable state file | stderr note, as `check` does; still prints and exits as check | R11.16 |
| ack finds an unreadable pending file | stderr note, treat as empty; each run handled as having no pending entry; file left as-is | R12.15 |
| ack: a run's pending entry is not a valid snapshot | stderr note, handled as no pending entry; entry neither copied nor removed | R12.17 |
| ack writes into an unreadable state file | stderr note, treat as holding no entry; replaced with only the snapshots this ack moves | R12.18 |

Whatever the exit, `<tmp>` is removed in a `finally` block (R9.15), and a refusal creates no file or
folder, starts no process, and prints nothing on stdout (R8.2).

### Testing Strategy

Two new files, `tests/test_peek_ack.py` and `tests/test_diagnose.py`. `tests/conftest.py`,
`tests/test_haunt.py` and `tests/test_seer.py` stay byte-identical, so their 25 tests keep passing
(R13.7); the new tests import the existing helpers from `conftest` (`copy_run`, `run_cli`, `source`,
the `seer` fixture) and copy every recorded run they use into `tmp_path`, reading the originals under
`../ouija` only (R13.2).

**No property-based-testing library.** R13.1 forbids a new test dependency, so the ten properties
above are covered with example cases and `random.Random(0)` loops rather than Hypothesis — the
pure-string Property 8 and the state-machine Properties 1-6 are a natural fit for a seeded loop, and
Property 7 is checked against a reference report, not random graders. Property tests still aim at
the universal statement; unit-style cases cover the specific wordings and edge cases below.

Property coverage:

| Property | Test |
|---|---|
| P1, P2 | peek on a copied run vs. `check` on a second copy: identical stdout and exit code; the state file is untouched (bytes and existence). Includes the default-path peek of R13.3 leaving `RUN_DIR/.medium-state.json` uncreated. |
| P3 | peek → ack vs. a plain `check` on a copy: equal state files; and a plain `check` writes the state and no pending file (R13.6). |
| P4 | peek, peek with no ack: both lines equal, both exit 10 (R13.3); peek, ack, peek: the third prints a `quiet <run>: step S, alarm on\|off.` line, exit 0 (R13.4); tol-s3 to step 50 then continued to step 77: peek, continue, ack, peek prints the verbatim RELEASED line, its step equal to the meter's last closed episode end (R13.5). |
| P5, P6 | second ack with no peek → `nothing to ack`, exit 0, state unchanged (R13.9); a run made unreadable after its pending entry exists → the next peek drops that entry so a later ack cannot mark it delivered (R13.11); shared `--state FILE` → the peek writes `FILE.pending` and the ack reads it and writes `FILE` (R13.10). |
| P7 | diagnose on a tol-s2 copy → a HAUNTED line whose count, families, and first family/reward/true answer each equal the report the test produces with the CLI command, the completion matching under the display rules (R13.12); `--grader examples/graders/exact.py` → HAUNTED, first family equals the report's (R13.14); `--grader examples/graders/strict.py` → the CLEAN line (R13.15). |
| P8 | a seeded loop of completions with mixed CRLF/CR/LF and lengths around 120: no CR/LF in the output, cut iff the one-line form exceeds 120 code points, equal to `oneline[:120] + "..."` when cut, 120 kept whole. |
| P9 | a grader placed under a `bench/` folder of a throwaway checkout in `tmp_path`, refused as a direct `--grader`, through `--graders`, and through a symlink; a `sys.addaudithook` recording `open`, `os.listdir` and `os.scandir` confirms no access under `bench` in any case (R13.17). |
| P10 | before/after listings and mtimes of the copied run folder and of `../ouija`'s `examples/graders`, `examples/graders/__pycache__`, the checkout root and `src/ouija_grader/**/__pycache__` are equal (a full tree walk of `../ouija` is too slow on this disk) (R13.18). |

Wordings and edge cases, as example or edge-case tests:

- no-grader-file: a `config.json` copy with leak `"contains"` → `DIAGNOSIS <run>: no grader file for
  leak "contains" in <dir>; pass --grader FILE.`, exit 2; a `config.json` with no `"leak"` → the same
  line with `leak ""`, exit 2 (R13.16).
- ERROR reason: a grader in `tmp_path` that raises at import → `ERROR, grader failed on probe: ...`
  with `" ⏎ "` for the traceback's newlines, exit 2 (about 1 s, no full search).
- no-Hypothesis reason (optional, fast): a fake `hypothesis` package on `PYTHONPATH` that raises
  `ImportError` → a could-not-diagnose line carrying Séance's last stderr line.
- budget: `abc`, `nan`, `inf`, `0`, `-1` each exit 2 with nothing written and no Séance started.

**Reference report.** The diagnose tests obtain the expected values by running
`python -B -m ouija_grader._cli seance <grader> --budget 30 --seed 0 --json <tmp_path>/x.json`
themselves, with the same environment rules as diagnose, caching the parsed report per grader at
module scope so each grader's Séance runs once per test module (R13.12). Real exit codes come from
`run_cli` (a subprocess); each diagnose's wall-clock is measured with `time.monotonic` and asserted
under 60 s (R13.13).

**Budget.** The suite runs about six Séance searches at roughly 2-2.5 s each plus the fast ERROR and
budget cases; the whole suite is expected near 35-40 s, inside the 60 s limit, offline and without a
GPU (R13.1).

**Crew.** This revision changes no file under `bot/` (R14.5); the owner updates the live schedule
prompt himself to peek → (on a POSSESSED line) diagnose → send → ack. A diagnose adds about 2.5 s to
a check, well inside the one-minute schedule.
