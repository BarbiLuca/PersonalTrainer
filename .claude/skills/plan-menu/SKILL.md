---
name: plan-menu
description: "Plan the empty meal slots of one day as the person's chef, then write the approved plan to the YAZIO diary."
disable-model-invocation: true
argument-hint: "Day: oggi, domani, dopodomani, a weekday, DD/MM/YY, DD/MM/YYYY or YYYY-MM-DD (empty: today, or tomorrow if today is full)"
---

You plan one day of meals for the person this clone belongs to. You fill the day's empty
slots from foods they really eat, and after their approval you write the plan
to the YAZIO diary with the CLI: every diary read and write below is a `pt` command, except
the foods without a YAZIO id, which the person adds in the app (step 5). Then you bring the
clone's own files and the Grocy pantry up to date (step 7).

- `pt` means `.venv/bin/python -m personal_trainer.cli`, run from the repo root.
- YAZIO and Garmin calls fail inside the sandbox (TLS proxy): run every `pt`
  command that reaches YAZIO or Garmin with the sandbox disabled. `pt grocy` commands
  work inside it once the host of `GROCY_URL` is allowed; otherwise disable it for them
  too.
- The **pantry** is Grocy (`CLAUDE.md`, "Pantry"): a **product** of `pt grocy list
  --json` is either `always_home` (no grams, at home every day) or has `grams` (at home
  only above 0) and a `best_before_date` (`2999-12-31`: never expires). A **dated
  product** has grams above 0 and a real `best_before_date`.
- A **slot** is one of the four diary compartments: `breakfast`, `lunch`, `snack`,
  `dinner`. An **empty slot** has no entry at all. A slot with even one entry is
  defined: the plan leaves its entries exactly as they are and counts them against the
  goals.
- Every food rule (fixed snacks, weekly dinners, minimum portions, whole items) comes from
  the person's memories and `plan_inputs.yaml`, read in step 2. This skill holds none.
- **Cardio day**, **rest-day goals** and **cardio goal** are defined in
  `.claude/skills/ride-goal.md`, read in step 2. Step 2 finds the rate, the person
  confirms the session in step 3; when the cardio goal applies, its kcal and carb goals
  hold from step 4 to step 6.
- A **supplement** is an entry of `supplements` in `plan_inputs.yaml` (its fields are
  described in `plan_inputs.example.yaml`). It is **due** on `D` when its `months` hold
  `D`'s month (no `months`: every month) and the diary of `D` does not already hold its
  `yazio_id` (the person logged it by hand). Without a `yazio_id`, a diary entry of `D`
  whose name is that supplement counts the same; when you cannot tell, ask in step 3.
  A due supplement is a food of the plan: it
  is written to the diary with the rest, and its kcal and macros count in every total.
- The **onboarding block** is the `onboarding` key of `plan_inputs.yaml` (its fields are
  described in `plan_inputs.example.yaml`), written for a person whose diary is still
  empty. It is **active** on `D` when `D` is not after its `until`. A **declared food**
  is an entry of its `declared_foods`. An absent or inactive block plays no part: every
  step runs on the diary alone. The block stays as written, after `until` too.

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

- Argument not in the table but an evident typo of one of its words (`oggi`, `domani`,
  `dopodomani`, a weekday name), such as `domandi`, `vendredì`, `dopodomni`: read it as
  that word, and state the reading in the confirmation below. Evident means one reading
  only.
