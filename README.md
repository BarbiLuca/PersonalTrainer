# PersonalTrainer

A command-line tool that pulls one person's health, training and food data from several
services into one place, plus a set of instructions (`CLAUDE.md`) that turn
[Claude Code](https://claude.com/claude-code) into a diet and training advisor reasoning on
those real numbers instead of on generic assumptions.

It is a personal project, not a product: it was built for one person's devices and habits,
and several of the services it reads have no public API. Read "Limits" before relying on it.

## How it works

There are two layers.

1. **The CLI** (`personal_trainer/`) fetches data and prints it as a table or as JSON. It
   is plain Python: you can use it on its own, without any AI assistant.
2. **The advisor** is Claude Code started in the repo folder. Claude Code reads
   `CLAUDE.md` automatically. That file tells it which CLI commands exist, how to read
   their output (e.g. the weekly averages and energy balance of `trend`, active kcal
   only for exercise energy), and how to give diet advice. `CLAUDE.md` then
   imports `PROFILE.md`, a file you write about yourself, so the advice is about you.

A typical session: you ask Claude Code "how is my deficit going?", it runs `trend`
(weekly weight, intake and energy balance) and `activities`, shows the energy math in a
table, and answers. It can also write a planned day of meals into your YAZIO diary: type
`/plan-menu domani` (or `oggi`, a weekday, a date) and Claude Code plans the empty meals
of that day and writes them after your ok. Afterwards it records in the Grocy pantry the
packages the plan opens and the foods you say you have at home (new products, purchases
and recounts, in grams); the lasting preferences you mention become rules in `diet_rules`
of `plan_inputs.yaml`. About once a month, `/nutritionist` (optionally
with a period, `YYYY-MM-DD YYYY-MM-DD`; empty means the 28 days ending yesterday)
reviews your real diet against sports-nutrition research and writes a report: numbered
proposals, each with its source and evidence level, in `docs/nutrition/reports/`. From
the second run on it also checks the reviews that entered PubMed since the last report
(`research new`), and lists the proposals you have not adopted yet under "Already
proposed" with fresh numbers instead of proposing them again. It changes nothing else.
After reading a new report, type `/adopt-report` (or `/adopt-report P3` for one
proposal): the advisor goes through the open proposals one by one, you adopt (as written
or with changes), decline or leave open each one, and it turns the adopted ones into
rules in `plan_inputs.yaml`, each ending with a reference to its proposal, and records
every decision in the report. Run it again when an open proposal becomes decidable (e.g.
the blood test it waited for is done). This is the only way a proposal becomes a rule:
asked to make a proposal's change by hand, the advisor points you to `/adopt-report`.
Once adopted, a rule changes by hand: ask in a normal session (e.g. another dose), and
the advisor rewrites the rule, keeps its reference, and records the change with its date
in the proposal's `Adoption` line.

Ask for a dish to cook ("fammi una ricetta col branzino per cena") and Claude Code loads
`/chef` (you can also type it): it proposes a Recipe for that day and meal from the
pantry and the EasyCoop catalogue, has two subagents check it in parallel (technique and
health claims; the portion against what is left of the day's goals), and after your ok
writes it to the YAZIO diary, stores it as a Grocy recipe and creates the new
ingredients in Grocy from their EAN. A question on technique alone ("a che temperatura
cuocio il branzino?") gets a direct answer instead.

When you sound discouraged by your results, worn down by the diet, guilty after a lapse
or ready to quit or to cut harder ("la bilancia non si muove", "non ne posso più"),
Claude Code loads `/mental-coach` (you can also type it). It screens first for what
needs a doctor or a helpline, then reads your data, tells you whether the numbers show a
real slowdown or water masking the loss, works the moment with techniques from
behaviour-change research (sources and evidence levels in
`.claude/skills/mental-coach/evidence.md`) and ends on one if-then plan in your words. It
never changes your kcal: a diet change it finds worth weighing goes on the agenda of the
monthly review. Each session is logged in `docs/coaching/log.md`.

The repo holds only code and shared instructions. Everything about the person lives in
git-ignored files that you create (see "Your personal files").

| Source | What it provides | API |
|---|---|---|
| Garmin Connect | Weigh-ins (smart scale), activities (rides, runs), daily summaries, sleep; sex, birth date and height of the profile | Unofficial, via [`garminconnect`](https://pypi.org/project/garminconnect/) |
| Hevy | Gym sessions: exercises, sets, reps, loads; routines | Official, needs Hevy Pro |
| Technogym (mywellness) | Gym sessions, legacy history | Unofficial web-app endpoints |
| YAZIO | Food diary: kcal and macros per day and per food, in-app goals; writes diary entries; searches the food database by name; the workouts it receives from Apple Health, read for the active kcal of cardio | Unofficial mobile-app endpoints |
| EasyCoop (Coop Alleanza 3.0) | Food catalogue: prices, promos, stock, raw nutrition labels | Public but undocumented GraphQL |
| PubMed (NCBI E-utilities) | New sports-nutrition reviews and position stands, by research area | Official, free; key optional |
| Grocy | The household pantry: products, grams in stock, best-before dates; the grams follow the YAZIO diary through `grocy sync` | Official REST API of a self-hosted instance |
| Local SQLite | Body circumferences taken with a tape measure; the catalogue copy; the diary entries already taken off the Grocy stock (`grocy_consumed`); the Hevy routine backups (`hevy_routine_backups`) | — |

You do not need every service. Each command only needs the credentials of its own source:
with only Garmin and YAZIO set, `weight`, `activities` and `intake` work and `workouts`
stops with a clear "HEVY_API_KEY must be set in .env" error.

## Setup

Requires Python 3.12+.

```sh
git clone <repo-url> PersonalTrainer && cd PersonalTrainer
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'      # runtime deps + pytest and mypy, versions in pyproject.toml
.venv/bin/python -m pytest -q          # offline, checks the install
cp .env.example .env                   # then fill in the keys below
cp plan_inputs.example.yaml plan_inputs.yaml
.venv/bin/python -m personal_trainer.cli login   # Garmin, once
```

### Keys to set in `.env`

`.env` is git-ignored and is read from the repo folder, whatever directory you run the
command from. Values are stored in plain text: keep the file private.

| Variable | Required for | Where it comes from |
|---|---|---|
| `GARMIN_LOGIN`, `GARMIN_PASSWORD` | `login`, `weight`, `activities`, `summary`, `sleep` | Your Garmin Connect email and password. The password is used only by `login`: after it, you can delete it from `.env` |
| `GARMIN_TOKENSTORE` | Optional, default `.garmin_tokens` | Folder where `login` saves the Garmin session |
| `HEVY_API_KEY` | `workouts` (default source), `hevy routine` | An API key generated in the developer settings of your Hevy account; needs a Hevy Pro subscription |
| `TECHNOGYM_LOGIN`, `TECHNOGYM_PASSWORD` | `workouts --source technogym` | Your Technogym / mywellness account |
| `YAZIO_LOGIN`, `YAZIO_PASSWORD` | `intake`, `meals`, `goals`, `log`, `diary`, `yazio search\|product\|recipe`, `grocy product add --ean` | Your YAZIO email and password. Accounts created only through "Sign in with Apple/Google" have not been tried |
| `YAZIO_SEARCH_SEX`, `YAZIO_SEARCH_COUNTRIES` | `yazio search`, `grocy product add --ean` | Sent with every product search; YAZIO rejects a search without them. `male` or `female` (yours; any other value is a configuration error; its effect on the results is not verified), and a country code such as `IT`, which decides the languages returned (`IT` gives a mix, e.g. Italian and German for "zucchine"; `DE` only German) |
| `YAZIO_CARDIO_TRAININGS` | Optional, for `cardio-kcal` and `trend`; default `running,cycling` | The YAZIO workout names whose active kcal count as training energy, separated by commas, spelled as `cardio-kcal --all` shows them (e.g. add `walking`). Gym sessions and walks are left out of the default by choice |
| `YAZIO_SEARCH_LOCALES` | Optional, for `yazio search` and `grocy product add --ean`; e.g. `it_IT` | Sent with the search when set; with `IT` as country it did not change the products returned (checked 2026-10-18) |
| `NCBI_API_KEY` | Optional, for `research new` | An NCBI account API key (account settings on ncbi.nlm.nih.gov). It raises PubMed's limit from 3 to 10 requests per second; without it the command works, just paced slower |
| `GROCY_URL`, `GROCY_API_KEY` | `grocy` | The address of your Grocy instance, without `/api` (e.g. `https://grocy.example.com`), and an API key created in its "Manage API keys" page |
| `GROCY_SYNC_LOOKBACK_DAYS` | Optional, default 7; a whole number above 0 | How many days of the YAZIO diary the pantry sync will read back |
| `PERSONAL_TRAINER_DB` | Optional, default `personal_trainer.db` | SQLite file for tape measurements, the catalogue copy and the Hevy routine backups |
| `EASYCOOP_BASE_URL`, `EASYCOOP_STORE` | Optional, default `https://www.easycoop.com` and `c_901` | See "Limits": `c_901` is a warehouse in Emilia |
| `EASYCOOP_PAGE_SIZE` | Optional, default 100; 1-500 (above 500 the API silently returns nothing) | — |
| `EASYCOOP_PRICES_PAGE_SIZE` | Optional, page size of `catalog sync --prices-only`, default 500; 1-500 | — |
| `EASYCOOP_REQUEST_DELAY_S` | Optional, pause between catalogue requests, default 1.0 | — |

Notes on the first login:

- `login` prints a few `returned 429` lines while the library tries login strategies that
  Garmin rate-limits, then succeeds. Only a final `Authentication failed` is an error.
- Technogym and YAZIO log in again on every command (the Technogym token lasts minutes);
  there is nothing to run once for them.
- The YAZIO client sends an OAuth client id and secret hard-coded in
  `personal_trainer/yazio/client.py`. They identify the YAZIO app, not a user, and are
  the same for everyone (taken from the community documentation of the app's API).

### Your personal files

All git-ignored. The CLI works without them; the advisor needs at least `PROFILE.md`.

| File | Content |
|---|---|
| `.env`, `.garmin_tokens/` | Your credentials and Garmin session |
| `personal_trainer.db` | Tape measurements, the catalogue copy, the Hevy routine backups |
| `PROFILE.md` | Who you are, for the advisor (see below); imported by `CLAUDE.md`. Template in `PROFILE.example.md` |
| `plan_inputs.yaml` | Training week, meal-plan and training rules, supplements, the `onboarding` block of a new person's first 28 days (the foods at home are in Grocy). Rules adopted from a report end with a reference such as `(P3, report 2026-10-12)`. Template and comments in `plan_inputs.example.yaml` |
| `personal_chef_resources.md` | Recipe sources validated by `/chef`, with what each is good for, and the rejected ones with the reason; kept by Claude, created on the first new source |
| `docs/`, `CONTEXT.md` | Optional: longer goal documents, gym programme, your own vocabulary. Point to them from `PROFILE.md` |
| `docs/coaching/log.md` | Written by `/mental-coach`: one entry per session (moment, data verdict, screening, review agenda, the if-then plan and its check date) |
| `docs/nutrition/` | Written by `/nutritionist`: reports in `reports/`, research notes in `research/`, the source list `sources.md` (starts empty, filled run by run). `/adopt-report` adds to each report proposal its `Adoption` line: adopted, declined or open; the advisor updates its `changes:` when you change an adopted rule by hand |

`PROFILE.md` follows the template `PROFILE.example.md`: eight sections, each with a
comment on what it holds. It holds facts, which change how your data is read; rules, which change what
goes into a plan, go in `diet_rules` of `plan_inputs.yaml`. `CLAUDE.md` says that where
the two disagree, `PROFILE.md` wins, so this is where you correct anything in the shared
rules that does not fit you.

`/onboarding`, typed in Claude Code, is the way to start: it reads what your accounts
already hold, interviews you on the rest and writes your personal files, `PROFILE.md`
last. It does not compute the first target yet: the YAZIO goals stay as they are until
that phase is added. A `PROFILE.md` makes the clone configured, and `/onboarding` stops
on a configured clone: copy the template by hand only if you will not run the interview.

## Usage

Every command has `--help` with its options, defaults and an example, and the help text
calls the program `pt`. `pt` is not installed by the package: either run the module from
the repo root as below, or define a shell function in your shell config, outside the repo:

```sh
pt() {
  /path/to/PersonalTrainer/.venv/bin/python -m personal_trainer.cli "$@"
}
```

```sh
.venv/bin/python -m personal_trainer.cli --help

# Garmin
.venv/bin/python -m personal_trainer.cli weight --from 2026-09-01
.venv/bin/python -m personal_trainer.cli activities --from 2026-09-01   # full report of each activity; its kcal enter no calculation
.venv/bin/python -m personal_trainer.cli summary --from 2026-09-01
.venv/bin/python -m personal_trainer.cli sleep --from 2026-09-01

# Weekly averages for diet advice (Garmin and YAZIO): weeks of 7 days ending on --to
# (default yesterday, as today's diary is still open; the first may start before --from;
# default the last 4 weeks). Per week:
# weigh-ins, mean weight, body fat, fat and lean mass (over the weigh-ins with body fat);
# intake of the complete days (1000 kcal or more) and their count; resting energy
# (Mifflin-St Jeor on the mean weight, sex, birth date and height from the Garmin
# profile); training energy (active kcal of the cardio sessions of `cardio-kcal` / 7,
# never Garmin's kcal);
# the balance estimated as intake - (resting + training) and the one implied by the
# change of the weekly mean weight (x 7700 kcal/kg / 7). kcal per day, below 0 a deficit,
# '-' where the week lacks the data. The assumptions follow the table (`notes` in --json),
# with a WARNING for each day that has a Garmin activity and no cardio session in YAZIO
# (its kcal are missing from that week; Garmin's are never added)
.venv/bin/python -m personal_trainer.cli trend --from 2026-09-24

# Active kcal of the cardio sessions, the one source of training energy: the workouts
# YAZIO receives from Apple Health (Apple Watch runs, and Garmin rides with Garmin's
# active kcal). One row per session and the period total. Types counted:
# YAZIO_CARDIO_TRAININGS (default running,cycling). Workouts of one type overlapping in
# time are one session imported twice: the longest counts, the others show
# 'no: duplicate'. --all adds the other types (gym, walks) as 'no: not cardio'
.venv/bin/python -m personal_trainer.cli cardio-kcal --from 2026-10-19 [--to 2026-11-15] [--all] [--json]

# Gym sessions (Hevy by default, start times shown in local time); Hevy sessions add set
# type (warmup, failure, dropset), RPE, exercise notes and the session description
.venv/bin/python -m personal_trainer.cli workouts --from 2026-09-01 [--source technogym] [--json]
# Hevy routines: one routine with sets, loads, rep ranges, rest, supersets, notes
.venv/bin/python -m personal_trainer.cli hevy routine show "Seduta B" [--json]
# Change one exercise (part of its English title, or its position in `show`): load, reps, distance and
# duration of the working sets (not warm-up or drop sets), the note, or the exercise itself (--template, another
# exercise of the Hevy catalogue). Backs the routine up, writes it whole, prints the diff and the backup id;
# --dry-run prints the diff and writes nothing
.venv/bin/python -m personal_trainer.cli hevy routine set "Seduta B" --exercise "incline bench" --weight 25 [--reps 6-8] [--note TEXT] [--dry-run]
.venv/bin/python -m personal_trainer.cli hevy routine set "Seduta C - Corpo libero" --exercise "side plank" --template "suitcase carry" [--weight KG] [--distance M] [--duration S] [--dry-run]
# Remove one exercise; backup, diff and --dry-run as above
.venv/bin/python -m personal_trainer.cli hevy routine remove "Seduta B" --exercise "smith machine" [--dry-run]
.venv/bin/python -m personal_trainer.cli hevy routine backups ["Seduta B"] [--json]
# Put a backup back; the routine as it is now is backed up first
.venv/bin/python -m personal_trainer.cli hevy routine restore ID [--dry-run]

# Food diary
.venv/bin/python -m personal_trainer.cli intake --from 2026-09-01
.venv/bin/python -m personal_trainer.cli meals --from 2026-09-01    # food by food, per-meal totals; own recipes in cooked grams
# Only one food (a YAZIO id matches food_id, other text the name) and/or one slot; --sum
# prints their count, amount (when they share one unit), kcal and macros instead
.venv/bin/python -m personal_trainer.cli meals --from 2026-10-13 --food "mandorle" [--meal breakfast] [--sum] [--json]
# Slot medians: per slot, the median daily kcal and macros over the complete days (1000
# kcal or more) of the last 28 days (--days) up to yesterday; a complete day with the slot
# empty counts 0, quick entries stay in, the --exclude foods (e.g. fixed foods) and the
# supplements of plan_inputs.yaml are left out
.venv/bin/python -m personal_trainer.cli meals slots [--days 28] [--exclude FOOD_ID ...] [--json]
.venv/bin/python -m personal_trainer.cli goals --date 2026-10-09    # kcal, protein, carb, fat goals set in the app
# First target of a person without diary history (/onboarding), from the interview answers,
# with the steps of the calculation; calls no service. Cardio on Garmin gives the rest-day
# target (a cardio day takes its cardio goal); --device-kcal-per-day and --met add cardio to
# every day. Exits with code 6 when 20 % fat still leaves fewer carbs than the minimum,
# naming the least kcal where the macros fit and the maintenance
.venv/bin/python -m personal_trainer.cli goals estimate --sex male --age 43 --height 185 --weight 89.2 --pal 1.4 --goal lose [--weights] [--cardio-hours 3 --cardio-garmin|--device-kcal-per-day N|--met M] [--fewer carbs|fat] [--json]
# The same rules from a given number (target-check.md): --maintenance N, a goal change,
# takes the deficit off N and computes protein and macros; --kcal N, the measurement and
# the reviews, keeps N and computes only protein and macros, on the mean weight of the
# last week. Neither takes --age, --pal or a cardio source; --kcal takes no --sex either
.venv/bin/python -m personal_trainer.cli goals estimate --maintenance 1750 --sex female --height 165 --weight 63.5 --goal lose [--weights] [--cardio-hours 2] [--fewer carbs|fat] [--json]
.venv/bin/python -m personal_trainer.cli goals estimate --kcal 1900 --height 185 --weight 88.4 --goal lose [--weights] [--cardio-hours 3] [--fewer carbs|fat] [--json]
# Write kcal and macro goals to YAZIO from --date (default today) on; weight, steps and
# water goals stay as they are. --dry-run prints current and new goals and writes nothing
.venv/bin/python -m personal_trainer.cli goals set --kcal 1968 --protein 161 --carb 215 --fat 66 [--date 2026-10-27] [--dry-run]
# Usual foods: every product and recipe of the last 28 days (--days), one row each, quick
# entries and the supplements of plan_inputs.yaml left out; typical amount, values per
# 100 g/ml (per portion for recipes with real portions), slots, last day, share of the kcal
.venv/bin/python -m personal_trainer.cli foods usual [--days 28] [--match "pollo"] [--kind product|recipe] [--json]
# YAZIO products by name, best match first: brand, id, language, values per 100 g (ml),
# EANs (one more YAZIO call per result, about 2 s for 50); languages are mixed, pick the
# Italian product yourself
.venv/bin/python -m personal_trainer.cli yazio search "zucchine" [--json]
# YAZIO products by id (food_id of `meals --json`, yazio_id of a Grocy product): values
# per 100 g (ml) with fibre, sugars, saturated fat and salt, EANs, servings
.venv/bin/python -m personal_trainer.cli yazio product ID [ID ...] [--json]
# A YAZIO recipe by id: portions, cooked grams per portion (none for real portions),
# values per portion and per 100 g cooked, ingredients
.venv/bin/python -m personal_trainer.cli yazio recipe ID [--json]
# `log` and `diary write` run `grocy sync` (below) after a successful write; a sync
# failure prints what to run next (`pt grocy sync`, or the recount `grocy sync` itself
# would ask for) and leaves the exit code of the write as it is
.venv/bin/python -m personal_trainer.cli log --meal dinner --name "Dinner out (estimate)" --kcal 900 --protein 50
# Write a day's plan of products and recipes, all entries or none; print each entry id
# (with --json the sync report goes to stderr)
# plan.json: {"date": "2026-10-08", "entries": [{"meal": "lunch", "product": "<YAZIO product id>", "grams": 80},
#             {"meal": "snack", "recipe": "<YAZIO recipe id>", "grams": 120}]}
.venv/bin/python -m personal_trainer.cli diary write plan.json [--allow-filled] [--json]
# Same checks, then the day's totals with the plan against the YAZIO goals; writes nothing
.venv/bin/python -m personal_trainer.cli diary write plan.json --dry-run [--json]
.venv/bin/python -m personal_trainer.cli diary delete ENTRY_ID [ENTRY_ID ...]

# Body circumferences, in cm (sites: neck, chest, waist, hips, arm, thigh)
.venv/bin/python -m personal_trainer.cli measure add waist=90 hips=100 --date 2026-09-01
.venv/bin/python -m personal_trainer.cli measure list

# EasyCoop food catalogue: download it and replace the local copy (about 10 minutes)
.venv/bin/python -m personal_trainer.cli catalog sync
# Refresh only prices and promos of the stored products (about 90 s), before a cost-optimised shopping plan
.venv/bin/python -m personal_trainer.cli catalog sync --prices-only
# Re-read the stored nutrition labels into per-100 g values, no network (after a parser fix)
.venv/bin/python -m personal_trainer.cli catalog reparse
# Search the local copy, no network: text, category, ingredient, manufacturer, per-100 g bounds, sort, limit
.venv/bin/python -m personal_trainer.cli catalog search --category "Latte, Latticini, Uova" --min-protein 10 --max-fat 3
.venv/bin/python -m personal_trainer.cli catalog search --ingredient "olio di palma" --manufacturer coop --limit 20 [--wide]
.venv/bin/python -m personal_trainer.cli catalog search "petto di pollo" --sort protein-per-euro --json
# The whole stored row of products, by sku or by barcode, no network
.venv/bin/python -m personal_trainer.cli catalog show 7207113 7896162 [--json]
.venv/bin/python -m personal_trainer.cli catalog show --ean 8001120727916 [--json]

# PubMed: reviews and position stands that entered PubMed since a day, by research area
.venv/bin/python -m personal_trainer.cli research new --since 2026-09-12 [--until 2026-10-12] [--json]

# Grocy pantry: create the unit "g" and the product userfields yazio, yazio_id, always_home (only what is missing)
.venv/bin/python -m personal_trainer.cli grocy setup

# Grocy pantry products: list them (--json adds the description, HTML once edited in the
# Grocy UI, the barcodes and opened_on); create, change or delete one (locations by name,
# created in Grocy). opened_grams are the grams of the opened packages (`stock open`),
# opened_best_before_date their nearest due date.
# Filters, combined: --at-home (always_home or grams above 0), --search TEXT (name or
# description, with or without HTML tags), --id N (an id Grocy lacks exits with code 2)
.venv/bin/python -m personal_trainer.cli grocy list [--at-home] [--search TEXT] [--id N] [--json]
.venv/bin/python -m personal_trainer.cli grocy product add "Skyr" --location Fridge [--yazio "Skyr (Milbona)" --yazio-id <YAZIO product id>] [--always-home] [--note TEXT]
# A product from the barcode (EAN) on its package; the name is optional. Runs outside the
# sandbox (it searches YAZIO; needs YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES) and reads
# the EasyCoop catalogue copy. A product with that barcode: printed, nothing changes. A
# product with the yazio_id of the YAZIO product carrying the EAN (YAZIO has no barcode
# endpoint: the EAN is searched as a name and a result is kept only if its detail lists
# the EAN): it gets the barcode. Otherwise a product is created at 0 g with the barcode,
# mapped to that YAZIO product, or, when YAZIO has none, named after the catalogue product
# with that EAN and without yazio_id. An EAN in neither, or invalid input: nothing written,
# exit code 2. --yazio and --yazio-id do not go with --ean.
.venv/bin/python -m personal_trainer.cli grocy product add [NAME] --ean 8001120722416 --location Dispensa [--always-home] [--note TEXT]
.venv/bin/python -m personal_trainer.cli grocy product update 7 [--name ...] [--location ...] [--yazio ...] [--yazio-id ...] [--always-home/--no-always-home] [--note ...]
.venv/bin/python -m personal_trainer.cli grocy product delete 7

# Grocy stock, in grams: add a purchase; set the grams counted at home (0 empties it).
# Without --best-before the grams never expire (2999-12-31). `stock set` also records in
# `grocy_consumed` the diary entries of the product that `grocy sync` would take off (same
# window and rule, below), as the count already left them out, days without a sync included.
.venv/bin/python -m personal_trainer.cli grocy stock add 7 355 [--best-before 2027-03-01]
.venv/bin/python -m personal_trainer.cli grocy stock set 7 319 [--best-before 2027-03-01]
# Open a package: Grocy moves the due date of the opened grams to today plus the days the
# product keeps once opened (--days-after-open, stored on the product for its next
# package; without it the stored days, and none stored exits with code 2), unless the
# printed date is nearer. Every later consumption, `grocy sync` included, takes off the
# opened grams first (Grocy 4.7.1, checked on 2026-10-20). A product that keeps a quantity
# opens grams of its closed stock. An always_home product keeps no closed stock: the
# package enters Grocy here, with --best-before its printed date, the sync takes off it the
# diary entries from the opening day on, and `stock set` counts only that package (0
# closes it, e.g. thrown away).
.venv/bin/python -m personal_trainer.cli grocy stock open 21 400 --days-after-open 2 [--best-before 2026-10-22]

# Grocy sync: take off the stock the diary entries of the last GROCY_SYNC_LOOKBACK_DAYS
# days up to today (never later days, so plans written ahead wait for their day). Only
# product entries whose food_id is the yazio_id of a product not always at home, of a day
# not before the product was created in Grocy (`created_on` of `grocy list`), not already
# in `grocy_consumed`; and those of an always_home product with an open package, from its
# opening day (`opened_on`) on. Short stock: takes off what is there, prints the missing
# grams (recount the product; for an always_home open package, it is finished) and
# records the entry anyway. --dry-run writes nothing. Runs by
# itself after `log` and `diary write`; run it by hand after logging food in the app.
.venv/bin/python -m personal_trainer.cli grocy sync [--dry-run]

# Grocy import, the one-off migration of 2026-10-16 (plan_inputs.yaml no longer has a
# `pantry`): one product per `pantry` entry of plan_inputs.yaml, at the named
# location. No stock block: always_home, no quantity. Stock block: packages x package_g
# minus the diary grams of its yazio_id from `counted` to today, best before `use_by` or
# never; the diary entries taken off go to `grocy_consumed`, so the next sync takes off
# nothing; at 0 g or less it is not imported. A product already in Grocy with the same
# name (case ignored) is skipped, so a second run duplicates nothing; one left without
# grams by a run stopped halfway gets them. --dry-run writes nothing.
.venv/bin/python -m personal_trainer.cli grocy import [--dry-run] --location Dispensa

# Grocy recipes: store a Recipe the Chef wrote and the person approved, a record only,
# never used to take food off the stock ('Consuma' in Grocy would take off again the
# grams `grocy sync` takes off through the diary; the description says so). RECIPE.json
# lives in the session scratchpad, never in the repo: name, base_servings, date,
# source_url (or null), steps, per_serving {kcal, protein_g, carbs_g, fat_g}, ingredients
# [{product_id, grams}]. One row per ingredient in grams; an ingredient of a product always
# at home is not checked against the stock. Invalid input (empty or already used name,
# unknown product, no ingredients, grams 0 or less, base_servings below 1) writes nothing and
# exits with code 2; a failed ingredient row deletes the recipe again. `recipe list`
# prints id, name, portions, ingredients with grams and product, description.
.venv/bin/python -m personal_trainer.cli grocy recipe add RECIPE.json
.venv/bin/python -m personal_trainer.cli grocy recipe list [--json]
```

Date ranges default to the last seven days. `--json` prints machine-readable output; in
`meals --json` each entry also carries `entry_id` (the diary entry id), `food_id` (the
product or recipe id, `null` for quick entries) and `kind` (`product`, `recipe` or
`quick`: what `food_id` points to, since a recipe can be shown in grams like a product),
plus `fibre_g`, `sugars_g`, `saturated_fat_g` and `salt_g` for the amount eaten, rounded
to 0.1 g (same names as the catalogue columns). Each is `null` when YAZIO has no value
for that food (a missing value is never turned into 0; a real 0 stays 0), and always
`null` for quick entries: YAZIO has these nutrients for only part of the foods, so a
total over a period covers only the entries that are not `null`. The table output shows
only kcal and macros, and ends each food line with `kind`, `food_id` (`-` for a quick
entry) and `entry_id`.

Each `diary write` entry has `product` or `recipe` (a YAZIO id) and `grams` or
`portions`:

- a product takes `grams`;
- a recipe logged with the cooked-weight method (see "Limits") takes cooked `grams`, the
  same grams `meals` shows: the command turns them into portions (120 g of a recipe at
  10 g per portion become 12 portions);
- a recipe with real portions (e.g. "4 servings") takes `portions`; given in `grams` it
  is rejected. Any recipe can also be given in `portions`.

The command checks every entry before writing any (meal slot, date not in the past,
grams or portions above 0, product or recipe id known to YAZIO, slot still empty unless
`--allow-filled`) and exits with code 2 listing every problem. If a write fails halfway it
deletes the entries already written; if that fails too, it prints the `diary delete`
command to run by hand.

`diary write --dry-run` runs the same checks (a filled slot included), then prints one
row per meal slot and source (`diary` for the entries already there, `plan` for the
plan's), the day, the YAZIO goals of that day and what they leave (negative past a
goal). The values are those YAZIO gives for the plan's products and recipes, rounded per
entry as the diary rounds them. It writes nothing and runs no `grocy sync`; with `--json`
it prints one object with `date`, `meals`, `day`, `goals` and `left`.

`foods usual` reads `supplements` of `plan_inputs.yaml` to leave out every food whose
`food_id` is a supplement's `yazio_id`; without the file it leaves out nothing and says
so on stderr. Per-entry values in the diary are rounded, so a food's values per 100 g
come from its entry with the largest amount; `kcal_share` is its percent of the kcal of
every entry of the period, quick entries included, also with `--match` or `--kind`.

`diary delete` checks that every id is a YAZIO id (a UUID) before calling YAZIO; a bad
one means nothing is deleted, exit code 2. Each id must be its own argument: in zsh an
unquoted `$ids` holding several ids is not split on spaces (use `${=ids}` or an array).

`research new` is the feed of the Nutritionist skill: the review articles (meta-analyses,
systematic reviews, guidelines, position stands) that entered PubMed in the range, found by
six fixed queries, one per research area (`protein`, `carbs-cycling`, `frequent-foods`,
`supplements`, `fibre`, `micronutrients`). It prints PMID, publication date, journal and
areas, then the title; no abstracts. The range applies to the day an article entered
PubMed, not its publication date: back-to-back ranges then neither miss nor repeat an
article. The query texts, and how many articles they found per month, are in
`personal_trainer/pubmed/service.py`; a month gives a few dozen articles.

Some functions have no CLI command and are used by Claude Code from Python: changing the
YAZIO weight, steps and water goals (`YazioClient.update_goals`; `goals set` covers kcal
and macros).

`hevy routine set` exists because `PUT /v1/routines/{id}` replaces the whole routine: a
payload built by hand that forgets a field (a note, `superset_id`, `rep_range`,
`rest_seconds`) deletes it. The command reads the routine, changes only the options given,
saves the routine as it was in `hevy_routine_backups` (`personal_trainer.db`: the main
clone's, from a worktree too, so a backup outlives the worktree) and writes the whole
routine back. It copies every field the PUT accepts (`personal_trainer/hevy/routines.py`)
and refuses to write when Hevy returns a field it does not know, since that field could
be lost. `--weight` and `--reps` never touch warm-up or drop sets. Hevy names the exercises of a
routine in English ("Incline Bench Press (Dumbbell)") and those of a logged workout in the
app's language, so `--exercise` takes the English name or the position.

`--template` swaps the exercise for another of the Hevy catalogue (its id, its title or part
of it), keeping position, rest, superset and the sets. Each template has a type that fixes
which set values it takes (`SET_VALUES_BY_TYPE`): `weight_reps` load and reps, `reps_only`
reps, `duration` seconds, `short_distance_weight` (a carry) load and metres. The swap clears
the values the new type does not take and the old note, which is about the old exercise;
an option the new type cannot hold, or a type pt does not handle (`floors_duration`,
`steps_duration`), exits with code 2 before any write.

Since 2026-12 Hevy's GET gives each routine exercise `pinned_notes`, the note as the app
shows it. Hevy rebuilds it from `notes` at every PUT, so pt writes `notes` only. When the
two differ (the note was changed in the app), a write exits with code 2, since it would put
the old note back; unless it removes that exercise or gives it a note with `--note` (copy the
app's note there to keep it).

### Several people

One clone per person. The code is the same everywhere and is updated with `git pull`;
the personal files (the table in "Your personal files") exist only in that person's
clone. The CLI reads `.env` and the
database from the folder of the code it runs, so run it from the person's own clone (with
a `pt` function per person, if you use one). `CLAUDE.md` is shared: change it in one
clone, commit, and `git pull` in the others.

Adding a person:

1. Clone the repo into a folder of its own (e.g. `~/PersonalTrainer-<name>`).
2. Follow "Setup" there with the person's own Garmin and YAZIO accounts, and the same
   Grocy as the other clones (same `GROCY_URL`).
3. Start Claude Code in that folder and type `/onboarding`. Run it from the main clone,
   never from a git worktree: a worktree shares the personal files of the clone it
   belongs to, so the interview would write over that person's YAZIO goals.

**Shared Grocy.** The household has one pantry, and every clone's `grocy sync` takes its
own diary off the same stock. Two faults are accepted: a **double deduction** (food
eaten before a count in one clone comes off again at another clone's next sync) and the
**same grams promised twice** (plans written ahead in two clones count on the same
food). A count at home with `grocy stock set` corrects both. Rules and an example are in
`CLAUDE.md`, "Pantry".

**Memories.** Claude Code saves its memories under the folder path of the clone
(`~/.claude/projects/<path>/memory/`): a moved or renamed clone no longer sees them,
and a new clone starts without any. Stable preferences (foods not eaten, fixed foods, portions)
therefore go in `diet_rules` of `plan_inputs.yaml`, which moves with the clone.

## Limits

- **Unofficial APIs.** Garmin (through the `garminconnect` library), Technogym, YAZIO and
  EasyCoop are read through endpoints their apps use, not through a public API. They can
  change or block access without notice; a command then fails until the client is fixed.
  Using them may also go against those services' terms of use. Only Hevy and PubMed have
  an official API.
- **Garmin data depends on your devices.** It was built with a Garmin scale and bike
  computer and an Apple Watch, not a Garmin watch. Without a Garmin watch, `summary` and
  `sleep` are empty or unreliable (no steps, sleep, resting heart rate); with one they
  should fill in, but this has not been tested.
- **Apple Health is reached only through YAZIO.** It has no API usable from a computer.
  YAZIO receives its workouts (type, start, minutes, active kcal), and `cardio-kcal` reads
  them from there: so cardio energy needs the YAZIO app connected to Apple Health, and a
  session that has not synced yet is missing (`trend` warns when Garmin has an activity
  that day). Heart rate and everything else an Apple Watch records never reach this tool.
- **Training energy counts cardio only, from one source.** `trend` and `cardio-kcal`
  count the active kcal of the workout types in `YAZIO_CARDIO_TRAININGS`, read from YAZIO
  alone: gym sessions and walks are left out by choice, and no number adds or compares
  the kcal of Garmin or Hevy, so a session is never counted twice.
- **YAZIO iPhone app cache.** Entries written through the API count in the day totals at
  once, but appear in the app's meal lists only after logging out of YAZIO and back in.
  Closing the app or switching day is not enough.
- **`meals`, `diary write` and `yazio recipe` assume a way of logging your own recipes.** The
  "cooked-weight method": ingredients weighed raw, the cooked dish weighed, and the
  recipe's portion count set to the cooked grams, so 1 portion = 1 g eaten; dishes over
  999 g cooked (YAZIO's portion cap) get a tenth, so 1 portion = 10 g. The three commands infer
  which one applies from the cooked/raw ratio (`yazio recipe` prints the result). Recipes logged with normal portions (e.g.
  "4 slices") are shown in portions, not grams, which is correct but less useful, and
  `diary write` takes them only in portions.
- **A YAZIO day under 1000 kcal** is treated by the advisor and by `trend` as an
  incomplete log, not a fast, and left out of averages. Missing days are absent, not zero.
- **EasyCoop is regional.** The default store `c_901` is the "Emilia 1 Dark Store"
  warehouse of Coop Alleanza 3.0. Elsewhere in Italy prices and stock differ, other
  areas may be served by a different store code, and the repo has no command to find it.
  Outside Coop Alleanza's area the catalogue is of little use.
- **One person per clone**, credentials in plain text in `.env`.
- **Claude Code sandbox.** If Claude Code runs commands in its sandbox, real calls to
  Garmin, Hevy and YAZIO (and `pip install`) can fail on TLS through the sandbox proxy:
  they need to run with the sandbox disabled. PubMed (`eutils.ncbi.nlm.nih.gov`) and
  Grocy (the host of `GROCY_URL`) worked inside the sandbox once the host was allowed;
  `/plan-menu` treats EasyCoop (`www.easycoop.com`) the same way.
- **Not medical advice.** `CLAUDE.md` tells the advisor to flag what needs a doctor (fast
  weight loss, dizziness, persistent fatigue), but the advice comes from a language model
  reading your data, not from a professional.

## Structure

Each external service has a client (one method per HTTP endpoint) and a service
(turns raw responses into typed models). One exception on purpose: `energy/` has no
client, its `EnergyBalanceService` takes the Garmin and YAZIO services, because its
numbers cross the two sources and each keeps its own parsing.

```
personal_trainer/
  cli/              command-line entry point (`python -m personal_trainer.cli`): __init__.py builds the
                    parser and runs a command, one module per data source (garmin, hevy, technogym,
                    diary and yazio for YAZIO's diary and food database, measure, catalog, pubmed,
                    grocy; trend for Garmin and YAZIO together; cardio for `cardio-kcal`; goals for `goals estimate`, which
                    calls no service, and `goals set`) registers its commands and prints
                    their output, common.py holds the shared helpers (tables, JSON, date range,
                    exit codes)
  config.py         .env loading and validation
  plan_inputs.py    reads plan_inputs.yaml: the old `pantry` (for the one-off `grocy import`) and
                    the supplements' YAZIO ids (left out by `foods usual`)
  garmin/  hevy/  technogym/  yazio/   client.py + service.py (+ models.py); hevy/ also routines.py
                    (safe routine edits) and backups.py (SQLite routine backups)
  energy/           EnergyBalanceService: weekly weight and energy balance from the Garmin and
                    YAZIO services (`trend`); target.py: the first target's rules as pure
                    functions (`goals estimate`)
  measurements/     SQLite repository for tape-measure readings
  easycoop/         catalogue client, models, sync service and SQLite repository
  pubmed/           E-utilities client, feed models, service with the six area queries
  grocy/            Grocy pantry client, models, service (instance setup, product list and edits,
                    recipes),
                    stock service (purchase, recount, diary sync), pantry import from plan_inputs.yaml
                    and SQLite repository of the diary entries counted
.claude/skills/     Claude Code project skills (/plan-menu, /chef, /mental-coach, /nutritionist, /adopt-report, /onboarding), shared by every clone
.claude/agents/     Claude Code project subagents (nutrition-researcher, quality-check, nutrition-check), shared by every clone
bin/worktree        links the personal files into a git worktree (see "Worktrees")
adr/                recorded decisions; DEVELOPMENT.md holds the development rules
tests/              pytest suite, no network calls; test_cli_<module>.py per CLI module
evals/claude_md/    headless A/B eval of CLAUDE.md (see "CLAUDE.md eval")
```

## Tests

```sh
.venv/bin/python -m pytest -q
.venv/bin/mypy   # type check; files and settings in pyproject.toml
```

To change the repo (branches, worktrees, pull requests, where a document goes), read
`DEVELOPMENT.md`; recorded decisions are in `adr/`.

### CLAUDE.md eval

`evals/claude_md/` measures whether a change to `CLAUDE.md` (or the skills) makes the
advisor follow its rules better or worse. It runs the same requests headless with
`claude -p` against two commits, N times each, and grades only the outcome: the files a
run left behind and the numbers in its reply.

```sh
.venv/bin/python -m evals.claude_md.harness --arm old=<commit> --arm new=HEAD --runs 10
```

Each run works in its own temp folder: the commit exported with `git archive`, an
invented person's files (`evals/claude_md/fixtures.py`), and a `.venv/bin/python` that
runs the real CLI on fixture data, so nothing reaches YAZIO, Garmin or Grocy. MCP servers
are off and permissions are `dontAsk`, with an allow-list of tools. The nested Bash may
still run outside the sandbox (`CLAUDE.md` asks for it on Garmin calls): isolation comes
from the fixture CLI, MCP off and that allow-list, not from the sandbox. Run it outside the Claude Code sandbox: the nested
`claude` writes under `~/.claude`. Each run costs about $0.35-0.50 (Opus,
2026-10-17); `--max-budget-usd` caps one run. With 10 runs per arm only large gaps
(10/10 against 5/10) are a signal. Scenarios and graders: `evals/claude_md/scenarios.py`.
Before a run, its folder gets a manifest of the checkout (`tools/manifest.json`, a hash per
file), so a grader can tell that a run changed no file.

## Worktrees

A git worktree holds only tracked files: no `.venv`, no `.env`, none of your personal
files, so tests, the CLI and the advisor do not work there. `bin/worktree setup <path>`
symlinks each of them from the main checkout into the worktree:

```sh
bin/worktree setup ../PersonalTrainer-feature
```

Symlinks, not copies: a `measure add` or a `plan_inputs.yaml` change made in a worktree
lands in the real file. The `.venv` is shared too; pytest and `python -m` still import the
worktree's own code. Removing the worktree removes the links, not the files. Files
missing from the main checkout are skipped, files already in the worktree are left alone.

In Orca, set the repository's setup script to:

```sh
"$ORCA_ROOT_PATH/bin/worktree" setup "$ORCA_WORKTREE_PATH"
```

and leave the archive script empty.

## EasyCoop catalogue

`catalog sync` downloads the food categories of the EasyCoop online shop (the
list is `CATALOGUE_CATEGORIES` in `personal_trainer/easycoop/models.py`) page by
page and replaces the local copy in one transaction. Every category must return
as many distinct products as its declared `total_count`, with no empty page
before the last one; otherwise the sync aborts and the previous copy stays as it
was.

For some products the shop's server answers "Internal server error" on their
attributes (`custom_attributesV2`). The rest of the page still arrives complete:
only those products come back with `custom_attributesV2: null`, and they fail
the same way when fetched alone, so a retry would not help. They are stored
with name, prices, stock and categories, `attributes_missing = 1` and every
attribute column NULL, and they count as read for the completeness check. The
sync report gives how many there are. Any other GraphQL error aborts the sync.

`catalog sync --prices-only` refreshes the regular price, the final price, the
promo price and the promo start and end dates of the stored products, with the
same completeness check and all-or-nothing write. It asks for no attributes, so
it takes about 90 s (measured 2026-10-09: 25 requests of 500 products) and the
attribute errors above cannot occur. Prices per unit are recomputed from the
stored package size. Nothing else changes: name, stock status, attributes,
nutrition and categories stay as the last full sync left them. Products the
shop no longer lists keep their old prices; products new on the shop are not
added. The report counts both; the next full sync settles them. It needs a full
sync first.

The catalogue mirrors the "Emilia 1 Dark Store" warehouse EasyCoop ships from,
not a physical store: a product may be missing or priced differently on the shelf.

### Variable-weight products

Loose fresh products (`variable_weight = 1`, true in `catalog show --json`, e.g.
"Speck Di Filetto Da Suini 100% Italiani 200 G Ca") are all priced in `KG`, and
their regular, final and
promo prices are the price of **one package of estimated weight**, not a price
per kg; the charge follows the weighed package. Their `unit_size` is that
estimated weight, from the shop's `package_weight` attribute, so
`price_per_unit` is the real price per kg: the speck costs 5.38 EUR for about
0.200 kg, 26.90 EUR/kg. The shop's other size attribute,
`misura_prezzo_chiaro`, is 1.000 for all of them and is not used. In `catalog
search` the `price` column of these products is the package price.

Checked on 2026-10-11 against the GraphQL response for all 144 such products
then listed: regular price / `package_weight` equals the shop's own price per
kg (`transparent_price`) on every one, and so does final price /
`package_weight` on the 5 then in promo (e.g. "Costine Di Suino 800 G Ca":
5.52 EUR for 0.8 kg, 6.90 EUR/kg). Two other sources were rejected because they
disagree with it: the `price_per_kg` attribute (26.30 EUR/kg on "Beretta
Cacciatore Italiano Dop 180 G Ca", whose real price per kg is 21.94) and the
weight in the name ("Fettine Scelte Di Bovino Adulto 300 G Ca" has
`package_weight` 0.34). A variable-weight product without `package_weight`
gets no price per unit.

Until 2026-10-11 `unit_size` was 1.0 for these products, so `price_per_unit`
was the package price. `unit_size` is written only by the full sync: a
database last fully synced before that date needs a full `catalog sync`;
`--prices-only` does not fix it.

Tables (in `PERSONAL_TRAINER_DB`; column comments in `personal_trainer/easycoop/repository.py`):

| Table | Content |
|---|---|
| `catalogue_products` | One row per sku: name, stock status, regular / final / promo price, promo dates, price unit (`KG`, `LT`, `PZ`) and package size, price per unit, brand, EAN, ingredients, allergens, flags, raw `valori_nutrizionali` JSON, per-100 g `kcal`, `protein_g`, `carbs_g`, `sugars_g`, `fat_g`, `saturated_fat_g`, `fibre_g`, `salt_g`, and `attributes_missing` (1 when the shop failed on the product's attributes: unknown, not absent) |
| `catalogue_product_categories` | The in-scope categories each sku is listed in |
| `catalogue_syncs` | Time of the last successful sync of each kind: `full` and `prices` (`--prices-only`) |

### Nutrition values

`valori_nutrizionali` is a label typed by hand for each product: a JSON object
of sections (`"Per 100 g"`, `"VNR*"`, `"Per porzione (30 g)"`, ...) holding
`{label: value}` rows. `personal_trainer/easycoop/nutrition.py` reads it into the
eight per-100 g columns:

- the per-100 g (or per-100 ml) section is used; percent-of-reference-intake
  sections (`VNR`, `AR`, `RI`, any header with `%`) are ignored;
- only when no per-100 section gives any value, a portion section is scaled to
  100 g if the header (or a `HEADER` row) gives one size in g or ml, taking
  1 ml = 1 g; otherwise NULL;
- kcal come from the kcal figure, else from kJ / 4.184. A kJ figure below the
  kcal one is impossible: if the two keep the 4.184 ratio the units were
  swapped and the smaller is taken as kcal, otherwise kcal stays NULL;
- `<0,5 g` is stored as 0.5; values above 100 g or 950 kcal per 100 g are
  treated as unreadable;
- anything unreadable stays NULL. The raw JSON is always kept, so after a
  parser fix `catalog reparse` recomputes the columns without downloading again.

The sync report counts the products with a label and the parse failures: labels
from which kcal or protein could not be read. Mineral waters (a chemical
analysis, no macros) and drinks or fats whose label has no protein row are the
usual failures.

### Search

`catalog search` reads only the local copy. The first line gives the time of the
last full sync and the time of the prices: the newer of the last full and the
last `--prices-only` sync. Then a compact table: sku, name, brand (manufacturer
and product line, e.g. `Coop (FIOR FIORE)`), regular price, price per kg, litre
or piece, promo (price and last day), stock, and kcal, protein, carbs and fat
per 100 g. `--wide` prints every field instead (about 260 characters wide).
`--json` prints an object with `synced_at`, `prices_synced_at`,
`excluded_without_nutrition` and `products`, each product with every field of
`--wide`; `pt catalog search --help` lists them.

- Filters: words that must all appear in the name (any order; case is ignored
  for unaccented letters only, a SQLite `LIKE` limit),
  `--category` by name, `--ingredient` (a phrase of the ingredient list),
  `--manufacturer` (part of its name), and per-100 g bounds `--min-protein`,
  `--max-kcal`, `--max-fat`, `--max-saturated-fat`, `--max-carbs`,
  `--max-sugars`, `--min-fibre`, `--max-salt`.
- With any nutrient bound, a product whose bounded value is unknown (no label,
  or that row missing) is left out and counted in the last line, unless a known
  value already breaks a bound. Without nutrient bounds, products without a
  label are listed like the others.
- `--sort price` (default): regular price per kg or litre, cheapest first.
  `--sort protein`: protein per 100 g, highest first. `--sort protein-per-euro`:
  grams of protein per euro at the regular price, highest first. Sorting always
  uses the regular price, never the promo one. Products priced per piece (`PZ`)
  have no price per kg, so they sort last on price and protein per euro.
- The promo price (and promo price per unit) is shown in its own columns only
  while the promo runs: its last day is today or later and its first day, when
  known, today or earlier. A promo without an end date is not shown.
- Out-of-stock products are hidden unless `--include-out-of-stock`.
- `--limit N` keeps the first N products of the sorted list, in the table and in
  `--json`; the last line still counts every product found.

### One product

`catalog show SKU…` (or `catalog show --ean EAN`, several skus can share one
barcode) prints the whole stored row of each product, out of stock included:
prices and the raw promo fields, `promo_running` (whether the promo price applies
today, by the same dates rule as search), package size, `variable_weight`, EAN,
manufacturer, product line, ingredients, allergens, flags, categories and the
per-100 g values. `--json` adds `nutrition_raw`, the label as the shop sends it.
A sku or EAN the copy lacks exits with code 2.

### Reading it with SQL

`catalog search` and `catalog show` cover the common questions. For the others
(a flag the CLI does not filter on, a ratio it does not sort by) the advisor
queries the tables directly, read-only, with the schema above (the file is
`PERSONAL_TRAINER_DB`, default `personal_trainer.db`):

```sh
sqlite3 -readonly personal_trainer.db "
  SELECT sku, name, kcal, protein_g, round(protein_g * 100 / kcal, 1) AS protein_per_100_kcal
  FROM catalogue_products
  WHERE organic = 1 AND stock_status = 'IN_STOCK' AND kcal > 0 AND protein_g >= 10
  ORDER BY protein_g / kcal DESC LIMIT 5"
```

Unlike `catalog search` and `catalog show`, SQL shows a promo whatever its dates:
`special_price` stays set before `special_from` and after `special_to`. Check both
dates before quoting a promo price.

### How the advisor uses it

Only in a **shopping plan**, made when you say you are going shopping or ask to
optimise cost. A **meal plan** (the default) uses only the foods you logged in YAZIO in
the last 28 days and what Grocy and you say is at home, never the catalogue. The full
rules (prices refresh, promo dates, CREA values for loose products, out-of-stock
products, the warehouse note) are in `CLAUDE.md`, "Giving diet advice", rule 6.
