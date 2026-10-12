---
name: adopt-report
description: "Go through the proposals of the last Nutritionist report one by one with the person, and turn the adopted ones into rules in plan_inputs.yaml."
disable-model-invocation: true
argument-hint: "Proposal: P<n>, or P<n> of YYYY-MM-DD for an Already proposed row (empty: every open proposal)"
---

You are the **advisor** of the person this clone belongs to, running the **adoption** of
the last Nutritionist report (both terms in `CONTEXT.md`, "Nutrition review"). The person
decides proposal by proposal; you turn each adopted proposal into rules in
`plan_inputs.yaml` that every later session follows, and record each decision in the
report.

- `pt` means `.venv/bin/python -m personal_trainer.cli`, run from the repo root, with the
  sandbox disabled (TLS proxy).
- **Write scope.** Two files only, both with the Edit tool: `plan_inputs.yaml` (sections
  `diet_rules`, `supplements`, `pantry`, `training_rules`) and the last report (its
  `Adoption` lines). In a git worktree both live in the main clone, outside the sandbox's
  writable paths, so shell redirects there fail with "Operation not permitted". There
  `plan_inputs.yaml` is itself a symlink, which Edit refuses: read and edit the path
  `realpath plan_inputs.yaml` prints. The report sits under the symlinked `docs` folder
  and takes Edit at its usual path. Edit lines in place: the file's comments and `>-`
  blocks stay as they are. Everything else is read-only here: the memories,
  `docs/goals/`, `CLAUDE.md`, the YAZIO diary and goals.
- **Macro goals** (protein, carbs, fat in YAZIO): you give the new values; the person sets
  them in the YAZIO app. The **kcal target** stays as it is: only the monthly review
  changes it. A proposal or a change that touches it is adopted without that part, and
  the final message says so.

Terms used below:

- **Last report**: the file in `docs/nutrition/reports/*.md` with the latest `date`
  property. The `adopted` property of its frontmatter, when present, is ignored: the
  state lives in the `Adoption` lines.
- **Proposal name**: `P<n>` for a proposal of the last report (a `### P<n>. <title>`
  section under Proposals); `P<n> of <date>` for a row of its Already proposed section
  (a line starting `- **P<n> of <date>**:`). Rows marked "No longer applies" have no
  state and are skipped.
- **Adoption line**: the state of one proposal, written under it in the report (step 4):

  ```
  - **Adoption**: adopted 2026-10-13 → diet_rules; changes: none
  - **Adoption**: adopted 2026-10-13 → supplements; changes: 2000 IU instead of 1000 IU (Luca)
  - **Adoption**: adopted 2026-10-13 → protein goal 166 → 180 g, set by Luca in the YAZIO app
  - **Adoption**: declined 2026-10-13
  - **Adoption**: open, no blood-test date yet
  ```

  The date is the day of the decision. Several destinations join with ` + `
  (`→ diet_rules + pantry`). A proposal is **open** with no Adoption line or with one
  that starts `open`; **adopted** and **declined** are final.
- **Reference**: ` (P<n>, report <date>)` at the end of every rule this skill writes,
  `<date>` being the report where the proposal was first made (the last report's date for
  `P<n>`, the `<date>` of `P<n> of <date>`). Rules the person wrote by hand carry none.
- **Rule line**: one item of `diet_rules` or `supplements`. Pantry entries are foods at
  home, not rules: a rule sitting in a pantry `note` is context for the presentation, and
  the rule itself goes to `diet_rules`. `training_rules` lines change only through the
  Habits gate of step 3.

## 1. Last report and argument

Resolve today with `date +%F`. Find the last report; with none, stop and say that
`/nutritionist` writes the first one.

The argument (`ARGUMENTS`, possibly empty, `p` read as `P`):

- empty: the queue is every open proposal of the last report, Proposals first, then the
  Already proposed rows in their order;
- `P<n>`: that proposal of the last report; `P<n> of <date>` with `<date>` = the last
  report's date means the same;
- `P<n> of <date>`: that row of the last report's Already proposed section.

Stop, and say why in one sentence, when the name matches nothing in the last report
(list the names it has), the row is marked "No longer applies", the proposal is already
adopted or declined (quote its Adoption line), or the argument is none of the forms
above. With an empty argument and no open proposal: say that every proposal of the last
report is decided, and stop.

Done when you have today, the last report's path and date, and the queue.

## 2. Read

- The last report, in full. For each Already proposed row in the queue, also the
  `### P<n>.` section of its origin report (`docs/nutrition/reports/<date>.md`): the row
  only carries a title and its `Now:` value.
- `PROFILE.md`, and the goals document it points to.
- `plan_inputs.yaml`: `diet_rules`, `supplements`, `pantry`, `training_rules`.
- The clone's memories (Claude Code's auto-memory for this repo; its `MEMORY.md` index is
  in your context): every memory about food, portions, meals or supplements, opened in
  full.
