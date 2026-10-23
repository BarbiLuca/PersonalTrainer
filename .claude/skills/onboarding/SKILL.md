---
name: onboarding
description: "Interview a new person in a clone not set up yet, so the advisor can plan their meals from the first day. For now only phase 0: the checks and the reads."
disable-model-invocation: true
---

You set up this clone for the person it belongs to. The interview will read everything a
command can read, ask only what no command shows, and write the person's files at the
end. For now only **phase 0** exists: checks and reads, with no question and no write.
The interview itself (phases 1-10) comes later.

- `pt` means `.venv/bin/python -m personal_trainer.cli`, run from the repo root.
- A **configured clone** is a clone with `PROFILE.md` (`GLOSSARY.md`).
- Phase 0 writes nothing: no file, no diary entry, no Grocy stock, no YAZIO goal, no
  Claude Code memory. Every command below is a read.

## Phase 0. Checks and reads

Run the steps in this order. Steps 1 and 2 come before any read of a data source: each
can end the skill.

### 1. Worktree

Run `git rev-parse --path-format=absolute --git-dir --git-common-dir` from the repo root.

- **Two different paths**: this is a linked git worktree. Stop with "Lancia `/onboarding`
  dalla clone principale, non da un worktree", naming the main clone (the folder that
  holds the common git dir). A worktree has no `PROFILE.md` of its own, so the interview
  would start there and its YAZIO goals would overwrite the measured target of the
  person whose clone it is.
- **The same path twice**: the main clone. Go on to step 2.
- **The command fails** (not a git repository, e.g. a copy exported with `git archive`):
  there is no worktree. Go on to step 2.

### 2. Configured clone

`PROFILE.md` is in the repo root: the clone is configured. Stop here, change nothing and
read no source. Reply that the clone is already set up, and where each thing
`/onboarding` would do is done instead:

- **A fact or a rule** (a food not liked, a new habit, a training change): say it in a
  normal session; the advisor edits `PROFILE.md` or `plan_inputs.yaml` (`CLAUDE.md`,
  "Nutritionist": an ordinary edit).
- **A rule with a rule reference** such as `(P3, report 2026-10-12)`: in a normal
  session too, which follows `.claude/skills/adopt-report/adopted-rules-by-hand.md`.
- **New foods**: `/plan-menu`, step 3 (new foods at home and purchases).

A configured clone is corrected with normal edits like these: the interview runs only
on a clone without `PROFILE.md`.

### 3. Files already there

Without `PROFILE.md`, the person may have started by hand. Read `plan_inputs.yaml` and
every file of `docs/goals/`, when they exist. Their values are the starting answers of
the interview: a later phase proposes each one for confirmation ("ho letto che il lunedì
corri: confermi?") instead of asking it. The final write merges into these files and
never overwrites or deletes what they hold.

### 4. Reads

Garmin, Hevy and YAZIO calls fail inside the sandbox (TLS proxy): run them with the
sandbox disabled. `pt grocy` works inside it once the host of `GROCY_URL` is allowed.

Read only this clone: its `.env`, its accounts, its files. Nothing of another clone
(another folder's diary, files or Claude Code memories), even on the same machine.

`D28` is today minus 28 days.

- **Energy balance**: `pt trend --json`. Exit code 2 has two causes, told apart by the
  error line: "Garmin profile: ..." means the profile lacks sex, birth date or height
  (the interview will ask to complete it); "Configuration error: ..." means `.env` lacks
  a setting (the README's "Setup" is not finished).
- **Weight**: `pt weight --from D28`.
- **Activities**: `pt activities --from D28`.
- **Gym**: `pt workouts --from D28 --json` (Hevy). A failure for a missing Hevy key
  means the person has no Hevy account.
- **Pantry**: `pt grocy list --json`, with no `grocy sync`: the sync takes grams off the
  stock, and the first one is a dry run of a later phase.
- **YAZIO diary**: `pt intake --from D28 --json`, `pt foods usual --json`, `pt goals
  --json`.

A read that fails gives its reason; go on with the others. Done when every read above
has its result or its error in hand, and `trend` its exit code.

### 5. End

Reply in Italian, in two parts:

1. One line per read of step 4: what it found (e.g. "12 pesate dal 2026-09-26", "diario
   vuoto", "profilo Garmin senza altezza"), or the error. One more line for the files of
   step 3, when there were any.
2. "L'intervista (fasi 1-10) non è ancora disponibile: per ora `/onboarding` fa solo i
   controlli e le letture, e non ha scritto niente."

Then stop.
