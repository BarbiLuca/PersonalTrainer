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
| Local SQLite | Body circumferences taken with a tape measure | — |

The unofficial APIs can break without notice.

## Setup

Requires Python 3.12+.

```sh
python -m venv .venv
.venv/bin/pip install garminconnect requests python-dotenv pytest   # versions in pyproject.toml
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
| `YAZIO_LOGIN`, `YAZIO_PASSWORD` | `intake`, `meals`, `log` |
| `PERSONAL_TRAINER_DB` | Optional, default `personal_trainer.db` |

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
.venv/bin/python -m personal_trainer.cli log --meal dinner --name "Dinner out (estimate)" --kcal 900 --protein 50

# Body circumferences, in cm (sites: neck, chest, waist, hips, arm, thigh)
.venv/bin/python -m personal_trainer.cli measure add waist=90 hips=100 --date 2026-09-01
.venv/bin/python -m personal_trainer.cli measure list
```

Date ranges default to the last seven days. `--json` prints machine-readable output.

## Structure

Each external service has a client (one method per HTTP endpoint) and a service
(turns raw responses into typed models):

```
personal_trainer/
  cli.py            command-line entry point
  config.py         .env loading and validation
  garmin/  hevy/  technogym/  yazio/   client.py + service.py (+ models.py)
  measurements/     SQLite repository for tape-measure readings
tests/              pytest suite, no network calls
```

## Tests

```sh
.venv/bin/python -m pytest -q
```

## Personal data

Credentials, tokens, the measurement database and the personal notes
(profile, goals, training programme) are git-ignored and never committed.
