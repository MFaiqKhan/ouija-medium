# Medium: rules

Standing rules for every task. Each rule is one imperative sentence; the reason follows.

## Ouija Grader is read-only

1. **Never let Medium's code, tests or agent tasks create, edit or delete anything under
   `../ouija`, including `__pycache__` and egg-info; to make the meter importable, add a `.pth`
   file to the venv instead of running `pip install -e ../ouija`.**
   Ouija Grader holds the recorded evidence and the meter; Medium must not change either.
   (`pip install -e ../ouija` writes `src/ouija_grader.egg-info` there; it stays the owner's
   own install step.)
2. **Tests copy the files they need from `../ouija` into `tmp_path` and only read the originals.**
   A test that writes into a recorded run would change the evidence it checks.
3. **Both CLIs refuse any write path inside an Ouija Grader checkout before creating anything,
   and set `sys.dont_write_bytecode` before importing `ouija_grader`.**
   A refusal after a `mkdir` or a bytecode cache is already a write.

## No numbers of our own

4. **Never add a threshold, window, smoothing, score or rounding rule to Medium; every judgement
   and every number comes from `ouija_grader.meter.read_run` or the meter's own constants, except
   in a DIAGNOSIS line, where they come from the Séance report that `ouija-grader seance` writes.**
   Medium is trusted only because it repeats Ouija Grader's own tools, which were tested on
   held-out runs and graders.
5. **Import every `ouija_grader` name in `medium/_meter.py` and nowhere else.**
   One adapter means one place to look when Ouija Grader changes, and a renamed constant fails
   loudly instead of drifting.

## Messages verbatim from the meter

6. **Every number in a POSSESSED, RELEASED, quiet or status line is a field of the meter's report,
   printed with the meter's own rounding (its two-decimal string, as a percent); every number in a
   DIAGNOSIS line is a field of the Séance report, printed as its JSON writes it.**
   The owner must be able to run `ouija-grader meter` or `ouija-grader seance` and see the same
   number.
7. **The example in a POSSESSED line is the meter's first example, with the model's answer copied
   from the completion text, not recomputed.**
   A paraphrased example could hide the exact way the model fooled the grader.
8. **Every message test re-reads the same folder with the meter and compares each number.**
   That is the only check that the message is still the meter's after a change on either side.
9. **The bot relays POSSESSED and RELEASED lines word for word and adds one sentence with no number.**
   The bot is a messenger; anything it computes is a number of our own.

## Engineering

10. **Python 3.12, standard library only, type hints on public functions, docstrings that say what
    and why.**
11. **The suite runs offline, without a GPU, in under 60 seconds: `python -m pytest -q`.**
12. **Never write `bot/Medium.kirobot`; only Crew's export does.**
13. **Never add `.kiro/` to `.gitignore`.**
