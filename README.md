# PersonalTrainer

A small command-line tool that pulls personal health and training data from
several services into one place, so a diet and training advisor (a human or an
AI assistant) can reason on real measurements instead of assumptions.

| Source | What it provides | API |
|---|---|---|
| Garmin Connect | Weigh-ins (smart scale), activities (rides), daily summaries | Unofficial, via [`garminconnect`](https://pypi.org/project/garminconnect/) |
| Hevy | Gym sessions: exercises, sets, reps, loads; routines | Official, needs Hevy Pro |
| Technogym (mywellness) | Gym sessions, legacy history | Unofficial web-app endpoints |
| YAZIO | Food diary: kcal and macros per day, in-app goals | Unofficial mobile-app endpoints |
| EasyCoop (Coop Alleanza 3.0) | Food catalogue: prices, promos, stock, raw nutrition labels | Public but undocumented GraphQL |
| Local SQLite | Body circumferences taken with a tape measure; the catalogue copy | — |

The unofficial APIs can break without notice.

## Setup

Requires Python 3.12+.

```sh
python -m venv .venv
.venv/bin/pip install garminconnect requests python-dotenv pytest mypy   # versions in pyproject.toml
cp .env.example .env   # then fill in your credentials
.venv/bin/python -m personal_trainer.cli login   # Garmin, once; tokens saved in .garmin_tokens/
```

Environment variables (`.env`):

| Variable | Required for |
|---|---|
| `GARMIN_LOGIN`, `GARMIN_PASSWORD` | Garmin commands (password only needed for `login`) |
| `GARMIN_TOKENSTORE` | Optional, default `.garmin_tokens` |
| `HEVY_API_KEY` | `workouts` (default source) |
| `TECHNOGYM_LOGIN`, `TECHNOGYM_PASSWORD` | `workouts --source technogym` |
| `YAZIO_LOGIN`, `YAZIO_PASSWORD` | `intake`, `meals`, `goals`, `log`, `diary` |
| `PERSONAL_TRAINER_DB` | Optional, default `personal_trainer.db` |
| `EASYCOOP_BASE_URL`, `EASYCOOP_STORE` | Optional, default `https://www.easycoop.com` and `c_901` |
| `EASYCOOP_PAGE_SIZE` | Optional, default 100; 1-500 (above 500 the API silently returns nothing) |
| `EASYCOOP_REQUEST_DELAY_S` | Optional, pause between catalogue requests, default 1.0 |

## One clone per person

Each person has their own clone of this repo, e.g. `FamilyPersonalTrainers/LucaPersonalTrainer`
and a sibling folder per family member. The code is the same everywhere and is updated with
`git pull`; the personal files below are git-ignored and exist only in that person's clone:

| File | Content |
|---|---|
| `.env`, `.garmin_tokens/` | The person's own credentials and Garmin session |
| `personal_trainer.db` | Tape measurements and the catalogue copy |
| `PROFILE.md` | Profile, devices, goals pointer, data history; loaded by `CLAUDE.md` |
| `plan_inputs.yaml` | Training week, meal-plan and training rules, pantry, supplements |
| `open_items.md` | Opened perishable packages still to finish, with their use-by date; kept by Claude (see `CLAUDE.md`) |
| `docs/`, `CONTEXT.md` | Goals, gym programme, vocabulary |

To set up a new person: clone the repo, follow Setup above with their credentials, copy
`plan_inputs.example.yaml` to `plan_inputs.yaml`, and write `PROFILE.md`. `CLAUDE.md` is
shared: change it in one clone, commit, and `git pull` in the others.

The CLI reads `.env` and the database from the folder of the code it runs, so run it from
the person's own clone. The `pt` function below points to one fixed clone: with several
clones, define one function per person or use `.venv/bin/python -m personal_trainer.cli`.

## Usage

Help and usage lines call the program `pt`: a zsh function that runs the CLI from any
directory (kept in `~/.oh-my-zsh/custom/personal_trainer.zsh`, outside the repo):

```sh
pt() {
  PYTHONPATH=~/PersonalTrainer ~/PersonalTrainer/.venv/bin/python -m personal_trainer.cli "$@"
}
```

Every command has `--help` with its options, defaults and an example (`pt meals --help`).
Without the function, run the module from the repo root as below.

```sh
.venv/bin/python -m personal_trainer.cli --help

# Garmin
.venv/bin/python -m personal_trainer.cli weight --from 2026-09-01
.venv/bin/python -m personal_trainer.cli activities --from 2026-09-01
.venv/bin/python -m personal_trainer.cli summary --from 2026-09-01

# Gym sessions (Hevy by default, start times shown in local time)
.venv/bin/python -m personal_trainer.cli workouts --from 2026-09-01 [--source technogym] [--json]

# Food diary
.venv/bin/python -m personal_trainer.cli intake --from 2026-09-01
.venv/bin/python -m personal_trainer.cli meals --from 2026-09-01    # food by food, per-meal totals; own recipes in cooked grams
.venv/bin/python -m personal_trainer.cli goals --date 2026-10-09    # kcal, protein, carb, fat goals set in the app
.venv/bin/python -m personal_trainer.cli log --meal dinner --name "Dinner out (estimate)" --kcal 900 --protein 50
# Write a day's plan of products, all entries or none; print each entry id
# plan.json: {"date": "2026-10-08", "entries": [{"meal": "lunch", "product": "<YAZIO product id>", "grams": 80}]}
.venv/bin/python -m personal_trainer.cli diary write plan.json [--allow-filled] [--json]
.venv/bin/python -m personal_trainer.cli diary delete ENTRY_ID [ENTRY_ID ...]

# Body circumferences, in cm (sites: neck, chest, waist, hips, arm, thigh)
.venv/bin/python -m personal_trainer.cli measure add waist=90 hips=100 --date 2026-09-01
.venv/bin/python -m personal_trainer.cli measure list

# EasyCoop food catalogue: download it and replace the local copy (about 10 minutes)
.venv/bin/python -m personal_trainer.cli catalog sync
# Re-read the stored nutrition labels into per-100 g values, no network (after a parser fix)
.venv/bin/python -m personal_trainer.cli catalog reparse
# Search the local copy, no network: text, category, per-100 g bounds, sort
.venv/bin/python -m personal_trainer.cli catalog search --category "Latte, Latticini, Uova" --min-protein 10 --max-fat 3
.venv/bin/python -m personal_trainer.cli catalog search "petto di pollo" --sort protein-per-euro --json
```

Date ranges default to the last seven days. `--json` prints machine-readable output; in
`meals --json` each entry also carries `entry_id` (the diary entry id), `food_id` (the
product or recipe id, `null` for quick entries) and `kind` (`product`, `recipe` or
`quick`: what `food_id` points to, since a recipe can be shown in grams like a product).

`diary write` checks every entry before writing any (meal slot, date not in the past,
grams above 0, product id known to YAZIO, slot still empty unless `--allow-filled`) and
exits with code 2 listing every problem. If a write fails halfway it deletes the entries
already written; if that fails too, it prints the `diary delete` command to run by hand.
Recipes are not supported yet.

## Structure

Each external service has a client (one method per HTTP endpoint) and a service
(turns raw responses into typed models):

```
personal_trainer/
  cli.py            command-line entry point
  config.py         .env loading and validation
  garmin/  hevy/  technogym/  yazio/   client.py + service.py (+ models.py)
  measurements/     SQLite repository for tape-measure readings
  easycoop/         catalogue client, models, sync service and SQLite repository
tests/              pytest suite, no network calls
```

## Tests

```sh
.venv/bin/python -m pytest -q
.venv/bin/mypy   # type check; files and settings in pyproject.toml
```

## Personal data

Credentials, tokens, the measurement database and the personal notes
(profile, plan inputs, goals, training programme) are git-ignored and never committed.
See "One clone per person" for the full list.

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

The catalogue mirrors the "Emilia 1 Dark Store" warehouse EasyCoop ships from,
not a physical store: a product may be missing or priced differently on the shelf.

Tables (in `PERSONAL_TRAINER_DB`; column comments in `personal_trainer/easycoop/repository.py`):

| Table | Content |
|---|---|
| `catalogue_products` | One row per sku: name, stock status, regular / final / promo price, promo dates, price unit (`KG`, `LT`, `PZ`) and package size, price per unit, brand, EAN, ingredients, allergens, flags, raw `valori_nutrizionali` JSON, per-100 g `kcal`, `protein_g`, `carbs_g`, `sugars_g`, `fat_g`, `saturated_fat_g`, `fibre_g`, `salt_g`, and `attributes_missing` (1 when the shop failed on the product's attributes: unknown, not absent) |
| `catalogue_product_categories` | The in-scope categories each sku is listed in |
| `catalogue_syncs` | Time of the last successful full sync |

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

`catalog search` reads only the local copy and prints a table (or `--json`, an
object with `synced_at`, `excluded_without_nutrition` and `products`). The first
line gives the time of the last full sync.

- Filters: words that must all appear in the name (any order; case is ignored
  for unaccented letters only, a SQLite `LIKE` limit),
  `--category` by name, and per-100 g bounds `--min-protein`, `--max-kcal`,
  `--max-fat`, `--max-saturated-fat`, `--max-carbs`, `--max-sugars`,
  `--min-fibre`, `--max-salt`.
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
