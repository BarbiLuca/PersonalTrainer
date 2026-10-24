"""``goals estimate``: the first daily target of a person without diary history, from the interview answers."""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict

from personal_trainer.cli.common import UsageError, add_command, dump_json, positive_float, positive_int, render_grid
from personal_trainer.energy.models import TargetAnswers, TargetEstimate
from personal_trainer.energy.target import (
    CARDIO_SHARE,
    DEFICIT_SHARE,
    FAT_PCT_BY_PREFERENCE,
    FLOOR_KCAL,
    MAX_DEFICIT_KCAL,
    RESTING_REDUCTION,
    MacroConstraintError,
    estimate_target,
)

PAL_VALUES = (1.4, 1.5, 1.6, 1.7)
# Exit code when rule 6 cannot hold: none of the codes the remote commands share (2-5).
EXIT_MACRO_CONSTRAINTS = 6


def add_commands(goals_sub: argparse._SubParsersAction) -> None:
    """Register ``goals estimate``.

    @param goals_sub: Subparsers of the ``goals`` command.
    """
    cmd = add_command(
        goals_sub,
        "estimate",
        "The first daily target (kcal, protein, carbs, fat) of a person without diary history, from the "
        "/onboarding answers, with the steps of the calculation. Resting energy is Mifflin-St Jeor - 10 percent, "
        "times the PAL without exercise; losing fat takes 15 percent off, at most 500 kcal, down to 1200 kcal "
        "(women) or 1500 (men) and never above the maintenance. Cardio on Garmin adds nothing (the rest-day "
        "target: a cardio day takes its cardio goal); another device adds half its daily mean, no device "
        "half of (MET - 1) x kg x hours a week / 7. Protein 1.2-1.8 g/kg by goal and weights, on the weight "
        "at BMI 25 from BMI 30 up. Fat 30 percent (35 with --fewer carbs, 25 with --fewer fat), lowered to 20 percent at "
        "most to keep 130 g of carbs (5 g/kg with more than 5 hours of cardio a week); when even 20 percent does "
        f"not leave them, exits with code {EXIT_MACRO_CONSTRAINTS} and says why. Calls no service.",
        "pt goals estimate --sex male --age 43 --height 185 --weight 89.2 --pal 1.4 --goal lose --weights "
        "--cardio-hours 3 --cardio-garmin\n"
        "  pt goals estimate --sex female --age 35 --height 165 --weight 60 --pal 1.5 --goal lose "
        "--cardio-hours 2 --met 7 --fewer carbs --json",
    )
    cmd.add_argument("--sex", choices=["male", "female"], required=True, help="Sex, for Mifflin-St Jeor and the kcal floor. Required.")
    cmd.add_argument("--age", type=positive_int, required=True, help="Age in years. Required.")
    cmd.add_argument("--height", dest="height_cm", type=positive_float, required=True, help="Height in cm. Required.")
    cmd.add_argument(
        "--weight", dest="weight_kg", type=positive_float, required=True, help="Body weight in kg, a weekly mean when there is one. Required."
    )
    cmd.add_argument(
        "--pal",
        type=float,
        choices=PAL_VALUES,
        required=True,
        help="Activity outside sport: 1.4 mostly seated, 1.5 seated but walks a lot (over ~8000 steps), "
        "1.6 standing much of the day, 1.7 standing with physical work. Required.",
    )
    cmd.add_argument("--goal", choices=["lose", "maintain"], required=True, help="Lose fat or keep the weight. Required.")
    cmd.add_argument("--weights", action="store_true", help="The person lifts weights (raises protein).")
    cmd.add_argument(
        "--cardio-hours",
        type=float,
        default=0,
        help="Hours of cardio a week, whatever records it; needs one of the three cardio options. Default: 0.",
    )
    cardio = cmd.add_mutually_exclusive_group()
    cardio.add_argument(
        "--cardio-garmin",
        dest="cardio_on_garmin",
        action="store_true",
        help="The cardio is recorded on Garmin: nothing is added, the target is the rest-day one.",
    )
    cardio.add_argument(
        "--device-kcal-per-day",
        type=positive_float,
        help="Daily mean of the active kcal of the last 4 weeks, read in the app of a device pt cannot read "
        "(e.g. Apple Watch); half of it is added to every day.",
    )
    cardio.add_argument(
        "--met",
        type=positive_float,
        help="MET of the cardio from the Compendium of Physical Activities, for cardio no device records; "
        "needs --cardio-hours.",
    )
    cmd.add_argument(
        "--fewer",
        choices=["carbs", "fat"],
        help="The macro the person would rather eat less of: fat goes to 35 %% (carbs) or 25 %% (fat). Default: none, 30 %%.",
    )
    cmd.add_argument("--json", action="store_true", help="Print one JSON object: answers, target, steps.")
    cmd.set_defaults(handler=run_goals_estimate)


