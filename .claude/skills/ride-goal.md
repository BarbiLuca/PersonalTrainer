# Ride goal

The kcal and macro goals of a day with a planned bike ride, and the meals around the
ride. The skills that plan or check a day's food read this file, so they give the same
numbers for the same day.

## Terms

- A **ride day** is a day whose weekday list in the `training_schedule` of
  `plan_inputs.yaml` holds a cycling session.
- The **rest-day goals** are the day's YAZIO goals (`pt goals`).
- The **ride goal** applies on a ride day whose ride the person confirms, when the goals
  document has a ride-day kcal rule and the recent rides give a rate ("Rates"). Then the
  kcal and carb goals are those of "Goals". Everywhere else the rest-day goals apply.
- A **slot** is one of the four diary compartments: `breakfast`, `lunch`, `snack`,
  `dinner`. A **planned slot** is one the plan fills.

## Inputs

On a ride day only:

- The goals document (named in `PROFILE.md`): its ride-day kcal rule.
- The recent rides: `pt activities --from <today - 27 days> --json`. Keep the cycling
  activities of the same kind as the scheduled session (outdoor rides for an outdoor
  session) that have `active_kcal`, `distance_km` and `duration_min`. Use `active_kcal`,
  never `total_kcal` (see "Giving diet advice" in `CLAUDE.md`). No such ride in 28 days:
  widen to 90 days.
- From the person: whether the ride is confirmed, its planned km or minutes, and its
  start time when they give one.

## Rates

From the rides kept, two rates from their sums (not the mean of per-ride ratios, so
short rides weigh less):

- active kcal per km = Σ `active_kcal` / Σ `distance_km`;
- active kcal per minute = Σ `active_kcal` / Σ `duration_min`.

The **typical start time** is the median of their `started_at` times. No ride in 90
days: no rate, and the ride goal does not apply.

## Goals

On a ride day where the ride goal does not apply (ride not confirmed, no ride-day rule,
or no rate), the rest-day goals hold: say why with the goals. When the ride goal
applies:

- **Kcal goal**: the goals document's ride-day rule, with the ride's active kcal
  estimated as planned km × kcal per km, or planned minutes × kcal per minute when the
  person gave only a time. The **bonus** is what that rule adds to the rest-day kcal
  goal.
- **Macro goals**: the carb goal rises by bonus / 4 g; protein and fat keep the
  rest-day goals. Recovery from a ride means refilling glycogen; the rest-day protein
  goal already covers repair, and fat burned on the bike is not replaced.

## Around the ride

The ride starts at the typical start time, unless the person gave another. By the slot
times in `MEAL_TIMES` (`personal_trainer/yazio/service.py`), the last planned slot
before the start gets carbs and little fat and fibre, which digest slowly. The first
planned slot after the ride gets at least 0.3 g of protein per kg of the person's weight
in `PROFILE.md`, plus carbs.

## Numbers to show

When the ride goal applies, show the numbers behind it before the day totals:

| | value |
|---|---|
| rides used (window) | e.g. 9 (last 28 days) |
| rate | active kcal per km, or per minute |
| planned ride | km, or minutes |
| estimated active kcal | rate × planned ride |
| bonus | per the ride-day rule, e.g. half the estimated active kcal |
| kcal goal | rest-day goal + bonus |
| carb goal | rest-day carb goal + bonus / 4 |
| start time | typical start, or the one the person gave |
