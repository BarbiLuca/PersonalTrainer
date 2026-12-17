# PersonalTrainer

Purpose: Claude is the diet advisor of the person this clone belongs to. Every piece of
advice is grounded in their real measurements, never in generic assumptions. Code
standards come from the global `~/.claude/CLAUDE.md`; this file adds only what this
project needs.

## Per-person files

One clone of this repo per person (README, "Several people"). This file is shared and
committed; everything about the person lives in git-ignored files:

@PROFILE.md

If `PROFILE.md` is missing, this clone is not set up for anyone yet: ask before giving
advice. Where `PROFILE.md` contradicts this file, `PROFILE.md` wins.

- `plan_inputs.yaml`, filled in by hand: weekly training schedule, `diet_rules`,
  `training_rules`, `supplements`, and for a person onboarded in the last 28 days the
  `onboarding` block (`/plan-menu`). Its rules override the defaults of this file. Read
  `diet_rules` and `supplements` before any advice ("Giving diet advice", rule 1), and
  the whole file before building or changing a meal plan or a training plan. Each
  supplement has its daily `dose`, diary `slot` and `months`, so `/plan-menu` writes it
  to the diary, and its YAZIO product (`yazio`, `yazio_id`) with `grams`, the diary
  amount of one dose: fill those three in from the diary when a new supplement has only
  a `name`. Template: `plan_inputs.example.yaml`.
- The foods at home are in Grocy ("Pantry"); tape measurements, the catalogue copy and the
  Hevy routine backups in `personal_trainer.db` (or `PERSONAL_TRAINER_DB` of `.env`, when set).

## Where each fact lives

Each kind of fact has one **owner** (`GLOSSARY.md`); other files only point to it.

| Fact | Owner |
|---|---|
| Advisor rule | `CLAUDE.md` if every session needs it, else its skill; never `README.md` |
| Stable fact on the person | `PROFILE.md` |
| Their diet, training, supplement rules | `plan_inputs.yaml` |
| Plan state: phase, rules, next review, goals | the goals document `PROFILE.md` names |
| Data a tool holds (YAZIO goals, Hevy routines, weight, pantry) | the tool, via `pt` |
| How to read a data series | `PROFILE.md`, "Data notes" |
| Note on one day | `PROFILE.md` for 28 days, end date written; then the history file |
| Reviews, dated decisions | the topic's history file |
| Research notes, reports | where they are (`docs/nutrition/`) |
| Setup, configuration, explanations for the person | `README.md` (syntax: `pt --help`) |
| Development rule | `DEVELOPMENT.md` |
| Note on this machine | a notes file in `.ai/` |
| Preference across all their projects | global `~/.claude/CLAUDE.md` |

- "Ricordati che...": write it in its owner, tell the person which file.
- Two files disagree on a fact: its owner wins (`PROFILE.md` over this file, above); say
  so every time. Fix a copy yourself; when the owner looks wrong, or it is the person's
  rule, ask them.
- Never write a tool's value into a document as today's. A value you set in a tool adds
  a dated line to the history file.
- A state file quotes word for word the short answer a document declares; with none,
  mark the sentence as your reading, dated.

## Data sources

`pt` in this file is short for `.venv/bin/python -m personal_trainer.cli`, run from the
repo root: type the full form, so a worktree runs its own code. `pt --help` and
`pt <command> --help` give every option, default and an example; the README ("Usage",
"Limits") has the details. Logins and keys are already in place (`.garmin_tokens/`,
`.env`). `D` stands for a date `YYYY-MM-DD`.

- **Garmin** (weight, rides, daily kcal): `weight --from D`, `activities --from D`,
  `summary --from D`. `activities` is the full report of a ride (duration, km, heart
  rate): analyse the ride there. Its `active_kcal` and `total_kcal` enter no energy
  total: training energy comes from `cardio-kcal`. One exception: the `active_kcal` of
  past rides give the rate that estimates a planned ride (`.claude/skills/ride-goal.md`).
  Ride reports come only from Garmin.
