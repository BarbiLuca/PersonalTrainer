# Target check

The rules that turn the estimated target written by `/onboarding` into a measured target,
and keep it measured. No skill runs them: a normal session sees that a date of the goals
document has passed (rule 1 of "Giving diet advice" in `CLAUDE.md`, step 2 of
`/plan-menu`), proposes the step, and runs it here when the person accepts. `/onboarding`
writes the dates and labels of "The goals document".

## Terms

- The **target** is the daily kcal and macro goals in YAZIO (`GLOSSARY.md`: Estimated
  target, Measured target), never an outcome goal such as a weight or a waist.
- The **goals document** is the one `PROFILE.md` names, `docs/goals/<O>.md`.
- `O` is the onboarding day, the date in the goals document's name.
- The **planned balance** is the deficit the target was built with, as a balance in kcal
  per day (below 0 is a deficit, as in `pt trend`): minus the deficit that `pt goals
  estimate` printed in its step 3, 0 for `maintain`; for a target `/onboarding` took from
  a smaller deficit (`--kcal`), the target minus the maintenance. It changes only with a
  goal change.
- The **weight balance** of a measurement or review is the mean `trend_balance_kcal` of
  the 2nd, 3rd and 4th week of `pt trend --json` (the weight change from the 1st week's
  mean to the 4th's, × 7700 / 21). The 1st week's own `trend_balance_kcal` is left out: it
  is measured against the week before, which for the first measurement is the first week
  of the diet, when water and glycogen drop.
- A **valid week** is a week of `pt trend` with `weigh_ins` 5 or more.
- A **step** is one of: the check, the first measurement, a review, a goal change.

Every date (`O` + 21, + 28, + 35) and every sum or mean of this file comes from a
command (`date`, Python), never from mental arithmetic.

## Which goals documents

Only a goals document whose diet table labels the target `stima` or `misurato <data>`
(written by `/onboarding`). A goals document without either label keeps its own review
rule, and no session proposes anything of this file for it. Example: Luca's
`docs/goals/2026-09-22.md` has its monthly rule (rest day −150 kcal unless the weekly mean
weight dropped 1.2 kg or the waist 1 cm over the block) and no label: nothing here
applies to his clone.

## The goals document

What this file reads and writes, besides the answers and steps `/onboarding` records.
The strings in backticks are written exactly so, in Italian.

- **Diet table**: the rest-day kcal and macros with the label `stima` (estimated target)
  or `misurato <data>` (measured target, the day of the last measurement or review that
  set it).
- **Planned balance**: a line `Bilancio pianificato: <N> kcal/giorno`, e.g. `Bilancio
  pianificato: -262 kcal/giorno`.
- **Dates**: `Controllo: <O + 21>` and `Prima misura: <O + 35>`, both written by
  `/onboarding`; `Prossima revisione: <data>`, written by the first measurement.
- **Done steps**: one section per step, `## Controllo <data>`, `## Prima misura <data>`,
  `## Revisione <data>`, `## Cambio di obiettivo <data>`. Earlier sections stay as
  history, the one `/onboarding` wrote with the estimated target included.

A step is **due** when:

- the check: today is on or after `Controllo:`, no `## Controllo` section exists, and the
  first measurement is not due yet (once it is, the measurement covers the check);
- the first measurement: today is on or after `Prima misura:` and no `## Prima misura`
  section exists;
- a review: today is on or after `Prossima revisione:`.

## Proposing a step

A normal session that finds a due step says it in one line, in Italian, before its
answer ("È passata la data della prima misura (2026-12-01): la facciamo adesso? Ci
vogliono pochi minuti."). The person accepts: the same session runs the step as this file
says. The person declines: the session goes on, and the next one proposes it again. A
step never runs without the person's yes, and never changes YAZIO without the confirmed
dry run of its section.

## Check at +21 days

Only big errors, never a cut. Read `pt trend --from <O + 7> --to <O + 20> --json` (the
second and third week of the diet), and ask the person about fatigue, dizziness, hunger
and, when `PROFILE.md` notes a cycle, whether it is regular.

1. **Data**: name every week with fewer than 5 `weigh_ins` or fewer than 5 `intake_days`.
   A week under 5 weigh-ins is not valid, so the first measurement moves ("Moving the
   date"). A week under 5 complete days only warns that adherence may not be checkable at
   the measurement.
2. **Weight down more than 1% a week** (the 2nd week's `weight_kg` below the 1st's by
   more than 1% of the 1st): +10% kcal. With fatigue or dizziness, also a doctor
   (`CLAUDE.md`, "Giving diet advice", rule 5).
3. **Weight up**: no correction, a note in the section (it can be water of the cycle).
4. **Fatigue, unbearable hunger, an irregular cycle**: a doctor, not the menu. Hunger
   also gives +10% kcal.

+10% applies once, whatever raised it: new kcal = current kcal × 1.1, rounded, then
"Writing a new target". The planned balance stays. A raised target moves the first
measurement ("Moving the date").

Write `## Controllo <data>`: the `trend` table, the weekly change with its numbers, the
answers, the decision.

## First measurement at +35 days

Read `pt trend --json` (the 4 weeks up to yesterday), `pt goals --json` (the current
target), and, when the goals document has the cardio-day rule (`ride-goal.md`), `pt
cardio-kcal --from <the 1st week's start> --to <yesterday> --json`. When the check at
+21 days was not done, ask its questions (fatigue, dizziness, hunger, cycle): its doctor
rules apply here too.

1. **Four valid weeks**: each of the 4 has 5 `weigh_ins` or more. Otherwise name the
   weeks that fail, move the date ("Moving the date") and stop: nothing else changes.
2. **Adherence**: the mean intake of the complete days of the weeks with 5 `intake_days`
   or more, against the mean allowed intake: the rest-day kcal target, plus, with the
   cardio-day rule, the rule's bonus over those days (half the `active_kcal` of the
   sessions `cardio-kcal` counts, spread over the days). No week with 5 complete days: adherence is not
   checked; say so, and go on. The mean intake above the allowed intake by more than 100
   kcal: the problem is adherence, not the target. Show the numbers and talk about which
   meals go over; the target stays, the decision is "invariato: aderenza", and the
   section is written as in step 5 with the next review.
3. **Formula**: gap = planned balance − weight balance; new kcal = current kcal + gap.
   A person losing faster than planned gets more kcal. The gap counts only above 100 kcal
   either way (a 4-week weight trend carries an error of ±215-300 kcal a day; Hall & Chow
   2011, PMID 21562087): at 100 or under, the kcal stay.
4. **Floor**: never below 1200 kcal for a woman, 1500 for a man (the sex in `PROFILE.md`
   or the Garmin profile). `pt goals estimate --kcal` does not apply it: clamp the kcal
   before calling it.
5. **Write** `## Prima misura <data>`: the `trend` table, the weight balance and the
   formula with their numbers, the adherence outcome, the decision. The diet table's label
   becomes `misurato <data>`, with the new numbers when they changed; the section of the
   estimated target stays. Add `Prossima revisione: <data + 28>`. Then YAZIO, by "Writing a new
   target".

## Reviews every 28 days

The first measurement's steps 1-5, with these differences:

- The planned balance stays the one of the onboarding until a goal change.
- **Waist**: when the person measures it (`pt measure list`), a waist at the end of the
  block at least 1 cm below the one at its start blocks a cut (a new kcal below the
  current one): the kcal stay, and the section says why.
- Write `## Revisione <data>`; the label becomes `misurato <data>` when the kcal change;
  `Prossima revisione:` becomes `<data + 28>`. Four valid weeks missing: `Prossima
  revisione:` moves as in "Moving the date".

## Goal change

Any day, when the person wants to switch between losing fat and keeping the weight
(pregnancy or breastfeeding make it `maintain`).

1. Maintenance = current kcal − planned balance (1500 − (−250) = 1750).
2. `pt goals estimate --maintenance <maintenance> --sex … --height … --weight <mean of the
   last week> --goal <new goal>`, with `--weights`, `--cardio-hours` and `--fewer` as the
   goals document's answers say.
3. Write `## Cambio di obiettivo <data>`: old and new goal, the maintenance with its
   numbers, the output of the estimate. `Bilancio pianificato:` becomes minus the deficit
   the estimate printed (0 for `maintain`). The label stays. The next date moves to the
   change day + 28 (`Prima misura:` before the first measurement, `Prossima revisione:`
   after it): the weeks of a measurement hold one target. `PROFILE.md`, Goal, gets the
   new goal (an ordinary edit).
4. YAZIO, by "Writing a new target".

## Moving the date

A measurement or review needs 4 valid weeks at one target, after the first week of the
diet. When a week is not valid, or the target changes (the check's +10%, a goal change),
the date becomes the day after that week (or the change day) + 28. Update the date line
and add under it why ("spostata dal 2026-12-01: 3 pesate nella settimana dal 2026-11-17").

## Writing a new target

1. Macros: `pt goals estimate --kcal <kcal> --height … --weight <mean of the last week>
   --goal <goal>`, with `--weights`, `--cardio-hours` and `--fewer` as the goals
   document's answers say.
2. Kcal unchanged: YAZIO stays as it is, unless the protein of step 1 differs from the
   YAZIO protein goal by more than 10 g (the weight changed); then go on with step 3.
3. `pt goals set --kcal … --protein … --carb … --fat … --dry-run` (outside the sandbox),
   show current and new to the person, and write without `--dry-run` after their yes.

## Simulations

**The formula, on Luca's review of 2026-10-20** (an example only: his goals document has
its own rule). Target 1900 kcal; planned balance −385 (0.35 kg a week × 7700 / 7);
weekly means 90.59 → 89.33 kg from the 1st to the 4th week, so the weight balance is
(89.33 − 90.59) × 7700 / 21 = −462, about −460. Gap = −385 − (−460) = 75: not above 100,
the target stays 1900. Had the weight balance been −520, the gap would be 135 and the
target 2035: the deficit back to the planned one.

**A goal change, Federica at +60 days.** Target 1500 kcal, planned balance −250. She wants
to keep the weight: maintenance = 1500 − (−250) = 1750; `--maintenance 1750 --goal
maintain` gives 1750, planned balance 0. Later she wants to lose fat again: maintenance =
1750 − 0 = 1750; `--maintenance 1750 --goal lose` gives 1488 (deficit 262), planned
balance −262.
