# bot/

What the owner pastes into Kiro Crew, and the bot exported back from it.

| File | What it is |
|---|---|
| `goal.md` | The goal text for creating the Medium bot in Crew. |
| `schedule.md` | The schedule to add to the bot, and why. |
| `Medium.kirobot` | The live bot, exported from Kiro Crew 0.14.1 on 2026-12-04 (Medium's **Profile card → Export as file**): its name, goal and the every-minute "Medium check" schedule. After **Bots → Import from file**, change the Medium folder path in the goal to your own checkout. |

`Medium.kirobot` is written only by Crew's export. No script and no agent in this repo writes it.
Per the Crew docs it holds the bot's name, description, picture, rules, goals, schedules, model
hint, skills and dashboard choice, and never its memory, transcripts, grants, approval mode or
MCP servers. Another install loads it with **Bots → Import from file**.
