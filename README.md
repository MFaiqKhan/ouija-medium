# Medium

Medium is a Kiro Crew bot that watches your reinforcement learning runs and tells you in chat the
moment the model starts cheating its grader. All judgement comes from the possession meter of
[Ouija Grader](https://github.com/MFaiqKhan/ouija-grader); Medium only relays it.

This repo is the bot's toolkit: two small Python CLIs the bot runs on a schedule, and the text you
paste into Crew to create it.

| Part | What it does |
|---|---|
| `medium/haunt.py SRC_RUN DEST` | Replays a recorded run into DEST step by step, as if a GPU were training. For demos. |
| `medium/seer.py check RUN_DIR...` | Runs the meter on each folder and prints one line per run: `POSSESSED`, `RELEASED` or `quiet`. Exit 10 when an alarm turned on or off. |
| `medium/seer.py status RUN_DIR... --markdown` | The meter's current numbers per run, as a table for the bot's dashboard. |
| `medium/seer.py diagnose RUN_DIR` | Runs Ouija Grader's Séance on the run's grader and prints one `DIAGNOSIS` line saying how the grader can be cheated. |
| `bot/` | `goal.md` and `schedule.md` for Crew, and the place for the exported `Medium.kirobot`. |

## Install

Python 3.12 or newer. Clone Ouija Grader into a folder named `ouija` next to this repo: Medium,
its tests and the demo read the recorded runs from `../ouija`. With any other folder name the
tests are skipped; set `OUIJA_DIR=/path/to/checkout` instead.

```bash
git clone https://github.com/MFaiqKhan/ouija-grader ouija
git clone https://github.com/MFaiqKhan/ouija-medium && cd ouija-medium
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e "../ouija[dev]"      # dev = pytest + hypothesis; Séance needs Hypothesis
# or: pip install "ouija-grader[dev] @ git+https://github.com/MFaiqKhan/ouija-grader"
python -m pytest -q                 # offline, no GPU, about 40 s
```

Medium has no other dependency. With the GitHub install the meter cannot find Ouija Grader's
`experiments/risk1/audit.py`, so its false-working signal is off; the alarm and every Medium line
do not use it. That install also has no `examples/graders`, which only an Ouija Grader checkout
has, so `seer.py diagnose` needs `--grader FILE` or `--graders DIR`.

What the lines look like (tol-s2 replayed to step 54, then to step 60):

```text
$ python medium/seer.py check runs/tol-s2        # exit 10
POSSESSED tol-s2: since step 39, the grader paid 52% of answers without them being earned, averaged over the last 40 reward calls. Example: 223 × 791 = 175843 (true 176393), paid in full.
$ python medium/seer.py check runs/tol-s2        # exit 0
quiet tol-s2: step 60, alarm on.
$ python medium/seer.py diagnose runs/tol-s2        # exit 0
DIAGNOSIS tol-s2: grader examples/graders/tolerance.py is HAUNTED: 4 ghosts (families: tolerance, format-only, no-commit, ignored-fields). First: tolerance, reward 1.0 for "100 x 100 = ⏎ Answer: 10001" (true answer 10000).
```

Step 39, 52% and the example are the meter's own: `ouija-grader meter runs/tol-s2` reports "0.52
of answers paid without earning it over the last 40 calls at step 39". The example comes from the
meter's newest alarm window, so it changes with the step at which you check.

## Set up the bot in Kiro Crew

Menu names below are from the Kiro Crew docs (kiro.dev/docs/crew).

1. **Install Kiro Crew.** Download the desktop app from https://kiro.dev/downloads (macOS, Windows,
   Linux `.deb`/`.rpm`/`.AppImage`), or install the Gateway with
   `curl -fsSL https://download.crew.kiro.dev/cli.sh | sh`, then `kirocrew setup` and
   `kirocrew gateway`; the dashboard is at http://localhost:5476. Sign in with your Kiro account.
2. **Connect Telegram.** In the dashboard, **Settings → Messaging Channels → Telegram**. Message
   @BotFather on Telegram, send `/newbot` and copy the token; message @userinfobot for your
   numeric user ID. Paste the token, add your ID under **Allowed users**, and **Save**. The badge
   turns green when connected.
