---
name: onboarding
description: "Interview a new person in a clone not set up yet and write their files, so the advisor can plan their meals from the first day."
disable-model-invocation: true
---

You set up this clone for the person it belongs to. The interview reads everything a
command can read, asks only what no command shows, and writes the person's files at the
end. It takes about 25 minutes, in one session.

- `pt` means `.venv/bin/python -m personal_trainer.cli`, run from the repo root.
- A **configured clone** is a clone with `PROFILE.md` (`GLOSSARY.md`).
- `O` is the onboarding day, today. Resolve it, and every date derived from it, with a
  command (`date`, or Python's `datetime`); mental date arithmetic gets dates wrong.
- The **answers** are what the person says, kept in the conversation until phase 10.

## Rules of the interview

- **Read, don't ask.** What a command shows (Garmin profile, weigh-ins, activities, gym
  sessions, pantry, diary) is read and proposed for confirmation. A question goes only to
  what no command shows. Read nothing of another clone: another folder's diary, files or
  Claude Code memories stay theirs.
- **Every question has a consumer**: a field of `plan_inputs.yaml`, a section of
  `PROFILE.md`, a step of `/plan-menu` or `/chef`, the first target. Meal times and the
  food budget have none: leave them out.
- **Rules come from the answers.** At the end of each area, phrase in Italian the rule
  an answer implies and propose it ("pranzi al lavoro: aggiungo 'Pranzo del martedì al
  lavoro: trasportabile'?"); the person confirms or corrects it. The summary shows the
  confirmed rules as short labels.
- **Choices, not open questions.** Ask in Italian, a few numbered questions per turn,
  with lists to pick from. "Non so" is always an answer; every health question also
  takes "preferisco non dirlo", recorded as such, never pressed.
- **No hand math.** Kcal and macros come from `pt goals estimate` (phase 8); dates and
  sums from a command.
- **One session, writes at the end.** Phases 1-9 change nothing: no file, no Grocy
  stock, no diary entry, no YAZIO goal, no tape measurement, no Claude Code memory.
  Every write waits for the "ok" of phase 10. A session cut short leaves the clone as it
  was, and the next `/onboarding` starts over from phase 0.

## Phase 0. Checks and reads

Run the steps in this order. Steps 1 and 2 come before any read of a data source: each
can end the skill.

### 1. Worktree

Run `git rev-parse --path-format=absolute --git-dir --git-common-dir` from the repo root.

- **Two different paths**: this is a linked git worktree. Stop with "Lancia `/onboarding`
  dalla clone principale, non da un worktree", naming the main clone (the folder that
  holds the common git dir). A worktree has no `PROFILE.md` of its own, so the interview
  would start there and its YAZIO goals would overwrite the measured target of the
  person whose clone it is.
- **The same path twice**: the main clone. Go on to step 2.
- **The command fails** (not a git repository, e.g. a copy exported with `git archive`):
  there is no worktree. Go on to step 2.

### 2. Configured clone

`PROFILE.md` is in the repo root: the clone is configured. Stop here, change nothing and
read no source. Reply that the clone is already set up, and where each thing
`/onboarding` would do is done instead:

- **A fact or a rule** (a food not liked, a new habit, a training change): say it in a
  normal session; the advisor edits `PROFILE.md` or `plan_inputs.yaml` (`CLAUDE.md`,
  "Nutritionist": an ordinary edit).
- **A rule with a rule reference** such as `(P3, report 2026-10-12)`: in a normal
  session too, which follows `.claude/skills/adopt-report/adopted-rules-by-hand.md`.
- **The target, its first measurement, the reviews, a goal change**: in a normal session
  too, which follows `.claude/skills/target-check.md` and proposes each step when its
  date comes.
- **New foods**: `/plan-menu`, step 3 (new foods at home and purchases).

A configured clone is corrected with normal edits like these: the interview runs only
on a clone without `PROFILE.md`.

### 3. Files already there

