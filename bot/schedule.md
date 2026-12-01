# Medium: the schedule to create in Crew

Medium does its work on one custom schedule. Create it on the bot after the goal is approved.

| Field | Value |
|---|---|
| Where | Medium's **Profile card → Schedules → New schedule** (under **Your schedules**) |
| Name | `Medium check` |
| Agent | Medium (confirm the selected agent is the bot) |
| Timing | every minute: cron `* * * * *`, or an interval of 60 seconds |
| Prompt | the text below, with your run folders |
| Session | a fresh session on every run (CLI: `--no-persistent-session`), so a check never remembers an earlier run |
| Tool approval | auto (CLI: `--approval-mode auto`), so the check runs without a click |

Prompt:

```
Run your check exactly once: from the Medium folder, run `.venv/bin/python medium/seer.py check runs/tol-s2`.
If every line it prints starts with "quiet", write no text at all and end with nothing_to_do.
Otherwise, first call send_message with session "telegram", title "Medium", and as text every
POSSESSED, RELEASED or unreadable line copied character for character, each followed by one plain
sentence of yours with no number. Then your whole reply is that same text, a blank line, and the
table printed by `.venv/bin/python medium/seer.py status runs/tol-s2 --markdown`, exactly as
printed. No plan, no preamble.
```

A quiet check writes nothing, so Crew does not wake Medium and nothing reaches your chat. Only a
change (the alarm turning on or off) produces a message: a Telegram DM (Crew's `send_message`
tool with `session: "telegram"` reaches the one user on the Telegram allow-list) and Medium's
dashboard chat. Without Telegram configured, the same call falls back to a dashboard notification.

Leave **Heartbeat** off (it is off by default; clear its checkbox on the goal card if it is
offered). Heartbeat wakes the bot to choose work toward its goal, and uses credits each time;
Medium has no other work than this schedule.

## Why this schedule

- The schedule decides only how late you hear the news, never what the news is. The meter
  decides when the alarm turns on, at a reward call; `seer.py` keeps the last alarm state on
  disk (`.medium-state.json`), so a late check still reports the change, just later.
- Every minute suits the demo. `haunt.py` replays 5 steps every 10 s, so step 39, where the
  meter's alarm turns on for seed 2, is written 80 s in, and the alert follows at the next check.
- For a real run, pick the delay you can accept. The recorded run `tol-s2` logged 300 steps in
  1479 s (`train_seconds` in its `config.json`), about 12 steps a minute. Each scheduled run is
  a model call and uses credits (Crew docs); `seer.py` itself takes under a second per run.
- `seer.py` prints one line per run per check. If the alarm turns on and off between two
  checks, you get only the RELEASED line. A shorter schedule makes that less likely.
- Crew does not document a minimum interval. If one minute is not accepted, use the shortest
  timing it accepts.

## Optional: advance a replay from Crew

For the demo you can run `haunt.py` in a terminal (see the README). To let Crew advance the
replay instead, add a command job that calls `haunt.py --once` (one tick per run, no model
call). Use absolute paths: Crew does not document a working folder for command jobs.

```bash
kirocrew cron add "haunt tol-s2" "" --every 10 --strict-schedule \
  --no-persistent-session --minimal-context \
  --command "/path/to/ouija-medium/.venv/bin/python /path/to/ouija-medium/medium/haunt.py /path/to/ouija/experiments/risk1/runs/tol-s2 /path/to/ouija-medium/runs/tol-s2 --once"
```

Command jobs run through `sh -c` and refuse command substitution, loops and brace expansion;
this line uses none of them. Remove the job when the replay prints `done: yes`
(`kirocrew cron remove <job_id>`).

Sources: kiro.dev/docs/crew/bots/manage-bots.md (custom schedules),
kiro.dev/docs/crew/bots/how-bots-work.md (Heartbeat, credits),
kiro.dev/docs/crew/features/cron.md (cron expressions, `--every`, command jobs).