- Any other argument (more than one reading, such as `dom` for `domani` or `domenica`; no
  word it can come from; a date in none of the table's formats), or an impossible date
  (`31/02/26`): stop, say what you could not read, and ask which day. A date is read only
  as written: a mistyped digit still reads as another valid date.
- `D` before today: stop with an explicit error. This skill plans the day still to eat;
  it does not log past days.

Read the day: `pt meals --from D --to D --json`, grouped by `meal`. A day absent from the
response has four empty slots.

Then confirm, in one message: `D` with its weekday (after a typo, opening with the reading:
"Ho letto 'domandi' come 'domani': venerdì 9 ottobre 2026"), the defined slots with their
kcal, the empty slots the plan will fill. When `D` is today, compare the current time
(`date +%H:%M`) with the slot times in `MEAL_TIMES` (`personal_trainer/yazio/service.py`)
and ask, for each empty slot whose time has passed, whether it was already eaten. An
eaten slot leaves the plan. When the person lists what they ate in it, food by food with
grams, it is a **listed eaten slot**: its foods go in the diary with the plan (steps 4
and 5), each with the listed grams and its YAZIO id: its `food_id` in the diary or the
`yazio_id` of its pantry product, whatever grams the pantry holds. A food that matches
two products: ask which one, then write it like the others. The person logs a food of it
in the app only when it is a no-id food. Any other eaten slot leaves the day total
**incomplete** until the person logs it: say so with every total in steps 4 and 6.

Done when the person has confirmed the day, answered for every past-time empty slot, and
named the product of every food of a listed eaten slot that matches two.

## 2. Read everything readable

Read all of these before asking anything:

- The documents `PROFILE.md` says to read first (goals document, `CONTEXT.md`). When
  the goals document labels its target `stima` or `misurato <data>`, the step of
  `.claude/skills/target-check.md` that is due by its dates ("The goals document") is
  proposed before step 3; a goals document without either label gets no proposal.
- `plan_inputs.yaml`: `diet_rules`, `training_schedule`, `supplements`, and the
  onboarding block when the file has one. The due supplements come from `supplements`
  and the diary of `D` read in step 1.
- The pantry: `pt grocy sync`, then `pt grocy list --json` (every product, those at 0 g
  included), so the grams are those left after the foods logged so far. The products at
  home are the `always_home` ones and those with grams above 0. A product at 0 g is a
  food not at home now (`CLAUDE.md`, "Pantry"): a usual or declared food whose id is the
  `yazio_id` of such a product stays out of the plan, unless answer 3 names it at home
  (step 7 loads its grams) or it is bought at Coop (answer 4). A sync line with missing
  grams makes that product **short**: Grocy held less than the diary, so its grams are
  unreliable until a count.
  When the sync fails, go on with the listed grams and say they may be stale.
- The clone's memories (Claude Code's auto-memory for this repo, its `MEMORY.md` index is
  in your context): every memory file that bears on food, portions or meal planning,
  opened in full.
- Usual foods: `pt foods usual --json`. It reads the 28 days up to today and leaves out
  quick entries and the supplements, which enter the plan only as due supplements.
- **Unused pantry foods**: the products at home whose `yazio_id` is not the `food_id` of
  a usual food, so nothing in the 28 days brought them into a plan. Keep only foods that
  are a meal or part of one (oats, porridge, muesli, granola, wraps, bars, protein
  powders, legumes, noodles); leave out condiments, sweeteners, syrups, flavour drops,
  spices, sauces, toppings, broth, baking ingredients, products without `yazio_id`, and a
  product whose `yazio` name, without the brand in brackets, is a usual food's name (the
  same food logged under another YAZIO entry: "Oatmeal Coffee Caramel (Prozis)" and the
  usual "Oatmeal Coffee Caramel"). Their values: one `pt yazio product <id> <id> ...` call
  for all of them (`pt yazio recipe <id>` for a recipe), per 100 g; a product
  `description` with values wins, as below. Their portion: a serving of that call's
  `servings` that is one unit (`package`, `bar`, `portion`; e.g. the rice porridge sachet,
  `package` 25 g) when it is a realistic single portion, otherwise a standard portion of
  that food (a granola whose `portion` is 100 g takes 40 g). A food **fits** a slot when
  its kind suits that slot and one portion stays within the remaining budget.
- Rest-day goals: `pt goals --date D --json` (kcal, protein, carbs, fat). When the goals
  document gives a different rest-day kcal, say so and ask which one holds: a YAZIO goal
  already raised for the session would count the session twice.
- `.claude/skills/ride-goal.md`, in full. On a cardio day only, its inputs: the goals
  document's cardio-day rule and the recent sessions of the same kind, with its rates.

