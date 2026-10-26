"""``goals estimate``: a daily target, from the interview answers (the first one of a person without diary
history), from a given maintenance or from given kcal; ``goals set``: write a target to the YAZIO goals."""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict, fields
from datetime import date

from personal_trainer.cli import yazio
from personal_trainer.cli.common import (
    UsageError,
    add_command,
    cell,
    dump_json,
    positive_float,
    positive_int,
    remote_errors_to_exit_codes,
    render_grid,
)
from personal_trainer.energy.models import FewerMacro, Goal, TargetAnswers, TargetEstimate
from personal_trainer.energy.target import (
    CARDIO_SHARE,
    DEFICIT_SHARE,
    ENDURANCE_CARB_G_PER_KG,
    ENDURANCE_HOURS_PER_WEEK,
    FAT_PCT_BY_PREFERENCE,
    FLOOR_KCAL,
    MAX_DEFICIT_KCAL,
    MIN_CARB_G,
    MIN_FAT_PCT,
    OBESE_BMI,
    PROTEIN_BMI,
    PROTEIN_G_PER_KG,
    RESTING_REDUCTION,
    MacroConstraintError,
    estimate_from_maintenance,
    estimate_macros,
    estimate_target,
)
from personal_trainer.garmin.models import Sex
from personal_trainer.yazio.models import DailyGoals
from personal_trainer.yazio.service import YazioService

PAL_VALUES = (1.4, 1.5, 1.6, 1.7)
# Exit code when rule 6 cannot hold: none of the codes the remote commands share (2-5).
EXIT_MACRO_CONSTRAINTS = 6
# Built from the rule constants so the help follows them. No percent sign: argparse
# %-formats a subcommand's help in the parent's list.
_DESCRIPTION = (
    "A daily target (kcal, protein, carbs, fat) with the steps of the calculation. From the /onboarding "
    "answers, the first target of a person without diary history: resting energy is Mifflin-St Jeor - "
    f"{RESTING_REDUCTION * 100:g} percent, times the PAL without exercise; losing fat takes "
    f"{DEFICIT_SHARE * 100:g} percent off, at most {MAX_DEFICIT_KCAL} kcal, down to {FLOOR_KCAL['female']} kcal "
    f"(women) or {FLOOR_KCAL['male']} (men) and never above the maintenance. Cardio on Garmin adds nothing "
    "(the rest-day target: a cardio day takes its cardio goal); another device adds "
    f"{CARDIO_SHARE * 100:g} percent of its daily mean, no device {CARDIO_SHARE * 100:g} percent of "
    f"(MET - 1) x kg x hours a week / 7. Protein {min(PROTEIN_G_PER_KG.values()):g}-"
    f"{max(PROTEIN_G_PER_KG.values()):g} g/kg by goal and weights, on the weight at BMI {PROTEIN_BMI} from "
    f"BMI {OBESE_BMI} up. Fat {FAT_PCT_BY_PREFERENCE[None]} percent ({FAT_PCT_BY_PREFERENCE['carbs']} with "
    f"--fewer carbs, {FAT_PCT_BY_PREFERENCE['fat']} with --fewer fat), lowered to {MIN_FAT_PCT} percent at most "
    f"to keep {MIN_CARB_G} g of carbs ({ENDURANCE_CARB_G_PER_KG} g/kg with more than {ENDURANCE_HOURS_PER_WEEK} "
    f"hours of cardio a week); when even {MIN_FAT_PCT} percent does not leave them, exits with code "
    f"{EXIT_MACRO_CONSTRAINTS} and says why. With --maintenance N (a goal change) only the deficit, protein "
    "and macros are computed from N; with --kcal N (the measurement and the reviews) only protein and macros, "
    "the kcal unchanged. Calls no service."
)


