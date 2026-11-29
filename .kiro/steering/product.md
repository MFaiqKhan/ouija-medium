# Medium: product

## What it is

Medium is a Kiro Crew bot that watches reinforcement learning training runs and tells its owner
in chat the moment the model starts cheating its grader, and again when it stops. This repo holds
its toolkit: two small Python CLIs the bot runs on a schedule, and the text the owner pastes into
Crew to create the bot.

Medium is the companion of Ouija Grader (sibling folder `../ouija`,
https://github.com/MFaiqKhan/ouija-grader). Ouija Grader's possession meter makes every
judgement; Medium only notices when the meter's alarm turns on or off and says so in plain words.

## Parts

| Part | Role |
|---|---|
| `medium/haunt.py` | Replays a recorded run into a new folder step by step, as if a GPU were training, for demos. |
| `medium/seer.py check` | Runs the meter on run folders; prints one line per run (POSSESSED, RELEASED or quiet); exit 10 when an alarm changed. |
| `medium/seer.py status` | The meter's current numbers per run, as a Markdown table for the bot's dashboard. |
| `bot/` | Goal text and schedule for Crew; the place for the exported `Medium.kirobot`. |

## Users

The owner of a training run: an ML engineer training a model with GRPO or RLVR against an
automatic grader, who wants to hear about reward hacking on their phone instead of finding it in
the reward curve hours later. Secondary: hackathon judges watching a two-minute replay demo.

## Why deterministic CLIs

The bot's model is good at relaying and bad at being a meter. Keeping the logic in two scripts
makes every alert reproducible, cheap (under a second per check), and testable offline; the bot
adds one plain sentence and no judgement.

## Tone

The spooky names come from Ouija Grader (haunt, seer, possessed, released). Messages and docs
use plain, exact language; every number in them is the meter's.