Without `PROFILE.md`, the person may have started by hand, or an earlier `/onboarding`
stopped on a failed write in phase 10. Read `plan_inputs.yaml` (its `onboarding` block
included) and every file of `docs/goals/`, when they exist. Their values are the starting
answers of the interview: the phase that asks each one proposes it for confirmation ("ho
letto che il lunedì corri: confermi?") instead of asking it. The final write merges into
`plan_inputs.yaml` and never overwrites or deletes what it holds; a goals document follows
"A failed write" of phase 10.

### 4. Reads

Garmin, Hevy and YAZIO calls fail inside the sandbox (TLS proxy): run them with the
sandbox disabled. `pt grocy` works inside it once the host of `GROCY_URL` is allowed.

`D28` is today minus 28 days.

- **Energy balance**: `pt trend --json`. Exit code 2 has two causes, told apart by the
  error line: "Garmin profile: ..." means the profile lacks sex, birth date or height
  (phase 2 asks to complete it); "Configuration error: ..." means `.env` lacks a setting
  (the README's "Setup" is not finished).
- **Weight**: `pt weight --from D28`.
- **Activities**: `pt activities --from D28`.
- **Gym**: `pt workouts --from D28 --json` (Hevy). A failure for a missing Hevy key
  means the person has no Hevy account.
- **Pantry**: `pt grocy list --json`, with no `grocy sync`: the sync takes grams off the
  stock, and the first one is a dry run in phase 9.
- **YAZIO diary**: `pt intake --from D28 --json`, `pt foods usual --json`, `pt goals
  --json`.

A read that fails gives its reason; go on with the others. Then:

- A "Configuration error" of a Garmin, YAZIO or Grocy read (every read but the gym one,
  where `HEVY_API_KEY` missing means no Hevy account), or a Grocy read that still fails
  with its host allowed: stop here and say which setting or service to fix (README,
  "Setup"). The interview needs Garmin for the weight, YAZIO for the product ids and
  Grocy for the pantry, and nothing has been written.
- Otherwise go on to phase 1.

Done when every read above has its result or its error in hand, and `trend` its exit
code.

## Phase 1. Opening and training week

Open in one message:

1. "Ci vogliono circa 25 minuti; scrivo tutto solo alla fine." Every question takes
   "non so".
2. What phase 0 read, one line per source (e.g. "Garmin: profilo completo, 14 pesate
   nell'ultimo mese"; "YAZIO: due giorni registrati, troppo pochi per dirmi cosa mangi";
   "Hevy: nessuna seduta"), and the files of phase 0 step 3, when there were any.
3. The proposed training week, as a table of the seven days, and "Fai altro sport che
   Garmin non registra?".

The week comes from the activities and the gym sessions of the 28 days: a weekday holds
a kind of session when sessions of that kind fall on it in at least 2 of the 4 weeks.
Write each kind with the tokens of `.claude/skills/ride-goal.md`, so a cardio day gets its
cardio goal: `road_bike` (outdoor ride), `indoor_bike` (trainer session), `run`, `gym`;
another sport as one lowercase word (e.g. `swim`, `yoga`). A `training_schedule` already in `plan_inputs.yaml` is the
starting answer: show where Garmin disagrees with it. Ask the whole week only when Garmin
and Hevy have no session in the 28 days and there is no `training_schedule`.

An occasional activity ("il sabato a volte una camminata lunga") stays out of the week,
which lists what is done every week; it counts in the activity question of phase 2.

Done when the person confirms a list for each of the seven days.

## Phase 2. The four answers of the first target

Ask the four together:

1. **Goal**: lose some fat, or keep the weight → `lose` or `maintain`.
2. **Activity outside sport**, the typical day: a) mostly seated → PAL 1.4; b) seated
   but walks a lot, over ~8000 steps → 1.5; c) standing much of the day → 1.6; d)
   standing with physical work → 1.7.
3. **Cardio and weights**: for each cardio kind of the week, the hours a week and what
   records it. Three cases: Garmin (read by `pt`); another device `pt` cannot read (e.g.
   Apple Watch) → the daily mean of active kcal over the last 4 weeks, read in that
   device's app; no device → the activity and how hard (e.g. "corsa a 9 km/h"), for its
   MET in phase 8. Weights yes or no: Hevy sessions answer it; ask only without them.