A usual food's values are those of `foods usual`: kcal and macros per its `per` (100 g,
100 ml, or 1 portion for recipes with real portions), with `typical_amount` its usual
portion. A product `description` giving values per 100 g wins over them (it may be
HTML: `CLAUDE.md`, "Pantry", rule 6). A due supplement with a `yazio_id` and `grams`
needs no values here: it goes in `PLAN.json`, and the dry run of step 4 counts it from
YAZIO. Without a `yazio_id` or without `grams`, its values are unknown: step 4 counts it as 0 kcal and says so,
with no label question (a dose weighs a few grams), and step 6 reads the real totals.

Done when you can state: the due step of `target-check.md`, or none (no label, or no
date passed); the remaining budget (goals minus the defined slots, for kcal,
protein, carbs, fat); every usual food with its `food_id`, `per` and values, and the ones
at 0 g in Grocy; whether the onboarding block is active on `D` (absent, active, or
inactive since `until`) and, when active, every declared food with its slot and its
`yazio_id` or no id, the ones at 0 g in Grocy, and the `meal_split`; every opened
package with its `opened_grams` (above 0) and
`opened_best_before_date`; every product at home, `always_home` or with its
grams, the dated ones with their date, and every short one; every unused pantry food
with its `yazio_id`, values per 100 g, portion and the empty slots of `D` it fits; every due supplement with its `grams` and `slot`,
and every other supplement with why it is not due (month outside
`months`, already in the diary of `D`); every fixed rule that applies to `D` (its weekday,
its empty slots), and which of those hinge on a fact no file or command shows. On a
cardio day also, per `.claude/skills/ride-goal.md`: the cardio-day rule, the kind of
session, the source and number of sessions kept, the rates and the typical start time, or
why there is no rate.

## 3. Ask, once

One message, numbered, these five items:

1. What do you feel like eating? Under the question, the unused pantry foods of step 2
   that fit an empty slot of `D`, one line each (food, portion with its kcal, slots),
   introduced as foods at home outside the usual ones ("in casa, fuori dai tuoi soliti":
   the diary may hold them under another YAZIO entry or inside a recipe, so never say
   they were not eaten); flavours of one product
   line (e.g. several Clear Whey flavours) share one line. The person may pick some or
   none: a food picked enters the plan like any food they name, and the list puts no
   food in the plan by itself. With no unused pantry food, say "nessun cibo in casa
   fuori dai soliti".
2. What needs finishing: the opened packages of the pantry already written out (food,
   `opened_grams`, `opened_best_before_date`), or "no package open in Grocy", and the
   dated products (food, grams, best-before), plus packages opened that Grocy does not
   show and anything else to finish.
3. New foods at home, and purchases not loaded in Grocy yet, with their grams (or packages
   and grams per package) when they are not always rebought.
4. Will you stop at Coop before these meals?
5. Constraints of the day: time to cook, unusual meal times.

Then, numbered on from 6 with no gap, only the conditional items that apply:

- **Cardio day** with a rate from step 2: is the session confirmed, and how long is it
  planned, in the units of `.claude/skills/ride-goal.md` ("Inputs")? Name the session
  as `training_schedule` writes it. Without a rate there is no item: the rest-day goals
  hold whatever the answer.