def add_commands(goals_sub: argparse._SubParsersAction) -> None:
    """Register ``goals estimate`` and ``goals set``.

    @param goals_sub: Subparsers of the ``goals`` command.
    """
    cmd = add_command(
        goals_sub,
        "estimate",
        _DESCRIPTION,
        "pt goals estimate --sex male --age 43 --height 185 --weight 89.2 --pal 1.4 --goal lose --weights "
        "--cardio-hours 3 --cardio-garmin\n"
        "  pt goals estimate --sex female --age 35 --height 165 --weight 60 --pal 1.5 --goal lose "
        "--cardio-hours 2 --met 7 --fewer carbs --json\n"
        "  pt goals estimate --maintenance 1750 --sex female --height 165 --weight 63.5 --goal lose --cardio-hours 2\n"
        "  pt goals estimate --kcal 1900 --height 185 --weight 88.4 --goal lose --weights --cardio-hours 3 --json",
    )
    mode = cmd.add_mutually_exclusive_group()
    mode.add_argument(
        "--maintenance",
        type=positive_int,
        help="Start from this maintenance in kcal (a goal change: current target minus planned balance): "
        "only the deficit, protein and macros are computed. Takes --sex, --height, --weight, --goal, "
        "--weights, --cardio-hours and --fewer.",
    )
    mode.add_argument(
        "--kcal",
        type=positive_int,
        help="Start from these kcal (the measurement at +35 days and the reviews): they come out unchanged, "
        "only protein and macros are computed. Takes --height, --weight (mean of the last week), --goal, "
        "--weights, --cardio-hours and --fewer.",
    )
    cmd.add_argument(
        "--sex", choices=["male", "female"], help="Sex, for Mifflin-St Jeor and the kcal floor. Required, except with --kcal."
    )
    cmd.add_argument("--age", type=positive_int, help="Age in years. Required from the answers.")
    cmd.add_argument("--height", dest="height_cm", type=positive_float, required=True, help="Height in cm. Required.")
    cmd.add_argument(
        "--weight", dest="weight_kg", type=positive_float, required=True, help="Body weight in kg, a weekly mean when there is one. Required."
    )
    cmd.add_argument(
        "--pal",
        type=float,
        choices=PAL_VALUES,
        help="Activity outside sport: 1.4 mostly seated, 1.5 seated but walks a lot (over ~8000 steps), "
        "1.6 standing much of the day, 1.7 standing with physical work. Required from the answers.",
    )
    cmd.add_argument("--goal", choices=["lose", "maintain"], required=True, help="Lose fat or keep the weight. Required.")
    cmd.add_argument("--weights", dest="lifts_weights", action="store_true", help="The person lifts weights (raises protein).")
    cmd.add_argument(
        "--cardio-hours",
        type=positive_float,
        default=0,
        help="Hours of cardio a week, whatever records it. From the answers it needs one of the three cardio "
        "options; with --maintenance or --kcal it only sets the carb minimum. Default: none.",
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
        help=f"The macro the person would rather eat less of: fat goes to {FAT_PCT_BY_PREFERENCE['carbs']} %% (carbs) "
        f"or {FAT_PCT_BY_PREFERENCE['fat']} %% (fat). Default: none, {FAT_PCT_BY_PREFERENCE[None]} %%.",
    )
    cmd.add_argument("--json", action="store_true", help="Print one JSON object: answers, target, steps.")
    cmd.set_defaults(handler=run_goals_estimate)

    goals_set = add_command(
        goals_sub,
        "set",
        "Write the kcal, protein, carb and fat goals to the YAZIO app, from --date on; weight, steps and water "
        "goals stay as they are. Prints the goals the app has on that day and the new ones. With --dry-run it "
        "prints them and writes nothing.",
        "pt goals set --kcal 1968 --protein 161 --carb 215 --fat 66 --dry-run",
    )
    goals_set.add_argument("--kcal", type=positive_int, required=True, help="Daily energy goal in kcal. Required.")
    goals_set.add_argument("--protein", type=positive_int, required=True, help="Daily protein goal in grams. Required.")
    goals_set.add_argument("--carb", type=positive_int, required=True, help="Daily carbohydrate goal in grams. Required.")
    goals_set.add_argument("--fat", type=positive_int, required=True, help="Daily fat goal in grams. Required.")
    # SUPPRESS: without --date here the parent's value stays, so 'goals --date D set' writes from D too
    # instead of falling back to today.
    goals_set.add_argument(
        "--date",
        dest="day",
        type=date.fromisoformat,
        default=argparse.SUPPRESS,
        help="First day the new goals apply to, YYYY-MM-DD. Default: today.",
    )
    goals_set.add_argument("--dry-run", action="store_true", help="Print the current and new goals; write nothing.")
    goals_set.set_defaults(handler=remote_errors_to_exit_codes(_handle_goals_set))


def run_goals_estimate(args: argparse.Namespace) -> int:
    """Handle ``goals estimate``: print the target as a one-row table followed by its steps, or as JSON.

    Three modes: from the interview answers (rules 1-6), from a given maintenance (``--maintenance``,
    rules 3, 5 and 6) or from given kcal (``--kcal``, rules 5 and 6).

    @param args: Parsed ``goals estimate`` arguments.
    @return: Exit code 0, or ``EXIT_MACRO_CONSTRAINTS`` when the macros of rule 6 cannot hold together.
    @throws UsageError: If an option the mode needs is missing or one of a step it skips is given, if
        --met comes without --cardio-hours, or --cardio-hours without a cardio option from the answers.
    """
    try:
        if args.maintenance is not None:
            answers, target, steps = _from_maintenance(args)
        elif args.kcal is not None:
            answers, target, steps = _from_kcal(args)
        else:
            answers, target, steps = _from_answers(args)
    except MacroConstraintError as exc:
        print(f"Macros: {exc}.", file=sys.stderr)
        return EXIT_MACRO_CONSTRAINTS
    if args.json:
        print(dump_json({"answers": answers, "target": asdict(target), "steps": steps}))
    else:
        print(render_grid(["kcal", "protein_g", "carb_g", "fat_g"], [[str(target.kcal), str(target.protein_g), str(target.carb_g), str(target.fat_g)]]))
        print()
        print("\n".join(f"- {step}" for step in steps))
    return 0


