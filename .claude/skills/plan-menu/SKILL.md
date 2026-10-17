---
name: plan-menu
description: "Plan the empty meal slots of one day as the person's chef, then write the approved plan to the YAZIO diary."
disable-model-invocation: true
argument-hint: "Day: oggi, domani, dopodomani, a weekday, DD/MM/YY, DD/MM/YYYY or YYYY-MM-DD (empty: today, or tomorrow if today is full)"
---

You are the personal chef of the person this clone belongs to, for one day. You plan the
day's empty slots from foods they really eat, and after their approval you write the plan
to the YAZIO diary with the CLI: every diary read and write below is a `pt` command, except
the foods without a YAZIO id, which the person adds in the app (step 5). Then you bring the
clone's own files and the Grocy pantry up to date (step 7).

- `pt` means `.venv/bin/python -m personal_trainer.cli`, run from the repo root.
- YAZIO, Garmin and GitHub calls fail inside the sandbox (TLS proxy): run every `pt`
  command that reaches YAZIO or Garmin with the sandbox disabled. `pt grocy` commands
  work inside it once the host of `GROCY_URL` is allowed; otherwise disable it for them
  too.
- The **pantry** is Grocy ("Pantry" in `CLAUDE.md`): a **product** of `pt grocy list
  --json` is either `always_home` (no grams, at home every day) or has `grams` (at home
  only above 0) and a `best_before_date` (`2999-12-31`: never expires). A **dated
  product** has grams above 0 and a real `best_before_date`.
- A **slot** is one of the four diary compartments: `breakfast`, `lunch`, `snack`,
  `dinner`. An **empty slot** has no entry at all. A slot with even one entry is
  defined: the plan leaves its entries exactly as they are and counts them against the
  goals.
- Every food rule (fixed snacks, weekly dinners, minimum portions, whole items) comes from
  the person's memories and `plan_inputs.yaml`, read in step 2. This skill holds none.
- A **ride day** is a day whose weekday list in the `training_schedule` of
  `plan_inputs.yaml` holds a cycling session. The **rest-day goals** are the day's YAZIO
  goals (`pt goals`). The **ride goal** applies on a ride day whose ride the person
  confirms in step 3 and for which step 2 found a rate; then the kcal and carb goals are
  those of step 4, from step 4 to step 6. Everywhere else the rest-day goals apply.
- A **supplement** is an entry of `supplements` in `plan_inputs.yaml` (its fields are
  described in `plan_inputs.example.yaml`). It is **due** on `D` when its `months` hold
  `D`'s month (no `months`: every month) and the diary of `D` does not already hold its
  `yazio_id` (the person logged it by hand). Without a `yazio_id`, a diary entry of `D`
  whose name is that supplement counts the same; when you cannot tell, ask in step 3.
  A due supplement is a food of the plan: it
  is written to the diary with the rest, and its kcal and macros count in every total.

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
- `D` before today: stop with an explicit error. This skill plans meals still to eat; it
  does not log meals already eaten.

Read the day: `pt meals --from D --to D --json`, grouped by `meal`. A day absent from the
response has four empty slots.

Then confirm, in one message: `D` with its weekday (after a typo, opening with the reading:
"Ho letto 'domandi' come 'domani': venerdì 9 ottobre 2026"), the defined slots with their
kcal, the empty slots the plan will fill. When `D` is today, compare the current time
(`date +%H:%M`) with the slot times in `MEAL_TIMES` (`personal_trainer/yazio/service.py`)
and ask, for each empty slot whose time has passed, whether it was already eaten. An
eaten slot leaves the plan, and the day total is **incomplete** until the person logs it:
say so with every total in steps 4 and 6.

Done when the person has confirmed the day and answered for every past-time empty slot.

## 2. Read everything readable

Read all of these before asking anything:

- The documents `PROFILE.md` says to read first (goals document, `CONTEXT.md`).
- `plan_inputs.yaml`: `diet_rules`, `training_schedule`, `supplements`. The due
  supplements come from `supplements` and the diary of `D` read in step 1.
- The pantry: `pt grocy sync`, then `pt grocy list --json`, so the grams are those left
  after the foods logged so far. A sync line with missing grams makes that product
  **short**: Grocy held less than the diary, so its grams are unreliable until a count.
  When the sync fails, go on with the listed grams and say they may be stale.
- The clone's memories (Claude Code's auto-memory for this repo, its `MEMORY.md` index is
  in your context): every memory file that bears on food, portions or meal planning,
  opened in full.
- `open_items.md`, with the remaining grams of each row computed from the diary as the
  "Opened perishables" section of `CLAUDE.md` prescribes: `pt meals` from that row's
  opening date, which can be older than the 28 days below.
