# Cardio goal

The kcal and macro goals of a day with a planned cardio session, and the meals around
the session. The skills that plan or check a day's food read this file, so they give the
same numbers for the same day.

## Terms

- A **cardio session** is an outdoor ride, a trainer session (indoor bike, Zwift) or a
  run. Its **kind** is one of those three.
- A **cardio day** is a day whose weekday list in the `training_schedule` of
  `plan_inputs.yaml` holds a cardio session. The entry gives the kind: `road_bike` an
  outdoor ride, `indoor_bike` a trainer session, `run` a run (`gym` is not a cardio
  session). An entry whose kind you
  cannot tell: ask with the session question of the skill that reads this file.
- The **rest-day goals** are the day's YAZIO goals (`pt goals`).
- The **cardio goal** applies on a cardio day whose session the person confirms, when
  the goals document has a cardio-day kcal rule and the recent sessions of the same kind
  give a rate ("Rates"). Then the kcal and carb goals are those of "Goals". Everywhere
  else the rest-day goals apply.
- A **slot** is one of the four diary compartments: `breakfast`, `lunch`, `snack`,
  `dinner`. A **planned slot** is one the plan fills.

## Inputs

On a cardio day only:

- The goals document (named in `PROFILE.md`): its cardio-day kcal rule.
- The recent sessions of the same kind as the scheduled one, from 28 days (`--from
  <today - 27 days>`); none in 28 days: widen to 90 days. The source depends on the kind:
  - **Outdoor ride, trainer session**: Garmin, `pt activities --from ... --json`. Keep
    the activities of that kind by `activity_type`: outdoor rides (e.g. `road_biking`,
    `cycling`, `gravel_cycling`) or trainer sessions (e.g. `indoor_cycling`,
    `virtual_ride`), with `active_kcal` and `duration_min`. Use `active_kcal`, never
    `total_kcal`.
  - **Run**: YAZIO, `pt cardio-kcal --from ... --json`. Keep the `sessions` with
    `training_type` `running` and `counted` `yes` (a duplicate is left out). No YAZIO run
    in 90 days: the Garmin runs (e.g. `running`, `treadmill_running`, `trail_running`),
    28 days widened to 90 as above, for a person whose runs reach Garmin and not YAZIO
    (a Garmin watch without Apple Health).

  Rides stay on Garmin (LB-116), the exception `CLAUDE.md`, "Data sources", makes to
  training energy from `cardio-kcal` only: that one-source rule keeps the energy totals
  of `trend` and the reviews on one source, while here one future session is estimated, and Garmin has the km and every
  ride, where YAZIO misses some and gives other kcal for the same ride.
- From the person: whether the session is confirmed, its planned length (a run: minutes;
  a ride or trainer session: km or minutes), and its start time when they give one.

## Rates

From the sessions kept, the rates from their sums (not the mean of per-session ratios,
so short sessions weigh less):

- active kcal per minute = Σ `active_kcal` / Σ `duration_min`, over all of them;
- for a ride or trainer session only, active kcal per km = Σ `active_kcal` / Σ
  `distance_km`, over the sessions with a `distance_km` above 0 (a trainer session
  without a speed sensor has none). A run has a rate per minute only: YAZIO serves its
  kcal, not its distance.

The **typical start time** is the median of their start times (`started_at` of Garmin,
`start` of YAZIO). No session of that kind in 90 days in its sources (e.g. a device that
reaches neither Garmin nor YAZIO): no rate, and the cardio goal does not apply.

## Goals

On a cardio day where the cardio goal does not apply (session not confirmed, no
cardio-day rule, or no rate), the rest-day goals hold: say why with the goals. When the
cardio goal applies:

- **Kcal goal**: the goals document's cardio-day rule, with the session's active kcal
  estimated as planned minutes × kcal per minute; for a ride or trainer session, planned
  km × kcal per km when the person gave km and a session kept has a distance. The
  **bonus** is what that rule adds to the rest-day kcal goal.
- **Macro goals**: the carb goal rises by bonus / 4 g; protein and fat keep the
  rest-day goals. Recovery from endurance work means refilling glycogen; the rest-day
  protein goal already covers repair, and fat burned in the session is not replaced.

## Around the session

Only when the cardio goal applies; otherwise the slots follow no session timing. The
session starts at the typical start time, unless the person gave another. By the
slot times in `MEAL_TIMES` (`personal_trainer/yazio/service.py`), the last planned slot
before the start gets carbs and little fat and fibre, which digest slowly. The first
planned slot after the session gets at least 0.3 g of protein per kg of the person's
weight in `PROFILE.md`, plus carbs.

## Numbers to show

When the cardio goal applies, show the numbers behind it before the day totals:

| | value |
|---|---|
| sessions used (kind, source, window) | e.g. 7 outdoor rides, Garmin (last 28 days); 3 runs, YAZIO (last 28 days) |
| rate | active kcal per km, or per minute |
| planned session | km, or minutes (a run: minutes) |
| estimated active kcal | rate × planned session |
| bonus | per the cardio-day rule, e.g. half the estimated active kcal |
| kcal goal | rest-day goal + bonus |
| carb goal | rest-day carb goal + bonus / 4 |
| start time | typical start, or the one the person gave |