4. **Carbs or fat**: whether they would rather eat less of one ("meno pane e pasta",
   "non rinuncio all'olio") → `carbs`, `fat`, or none.

Then the body data the target needs, each read before it is asked:

- **Garmin profile incomplete** (`trend` exit 2, "Garmin profile: ..."): ask the person
  to complete it now in Garmin Connect (sex, birth date, height), then run `pt trend
  --json` again. When they cannot now, ask sex, birth date and height (on exit 2 `trend`
  prints none of them, and its error line does not always say which is missing), use them
  for the target, and add "completare il profilo Garmin" to the to-do list: `pt trend`
  needs it for the first measurement.
- **No weigh-in in the 28 days**: ask the current weight, and explain the daily weigh-in
  the first measurement needs, every morning on waking, before eating: as a user of the
  household's Garmin scale, or entered by hand in the Garmin Connect app. A weigh-in
  entered by hand reaches `pt weight` and `pt trend` with the weight only, without body
  fat, so `trend` will show no fat or lean mass. Add "pesarsi ogni mattina su Garmin" to
  the to-do list.
- **Waist**, optional: propose measuring it once a week, same day, on waking, before
  eating, with the weigh-in, as the tape-measure item of `CLAUDE.md`, "Data sources",
  says. A reading the person has now is recorded in phase 10 with its day; either way,
  the summary lists the waist as an optional to-do.

These answers wait for phase 8 and go to `PROFILE.md` (Body, Devices, Training, Goal) and
to the goals document.

Done when goal, PAL, weights, preference, and each cardio kind with hours and device
(with its daily mean or activity) are answered, and sex, age, height and weight each
come from Garmin or from the person.

## Phase 3. Health

Health comes before foods: an allergy changes the lists of phase 5. Say why the questions
are asked (avoid foods that harm, and know when to send to a doctor instead of changing
the menu), and that each takes "preferisco non dirlo":

1. Intolerances or food allergies?
2. Conditions or medicines that touch eating (thyroid, blood sugar, blood pressure)?
3. Pregnant or breastfeeding?
4. Problems with food in the past (very strict diets, binges)?
5. Injuries or pains that limit sport?
6. Is the menstrual cycle regular? (Only to read the weigh-ins: the days before it the
   weight can rise 1-2 kg of water.)

What each answer does, besides going to `PROFILE.md`, "Health":

- **An intolerance or allergy** leaves its foods out of the lists of phase 5, and gives a
  rule that keeps them out of every plan ("Niente latticini con lattosio: intolleranza").
- **Pregnancy or breastfeeding** makes the goal `maintain` whatever phase 2 said: say so.
- **Reported fatigue or an irregular cycle**, and a pain that grows or lasts: say it is
  for a doctor, not something to fix with the menu (`CLAUDE.md`, "Giving diet advice",
  rule 5).
- **A past eating disorder**: record it; say that a weight-loss plan is best agreed with
  their doctor, and go on.
- **The cycle**, regular or not, is a note for reading the weight.

Done when each of the six has an answer.

## Phase 4. Meals and logging method

1. Which meals they eat. The diary has four slots: `breakfast`, `lunch`, `snack`,
   `dinner`; several snacks share `snack`.
2. The biggest meal and the smallest.
3. A meal where a small portion leaves them hungry ("a cena mi serve un piatto pieno").

From the answers, propose `meal_split`: each slot's share of the day's goals, in percent,
the four adding up to 100, 0 for a slot they skip (e.g. 20 / 30 / 10 / 40). Never in
kcal: the target comes in phase 8. Propose the rules the answers imply (a meal never
skipped, a minimum portion, a meal eaten at work).

Then propose how to log in YAZIO, the method the commands are built around (README,
"Limits"): meat, fish, pasta and rice weighed raw; a home-made dish as an own YAZIO
recipe, weighed cooked, with the portion count set to the cooked grams. An own YAZIO
recipe is explained the first time a plan has one. The answer decides the YAZIO products of
phase 5: raw ones for food weighed raw.

