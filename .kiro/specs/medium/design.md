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
