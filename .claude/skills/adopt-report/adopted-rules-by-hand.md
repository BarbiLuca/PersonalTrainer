# Adopted rules changed or dropped by hand

Read from a normal session (`CLAUDE.md`, "Nutritionist") when the person changes or
drops an **adopted rule**: a line holding a rule reference such as
`(P4, report 2026-10-12)`, in `plan_inputs.yaml` (`diet_rules`, `training_rules`, a
`supplements` entry, which holds it at the end of its `note`) or in the `description`
of a Grocy product (`CLAUDE.md`, "Pantry", rule 6). The Adoption line and its parts are
defined in `SKILL.md` of this folder.

## Changing an adopted rule

The person moves the rule to another dose, food or time, e.g. "prendi la D3 a
colazione".

First look for an open proposal, of the last report or one of its Already proposed
rows, whose `Replaces` names this rule. If there is one, change nothing: answer with its
`/adopt-report` command, as for any open proposal.

Otherwise make the change in the session, without waiting for a report:

1. Rewrite the line, every field the change touches: for a `supplements` entry `dose`
   and `grams`, `slot`, `months`, and `name`, `yazio` and `yazio_id` too when the
   product changes; for a `diet_rules` or `training_rules` line, its text. Keep the rule
   reference at the end (of the `note`, for a supplement). A rule in a Grocy product's
   `description` is rewritten there (`CLAUDE.md`, "Pantry", rule 6).
2. Find the proposal's Adoption line with `grep` in `docs/nutrition/reports/`: under
   `### P<n>.` of the report `<date>`, or, adopted from an Already proposed row, under
   the row `- **P<n> of <date>**:` of a later report. Rewrite only its `changes:` part
   (from `changes:` to the next labelled part, `rules changed:` or `calendar:`, or to
   the end of the line), so it lists, joined with `, `, the differences between the
   rule as it now stands and the proposal:
   - a difference this change ends is removed;
   - a new or altered one ends with `(<who asked>, <today>)`;
   - with none left it reads `none (<who asked>, <today>)`.

   The adoption date and the other parts stay. P4 of 2026-10-12, before and after
   moving D3 to breakfast on 2026-11-02:

   ```
   - **Adoption**: adopted 2026-10-13 → supplements; changes: 2000 IU instead of 1000 IU, Bandini tablets already at home (<name>); calendar: found 2027-01-15
   - **Adoption**: adopted 2026-10-13 → supplements; changes: 2000 IU instead of 1000 IU, Bandini tablets already at home (<name>), breakfast instead of the meal with the most fat (<name>, 2026-11-02); calendar: found 2027-01-15
   ```

3. When the Adoption line names a blood-test event (`calendar: found`, `created` or
   `updated <date>`) and that event's description states the old value, quote it and
   ask whether to update it; on a yes, change only its `description`.

A rule whose Adoption line says `open, no blood-test date yet` is in force too: do step
1 only, and `/adopt-report P<n>` writes its `changes:` from the line when it records the
date.

## Dropping an adopted rule

The person no longer wants the rule, e.g. "le mandorle non mi piacciono".

1. Remove the `diet_rules` lines and the `supplements` entries holding that reference.
   For a `training_rules` line or the `description` of a Grocy product holding it, ask
   what to do (the food may still be at home).
2. Save a `feedback` memory with the proposal name, the rule and the reason:
   `/nutritionist` reads the food and supplement memories, and this one tells it why
   the rule was dropped.
3. Search the person's Google Calendar, from today on, for events on the proposal's
   subject (its food, supplement or test, e.g. "25(OH)D"); ask whether to delete each
   one found, and delete it only on a yes. When the calendar cannot be read, ask
   whether such a reminder exists.