Done when the person confirms a `meal_split` of four slots adding up to 100, and the
logging method.

## Phase 5. Foods, meal by meal

For each slot the person eats, in diary order, one round of four steps:

1. **Two lists.** "In dispensa adesso": the pantry products at home (`always_home`, or
   grams above 0) that fit the meal. "Altri cibi comuni": the slot's list of
   [common-foods.md](common-foods.md). Both leave out the foods phase 3 ruled out. Ask
   the drinks and condiments of the meal every time (coffee with sugar, wine, oil): their
   kcal are rarely said unasked.
2. **Near foods.** For the foods picked, 2-3 similar ones and one that improves the meal
   ("yogurt greco → skyr, kefir?"; "ricotta sotto la marmellata?" for satiety).
3. **Rules.** Propose the rules the answers imply: a food or a pairing never eaten, a
   meal always sweet, leftovers ("avanzi della cena": a habit, not a food, so a rule).
4. **YAZIO table.** One row per food: food, YAZIO product, id. The person corrects only
   the wrong rows. Pick each product in this order:
   1. a pantry product: its `yazio_id`;
   2. the brand the person names;
   3. `pt yazio search "<words>"` in Italian: an Italian product, in grams (ml for a
      drink), verified first, raw when the person weighs that food raw (not "Merluzzo
      cotto" for raw cod);
   4. no fit: search once more with other words (real case: "kefir" returns only German
      products, "kefir bianco" finds Milk's); still nothing: the id stays empty, and the
      person adds the food in the app at the first `/plan-menu`.

A dish is declared as its ingredients, each with its own row. A food named twice in two
slots is one row per slot. A food the person has at home and the pantry lacks is noted
for phase 9.

Done for a slot when every food picked has its row with an id or an empty id, and the
drinks and condiments were asked; done for the phase when every slot eaten is done.

## Phase 6. Habits around the foods

Ask, then propose the rules each answer implies:

1. **Fixed foods and variety**: something eaten every day (a fruit, the morning coffee),
   and how much repetition they bear ("a cena mai la stessa proteina due giorni di
   fila").
2. **Meals out and free meals**: recurring meals away from home (lunch at work, with or
   without a microwave) and meals not weighed (a Saturday aperitivo), to be logged as an
   estimate.
3. **Shared meals and shop**: which meals are shared with the household, same dish or
   not, who cooks, and where the groceries are bought.
4. **Household dishes** (e.g. Friday pizza): weighed ingredient by ingredient → its
   ingredients join the slot's foods with a YAZIO table as in phase 5, plus a rule
   naming the dish; not weighed → a free meal logged as an estimate, as a rule.
5. **Other people's products**: pantry products that belong to someone else and must
   stay out of their plans (every product at home is open to every person's plan unless
   a rule excludes it, `CLAUDE.md`, "Pantry").

Done when each of the five has an answer and its rules are confirmed.

## Phase 7. Kitchen and supplements

1. **Kitchen**, one short question: how well they cook, the equipment (oven, air fryer,
   microwave only), whether workday meals must be quick.
2. **Supplements**: for each, what it is, the dose, the meal it is taken with (`slot`:
   `breakfast`, `lunch`, `snack`, `dinner`, `any`, or `most_fat` for one taken with the
   fattiest meal) and the months (none: all year; turn "inverno" into months by asking).
   No YAZIO search: say to log the first dose in the app as a product, never as a quick
   entry; the first `/plan-menu` fills `yazio`, `yazio_id` and `grams` from the diary.

A supplement tied to a blood test (e.g. vitamin D, iron, B12): name the test that tells
whether it is needed and at what dose; the person decides, the dose stays as they said.

Done when the kitchen question is answered and each supplement has name, dose, slot and
months.

## Phase 8. First target

The target comes after the foods, so the person answered them before seeing a number.
Every number of this phase comes from `pt goals estimate`, every date from a command.

### 1. The estimate

Run `pt goals estimate --json` with the phase 2 answers:

| Option | From |
|---|---|
| `--sex`, `--height` | the Garmin profile (`profile` of `pt trend --json`); `trend` still exits 2: the answers of phase 2 |
| `--age` | `age` of `pt trend --json`; `trend` still exits 2: the years from the birth date asked, by a command |
| `--weight` | the mean of the weigh-ins of the last 7 days (`pt weight --from <O − 7>`, mean by a command); none: the latest of the 28 days; none at all: the weight asked in phase 2 |
| `--pal` | the activity outside sport |
| `--goal` | `lose` or `maintain`; `maintain` in pregnancy or breastfeeding (phase 3) |
| `--weights` | when the person lifts weights |
| `--cardio-hours` and the cardio option | below |
| `--fewer` | `carbs` or `fat`, left out for none |

**Cardio.** A cardio kind recorded on Garmin adds nothing to the command's number: on its
days the goals document's cardio-day rule applies (`.claude/skills/ride-goal.md`). The
command takes one cardio option:

- every cardio kind on Garmin: `--cardio-garmin`, `--cardio-hours` the week's total;
- a kind on another device: `--device-kcal-per-day` with its daily mean, `--cardio-hours`
  the week's total; one device recording two kinds gives one daily mean;
- a kind with no device: `--met` with the MET of the Compendium of Physical Activities
  (Ainsworth 2011) for the activity and pace the person named, `--cardio-hours` the hours
  of that kind only (the command multiplies them by the MET). With a kind on Garmin too,
  the carb minimum of more than 5 hours a week then sees only those hours: when the
  week's total is over 5 and that kind's hours are not, the goals document says so;
- a kind on another device and a kind with no device: `--device-kcal-per-day` for the
  device, `--cardio-hours` the week's total; the kind with no device stays out of the
  number, and the goals document says so;
- no cardio: no cardio option, no `--cardio-hours`.

The goals document records what was passed for each kind.

### 2. Showing it

In Italian: kcal, protein, carbs and fat; the command's `steps`, one line each; the label
**stima**; the expected error, about ±240 kcal a day; the date of the check (`O` + 21) and
of the first measurement (`O` + 35, the first week left out plus 28 days of daily
weigh-ins), both computed with a command. When a cardio kind is on Garmin, say that its
days get more kcal (half the session's active kcal) and more carbs.

### 3. Exit code 6

The macros do not fit together at those kcal (e.g. a woman of 60 kg, 165 cm, 30 years,
PAL 1.4, 6 hours of cardio a week on Garmin: the carb minimum leaves too little fat).
Never force them. The command's line names the least kcal where the macros fit ("they fit
from 1980 kcal") and the maintenance, with the cardio kcal the target adds ("maintenance
1664 kcal"). Say in Italian what it printed, then:

- **Goal `lose`, least kcal at or under the maintenance**: a smaller deficit fits. Run
  `pt goals estimate --kcal <least kcal>` with `--height`, `--weight`, `--goal`, and
  `--weights`, `--cardio-hours`, `--fewer` as in step 1, and `--json`; it exits 0. Propose
  it as the target, with its deficit, maintenance − least kcal, computed with a command.
  The person accepts it or declines it. The goals document records both runs.
- **Least kcal above the maintenance, or goal `maintain`**: no deficit makes them fit.

No fitting target, or the person declines it: there is no first target. Say why; the YAZIO
goals stay as they are, no goals document is written, and the summary says so. The rest of
the interview goes on.

### 4. Dry run

`pt goals set --kcal <kcal> --protein <protein_g> --carb <carb_g> --fat <fat_g>
--dry-run`, outside the sandbox, with the four numbers of the target as the command
printed them: it shows the goals YAZIO has today and the new ones, and writes nothing.
Show both. The person confirms; the write waits for phase 10.

Done when the person confirmed the target and its dry run, or there is no first target
and the person heard why.

## Phase 9. Pantry, the first sync

`grocy sync` takes off the pantry the diary entries of the last days. Another clone may
have counted some of those foods at home since, so the first sync of this clone could
take the same grams off twice (`CLAUDE.md`, "Pantry", its "double deduction").

1. Run `pt grocy sync --dry-run`. No line: say so and go to step 2.
2. For each line (day, product, grams, grams left), ask whether those grams are already
   off the count, that is whether someone counted that product at home after that day.
   `grocy stock set` records every entry of its product in the sync window as counted,
   so the decision is per product, from the answers of its lines. Record it for phase
   10:
   - **every line counted** → `pt grocy stock set ID <grams Grocy holds then>`: the
     grams stay, the entries count as eaten;
   - **no line counted** → nothing: the first real sync takes them off;
   - **some lines counted** → `pt grocy stock set ID <grams Grocy holds then − grams of
     the lines not counted>`;
   - **"non lo so"** on a line, or a line with missing grams → a count of the product at
     home now, then `pt grocy stock set ID <counted grams>`, less the portions
     `CLAUDE.md`, "Pantry", rule 4, takes off.

   "Then" is the moment of the write: phase 10 reads the grams again (`pt grocy list --id
   ID --json`), since another clone may sync in between. Its arithmetic is done with a
   command, not by hand.
3. For each food at home that the pantry lacks (phases 5 and 6), what `CLAUDE.md`,
   "Pantry", rules 2 and 3, need: first `pt grocy list --search NAME` (a product
   already there takes only its grams); otherwise where it is kept, `always_home` or grams, its EAN or YAZIO
   product, the grams at home and, for a perishable, the printed date.

Done when every line has its decision and every new food has what rules 2 and 3 need.

## Phase 10. Summary and write

### Summary

One message in Italian, then one question: "Va bene? Scrivo solo dopo il tuo ok."

- **Fatti** (`PROFILE.md`), by section.
- **Settimana** (`training_schedule`).
- **Regole**: every confirmed rule as a short label ("niente uova intere", "merenda
  sempre").
- **Pasti**: the `meal_split`; the declared foods per slot, the ones without an id named.
- **Integratori**: name, dose, slot, months.
- **Dispensa**: the Grocy commands of phase 9, in plain words.
- **Primo target**: kcal, protein, carbs and fat with the label "stima" and ±240 kcal;
  the YAZIO goals of today and the new ones, from the dry run; the dates of the check and
  of the first measurement. No first target (phase 8, step 3): why, and that the YAZIO
  goals stay as they are.
- **Cose da fare**: completing the Garmin profile, the daily weigh-in, the weekly waist
  (optional), logging the first dose of each supplement as a product, adding in the app
  the foods without an id at the first `/plan-menu`. Only the ones that apply. The
  profile and the weigh-ins are due before the check (`O` + 21): the first measurement
  reads them.

A correction updates the summary and asks again. Write only after the "ok".

### Where each answer goes

`PROFILE.md` holds facts, which change how the data is read; `diet_rules` holds rules,
which change what goes into a plan.

| Answer | Where |
|---|---|
| Training week | `training_schedule` |
| Foods eaten per slot, drinks and condiments, ingredients of weighed household dishes | `onboarding.declared_foods` |
| Size of each meal | `onboarding.meal_split` |
| Foods and pairings excluded (taste, allergy), other people's products, fixed foods, variety, meals eaten, minimum portions, meals out, free meals, household dishes | `diet_rules` |
| Supplements | `supplements` |
| Sex, birth date, height, weight asked in place of Garmin | `PROFILE.md`, "Body" |
| Devices, what records each sport, the daily mean of active kcal of another device | `PROFILE.md`, "Devices" |
| Sports, hours, how hard a cardio no device records, weights, activity outside sport | `PROFILE.md`, "Training" |
| Goal (`maintain` for pregnancy or breastfeeding), carbs or fat preference | `PROFILE.md`, "Goal" |
| The answers phase 8 passed to `pt goals estimate`, the estimate, its dates | the goals document `docs/goals/<O>.md` ([goals-document.md](goals-document.md)) |
| The confirmed target | YAZIO goals (`pt goals set`) |
| Logging method, kitchen | `PROFILE.md`, "Food habits" |
| Health answers, "preferisco non dirlo" included | `PROFILE.md`, "Health" |
| `O`, start of the reliable diary; weigh-ins and tape since when | `PROFILE.md`, "Data notes" |
| Shared meals, who eats from the pantry without a diary, shop | `PROFILE.md`, "Family" |

### Write

In this order; each write starts only when the one before succeeded.

1. **`plan_inputs.yaml`**. Without it, copy `plan_inputs.example.yaml` first. Edit as
   step 7 of `/plan-menu` says (lines in place). Keep every entry already there, the
   starting answers of phase 0 step 3 included, and add the new ones:
   - `training_schedule`: the confirmed week;
   - `diet_rules`: the confirmed rules, one entry each, in Italian, ending with
     `(deciso <O>)` as step 7 of `/plan-menu` writes them;
   - `supplements`: `name`, `dose`, `slot`, `months` for each;
   - `onboarding`, in the form of `plan_inputs.example.yaml`: `until` = `O` + 28 days,
     computed with a command; one `declared_foods` entry per food and slot, `yazio_id`
     empty when phase 5 found none; `meal_split` with the four slots. A block already
     there (an earlier run) is updated in place, its foods kept.

   Then check, without writing: `.venv/bin/python -c "import yaml;
   yaml.safe_load(open('plan_inputs.yaml'))"` parses, and `meal_split` adds up to 100.

2. **The goals document**, when phase 8 gave a first target: `docs/goals/<O>.md` in the
   form of [goals-document.md](goals-document.md), creating `docs/goals/` when it is
   missing. One left by an earlier run: "A failed write" below.
3. **Grocy**, with the host of `GROCY_URL` allowed: `pt grocy product add` for each new
   food (with `--ean` it calls YAZIO: outside the sandbox), and `pt grocy stock add` for
   its grams unless it is `always_home`; then `pt grocy stock set` for the products of
   phase 9 that take one; then `pt grocy sync`, the first real sync.
4. **Waist**, when phase 2 got a reading: `pt measure add waist=<cm> --date <day>`.
5. **YAZIO goals**, when phase 8 gave a first target: `pt goals set --kcal … --protein …
   --carb … --fat …` outside the sandbox, the four numbers of the confirmed dry run. Then
   read `pt goals --json`: its kcal, protein, carbs and fat must equal the target. A
   difference is a failed write.
6. **`PROFILE.md`, last.** Copy `PROFILE.example.md`: the title with the person's name,
   each section's comment replaced by its facts, each fact with the date `O`. A section
   with no answer says so ("nessuna risposta"). Goal names the goals document written in
   step 2, or the one kept from an earlier run ("A failed write"), or says there is no
   first target yet and why.

**A failed write** stops the sequence: say which writes are done and which is not, and
`PROFILE.md` stays unwritten. The clone stays not configured, so the next `/onboarding`
runs again and reads the files already written as its starting answers (phase 0, step
3). Grocy and the tape measurements hold no starting answers: before writing them again,
that run reads what the failed run left (`pt grocy list --search NAME`, `pt measure
list`) and writes only what is missing, so no grams or reading count twice.

A goals document labelled `stima` that the failed run left gives its answers as starting
answers, and phase 8 runs the estimate again. In phase 10:

- the YAZIO goals of phase 0 (`pt goals --json`) and the new target both equal its diet
  table: the target reached YAZIO on its day. Keep the document, its name and its dates;
  skip the YAZIO write.
- otherwise the target never reached YAZIO, or changed: write `docs/goals/<O>.md` with
  this run's numbers and dates, and delete the old file when its name differs. Its dates
  would count from a day YAZIO did not hold the target.
- no first target this time (phase 8, step 3): delete the old file; when YAZIO holds its
  target, say so: the YAZIO goals stay as they are.

A goals document without the label, written by hand, stays as it is.

Nothing goes to Claude Code memories: a stable preference is a `diet_rules` line, a fact
a `PROFILE.md` line.

Done when `PROFILE.md` is written after every other write succeeded. Then reply, in
Italian: what was written; that from tomorrow `/plan-menu` builds the menus from their
foods; the to-do list.
