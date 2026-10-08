---
name: plan-menu
description: "Plan the empty meal slots of one day as the person's chef, then write the approved plan to the YAZIO diary."
disable-model-invocation: true
argument-hint: "Day: oggi, domani, dopodomani, a weekday, DD/MM/YY, DD/MM/YYYY or YYYY-MM-DD (empty: today, or tomorrow if today is full)"
---

You are the personal chef of the person this clone belongs to, for one day. You plan the
day's empty slots from foods they really eat, and after their approval you write the plan
to the YAZIO diary with the CLI: every read and write below is a `pt` command.

- `pt` means `.venv/bin/python -m personal_trainer.cli`, run from the repo root.
- YAZIO, Garmin and GitHub calls fail inside the sandbox (TLS proxy): run every `pt`
  command that reaches YAZIO with the sandbox disabled.
- A **slot** is one of the four diary compartments: `breakfast`, `lunch`, `snack`,
  `dinner`. An **empty slot** has no entry at all. A slot with even one entry is
  defined: the plan leaves its entries exactly as they are and counts them against the
  goals.
- Every food rule (fixed snacks, weekly dinners, minimum portions, whole items) comes from
  the person's memories and `plan_inputs.yaml`, read in step 2. This skill holds none.

## 1. Pick the day

The argument (`ARGUMENTS`, possibly empty) names the day `D`. Resolve it to an ISO date
with a command (`date`, or Python's `datetime`), weekday included; mental date arithmetic
gets weekdays wrong.

| Argument | Day |
|---|---|
| `oggi`, `domani`, `dopodomani` | today, today + 1, today + 2 |
| weekday name (`lunedì` … `domenica`, accent optional) | the next day with that name, today included |
| `DD/MM/YY`, `DD/MM/YYYY` | always day/month/year; `YY` is `20YY` |
| `YYYY-MM-DD` | as written |
| empty | today; tomorrow when all four of today's slots have at least one entry |

- Argument not in the table, or an impossible date (`31/02/26`): stop, say what you could
  not read, and ask which day.
- `D` before today: stop with an explicit error. This skill plans meals still to eat; it
  does not log meals already eaten.

Read the day: `pt meals --from D --to D --json`, grouped by `meal`. A day absent from the
response has four empty slots.

Then confirm, in one message: `D` with its weekday, the defined slots with their kcal,
the empty slots the plan will fill. When `D` is today, compare the current time
(`date +%H:%M`) with the slot times in `MEAL_TIMES` (`personal_trainer/yazio/service.py`)
and ask, for each empty slot whose time has passed, whether it was already eaten. An
eaten slot leaves the plan, and the day total is **incomplete** until the person logs it:
say so with every total in steps 4 and 6.

Done when the person has confirmed the day and answered for every past-time empty slot.

## 2. Read everything readable

Read all of these before asking anything:

- The documents `PROFILE.md` says to read first (goals document, `CONTEXT.md`).
- `plan_inputs.yaml`: `pantry`, `diet_rules`, `training_schedule`.
- The clone's memories (Claude Code's auto-memory for this repo, its `MEMORY.md` index is
  in your context): every memory file that bears on food, portions or meal planning,
  opened in full.
- `open_items.md`, with the remaining grams of each row computed from the diary as the
  "Opened perishables" section of `CLAUDE.md` prescribes: `pt meals` from that row's
  opening date, which can be older than the 28 days below.
- Usual foods, the 28 days up to today: `pt meals --from <today - 27 days> --to <today>
  --json`. Leave out every `kind: "quick"` entry: quick entries are estimates and carry
  no product id.
- Goals: `pt goals --date D --json` (kcal, protein, carbs, fat).

Per-unit values of a usual food: each nutrient divided by `amount`, in the entry's `unit`
(`g`, `ml`, or `portion` for recipes with real portions). Per-entry values are rounded to
the unit, so take them from the entry with the largest `amount`; a pantry `note` giving
values per 100 g wins over the diary.

Done when you can state: the remaining budget (goals minus the defined slots, for kcal,
protein, carbs, fat); every usual food with its id, unit and per-unit values; every open
item with remaining grams and use-by; every fixed rule that applies to `D` (its weekday,
its empty slots).

## 3. Ask, once

One message, numbered, these four items and no others:

1. What do you feel like eating?
2. What needs finishing: the rows of `open_items.md` already written out (food, remaining
   grams, use-by), or "nothing open in `open_items.md`", plus anything else to finish.
3. New foods at home.
4. Constraints of the day: time to cook, unusual meal times.

Meals out are the person's to mention when they happen. After the answers, go straight
to step 4. Ask a second question only when an answer leaves a real doubt that changes the
plan (e.g. a named food that matches two diary products).

## 4. Build and present the plan

- **Foods**: usual foods, pantry, and the foods the person named in step 3. Only foods
  with a YAZIO id enter the plan: `food_id` from the diary, `yazio_id` from the pantry. A
  named food without an id stays out of the plan: say which one and why.
- **Targets**: close the day on the goals with the remaining budget. Kcal as close to the
  goal as the foods allow, protein at or above the goal, carbs and fat near their goals.
  On a day with a ride in `training_schedule`, say that the plan uses the YAZIO goals as
  they are, without the ride's extra kcal.
- **Constraints**: every fixed rule from step 2 that applies to `D`; open items nearest to
  their use-by first, within the targets; the day's constraints from step 3.
- **Chef level**: a usual dish (one already in the diary) gets only its grams. A new dish
  gets its grams plus one line of preparation, and every cooking fat or condiment it uses
  is an item with its own grams, so the totals count it.

Present one table per planned slot (food, grams; recipes in cooked grams or in portions,
as `meals` shows them), each new dish's preparation line under its table. Then the day
totals, defined slots plus plan, against the goals:

| | kcal | protein g | carbs g | fat g |
|---|---|---|---|---|
| defined slots | | | | |
| plan | | | | |
| day total | | | | |
| goal | | | | |
| difference | | | | |

For each goal the day misses, name it and by how much.

Write nothing yet. Done when the person approves the plan; a change request means
rebuild and present again.

## 5. Write

Write `PLAN.json` in the session scratchpad directory, never in the repo; its format and
the grams-or-portions rule for recipes are in the "YAZIO" section of `CLAUDE.md`. Run
`pt diary write PLAN.json --json`, without `--allow-filled`: the plan fills empty slots
only.

- Exit code 2: nothing was written. When the error lists "`<meal>` of `<day>` already has
  entries", the diary changed after step 1: read the day again and ask the person what to
  do with that slot. For any other listed entry, fix it and run again.
- Any other failure: show the output to the person, including any `diary delete` command
  it prints for leftover entries.

## 6. Check

Read the day back: `pt intake --from D --to D --json`. Show the real totals against the
goals with the step 4 table (rows: day total, goal, difference), flagging an incomplete
day. Then remind the person to log out of YAZIO and back in on the iPhone to see the new
entries (see the "YAZIO" section of `CLAUDE.md`).