def _handle_goals_set(args: argparse.Namespace) -> int:
    return run_goals_set(args, yazio._yazio_service())


def run_goals_set(args: argparse.Namespace, service: YazioService) -> int:
    """Handle ``goals set``: print the current and new goals of the day, then write the new ones unless ``--dry-run``.

    @param args: Parsed ``goals set`` arguments.
    @param service: YAZIO service with a logged-in client.
    @return: Exit code 0.
    @throws YazioError: Reading or writing the goals failed; ``main`` maps it to exit code 3 or 5.
    """
    day = args.day or date.today()
    current = service.daily_goals(day)
    new = DailyGoals(day, args.kcal, args.protein, args.carb, args.fat)
    names = [f.name for f in fields(DailyGoals) if f.name != "day"]
    print(render_grid(["goal", "current", "new"], [[name, cell(getattr(current, name)), cell(getattr(new, name))] for name in names]))
    if args.dry_run:
        print(f"Dry run: nothing written. Without --dry-run these goals apply from {day} on.")
        return 0
    service.set_goals(new)
    print(f"Goals set in YAZIO from {day} on.")
    return 0


AnswersJson = dict[str, object]
# Options of the steps the given-number modes skip, by argparse dest: given with such a mode
# they would be ignored without a word, so they are refused.
_ANSWERS_ONLY_OPTIONS = {
    "age": "--age",
    "pal": "--pal",
    "cardio_on_garmin": "--cardio-garmin",
    "device_kcal_per_day": "--device-kcal-per-day",
    "met": "--met",
}


def _from_answers(args: argparse.Namespace) -> tuple[AnswersJson, TargetEstimate, list[str]]:
    _require(args, "without --maintenance or --kcal", {"sex": "--sex", "age": "--age", "pal": "--pal"})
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
        lifts_weights=args.lifts_weights,
        cardio_hours=args.cardio_hours,
        cardio_on_garmin=args.cardio_on_garmin,
        device_kcal_per_day=args.device_kcal_per_day,
        met=args.met,
        fewer=args.fewer,
    )
    target = estimate_target(answers)
    return asdict(answers), target, estimate_steps(answers, target)


def _from_maintenance(args: argparse.Namespace) -> tuple[AnswersJson, TargetEstimate, list[str]]:
    _require(args, "with --maintenance", {"sex": "--sex"})
    _refuse(args, "--maintenance", _ANSWERS_ONLY_OPTIONS)
    target = estimate_from_maintenance(
        args.maintenance, args.sex, args.weight_kg, args.height_cm, args.goal, args.lifts_weights, args.cardio_hours, args.fewer
    )
    steps = [
        f"Maintenance given: {args.maintenance} kcal.",
        f"3. Deficit: {_deficit_rule(args.goal, args.sex, target)}",
        f"Target: {args.maintenance} - {target.deficit_kcal} = {target.kcal} kcal (from the unrounded deficit).",
        *_macro_steps(args.weight_kg, args.goal, args.lifts_weights, args.fewer, target),
    ]
    return {"maintenance_kcal": args.maintenance, "sex": args.sex, **_macro_answers(args)}, target, steps


def _from_kcal(args: argparse.Namespace) -> tuple[AnswersJson, TargetEstimate, list[str]]:
    _refuse(args, "--kcal", {"sex": "--sex", **_ANSWERS_ONLY_OPTIONS})
    target = estimate_macros(args.kcal, args.weight_kg, args.height_cm, args.goal, args.lifts_weights, args.cardio_hours, args.fewer)
    steps = [
        f"kcal given: {args.kcal}, unchanged: only protein and macros are computed.",
        *_macro_steps(args.weight_kg, args.goal, args.lifts_weights, args.fewer, target),
    ]
    return {"kcal": args.kcal, **_macro_answers(args)}, target, steps


def _macro_answers(args: argparse.Namespace) -> AnswersJson:
    """The answers rules 5 and 6 take, as the given-number modes print them."""
    names = ("height_cm", "weight_kg", "goal", "lifts_weights", "cardio_hours", "fewer")
    return {name: getattr(args, name) for name in names}


