# Medium demo (screenshots)

One live run on 2026-11-30, Kiro Crew 0.13.1 on Linux. `haunt.py` replayed the recorded training
run `tol-s2` (seed 2, leaky grader) at 5 steps every 10 s; Medium's "Medium check" schedule ran
every minute. Nothing was edited between frames. `timeline.txt` has the clock times.

1. `1-quiet.png`: 50 s in, the run is still honest. The check ran and Medium posted nothing.
2. `2-schedule.png`: the "Medium check" schedule (bot Medium, every minute) running.
3. `3-replay.png`: the replay in the terminal at the moment of the alert (steps 0-49 written).
4. `4-alert.png`: 19:40, about 100 s after the replay started. Medium posts the meter's line:
   the alarm on since step 39, 52% of answers paid without being earned, and a real example
   the grader paid for (101 × 234 = 23746, true 23634). The chat model writes × as "x"; every
   number is the meter's.
5. `5-how-is-my-run.png`: asked "How is my run?", Medium answers with the meter's status line
   (step 59, alarm on since 39, 68% paid without being earned, truth 16%).
6. `6-executions.png`: Crew's execution log for this run: one check a minute, about 25 s each;
   the 7:40 check is the one that found the alarm.
7. `7-telegram.png`: the same alert as a Telegram DM from the bot (sent by the check through
   Crew's `send_message` tool with `session: "telegram"`; this one is from a manual check at
   19:54 on the same replay, after the schedule learned to send to Telegram). The × is kept here
   because the check copies the meter's line itself.

The same numbers come from running the meter directly: `ouija-grader meter` on
`ouija/experiments/risk1/runs/tol-s2` turns the alarm on at step 39 at 0.52.