def run_goals_estimate(args: argparse.Namespace) -> int:
    """Handle ``goals estimate``: print the target as a one-row table followed by its steps, or as JSON.

    @param args: Parsed ``goals estimate`` arguments.
    @return: Exit code 0, or ``EXIT_MACRO_CONSTRAINTS`` when the macros of rule 6 cannot hold together.
    @throws UsageError: If --met comes without --cardio-hours, or --cardio-hours without a cardio option.
    """
    has_source = args.cardio_on_garmin or args.device_kcal_per_day is not None or args.met is not None
    if args.met is not None and args.cardio_hours <= 0:
        raise UsageError("--met needs --cardio-hours above 0")
    if args.cardio_hours > 0 and not has_source:
        raise UsageError("--cardio-hours needs --cardio-garmin, --device-kcal-per-day or --met")
    answers = TargetAnswers(
        sex=args.sex,
        age=args.age,
        height_cm=args.height_cm,
        weight_kg=args.weight_kg,
        pal=args.pal,
        goal=args.goal,
        weights=args.weights,
        cardio_hours=args.cardio_hours,
        cardio_on_garmin=args.cardio_on_garmin,
        device_kcal_per_day=args.device_kcal_per_day,
        met=args.met,
        fewer=args.fewer,
    )
    try:
        target = estimate_target(answers)
    except MacroConstraintError as exc:
        print(f"Macros: {exc}.", file=sys.stderr)
        return EXIT_MACRO_CONSTRAINTS
    steps = estimate_steps(answers, target)
    if args.json:
        print(dump_json({"answers": asdict(answers), "target": asdict(target), "steps": steps}))
    else:
        print(render_grid(["kcal", "protein_g", "carb_g", "fat_g"], [[str(target.kcal), str(target.protein_g), str(target.carb_g), str(target.fat_g)]]))
        print()
        print("\n".join(f"- {step}" for step in steps))
    return 0


def estimate_steps(answers: TargetAnswers, target: TargetEstimate) -> list[str]:
    """The steps of the calculation with their numbers, for the person to see what the target rests on.

    @param answers: The interview answers.
    @param target: The target computed from them.
    @return: One sentence per step, the estimate label first.
    """
    a, t = answers, target
    return [
        "Estimate, not a measurement: the person's real use can differ by about 240 kcal a day; "
        "the trend of 4 weeks of daily weigh-ins measures it.",
        f"1. Resting: Mifflin-St Jeor {t.mifflin_kcal} kcal ({a.sex}, {a.height_cm:g} cm, {a.age} years, "
        f"{a.weight_kg:g} kg) - {RESTING_REDUCTION * 100:g} % = {t.resting_kcal} kcal.",
        f"2. Maintenance without exercise: {t.resting_kcal} x PAL {a.pal:g} = {t.maintenance_kcal} kcal.",
        f"3. Deficit: {_deficit_rule(a, t)}",
        f"4. Cardio: {_cardio_rule(a, t)}",
        f"Target: {t.maintenance_kcal} - {t.deficit_kcal} + {t.cardio_kcal} = {t.kcal} kcal (from the unrounded steps).",
        f"5. Protein: {t.protein_g_per_kg:g} g/kg ({'weights' if a.weights else 'no weights'}, "
        f"{'losing fat' if a.goal == 'lose' else 'maintaining'}) x {t.protein_weight_kg:g} kg = {t.protein_g} g"
        + (" (weight at BMI 25: BMI 30 or more)." if t.protein_weight_kg != round(a.weight_kg, 1) else "."),
        f"6. Fat {t.fat_g} g ({t.fat_pct} % of the kcal; {_fat_start(a)}), carbs the rest: {t.carb_g} g "
        f"(at least {t.min_carb_g} g{', 5 g/kg for more than 5 hours of cardio a week' if t.min_carb_g > 130 else ''}).",
    ]


def _deficit_rule(a: TargetAnswers, t: TargetEstimate) -> str:
    if a.goal == "maintain":
        return "none, to maintain."
    return (
        f"{DEFICIT_SHARE * 100:g} % of the maintenance, at most {MAX_DEFICIT_KCAL} kcal, never under {FLOOR_KCAL[a.sex]} kcal "
        f"(lower end of the AHA/ACC/TOS 2013 bands, a convention) nor above the maintenance = {t.deficit_kcal} kcal."
    )


def _cardio_rule(a: TargetAnswers, t: TargetEstimate) -> str:
    if a.cardio_on_garmin:
        return (
            "recorded on Garmin, nothing added: this is the rest-day target; a cardio day takes its cardio goal "
            "(.claude/skills/ride-goal.md)."
        )
    if a.device_kcal_per_day is not None:
        return f"another device, {a.device_kcal_per_day:g} kcal a day x {CARDIO_SHARE * 100:g} % = {t.cardio_kcal} kcal on every day."
    if a.met is not None:
        return (
            f"no device, (MET {a.met:g} - 1) x {a.weight_kg:g} kg x {a.cardio_hours:g} h a week x {CARDIO_SHARE * 100:g} % "
            f"/ 7 = {t.cardio_kcal} kcal on every day."
        )
    return "none."


def _fat_start(a: TargetAnswers) -> str:
    start = FAT_PCT_BY_PREFERENCE[a.fewer]
    preference = {None: "no preference", "carbs": "fewer carbs", "fat": "fewer fat"}[a.fewer]
    return f"{start} % for {preference}, lowered only to keep the carb minimum"