def _require(args: argparse.Namespace, context: str, options: dict[str, str]) -> None:
    missing = [flag for dest, flag in options.items() if getattr(args, dest) is None]
    if missing:
        raise UsageError(f"{', '.join(missing)} required {context}")


def _refuse(args: argparse.Namespace, mode: str, options: dict[str, str]) -> None:
    given = [flag for dest, flag in options.items() if getattr(args, dest) not in (None, False)]
    if given:
        raise UsageError(f"{', '.join(given)} not taken with {mode}, which skips their steps")


def estimate_steps(answers: TargetAnswers, target: TargetEstimate) -> list[str]:
    """The steps of the calculation with their numbers, for the person to see what the target rests on.

    @param answers: The interview answers.
    @param target: The target computed from them.
    @return: One sentence per step, the estimate label first.
    """
    return [
        "Estimate, not a measurement: the person's real use can differ by about 240 kcal a day; "
        "the trend of 4 weeks of daily weigh-ins measures it.",
        f"1. Resting: Mifflin-St Jeor {target.mifflin_kcal} kcal ({answers.sex}, {answers.height_cm:g} cm, {answers.age} years, "
        f"{answers.weight_kg:g} kg) - {RESTING_REDUCTION * 100:g} % = {target.resting_kcal} kcal.",
        f"2. Maintenance without exercise: {target.resting_kcal} x PAL {answers.pal:g} = {target.maintenance_kcal} kcal.",
        f"3. Deficit: {_deficit_rule(answers.goal, answers.sex, target)}",
        f"4. Cardio: {_cardio_rule(answers, target)}",
        f"Target: {target.maintenance_kcal} - {target.deficit_kcal} + {target.cardio_kcal} = {target.kcal} kcal (from the unrounded steps).",
        *_macro_steps(answers.weight_kg, answers.goal, answers.lifts_weights, answers.fewer, target),
    ]


def _macro_steps(weight_kg: float, goal: Goal, lifts_weights: bool, fewer: FewerMacro | None, target: TargetEstimate) -> list[str]:
    """Steps 5 and 6, the same in every mode."""
    return [
        f"5. Protein: {target.protein_g_per_kg:g} g/kg ({'weights' if lifts_weights else 'no weights'}, "
        f"{'losing fat' if goal == 'lose' else 'maintaining'}) x {target.protein_weight_kg:g} kg = {target.protein_g} g"
        + (" (weight at BMI 25: BMI 30 or more)." if target.protein_weight_kg != round(weight_kg, 1) else "."),
        f"6. Fat {target.fat_g} g ({target.fat_pct} % of the kcal; {_fat_start(fewer)}), carbs the rest: {target.carb_g} g "
        f"(at least {target.min_carb_g} g{_endurance_note(target)}).",
    ]


def _deficit_rule(goal: Goal, sex: Sex, target: TargetEstimate) -> str:
    if goal == "maintain":
        return "none, to maintain."
    return (
        f"{DEFICIT_SHARE * 100:g} % of the maintenance, at most {MAX_DEFICIT_KCAL} kcal, never under {FLOOR_KCAL[sex]} kcal "
        f"(lower end of the AHA/ACC/TOS 2013 bands, a convention) nor above the maintenance = {target.deficit_kcal} kcal."
    )


def _cardio_rule(answers: TargetAnswers, target: TargetEstimate) -> str:
    if answers.cardio_on_garmin:
        return (
            "recorded on Garmin, nothing added: this is the rest-day target; a cardio day takes its cardio goal "
            "(.claude/skills/ride-goal.md)."
        )
    if answers.device_kcal_per_day is not None:
        return f"another device, {answers.device_kcal_per_day:g} kcal a day x {CARDIO_SHARE * 100:g} % = {target.cardio_kcal} kcal on every day."
    if answers.met is not None:
        return (
            f"no device, (MET {answers.met:g} - 1) x {answers.weight_kg:g} kg x {answers.cardio_hours:g} h a week x {CARDIO_SHARE * 100:g} % "
            f"/ 7 = {target.cardio_kcal} kcal on every day."
        )
    return "none."


def _fat_start(fewer: FewerMacro | None) -> str:
    start = FAT_PCT_BY_PREFERENCE[fewer]
    preference = {None: "no preference", "carbs": "fewer carbs", "fat": "fewer fat"}[fewer]
    return f"{start} % for {preference}, lowered only to keep the carb minimum"


def _endurance_note(target: TargetEstimate) -> str:
    if target.min_carb_g == MIN_CARB_G:
        return ""
    return f", {ENDURANCE_CARB_G_PER_KG} g/kg for more than {ENDURANCE_HOURS_PER_WEEK} hours of cardio a week"