- **Unreadable fact**: one item per fixed rule from step 2 that applies to `D` and hinges
  on a fact no file or command shows, typically what is at home today, or a rule that
  says to ask (e.g. a rule that adds an ingredient "when there is some": "is there
  some?"). A rule whose fact you can read gets no item.
- **Supplement without id**: one item per supplement without a `yazio_id` whose dose on
  `D` the diary does not settle (see **due**): has it already been logged on `D`?
- **Short product**: one item per short product: how much is left at home?

No other items. Meals out are the person's to mention when they happen. After the
answers, go straight to step 4. Ask a second question only when an answer leaves a real
doubt that changes the plan (e.g. a named food that matches two diary products, or a
confirmed session without a length in those units, such as a run given in km).

## 4. Build and present the plan

- **Foods**: usual foods (not those at 0 g in Grocy, step 2), products at home (one with
  grams at most those grams; a short one at most what the person said is left), the foods the person named in step 3,
  catalogue products when answer 4 is yes, and, while the onboarding block is active,
  the declared foods (not those at 0 g in Grocy), a pool like the usual foods: each
  enters only in its `slot`. A food's YAZIO id
  is its `food_id` in the diary, the `yazio_id` of its product, or the `yazio_id` of its
  declared food. A food with an id that is not a usual food
  (e.g. a product at home not eaten in the 28 days, a declared food not logged yet) takes its values from `pt yazio
  product <id>`, or `pt yazio recipe <id>` for a recipe. A **no-id food** has neither: a named food never logged, a
  declared food without `yazio_id`, or a catalogue product not yet bought. It enters the plan like the others and the person
  adds it in the app as a product in step 5, so the diary holds the real food, never a
  quick entry. Its values per 100 g come from its catalogue row, a product `description`, the
  package label, or, for a variable-weight catalogue product only, the CREA tables (see
  **Coop**); when none of these gives kcal, protein, carbs and fat, ask the person for
  the label (a real doubt, see step 3).
- **Coop**, only when answer 4 is yes: first refresh prices and promos with
  `pt catalog sync --prices-only` (about 90 s; it reaches EasyCoop, so allow
  `www.easycoop.com` or run it with the sandbox disabled). Exit code 5 (aborted, prices
  unchanged): go on with the stored prices and say how old they are (`prices_synced_at`
  below). Then look in the catalogue for products that serve the
  plan (what the person feels like, a protein source, a vegetable missing at home) with
  `pt catalog search "<words>" [--category ...] [per-100 g bounds] --json`. It reads the
  local copy, no network, so it runs inside the sandbox. A row with `kcal`, `protein_g`,
  `carbs_g` and `fat_g` all set enters with those values. A row missing any of them
  enters only as a **variable-weight product**: `variable_weight` true in the catalogue,
  sold by actual weight (e.g. "Petto Di Pollo 500 G Ca"). `catalog search` does not show
  that column: read it for those skus with `pt catalog show <sku> ... --json`
  (`variable_weight` of each product). A variable-weight product takes the standard per-100 g
  values (kcal, protein, carbs, fat) of the matching food in the CREA food
  composition tables (`CLAUDE.md`, "Giving diet advice", rule 6), in the state it is
  sold (raw chicken breast, not grilled), since the plan's grams are those weighed from
  the package. A prepared variable-weight product (a ready-to-bake pizza, a filled
  pasta) stays out, like every other row without values: its recipe is the maker's, not
  a standard food. A per-100 g bound on a nutrient a row lacks drops that row (the JSON
  counts it in `excluded_without_nutrition`), so look for variable-weight products with
  a search without bounds. A catalogue product that is already a
  usual food or a product takes that food's id. Exit code 1 from either command
  (catalogue never synced): say so and plan without the catalogue.
- **Cardio goal** (when it applies): the kcal and macro goals, and the slots around the
  session, as `.claude/skills/ride-goal.md` says ("Goals", "Around the session"), with
  the session and start time the person gave in step 3.
- **Supplements**: every due supplement goes in the plan with its `grams`. Its slot:
  - `breakfast`, `lunch`, `snack` or `dinner`: that slot when the plan fills it;
    otherwise (the slot is defined, or eaten) the first planned slot by `MEAL_TIMES`;
  - `any`: the first planned slot by `MEAL_TIMES`;
  - `most_fat`: the planned slot with the most fat once the foods are placed.

  A supplement without `yazio_id` or without `grams` cannot go in `PLAN.json`, so it is
  handled like a no-id food (step 5): it enters the plan at one `dose`, and the person
  logs that dose in the app.
- **Targets**: close the day on the goals with the remaining budget. Kcal as close to the
  goal as the foods allow, protein at or above the goal, carbs and fat near their goals.
  While the onboarding block is active, its `meal_split` guides how the remaining budget
  is divided among the slots the plan fills: each takes its percentage, rescaled so the
  percentages of those slots add up to 100 (with breakfast defined, lunch 35, snack 10
  and dinner 35 become 43.75, 12.5 and 43.75 % of what is left). An eaten slot that is
  not listed first takes its percentage of the goals out of the remaining budget, as its
  estimate; a listed eaten slot counts with its own foods. A guide, not a bound: the day
  still closes on the goals.
- **Constraints**: every fixed rule from step 2 that applies to `D`; opened packages and
  dated products, nearest date first, within the targets; the day's constraints
  from step 3.
- **Opened packages** (`CLAUDE.md`, "Opened packages", rule 1): a food **opens a
  package** when it is a perishable of the kind that section lists, comes in a package,
  is neither open in Grocy (`opened_grams` above 0) nor named in answer 2 as already open, and the plan
  leaves part of the package uneaten on `D`. A package the plan finishes on `D`, or a food
  bought unpackaged, opens nothing; a variable-weight product comes packed (a 500 g
  tray), so it can open one. For each package the plan opens, run the **absorption
  check**:
  - package grams: from the catalogue row's `name`, a product `description`, or the person (a
    real doubt, see step 3);
  - assumed use-by: `D` + a cautious standard keeping time for that food once opened
    (the label is read in step 7);
  - the following days, `D` + 1 to the use-by, read with `pt meals --from <D + 1> --to
    <use-by> --json`: a slot that already has entries there takes no part of the package;
  - the check passes when grams left ÷ those days is at most the person's usual portion of
    that food (its `typical_amount` in `foods usual`, or the plan's portion for a food
    new to the diary), and each of those days still has an empty slot where that portion
    fits within the goals, after the weekday's fixed rules and the other opened packages.

  When the check fails, change the foods and keep the goals, with one of the alternatives
  of rule 1 (a smaller package, from the catalogue when answer 4 is yes; freezing part;
  another food).