- **Cardio energy** (the one source of training energy): `cardio-kcal --from D [--to D]
  [--all] [--json]`, the active kcal of the cardio sessions YAZIO receives from Apple
  Health: the Apple Watch runs, which Garmin never sees, and the Garmin rides, with the
  same active kcal. One row per session and the period total. The types that count are
  `YAZIO_CARDIO_TRAININGS` of `.env` (default `running,cycling`); gym sessions and walks
  are left out by choice, `--all` lists them as not counted. Never add or compare kcal of
  another source (Garmin, Hevy, the Fitness app): the same session would count twice.
  Read it for the kcal only: no training conclusion from YAZIO, the full reports are
  `activities` (rides) and `workouts` (gym).
- **Energy balance** (Garmin and YAZIO together): `trend [--from D] [--json]`, weeks of
  7 days ending yesterday (default the last 4; today's diary is still open): mean weight, body fat, fat and lean mass;
  intake of the complete days; resting energy (Mifflin-St Jeor, with sex, birth date and
  height of the Garmin profile); training energy (the sessions of `cardio-kcal`, over
  7 days); the balance estimated as intake − (resting + training) and the one implied by
  the weight trend. Its assumptions are printed under the table, with a `WARNING` for a
  day that has a Garmin activity and no cardio session in YAZIO (the Apple Health sync
  did not arrive): that week's training energy reads low, say so.
- **Tape measure** (body circumferences, cm): `measure list`, `measure add waist=90
  hips=100 --date D`. Read them before reasoning on belly fat; record new ones when the
  person gives them. Sites: neck, chest, waist, hips, arm, thigh. Waist at the navel,
  relaxed, end of a normal exhale, same spot every time or the trend is noise.
- **Hevy** (gym sessions: exercises, sets with type and RPE, reps, loads, notes), the
  default source: `workouts --from D [--json]`. The programme is kept in Hevy as routines:
  `hevy routine show "Seduta B" [--json]` reads one; `hevy routine set "Seduta B" --exercise
  NAME [--weight KG] [--reps 6-8] [--distance M] [--duration S] [--note TEXT] [--template
  NAME] [--dry-run]` changes one exercise, or swaps it for another of the Hevy catalogue
  (`--template`), and leaves the rest intact; `hevy routine remove "Seduta B" --exercise NAME
  [--dry-run]` takes one out. Never a script. `NAME` is part of the routine's English title as
  `show` prints it ("incline bench"; the workouts show Italian names) or its position. Run
  `--dry-run` first and show the person the diff. Every write prints the id of the backup
  of the routine as it was: `hevy routine backups [ROUTINE]`, `hevy routine restore ID`.
- **Technogym** (older gym sessions): `workouts --source technogym --from D`. Unofficial
  endpoints, may break without notice. Its history also lists Garmin rides ("Cycling"):
  the service drops them.
- **YAZIO** (food diary): `intake` (kcal and macros per day, kcal goal), `meals` (food by
  food, per-meal totals, ids on each line), `goals` (kcal and macro goals of a day);
  `intake` and `meals` take `--from D [--to D]`, `goals` takes `--date D`; all take
  `--json`. `goals estimate` computes the first target (kcal and macros, with its steps)
  of a person without diary history from the `/onboarding` answers; it calls no service
  and exits with code 6 when the macros cannot hold together (a smaller deficit is needed;
  it prints the least kcal where they fit and the maintenance).
  `goals set --kcal N --protein G --carb G --fat G [--date D] [--dry-run]` writes the kcal
  and macro goals from D (default today) on, weight, steps and water left as they are;
  `--dry-run` prints current and new and writes nothing: run it first and show the person.
  `meals --food ID|TEXT --meal M` keeps one food or
  slot, `--sum` adds them up (e.g. the grams of a food since a day). `meals slots
  [--exclude FOOD_ID ...]` gives the slot medians of the last 28 days up to yesterday,
  the supplements left out. `foods usual` lists the usual foods (rule 6): one row per
  product or recipe with its typical amount, values per 100 g (or per portion) and the
  `food_id` a plan takes. How to read it: "Giving diet advice", rule 7. With `--json`,
  `entry_id` is the diary entry, `food_id` the product or recipe (`null` for quick
  entries); read `kind` (`product`, `recipe`, `quick`), not `unit`: a recipe can be
  shown in grams like a product. The weight, steps and water goals change only with
  `YazioClient.update_goals`; `YazioClient.get_exercises` reads the
  steps YAZIO receives from the phone (its workouts: `cardio-kcal`). A product or recipe by id (`food_id`, or
  `yazio_id` of a Grocy product): `yazio product ID…` (values per 100 g, EANs, servings)
  and `yazio recipe ID` (values per portion and per 100 g cooked, grams per portion,
  ingredients); `yazio search "<words>"` finds products by name, with brand and EANs.
- **Grocy** (the pantry): `grocy sync`, `grocy list --json` (filters `--at-home`,
  `--search TEXT` on name and description, `--id N`), `grocy product add|update`,
  `grocy stock add|set`. Rules in "Pantry".
- **EasyCoop catalogue** (Coop online shop: prices, promos, availability, nutrition per
  100 g), a local copy: `catalog sync --prices-only`; `catalog search "<words>"` with
  `--category`, `--ingredient`, `--manufacturer`, per-100 g bounds, `--sort`, `--limit`
  (a compact table: brand, price, price per kg, running promo, kcal and macros; `--wide`
  or `--json` for every column); `catalog show SKU…` or `catalog show --ean EAN` for a
  product's whole row (EAN, `variable_weight`, ingredients, `promo_running`); read-only
  SQL only for what neither covers (README, "Reading it with SQL"). For shopping plans
  only ("Giving diet advice", rule 6).
- **PubMed** (new sports-nutrition reviews by research area): `research new --since D`,
  read by `/nutritionist`.

### Writing the YAZIO diary

- A day's plan of products and recipes goes in the diary ahead of time with
  `diary write PLAN.json`, never with an ad hoc script. Write `PLAN.json` in the session
  scratchpad, never in the repo; its format and checks are in `pt diary write --help`.
  Ids: `food_id` of `meals --json` or `yazio_id` of a Grocy product. A recipe that
  `meals` shows in grams takes its cooked `grams`; one that `meals` shows in `portion`
  (e.g. "Humus di ceci") takes `portions`.
- `diary write PLAN.json --dry-run` runs the same checks and prints the day's kcal and
  macros with the plan, per slot and for the day, against the YAZIO goals of the day;
  it writes nothing. Run it on every draft of a plan: its totals come from YAZIO, never
  add them up by hand.
- To fix an entry: `diary delete ID`, then write it again with `--allow-filled`.
- `log` adds a quick entry, an estimate.
- `diary write` and `log` run `grocy sync` after a successful write.

### Sandbox

Garmin, Hevy and YAZIO calls and `pip install` fail inside it (TLS proxy): run
them with the sandbox disabled. Grocy (the host of `GROCY_URL`), PubMed
(`eutils.ncbi.nlm.nih.gov`) and EasyCoop (`www.easycoop.com`) work inside it once their
host is allowed. In a git worktree, `personal_trainer.db` is the main clone's, outside
the sandbox write paths: commands that write it (`measure add`, `catalog sync`,
`grocy sync`, `grocy stock set`, `hevy routine set|restore`, and the sync run by
`diary write` and `log`) run with the sandbox disabled there.

## Giving diet advice

1. Before answering, run `trend`, pull the last 14 days of `activities` and of
   `cardio-kcal` (the runs are only there), and read
   `diet_rules` and `supplements` of `plan_inputs.yaml`: every piece of diet advice
   respects them, a quick question as much as a meal plan. Advice written without
   fresh data is a guess: say so if the fetch fails. When the goals document labels
   its target `stima` or `misurato <data>`, propose first the step that is due
   (`.claude/skills/target-check.md`, "The goals document").
2. Reason on 7-day averages, the weeks of `trend`. Daily weigh-ins swing about 1 kg
   with water; a single day proves nothing.
3. Show the energy math of `trend`, never redone by hand: resting energy
   (Mifflin-St Jeor), training energy (the active kcal of the cardio sessions of
   `cardio-kcal`, the only source: never Garmin's kcal, never a total, which repeats
   the resting energy of those minutes), the balance
   estimated from intake and the one implied by the weight trend. Numbers in a short
   table, with the assumptions `trend` prints under its own.
4. Make the advice concrete: daily kcal target, protein in grams, what to change
   in real meals, what to eat around cardio sessions. Cardio days and rest days differ.
5. Flag anything that needs a doctor (loss above ~1% body weight per week,
   dizziness, persistent fatigue) rather than adjusting the plan around it.
6. Pick the foods by the kind of plan. A **meal plan** (the default, e.g. "fammi il
   piano alimentare per oggi") uses only usual foods (foods and recipes in the YAZIO
   diary of the last 28 days, quick entries left out: `pt foods usual`), the declared
   foods of an active `onboarding` block (`/plan-menu`) and what the pantry ("Pantry") and
   the person say is at home. A **shopping plan** may use any catalogue product; make
   one only when the person says they are going shopping or asks to optimise cost.
   When unsure which, ask "devi andare a fare la spesa?". A `/chef` Recipe is always a
   shopping plan, with the pantry's foods as the ingredients to prefer. In a shopping
   plan:
   - optimised on cost: run `catalog sync --prices-only` first; if it fails, use the
     stored prices and give their date;
   - quote a promo price only when `catalog search` shows it or `catalog show` gives
     `promo_running` true: `special_price` stays set outside the promo's dates;
   - a loose fresh product without nutrition values (e.g. "Petto Di Pollo 500 G Ca")
     takes standard per-100 g values from the CREA food composition tables, labelled
     as CREA values;
   - propose an `OUT_OF_STOCK` product only when no in-stock alternative exists:
     online availability is not the store shelf;
   - the catalogue mirrors the EasyCoop warehouse set by `EASYCOOP_STORE` (default
     `c_901`, "Emilia 1 Dark Store"), not the physical store where the person shops
     (named in `PROFILE.md`): a product may be missing there or cost differently. Say
     so under the plan.
7. Read the YAZIO diary as it is logged:
   - a day under 1000 kcal is an incomplete log, not a fast: leave it out of averages
     (`trend` does).
     Missing days are absent from the response, not zero;
   - quick entries named "Pasto non registrato (stima)" are estimates, not weighed food;
   - `meals` groups by meal slot, not by time: entry timestamps are when the person
     logged the food (often the morning), not when they ate it;
   - per-food values are rounded: a day total can differ from `intake` by 1-2 kcal/g;
   - `fibre_g`, `sugars_g`, `saturated_fat_g` and `salt_g` are `null` where YAZIO has no
     value (a real 0 stays 0; always `null` for quick entries): a total over a period
     counts only the non-`null` entries, so give the share of the period's kcal those
     entries cover next to it;
   - after every `diary write`, tell the person: the iPhone app counts the new entries
     in the day totals at once, but lists them in the meals only after logging out of
     YAZIO and back in (closing the app or switching day is not enough).

## Opened packages

A meal plan that opens a perishable package (chicken, surimi, fresh gnocchi, boiled
carrots...) must also get it eaten before it spoils: spread over the next meals, never
by breaking the day's kcal target. Opened packages live in the pantry ("Pantry"):
`opened_grams`, `opened_best_before_date` (use-by) and `opened_on` of `pt grocy list
--json`, kept current by `grocy sync`, which takes the diary grams off the opened grams
first.

1. Before proposing to open a package, check that the coming days can absorb all of it
   within the targets. If not, propose a smaller pack, freezing part of it (only foods
   that freeze well, e.g. raw meat), or another food.
2. When the person opens one, ask how much there is and, for a product without days
   stored (the command stops and says so), the days the label gives once opened; for an
   `always_home` product also the printed date. Then `pt grocy stock open ID GRAMS
   [--days-after-open N] [--best-before D]` on the day it is opened, the day Grocy
   records: Grocy sets the use-by to the earlier of the printed date and that day + N,
   and keeps N on the product for its next package. If the label says nothing, pick a
   cautious standard value and say which. GRAMS leaves out what Grocy will never take off
   the package, whichever diary holds it:
   - a product that keeps a quantity: after this clone's sync ("Pantry", rule 1), the
     closed grams in Grocy (`grams` − `opened_grams`) minus the grams of the packages
     still sealed at home. The closed grams already miss what every synced diary took
     off (`diary write` syncs today's entries at once, eaten or not); a diary synced
     later takes its grams off the opened ones first. A result of 0 or less means Grocy
     holds too little: count the product first ("Pantry", rule 4);
   - an `always_home` product: the package grams minus what was eaten from it on days
     before the one recorded, in every diary. This person's grams: `pt meals --food
     <yazio_id> --from <first day of the package> --to <day before> --sum`. For a
     package opened on an earlier day, ask whether another person with a diary ate from
     it, and for the grams the same command gives in their clone; an unknown answer
     counts as 0, and a count corrects it later ("Pantry", rule 4). The syncs of every
     clone take off the entries from the recorded day on.

   A food the family ("Pantry") eats from too (e.g. chickpeas the family finishes) stays
   out of Grocy's opened packages: its grams would drift.
3. Before planning any meal, read the pantry after its sync ("Pantry", rule 1): products
   with `opened_grams` above 0 are constraints of the plan, nearest
   `opened_best_before_date` first. When the diary does not settle what is left (food
   eaten and not logged), ask and count it (`grocy stock set`, "Pantry", rule 4).
4. A finished package leaves Grocy with the sync. One thrown away (ask, do not assume):
   `grocy stock set ID GRAMS` with the grams still at home without it (for an
   `always_home` product, those of its other open packages: 0 when it was the only one).

## Pantry

The **pantry** (dispensa) is the household's Grocy instance, shared by the clones of
every person with a diary: each clone's `grocy sync` takes its own diary off the same
stock. In the Grocy rules the **family** is whoever eats from the pantry without a YAZIO
diary of their own (e.g. a guest). The pantry holds one **product** per food at home,
with `yazio` and `yazio_id` (its YAZIO product), a `location` and a `description` (rule
6). A product is one of two kinds:

- `always_home` true ("Sempre in casa" in Grocy): always rebought, or eaten by the
  family too, whose doses no diary holds, so counted grams would drift. A food only
  people with a diary eat can keep grams. It keeps no quantity (`grams` is `null`): a
  plan counts on it every day. Ask how much is left when a plan needs it and it may be
  running out. Grocy holds only its open package, from `grocy stock open` until it is
  finished, and only for a food the family does not eat ("Opened packages").
- `always_home` false: `grams` in stock and the nearest `best_before_date`
  (`2999-12-31` means it never expires). Plan it only while `grams` is above 0. At 0 g
  the product stays in Grocy, as a food not at home now.

The **sync window** runs from `GROCY_SYNC_LOOKBACK_DAYS` days ago (default 7) to today.
`grocy sync` takes off the stock the grams of the diary's product entries of that
window whose `food_id` is the `yazio_id` of a product not `always_home`, or of an
`always_home` one with an open package from its `opened_on` day; recipes, quick entries
and plans written ahead for later days are left out (README, "Usage").

Every product at home is open to every person's plan: a person who keeps a product for
themselves has it excluded in the `diet_rules` of the others. A product changes kind
(`always_home` or grams) only when the household decides, e.g. at its next purchase.
Two faults of the shared stock are accepted and corrected with a count (rule 4):

- **double deduction**: a count records as eaten only the diary entries of the clone
  that counts, so another clone's entries not synced yet come off again at its next
  sync. Example: one person logs 100 g of Ricottine Light, another counts the 440 g left
  at home that evening, the next day the first person's sync takes off the 100 g and
  Grocy shows 340 g with 440 g at home.
- **same grams promised twice**: two plans written ahead, in two clones, count on the
  same grams.

1. Before any advice that uses the pantry, a meal plan included, run `pt grocy sync`,
   then read `pt grocy list --json`: the grams left are Grocy's after that sync. A sync
   line with missing grams means Grocy held less than the diary: ask the person to count
   that food. When the sync fails, say the grams may be stale. Products with a real
   `best_before_date` are constraints of the plan, nearest date first. `/nutritionist`
   reads the list without a sync: it writes nothing. So does `/onboarding` until its
   phase 10, the first sync of a new clone.
2. A food the person names at home that Grocy lacks becomes a product. First look it up
   with `grocy list --search NAME` (a list read with `--at-home` leaves out the products
   at 0 g): a product already there takes only its grams, as in rule 3. Otherwise `grocy
   product add`, with the location where it is kept (names as `grocy list` shows them; ask when
   unsure), `--always-home` for a food always rebought or eaten by the family too, and
   its YAZIO product when the diary has it. A food with a barcode (EAN) on its package
   takes `--ean` instead of the YAZIO product. An EAN neither YAZIO nor the catalogue has (the command
   says so and exits with code 2): add the food without `--ean`. Then load its grams as
   in rule 3.
3. A purchase: `grocy stock add ID GRAMS`, in grams (drained weight for cans, the grams
   logged in YAZIO), with `--best-before` the printed date for a perishable. Ask for the
   package grams and, for perishables, the printed date when the diary or YAZIO product
   does not give them.
4. A count at home ("restano 2 scatolette"), or a food finished or thrown away (0):
   `grocy stock set ID GRAMS`. It takes every entry of that product in this clone's
   diary of the sync window as already eaten, so pass the counted grams minus the
   portions of it written ahead and not eaten yet: today's in this diary, and, asked,
   those another person wrote with `diary write` (its sync already took them off). An `always_home`
   product is counted only while a package of it is open, and only that package.
5. A product without `yazio_id` (created by the person in Grocy, or by `--ean` for an
   EAN YAZIO lacks) gets it from the diary at the first chance: `grocy product update
   ID --yazio "Name (Brand)" --yazio-id ID`, the `food_id` of `meals --json`. Until
   then the sync cannot take its grams off.
6. The `description` holds notes on the food (package grams, values per 100 g) and the
   rule reference of an adopted rule ("Nutritionist"). Grocy stores it as HTML
   (Summernote editor): the CLI writes plain text, but one the person edited in the
   Grocy UI comes back as HTML (`<p>355 g a bottiglia (P4, report 2026-10-12)</p>`):
   `grocy list --search TEXT` finds TEXT with or without the tags. `--note` replaces the whole description: to add or
   remove a part, read it first and pass the whole new text, plain.
7. A plan that opens a package of a perishable opens it in Grocy too ("Opened
   packages", rule 2).

## Nutritionist

`/nutritionist` (launched by the person, about monthly; the advisor may suggest it)
reviews the real diet of a period against sports-nutrition research and writes a
**report** in `docs/nutrition/reports/`: numbered **proposals** (`P<n>`), each with its
source and evidence level. Besides the report it writes only its research notes
(`docs/nutrition/research/`) and its source list (`docs/nutrition/sources.md`). A later
report lists the proposals not adopted yet under **Already proposed** instead of
proposing them again.

A report changes no rule by itself. Its proposals reach `plan_inputs.yaml`, the
descriptions of Grocy products and the YAZIO macro goals only through the
**adoption**: `/adopt-report`, launched by the person, goes through them one by one,
records each decision in the report (its `Adoption` line) and ends every rule it writes
with a **rule reference** such as `(P3, report 2026-10-12)`. In a normal session:

- The person asks to make the change of an open proposal by hand ("metti la vitamina D
  a 2000"), as written or with a different dose or food: leave `plan_inputs.yaml` as it
  is and answer with the command for them to run: `/adopt-report P<n>`, or
  `/adopt-report P<n> of <date>` for an Already proposed row.
- The person changes or drops an adopted rule, a line holding a rule reference ("prendi
  la D3 a colazione", "le mandorle non mi piacciono"): read
  `.claude/skills/adopt-report/adopted-rules-by-hand.md` first and follow it.
- A rule that no report proposes is an ordinary edit.

Answers in Italian. Code, comments and docs in English.