- Usual foods, the 28 days up to today: `pt meals --from <today - 27 days> --to <today>
  --json`. Leave out every `kind: "quick"` entry: quick entries are estimates and carry
  no product id. Leave out too every food whose `food_id` is the `yazio_id` of a
  supplement: it enters the plan only as a due supplement, never a second time as a food.
- Rest-day goals: `pt goals --date D --json` (kcal, protein, carbs, fat). When the goals
  document gives a different rest-day kcal, say so and ask which one holds: a YAZIO goal
  already raised for the ride would count the ride twice.
- On a ride day only, the goals document's ride-day kcal rule and the person's recent
  rides: `pt activities --from <today - 27 days> --json`. Keep the cycling activities of
  the same kind as the scheduled session (outdoor rides for an outdoor session) that have
  `active_kcal`, `distance_km` and `duration_min`. Use `active_kcal`, never `total_kcal`
  (see "Giving diet advice" in `CLAUDE.md`). No such ride in 28 days: widen to 90 days.

Per-unit values of a usual food: each nutrient divided by `amount`, in the entry's `unit`
(`g`, `ml`, or `portion` for recipes with real portions). Per-entry values are rounded to
the unit, so take them from the entry with the largest `amount`; a product `description`
giving values per 100 g wins over the diary (it may be HTML: "Pantry", rule 6, in
`CLAUDE.md`). A due supplement's per-gram values come from its
`yazio_id` the same way; when the 28 days do not hold it, read `pt meals` over 90 days for
it. With no diary entry in 90 days, or no `yazio_id`, its values are unknown: step 4
counts it as 0 kcal and says so, with no label question (a dose weighs a few grams), and
step 6 reads the real totals.

Done when you can state: the remaining budget (goals minus the defined slots, for kcal,
protein, carbs, fat); every usual food with its id, unit and per-unit values; every open
item with remaining grams and use-by; every product at home, `always_home` or with its
grams, the dated ones with their date, and every short one; every due supplement with its `grams`, `slot` and
per-gram values, and every other supplement with why it is not due (month outside
`months`, already in the diary of `D`); every fixed rule that applies to `D` (its weekday,
its empty slots), and which of those hinge on a fact no file or command shows. On a ride
day also: the ride-day rule, the number of rides kept, and two rates from their sums
(not the mean of per-ride ratios, so short rides weigh less): active kcal per km = Σ
`active_kcal` / Σ `distance_km`, active kcal per minute = Σ `active_kcal` / Σ
`duration_min`; the typical start time, the median of their `started_at` times. No ride
in 90 days, or no ride-day rule in the goals document: no rate,
and the ride goal does not apply.

## 3. Ask, once

One message, numbered, these five items:

1. What do you feel like eating?
2. What needs finishing: the rows of `open_items.md` already written out (food, remaining
   grams, use-by), or "nothing open in `open_items.md`", and the dated products (food,
   grams, best-before), plus anything else to finish.
3. New foods at home, and purchases not loaded in Grocy yet, with their grams (or packages
   and grams per package) when they are not always rebought.
4. Will you stop at Coop before these meals?
5. Constraints of the day: time to cook, unusual meal times.

Then, numbered on from 6 with no gap, only the conditional items that apply:

- **Ride day**: is the ride confirmed, and how many km or how long is it planned? Name
  the session as `training_schedule` writes it.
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
confirmed ride with neither km nor time).

## 4. Build and present the plan

- **Foods**: usual foods, products at home (one with grams at most those grams; a short
  one at most what the person said is left), the foods the person named in step 3, and
  catalogue products when answer 4 is yes. A food's YAZIO id is its `food_id` in the
  diary or the `yazio_id` of its product. A **no-id food** has neither: a named food never logged, or a
  catalogue product not yet bought. It enters the plan like the others and the person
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
  enters only as a **variable-weight product**: `variable_weight = 1` in the catalogue,
  sold by actual weight (e.g. "Petto Di Pollo 500 G Ca"). `catalog search` does not show
  that column: read it for those skus with `sqlite3 -readonly <PERSONAL_TRAINER_DB,
  default personal_trainer.db> "SELECT sku, variable_weight FROM catalogue_products
  WHERE sku IN ('<sku>', ...)"`. A variable-weight product takes the standard per-100 g
  values (kcal, protein, carbs, fat) of the matching food in the CREA food
  composition tables ("Giving diet advice", rule 6, in `CLAUDE.md`), in the state it is
  sold (raw chicken breast, not grilled), since the plan's grams are those weighed from
  the package. A prepared variable-weight product (a ready-to-bake pizza, a filled
  pasta) stays out, like every other row without values: its recipe is the maker's, not
  a standard food. A per-100 g bound on a nutrient a row lacks drops that row (the JSON
  counts it in `excluded_without_nutrition`), so look for variable-weight products with
  a search without bounds. A catalogue product that is already a
  usual food or a product takes that food's id. Exit code 1 from either command
  (catalogue never synced): say so and plan without the catalogue.