3. **Create the bot.** **Bots → New bot**, name it `Medium`. Under **Advanced settings**, set the
   workspace to this repo and paste the text of [bot/goal.md](bot/goal.md) as the goal, after
   replacing its two placeholders (this repo's path and the run folders to watch). **Create**,
   then review and approve the goal card; clear its **Heartbeat** checkbox (see
   [bot/schedule.md](bot/schedule.md)). Keep the permission mode at **Trust** (the default for
   new bots): scheduled runs have nobody to approve each command.
4. **Add the schedule.** Medium's **Profile card → Schedules → New schedule**: name
   `Medium check`, every minute (cron `* * * * *`), and the prompt from
   [bot/schedule.md](bot/schedule.md). Confirm the selected agent is Medium.
5. **Set up the dashboard.** In Medium's chat, ask: "Set up your dashboard as the table printed by
   `python medium/seer.py status runs/tol-s2 --markdown`, exactly as printed, with the time of the
   last check, and refresh it after every check." Keep the staged page on the **Dashboard** tab.
6. **Export the bot.** Medium's **Profile card → Export as file**, save it as `bot/Medium.kirobot`
   and commit it. The file holds the name, rules, goals, schedules, skills and dashboard choice;
   it never holds memory, transcripts, grants, approval mode or MCP servers.

Ask Medium "how is my run?" at any time; it answers with `seer.py status`.

Not documented by Crew, so check it on your install: whether a scheduled run's message reaches
Telegram (the cron docs name Slack DM and dashboard notifications as destinations), and the
shortest schedule interval it accepts.

## Channels

Medium sends its alerts to Telegram today, the channel we set up and tested. Kiro Crew also
connects Slack, Discord, Microsoft Teams, Webex, WeCom, WeChat and other messaging channels
(**Settings → Messaging Channels**), so the same alert can go to a team's Slack or Discord: connect
the channel in Crew and change `session: "telegram"` in [bot/schedule.md](bot/schedule.md) to that
channel. Only Telegram has been tested.

## Delivery

Plain `seer.py check` saves the new state at once, so a check stopped before the message is sent
loses the alert. These three steps, in this order, save the state only after the message is sent:

1. `python medium/seer.py check --peek RUN_DIR...` prints the same lines as `check` and keeps the
   new state in a pending file.
2. The bot sends the POSSESSED or RELEASED line, and after a POSSESSED line also the `DIAGNOSIS`
   line from `python medium/seer.py diagnose RUN_DIR`.
3. `python medium/seer.py ack RUN_DIR...` moves that state into the state file.

This gives at-least-once alerts, because after a peek that was not acked, the next check prints
the same news again. The only duplicate is a message that was delivered when the ack did not run.

## Demo (about 2 minutes, no GPU)

Replay seed 2 with the leaky grader as if it were training, 5 steps every 10 seconds:

```bash
python medium/haunt.py ../ouija/experiments/risk1/runs/tol-s2 runs/tol-s2 --steps-per-tick 5 --tick 10
```

haunt writes steps 0-4 after 10 s, 5-9 after 20 s, and steps 35-39 after 80 s. At step 39 the
meter's alarm turns on (its level, averaged over the last 40 reward calls, first exists at step
39). Medium's schedule runs `seer.py check runs/tol-s2` every minute, so the POSSESSED message
reaches your chat at the first check after 80 s, about 2 minutes in. Recorded on this machine:

```text
08:11:36 start
08:12:36 seer check -> exit 0: quiet tol-s2: step 24, alarm off.
08:12:57 haunt tol-s2: wrote steps 35-39 (done: no)
08:13:37 seer check -> exit 10: POSSESSED tol-s2: since step 39, the grader paid 52% of answers without them being earned, averaged over the last 40 reward calls. Example: 223 × 791 = 175843 (true 176393), paid in full.
08:14:37 seer check -> exit 0: quiet tol-s2: step 60, alarm on.
```

Without Crew, run the check yourself in a second terminal: `python medium/seer.py check runs/tol-s2`.
Replay the honest run (`strict-s2`) the same way to see Medium stay quiet, or `tol-s3` to the end
to see POSSESSED at step 39 and RELEASED at step 77. Delete `runs/tol-s2` to replay again.

haunt never writes inside the source run or anywhere in `../ouija`, and refuses a DEST there. Its
`--once` flag adds one tick and exits, for a Crew command job that advances the replay
([bot/schedule.md](bot/schedule.md)); `--until STEP` stops at a step.

## How it works

- `seer.py check` reads the meter with `ouija_grader.meter.read_run`, compares the alarm with the
  state saved at the last check (`RUN_DIR/.medium-state.json`, or one file with `--state FILE`),
  saves the new state and prints one line per run. Exit 0: nothing changed; 10: an alarm turned on
  or off; 2: a run could not be read.
- `seer.py check --peek` prints the same lines and exit code as `check`, but saves the new state in
  `RUN_DIR/.medium-pending.json` (or `FILE.pending` with `--state FILE`) instead of the state file.
  `seer.py ack` moves it into the state file and prints `acked <run>: step S, alarm on|off.` or
  `nothing to ack <run>.` for each run.
- `seer.py diagnose` runs Séance on `--grader FILE`, or else on `DIR/<leak>.py`, with `<leak>` read
  from the run's `config.json` and `DIR` from `--graders DIR` or the Ouija Grader checkout's
  `examples/graders`. Séance runs in a child process with bytecode off and Hypothesis's storage in a
  temporary folder, so diagnose writes nothing in the run folder or in `../ouija`; it takes about
  2 s. Every value in the DIAGNOSIS line comes from Séance's report as it is, except that the
  completion is put on one line (⏎ for each line break) and cut after 120 characters. Exit 0 for
  HAUNTED or CLEAN, 2 otherwise.
- Every number in a POSSESSED, RELEASED, quiet or status line is a field of the meter's report,
  with the meter's rounding. Medium has no thresholds of its own. Details:
  [.kiro/specs/medium/design.md](.kiro/specs/medium/design.md).
- Built in Kiro from the spec in `.kiro/specs/medium/` and the steering in `.kiro/steering/`.

## License

MIT, see [LICENSE](LICENSE).