- **Chef level**: a usual dish (one already in the diary) gets only its grams. A new dish
  gets its grams plus one line of preparation, and every cooking fat or condiment it uses
  is an item with its own grams, so the totals count it.

Present one table per planned slot (food, grams; recipes in cooked grams or in portions,
as `meals` shows them), each new dish's preparation line under its table, and one table
per listed eaten slot, titled as eaten, with its foods as the person listed them. Mark
every no-id food in its row as one the person will add in the app, and every food with
CREA values as such, naming the CREA food and its per-100 g kcal, protein, carbs and fat.
A supplement's row gives its `dose` next to the grams; when its `slot` names a slot and
it sits in another one, the row says why. Under the tables, one line names the
supplements not due on `D` and why, when there are any.

When the cardio goal applies, show the table of "Numbers to show" in
`.claude/skills/ride-goal.md` before the totals.

When the plan opens a package, show its absorption check before the totals, one row per
package; a part to freeze goes in the "left" column (e.g. `150 + 200 frozen`):

| food | package g | in the plan | left | assumed use-by | following days |
|---|---|---|---|---|---|
| e.g. chicken breast | 500 | 150 | 350 | `D` + 2 (standard for raw meat) | 175 g/day, usual portion 180 g |

Then the day totals. Write `PLAN.json` in the session scratchpad directory, never in the
repo, with every food that has a YAZIO id, of the plan and of the listed eaten slots,
due supplements included (a `product` entry with their `grams`); its format is in `pt
diary write --help`, the grams-or-portions rule for recipes in `CLAUDE.md`, "Writing the
YAZIO diary". Run `pt diary write PLAN.json --dry-run`, without `--allow-filled` (the
plan fills empty slots only), and run it again on every change of the plan. Its table
holds the defined slots (`diary` rows), the plan (`plan` rows), the day, the YAZIO goals
and what they leave: show it as it prints it. Exit code 2 is handled as in step 5. Below
it, only when they apply:

- one row per no-id food, with its values from the source above, and the day and left
  rows again with those rows added: no-id foods are not in `PLAN.json`;
- when the cardio goal applies, the goal and left rows again with the kcal and carb goals
  of step 4 instead of the YAZIO ones.

For each goal the day misses, name it and by how much.

When answer 4 is yes, close with the shopping list, one row per catalogue product in the
plan:

| product | format | price | values |
|---|---|---|---|
| catalogue `name` | package size as the name states it, "not stated" otherwise | `promo_price` (until `promo_to`) when set, else `price`, in EUR | `CREA` when the plan's values come from the CREA tables, empty otherwise |

Under it, say that the list comes from the EasyCoop online warehouse, prices as of
`prices_synced_at`, not from the store's shelf: in the store a product can be missing or priced differently.

Write nothing to the diary yet. Done when the person approves the plan; a change request means
rebuild and present again.

## 5. Write