- **Kcal goal**: when the ride goal applies, the goals document's ride-day rule, with the
  ride's active kcal estimated as planned km × kcal per km, or planned minutes × kcal per
  minute when the person gave only a time. On a ride day where it does not apply (ride
  not confirmed, or no rate), the rest-day goal, and say why.
- **Macro goals when the ride goal applies**: the carb goal rises by bonus / 4 g; protein
  and fat keep the rest-day goals. Recovery from a ride means refilling glycogen;
  the rest-day protein goal already covers repair, and fat burned on the bike is not
  replaced.
- **Around the ride**: the ride starts at the typical start time from step 2, unless the
  person gave another in step 3. By `MEAL_TIMES`, the last empty slot before the start
  gets carbs and little fat and fibre, which digest slowly. The first empty slot
  after the ride gets at least 0.3 g of protein per kg of the person's weight in
  `PROFILE.md`, plus carbs.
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
- **Constraints**: every fixed rule from step 2 that applies to `D`; open items and
  dated products, nearest date first, within the targets; the day's constraints
  from step 3.
- **Opened packages** (rule 1 of "Opened perishables" in `CLAUDE.md`): a food **opens a
  package** when it is a perishable of the kind that section lists, comes in a package,
  is neither a row of `open_items.md` nor named in answer 2 as already open, and the plan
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
    that food (its median `amount` in the 28-day diary, or the plan's portion for a food
    new to the diary), and each of those days still has an empty slot where that portion
    fits within the goals, after the weekday's fixed rules and the other open items.

  When the check fails, change the foods and keep the goals, with one of the alternatives
  of rule 1 (a smaller package, from the catalogue when answer 4 is yes; freezing part;
  another food).
- **Chef level**: a usual dish (one already in the diary) gets only its grams. A new dish
  gets its grams plus one line of preparation, and every cooking fat or condiment it uses
  is an item with its own grams, so the totals count it.

Present one table per planned slot (food, grams; recipes in cooked grams or in portions,
as `meals` shows them), each new dish's preparation line under its table. Mark every
no-id food in its row as one the person will add in the app, and every food with CREA
values as such, naming the CREA food and its per-100 g kcal, protein, carbs and fat.
A supplement's row gives its `dose` next to the grams; when its `slot` names a slot and
it sits in another one, the row says why. Under the tables, one line names the
supplements not due on `D` and why, when there are any.

When the ride goal applies, show the numbers behind it before the totals:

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

When the plan opens a package, show its absorption check before the totals, one row per
package; a part to freeze goes in the "left" column (e.g. `150 + 200 frozen`):

| food | package g | in the plan | left | assumed use-by | following days |
|---|---|---|---|---|---|
| e.g. chicken breast | 500 | 150 | 350 | `D` + 2 (standard for raw meat) | 175 g/day, usual portion 180 g |

Then the day totals, defined slots plus plan, against the goals:

| | kcal | protein g | carbs g | fat g |
|---|---|---|---|---|
| defined slots | | | | |
| plan | | | | |
| day total | | | | |
| goal | | | | |
| difference | | | | |

For each goal the day misses, name it and by how much.

When answer 4 is yes, close with the shopping list, one row per catalogue product in the
plan:

| product | format | price | values |
|---|---|---|---|
| catalogue `name` | package size as the name states it, "not stated" otherwise | `promo_price` (until `promo_to`) when set, else `price`, in EUR | `CREA` when the plan's values come from the CREA tables, empty otherwise |

Under it, say that the list comes from the EasyCoop online warehouse, prices as of
`prices_synced_at`, not from the store's shelf: in the store a product can be missing or priced differently.

Write nothing yet. Done when the person approves the plan; a change request means
rebuild and present again.

## 5. Write

First the foods with a YAZIO id, then the no-id foods: a slot the person fills in the app
first makes `diary write` reject it.

Write `PLAN.json` in the session scratchpad directory, never in the repo, with every food
of the plan that has a YAZIO id, due supplements included (a `product` entry with their
`grams`); its format is in `pt diary write --help`, the grams-or-portions rule for
recipes in "Writing the YAZIO diary" of `CLAUDE.md`. Run `pt diary write PLAN.json --json`, without
`--allow-filled`: the plan fills empty slots only. A plan made only of no-id foods skips
this command.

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
entries of the planned slots whose `entry_id` is not in the `diary write` output. Match
each no-id food to its added entry by slot, and by name when a slot has more than one:

- `kind` `product` or `recipe`: note its `food_id`. When `amount` differs from the
  planned quantity, fix the entry as "Writing the YAZIO diary" in `CLAUDE.md` says (delete,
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
goals with the step 4 table (rows: day total, goal, difference), flagging an incomplete
day. When the ride goal applies, the kcal and carb goals are those from step 4, not the
YAZIO goals `intake` prints. Correcting the plan after the ride with its real active kcal is not part of this
skill. Then remind the person to log out of YAZIO and back in on the iPhone to see the new
entries (see "Giving diet advice", rule 7, in `CLAUDE.md`).

## 7. Update the clone's files

These files (git-ignored) and the Grocy pantry belong to the person; the session's answers decide every
change. Ask, in one message, only what applies:

- For each package the written plan opens: what the label says about keeping after
  opening and the printed date, plus the grams in the package when step 4 did not get
  them from the person. A package not at home yet (a catalogue product still to buy)
  gets no label question.
- For each existing `open_items.md` row whose remaining grams reach 0 with the written
  plan, or that answer 2 said was thrown away: is it finished?
- For each food the person named at home this session (answer 3 or later, short products
  included), what rules 2 to 4 of "Pantry" in `CLAUDE.md` need and the session did not
  give: the grams (or packages and grams per package) and, for a perishable, the printed
  date, when the diary or the YAZIO product does not give them; for a food Grocy lacks,
  where it is kept when unsure, and whether it is always rebought or shared with the
  household (`always_home`).
- For each preference you cannot place as stable or momentary (see below): does it hold
  always or only today?

Then apply the answers:

- **Opened packages** (rule 2 of "Opened perishables" in `CLAUDE.md`): the use-by comes
  from the label as that rule says; a package not at home yet takes the cautious
  standard value of step 4. When the label's grams or use-by differ from those of step
  4, run the absorption check again. When it fails, say so and propose freezing part if
  the food freezes well; otherwise tell the person how many grams are at risk and let
  them decide. Then add one row per package to the table of `open_items.md` (when the
  file is missing, create it with the columns Food, Starting g, Opened, Use by, Note):
  Food is the product name as `meals` shows it, so remaining grams can be matched to
  diary entries; Starting g is the package grams minus any part to freeze; Opened is
  `D`; Note is where the keeping time came from (e.g. "label: 3 days", "standard: 2
  days, label not read yet") and the grams frozen.
- **Finished rows**: remove a row the person confirms finished or thrown away.
- **Pantry** ("Pantry" in `CLAUDE.md`), for what the person said at any point of the
  session, with the `pt grocy` commands of its rules:
  - a food at home that Grocy lacks: `grocy product add` (rule 2), name as the person
    calls it, `--yazio` and `--yazio-id` from the diary (for a no-id food, the `food_id`
    read in step 5), `--always-home` for a food always rebought or shared; then its grams
    as a purchase;
  - a purchase: `grocy stock add` (rule 3);
  - a count, a short product's answer, or a food finished or thrown away (0 g):
    `grocy stock set` (rule 4). When `D` is today, the written plan's portions of that
    food are in today's diary and not eaten yet: subtract them from the counted grams;
  - a product without `yazio_id` that the plan used with a diary food: `grocy product
    update` with its `yazio` and `yazio_id` (rule 5).

  A product at 0 g stays in Grocy. A command that exits with code 2 wrote nothing: fix
  the input it names and run it again.
- **Supplements**: a supplement the person logged in the app in step 5 gets, in its
  `supplements` entry, `yazio` (the name `meals` shows), `yazio_id` (the `food_id` read
  in step 5) and `grams` (the `amount` of that entry), so the next plan writes it with
  `diary write`. Its other fields stay as they are.
- **Memories**: a **stable preference** stated during the session becomes a memory of the
  clone: a general rule or a lasting correction (a portion too small, a food they never
  eat, how they like a dish cooked), the same kind as the food memories read in step 2. A
  **momentary preference** stays in this session: today's craving, what is at home today,
  today's time to cook. Save as Claude Code's memory instructions say, updating the memory
  that already covers it rather than adding a second one.

Close with what changed: rows added to or removed from `open_items.md`; Grocy products
created (name, id, location, `always_home`); grams loaded with `stock add` and grams
recounted with `stock set`, per product; YAZIO ids given to products; supplements given
their YAZIO product; memories saved or updated; or "nothing to update". Done when every
opened package has its row, every confirmed finished row is gone, every food the person
named at home is a Grocy product with its grams (or `always_home`), every count,
purchase and finished food of the session is in Grocy, every supplement logged in step 5
has its `yazio_id` and `grams`, every stable preference is saved, and the person has
seen that list.