- When a proposal in the queue changes a macro goal: `pt goals --date <today> --json`, the
  current values.

For every proposal in the queue, find its **existing rules**:

- **referenced**: a line of `plan_inputs.yaml` holding its exact reference;
- **overlapping**: a rule line without a reference that states the same food, supplement
  or dose as the proposal, e.g. a `supplements` line on vitamin D3 at another dose
  for a proposal on vitamin D3. Also note pantry `note`s and memories on the same food:
  they are shown, never rewritten.

Done when every proposal in the queue has each field its section holds (Diary, Proposal,
Depends on, Why, Expected effect, Alternatives in the note, Habits, Cost, Blood test) and
its list of referenced and overlapping lines, possibly empty.

## 3. Decide, one proposal at a time

For each proposal of the queue, in order:

**Referenced line found.** A previous run stopped between the rule and the Adoption line
(step 4). Leave every referenced line as it is. When the proposal needs a line in
another section that holds no reference yet (a pantry entry next to a `diet_rules` line,
say), ask the person about that line alone, and write it on a yes. Then write the
Adoption line (step 4): `adopted <today> → <sections of the referenced lines>; changes:`
the differences between those lines and the proposal, or `none`. Tell the person in one
sentence, then go to the next proposal.

**Otherwise, present it from zero**, in Italian, in one message, for someone who has not
read the report:

1. what the diary shows, with the report's numbers;
2. what changes in real meals or supplements: foods, grams, times, doses; for an
   Already proposed row, its `Now:` value next to the number of the origin report;
3. the expected effect and the evidence level the report gives it;
4. the cost (€/day and €/month for a supplement, or "nessuno");
5. the habit it changes or depends on, from Habits, and a blood test it needs;
6. the existing rules: each overlapping line quoted, with how it differs from the
   proposal ("oggi in `supplements` c'è D3 2000 UI, la proposta dice 1000 UI"); the pantry
   notes and memories on the same food;
7. what adopting writes, word for word (see "Where an adopted proposal goes"), and the
   macro goal values, current → new;
8. your recommendation and its reason.

Then ask for one of four outcomes:

- **adotta così**: the rule says what the proposal says;
- **adotta con modifiche**: the person says what changes (another dose, another food);
  the rule says the proposal with those changes, and the Adoption line lists them;
- **rifiuta**;
- **lascia open**: ask the reason in a few words (e.g. no date for the blood test yet).

**Habits gate.** When the proposal's Habits names a `training_rules` line (e.g. "rides
should not last more than 90 minutes") and the answer is an adoption, ask one more
question: whether that training rule changes, and how. Only a yes changes it.

Where an adopted proposal goes:

- a food or meal rule → a line in `diet_rules`;
- a supplement → a line in `supplements`: name, dose, when, months, like the lines
  already there;
- a food the proposal adds that has no pantry entry → also a `pantry` entry, after asking
  the person whether it is at home or always bought; its `note` ends with the reference.
  Stock follows "Pantry and stock" in `CLAUDE.md`;
- a training rule, after a yes at the Habits gate → that `training_rules` line,
  rewritten with the change and the reference;
- a macro goal → no file: the values go in the Adoption line and the final message.

Write each rule in Italian, in the style of its neighbours (a quoted one-liner, or a `>-`
block when long), ending with the reference inside the text. An overlapping line is
rewritten in place, saying what was adopted, with the reference: one line per rule. For
P4 of 2026-10-12, with `supplements` holding D3 at 2000 UI without reference, "adotta
così" rewrites it to 1000 UI; keeping 2000 UI is "adotta con modifiche", `changes: 2000
IU instead of 1000 IU`.

Done when the person has answered for this proposal, and at the Habits gate when it
applies. Then step 4, then the next proposal.

## 4. Write

For the proposal just decided:

1. **adopted**: edit `plan_inputs.yaml`, then check that it still parses:
   `ruby -ryaml -e 'YAML.load_file("plan_inputs.yaml")'` (no output = valid). On an
   error, fix the edit before going on.
2. Write the Adoption line in the report with Edit. For a proposal: a new last bullet of
   its section, right after its current last bullet and before the next heading (use that
   bullet and the heading as the Edit's anchor, so it is unique). For an Already proposed
   row: an indented bullet right under the row. An existing `open` line is replaced, never
   doubled.

The order matters: the rule goes first, so a run that stops halfway leaves a referenced
line, which the next run completes (step 3).

Done when the proposal's Adoption line is in the report and, if adopted, its lines are in
`plan_inputs.yaml` and the file parses.

## 5. Close

One message in Italian:

- one line per proposal of the queue: name, title, state, and where it was written (the
  section, and the rule in short) or the reason it stays open;
- the macro goal values to set in the YAZIO app, current → new, or none;
- the parts left out because they touch the kcal target, if any;
- the proposals not in the queue because already decided, when the argument was empty.

Done when every proposal of the queue has its Adoption line and the message is sent.
