# bot/

What the owner pastes into Kiro Crew, and the bot exported back from it.

| File | What it is |
|---|---|
| `goal.md` | The goal text for creating the Medium bot in Crew. |
| `schedule.md` | The schedule to add to the bot, and why. |
| `Medium.kirobot` | Not here yet. The owner exports it from Crew: Medium's **Profile card → Export as file**, saved as `bot/Medium.kirobot`. |

`Medium.kirobot` is written only by Crew's export. No script and no agent in this repo writes it.
Per the Crew docs it holds the bot's name, description, picture, rules, goals, schedules, model
hint, skills and dashboard choice, and never its memory, transcripts, grants, approval mode or
MCP servers. Another install loads it with **Bots → Import from file**.