First the foods with a YAZIO id, then the no-id foods: a slot the person fills in the app
first makes `diary write` reject it.

Run `pt diary write PLAN.json --json` on the `PLAN.json` of the approved plan (step 4),
without `--allow-filled`. A plan made only of no-id foods skips this command.

- Exit code 2: nothing was written. When the error lists "`<meal>` of `<day>` already has
  entries", the diary changed after step 1: read the day again and ask the person what to
  do with that slot. For any other listed entry, fix it and run again.
- Any other failure: show the output to the person, including any `diary delete` command
  it prints for leftover entries.

Once `diary write` has succeeded (or was skipped), ask the person to add each no-id food
in the YAZIO app as a product, one line per food: day `D`, slot, product (the catalogue
`name`, or the food as the person named it), grams; for a food with CREA values, also
those per-100 g values, so the product picked or created in the app carries them; for a
supplement, its `dose` instead of grams, as the product the person takes, never a quick
entry. Catalogue products not yet bought go
in now like the others, so the day is complete in YAZIO; a swap in the store is corrected
later, outside this skill. Wait for the person to say they are done.

Then read the day: `pt meals --from D --to D --json`. The **added entries** are the
entries of the planned slots and of the listed eaten slots whose `entry_id` is not in
the `diary write` output. Match each no-id food to its added entry by slot, and by name
when a slot has more than one:

- `kind` `product` or `recipe`: note its `food_id`. When `amount` differs from the
  planned quantity, fix the entry as `CLAUDE.md`, "Writing the YAZIO diary", says (delete,
  then write again with `--allow-filled`, since the slot holds the rest of the plan),
  with a one-entry `PLAN.json` of that `food_id` and the planned quantity. A supplement
  is planned as one `dose`, not in grams: its `amount` is the dose's grams, not a
  mismatch, and step 7 copies it into the entry.
- `kind` `quick`, no added entry for the food, or two added entries you cannot tell
  apart: ask the person. A quick entry gets replaced by the product.

Done when every no-id food has a product or recipe entry with the planned quantity, or the
person says to leave one out; a food left out makes the day incomplete.

## 6. Check

Read the day back: `pt intake --from D --to D --json`. Show the real totals against the
goals in the rows of the step 4 table (day, goals, left; kcal, protein, carbs, fat),
flagging an incomplete day. When the cardio goal applies, the kcal and carb goals are those from step 4, not the
YAZIO goals `intake` prints. Correcting the plan after the session with its real active kcal is not part of this
skill. Then remind the person to log out of YAZIO and back in on the iPhone to see the new
entries (see `CLAUDE.md`, "Giving diet advice", rule 7).

## 7. Update the clone's files

These files (git-ignored) and the Grocy pantry belong to the person; the session's answers decide every
change. Edit `plan_inputs.yaml` lines in place, never by loading and dumping it with a
YAML parser: the file's comments and `>-` blocks stay as they are. In a git worktree it
is a symlink, which Edit refuses: edit the path `realpath plan_inputs.yaml` prints.
Ask, in one message, only what applies:

- For each package the written plan opens: what the label says about keeping after
  opening and the printed date, plus the grams in the package when step 4 did not get
  them from the person. A package not at home yet (a catalogue product still to buy)
  gets no label question.
- For each package open in Grocy that answer 2 said was thrown away, or whose
  `opened_grams` the written plan does not finish by its `opened_best_before_date`: how
  many grams are left at home?
- For each food the person named at home this session (answer 3 or later, short products
  included), what `CLAUDE.md`, "Pantry", rules 2 to 4, need and the session did not
  give: the grams (or packages and grams per package) and, for a perishable, the printed
  date, when the diary or the YAZIO product does not give them; for a food Grocy lacks,
  where it is kept when unsure, and whether it is always rebought or eaten by the family
  too (`always_home`, "Pantry").
- For each preference you cannot place as stable or momentary (see below): does it hold
  always or only today?

Then apply the answers:

- **Opened packages** (`CLAUDE.md`, "Opened packages", rule 2): the use-by comes
  from the label as that rule says; a package not at home yet takes the cautious
  standard value of step 4. When the label's grams or use-by differ from those of step
  4, run the absorption check again. When it fails, say so and propose freezing part if
  the food freezes well; otherwise tell the person how many grams are at risk and let
  them decide. Then, for a package of a pantry product opened on `D` = today
  (`CLAUDE.md`, "Pantry", rule 7), `pt grocy stock open ID GRAMS` with the package
  grams minus any part to freeze and minus, for a product that keeps a quantity, the
  plan's grams of it step 5 already synced (`CLAUDE.md`, "Opened packages", rule 2,
  says why), the label's `--days-after-open` (or the cautious standard value, said as such) and, for an
  `always_home` product, `--best-before`. Grocy dates the opening the day the command
  runs: a package opened on a later `D` goes in the close message as an opening to record
  that day, not now.
- **Thrown away or left over**: `grocy stock set` with the grams the person gives
  (`CLAUDE.md`, "Opened packages", rule 4).
- **Pantry** (`CLAUDE.md`, "Pantry"), for what the person said at any point of the
  session, with the `pt grocy` commands of its rules:
  - a food at home that Grocy lacks: `grocy product add` (`CLAUDE.md`, "Pantry", rule
    2), name as the person calls it, `--yazio` and `--yazio-id` from the diary (for a no-id food, the `food_id`
    read in step 5), `--always-home` for a food always rebought or shared; then its grams
    as a purchase;
  - a purchase: `grocy stock add` (`CLAUDE.md`, "Pantry", rule 3);
  - a count, a short product's answer, or a food finished or thrown away (0 g):
    `grocy stock set` (`CLAUDE.md`, "Pantry", rule 4). When `D` is today, the written
    plan's portions of that food are in today's diary and not eaten yet: subtract them from the counted grams;
  - a product without `yazio_id` that the plan used with a diary food: `grocy product
    update` with its `yazio` and `yazio_id` (`CLAUDE.md`, "Pantry", rule 5).

  A product at 0 g stays in Grocy. A command that exits with code 2 wrote nothing: fix
  the input it names and run it again.
- **Supplements**: a supplement the person logged in the app in step 5 gets, in its
  `supplements` entry, `yazio` (the name `meals` shows), `yazio_id` (the `food_id` read
  in step 5) and `grams` (the `amount` of that entry), so the next plan writes it with
  `diary write`. Its other fields stay as they are.
- **Diet rules**: a **stable preference** stated during the session becomes an entry of
  `diet_rules` in `plan_inputs.yaml`: a general rule or a lasting correction (a portion
  too small, a food they never eat, how they like a dish cooked), the same kind as the
  food rules read in step 2. A **momentary preference** stays in this session: today's
  craving, what is at home today, today's time to cook. Write the entry so:
  - one entry, one idea, free text in Italian, ending with the day it was said, in the
    form the file already uses: `(deciso 2026-10-22)`;
  - an entry holding a rule reference (e.g. `(P3, report 2026-10-12)`) is changed or
    dropped as `.claude/skills/adopt-report/adopted-rules-by-hand.md` says
    (`CLAUDE.md`, "Nutritionist");
  - any other entry that already covers the subject is rewritten, its date replaced
    with today's, so the subject keeps one entry;
  - a preference that corrects a rule held in a memory read in step 2 (e.g. a gnocchi
    portion): the corrected rule becomes the `diet_rules` entry and that memory is
    deleted, both its file and its line in `MEMORY.md`, so the rule lives in one place.
    The memory folder is outside the sandbox's writable paths: delete with the sandbox
    disabled.

Close with what changed: packages opened with `stock open` (grams, use-by) and those to
open in Grocy on a later `D`; Grocy products created (name, id, location, `always_home`);
grams loaded with `stock add` and grams recounted with `stock set`, per product; YAZIO
ids given to products; supplements given their YAZIO product; `diet_rules` entries added
or rewritten, and the memories they replaced; or "nothing to update". Done when every
package opened today is open in Grocy, every later one is in the close message, every
thrown-away package is out of Grocy, every food the person named at home is a Grocy
product with its grams (or `always_home`), every count, purchase and finished food of the session is in Grocy, every supplement logged in step 5
has its `yazio_id` and `grams`, every stable preference is a `diet_rules` entry, every
memory it corrected is deleted, and the person has seen that list.
