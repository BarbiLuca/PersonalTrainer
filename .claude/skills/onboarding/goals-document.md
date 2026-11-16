# The goals document

The form of `docs/goals/<O>.md`, written in phase 10 when phase 8 gave a first target.
It holds only dates and numbers: the rules that read them are in
`.claude/skills/target-check.md` ("The goals document"), which reads the strings in
backticks exactly as written here, in Italian. Text in angle brackets is filled in; the
rest is written as it stands, in English like Luca's goals document.

Every value comes from the run: the numbers from `pt goals estimate` and `pt goals set
--dry-run` as they printed them, the dates from a command.

## Form

````markdown
# Goals, <O>

Written by `/onboarding` on <O>. The target is an estimated target until the first measurement;
the steps that measure and review it are in `.claude/skills/target-check.md`.

## Diet

| Day | kcal | Protein | Carbs | Fat | Target |
|---|---|---|---|---|---|
| Rest day or gym only | <kcal> | <protein_g> g | <carb_g> g | <fat_g> g | `stima` |
| Cardio day recorded on Garmin (<kinds>) | <kcal> + half the session's active kcal | <protein_g> g | <carb_g> g + bonus / 4 | <fat_g> g | |

Expected error: about ±240 kcal a day, the individual error of the NASEM equations;
Mifflin-St Jeor is within 10 % of the measured resting energy in only 70-87 % of people
(Frankenfield 2013, PMID 23631843; Thom 2020, PMID 32595965). The trend of 4 weeks of
daily weigh-ins measures the real use.

Bilancio pianificato: <planned balance> kcal/giorno
Controllo: <O + 21>
Prima misura: <O + 35>

## Answers used

| Answer | Value | From |
|---|---|---|
| Sex | <female or male> | <Garmin profile, or asked on O> |
| Age | <years> | <Garmin profile, or the birth date asked on O> |
| Height | <cm> | <Garmin profile, or asked on O> |
| Weight | <kg> | <mean of the weigh-ins of <first day> → <last day>, the latest weigh-in of <day>, or asked on O> |
| Activity outside sport | PAL <1.4-1.7>, <the option picked> | phase 2 |
| Goal | <lose or maintain> | <phase 2, or maintain for pregnancy or breastfeeding> |
| Weights | <yes or no> | <Hevy, or asked> |
| Cardio | <per kind: hours a week, device; the daily mean of another device; the activity, pace and MET with its Compendium code; a kind left out of the number and why> | phase 2 |
| Carbs or fat | <fewer carbs, fewer fat, or none> | phase 2 |

## Estimate of <O>

```text
<each pt goals estimate command run, and its output: the target and its steps>
```

## YAZIO

<From the dry run: the goals YAZIO had on <O> and the new ones.>
````

## Filling it in

- **Planned balance**: minus the `deficit_kcal` of the estimate, e.g. `Bilancio
  pianificato: -257 kcal/giorno`; `0` for `maintain`. When the target came from the smaller
  deficit of phase 8 step 3, least kcal − maintenance (the one exit 6 printed), computed
  with a command.
- **The cardio-day row** only when a cardio kind is recorded on Garmin; `<kinds>` are its
  tokens of `training_schedule` (e.g. `indoor_bike, run`). Without one, leave the row out
  and write under the table: "No cardio-day rule: <the cardio is in every day's target, or
  there is no cardio>." A kind on another device or with no device never gets the row: its
  kcal are in every day's number (or left out, phase 8), so without the row
  `ride-goal.md` adds no bonus on top of them.
- **Dates**: `O` + 21 and `O` + 35, e.g. `.venv/bin/python -c "import datetime as d;
  print(d.date.fromisoformat('<O>') + d.timedelta(days=21))"`.
- **A datum asked in place of Garmin** (sex, birth date, height, weight) says so in the
  From column, e.g. "asked on 2026-10-27; Garmin profile to complete".
