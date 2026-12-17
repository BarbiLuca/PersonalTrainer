# PersonalTrainer

Claude as the diet and training advisor of one person, grounded in their real
measurements, food diary and pantry.

## Recipes

**Chef**:
The agent that creates a Recipe on request, healthy and fitted to the person's diet.
_Avoid_: personal chef, cook

**Recipe**:
A dish the Chef proposes: ingredients with grams, preparation steps and values per
portion. Once the person approves it, it is kept as a Grocy recipe.
_Avoid_: dish (for the proposal), ricetta

**Grocy recipe**:
The stored form of an approved Recipe in the pantry: its ingredients linked to pantry
products. A record only, never used to take food off the stock.

**YAZIO recipe**:
A composite food of the YAZIO diary, created by the person in the app.
_Avoid_: Recipe (they are different things)

**Quality check**:
The review of a Recipe for technical mistakes and claims without scientific basis
(e.g. 1 g of gelatine to set 1 litre of milk).

**Nutrition check**:
The review of a Recipe's portion against the meal and the day it belongs to.
_Avoid_: Nutritionist analysis (the Nutritionist is the monthly diet review)

## Diary

**Usual food**:
A product or YAZIO recipe in the diary of the last 28 days, quick entries and
supplements left out. With the declared foods, the only foods a meal plan may use
besides those at home.
_Avoid_: habitual food, frequent food, regular food

**Declared food**:
A food named in the `/onboarding` interview, written in the `onboarding` block of
`plan_inputs.yaml`, that counts as a usual food until the block's `until`.
_Avoid_: onboarding food, starter food

**Fixed food**:
A food the person eats in the same meal slot every day (e.g. the evening apple).
_Avoid_: staple

**Complete day**:
A diary day of 1000 kcal or more. A shorter day is an incomplete log, not a fast.
_Avoid_: valid day

**Slot median**:
The median daily total of one meal slot over the complete days of the 28 up to
yesterday, fixed foods and supplements left out; a complete day with the slot empty counts 0. `pt meals
slots` computes it.

## Goals

**Cardio day**:
A day whose `training_schedule` holds a cardio session: an outdoor ride, a trainer
session or a run. Defined in `.claude/skills/ride-goal.md`.
_Avoid_: ride day (the Nutritionist's ride day is a past day with a Garmin ride, a
different thing), training day (a gym-only day is not one)

**Rest day**:
A day that is not a **cardio day**. A gym-only day is a rest day.
_Avoid_: rest day for a day with no session at all (say "a day without sessions")

**Cardio goal**:
The kcal and carb goals of a cardio day when its session raises them. Computed as
`.claude/skills/ride-goal.md` says.
_Avoid_: ride goal

**Estimated target**:
The daily kcal and macro goals in YAZIO computed by `/onboarding` (`pt goals estimate`),
before the first measurement; its goals document labels it `stima`. "Target" means
those daily goals in YAZIO, never an outcome goal (a weight, a waist).
_Avoid_: estimate (alone: it is also the output of `pt goals estimate`)

**Measured target**:
The same daily goals after the first measurement, corrected with the balance implied by
the weight trend (`.claude/skills/target-check.md`); its goals document labels it
`misurato <data>`. "Target" means the daily goals in YAZIO, never an outcome goal.
_Avoid_: real target, true maintenance

**Cut**:
A phase of the plan whose target is built with a planned balance below zero (planned
balance: `.claude/skills/target-check.md`, "Terms").
_Avoid_: cut for a lowering of the kcal target (write "kcal cut")

**Maintenance phase**:
A phase of the plan whose target is built with a planned balance of zero. A name of the
plan: it says what the target aims at, not what the body is doing.
_Avoid_: maintenance (alone)

**Maintenance estimate**:
The daily kcal at which the person's weight is estimated to hold, always given with its
method and the dates of the data used. A number computed with a method, while a
**plateau** is an observation on the scale: one is not the other. Written `maintenance`
in the CLI (`--maintenance`) and in `.claude/skills/target-check.md`.
_Avoid_: true maintenance

**Plateau**:
Three or more consecutive weekly mean weights of `pt trend` within ±0.4 kg of each
other, with every diary day a **complete day**, in a phase whose planned balance is not
zero. The fact a diagnosis explains: whether its cause is water, fat or muscle is a
separate finding.
_Avoid_: stall (the mental coach's word for a moment of discouragement), stallo

## Pantry

**Pantry**:
The household's Grocy instance: one for the whole household, shared by every person's
clone.
_Avoid_: the person's pantry, dispensa della persona

**Family**:
In the pantry rules, whoever eats from the pantry without a YAZIO diary of their own
(e.g. a guest). A food the family eats too is `always_home`.
_Avoid_: household (a wider term: everyone at home, with a diary or not)

**Opened package**:
A package of a pantry product that has been opened, recorded in Grocy with `grocy stock
open`: it keeps its own, earlier use-by date and is eaten before the closed ones. An
`always_home` product is in Grocy only while a package of it is open.
_Avoid_: open item, opened perishable

## Clones

**Configured clone**:
A clone of the repo with `PROFILE.md`, the file that says whom it belongs to. Without
it, no advice is given, and `/onboarding` may run.
_Avoid_: set-up clone, clone with a profile

## Documents

**State file**:
The file that says what holds today for a topic, and since when: the phase, the rules in
force, the next review. Each fact is written once there and rewritten in place when it
changes.
_Avoid_: status, summary

**History file**:
The file that tells what was done or decided on a given day, under that date: reviews,
dated decisions, session chronicles. Entries are only added; it is never read to learn
what holds today. One exception: the last entry of the coaching log (`/mental-coach`)
is the coaching state, read by the next session, and coaching keeps no state file. The
section `PROFILE.md`, "Data notes", is not one: it is read to interpret today's data.
_Avoid_: log, archive, changelog

**Owner**:
The one file where a kind of fact is written; every other file points to it.
_Avoid_: home (the pantry's word: at home, `always_home`), source of truth
