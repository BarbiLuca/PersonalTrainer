"""Daily targets of ``pt goals estimate`` (rules of LB-92): the first one of a person without
diary history, from the interview answers, or one from a given maintenance or kcal.

One pure function per rule, so the modes that start from a given maintenance or kcal reuse
the deficit (rule 3), protein (rule 5) and macro split (rule 6) without rewriting them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from personal_trainer.energy.models import FewerMacro, Goal, MacroAnswers, TargetAnswers, TargetEstimate
from personal_trainer.energy.service import DAYS_PER_WEEK, mifflin_st_jeor
from personal_trainer.garmin.models import Sex

# Rule 1: Mifflin-St Jeor x PAL overstated Luca's measured use by 13 %, the reduced value by
# 2 % (LB-92); the equation often overstates in young lean women too (LB-91).
RESTING_REDUCTION = 0.10
# Rule 3: share of the maintenance taken off to lose fat, at most MAX_DEFICIT_KCAL.
DEFICIT_SHARE = 0.15
MAX_DEFICIT_KCAL = 500
# Rule 3: a convention, not a prescribed minimum. AHA/ACC/TOS 2013 (Jensen, PMID 24222017)
# lists 1200-1500 kcal/day for women and 1500-1800 for men as one of the ways to lose weight;
# the floor is the lower end of those bands.
FLOOR_KCAL: dict[Sex, int] = {"female": 1200, "male": 1500}
# Rule 4: share of the cardio kcal counted. Not the 72 % the research leaves after compensation
# (Careau 2021): consumer devices overstate (Fuller 2020). Also Luca's cardio-day rule.
CARDIO_SHARE = 0.5
# Rule 5: g of protein per kg, by (lifts weights, goal).
PROTEIN_G_PER_KG: dict[tuple[bool, Goal], float] = {
    (False, "lose"): 1.6,
    (False, "maintain"): 1.2,
    (True, "maintain"): 1.6,
    (True, "lose"): 1.8,
}
# Rule 5: from BMI 30 up, protein is counted on the weight at BMI 25. A convention without a
# source: g per kg of a body weight that is largely fat gives gram counts out of reach.
OBESE_BMI = 30
PROTEIN_BMI = 25
# Rule 6: fat share of the kcal by the macro the person would rather eat less of, carbs the
# rest; all inside the IOM 2005 ranges (fat 20-35 % of the kcal, carbs at least 130 g).
FAT_PCT_BY_PREFERENCE: dict[FewerMacro | None, int] = {None: 30, "carbs": 35, "fat": 25}
MIN_FAT_PCT = 20
MIN_CARB_G = 130
# Rule 6: more than ~5 hours of cardio a week keeps at least 5 g of carbs per kg: the low end of
# "Moderate exercise program (eg, ~1 h per day): 5-7 g/kg/d", Table 2 of Thomas, Erdman, Burke
# 2016, Med Sci Sports Exerc 48(3):543-568 (PMID 26920240), read in the full text.
ENDURANCE_HOURS_PER_WEEK = 5
ENDURANCE_CARB_G_PER_KG = 5
KCAL_PER_G_PROTEIN = 4
KCAL_PER_G_CARB = 4
KCAL_PER_G_FAT = 9


@dataclass(frozen=True)
class ProteinTarget:
    """Daily protein (rule 5) and the weight it is counted on."""

    grams: int
    g_per_kg: float
    weight_kg: float


@dataclass(frozen=True)
class MacroSplit:
    """Fat and carbs of a day once protein is fixed (rule 6)."""

    fat_g: int
    carb_g: int
    # Share of the kcal the fat grams give, rounded.
    fat_pct: int
    min_carb_g: int


def estimate_target(answers: TargetAnswers) -> TargetEstimate:
    """Apply rules 1-6 to the interview answers.

    Every step is kept unrounded and only the day's kcal is rounded, so the target is the
    same whatever the shown steps round to. The macros come from the rounded kcal: their
    kcal (4 x protein + 9 x fat + 4 x carbs) add up to it within 2 kcal of rounding.

    @param answers: The interview answers.
    @return: The target with the number of each step.
    @throws MacroConstraintError: If even 20 % fat leaves fewer carbs than the minimum (rule 6).
    @throws ValueError: If more than one cardio source is set.
    """
    mifflin = mifflin_st_jeor(answers.sex, answers.height_cm, answers.age, answers.weight_kg)
    resting = mifflin * (1 - RESTING_REDUCTION)
    maintenance = resting * answers.pal
    deficit = deficit_kcal(maintenance, answers.sex, answers.goal)
    cardio = cardio_kcal(answers)
    try:
        target = estimate_macros(round(maintenance - deficit + cardio), answers.macro_answers)
    except MacroConstraintError as error:
        # The cardio kcal are part of the target, so a smaller deficit can rise up to the
        # maintenance with them: the maintenance target-check.md gets back from a target.
        raise error.with_maintenance(round(maintenance + cardio)) from None
    return replace(
        target,
        mifflin_kcal=round(mifflin),
        resting_kcal=round(resting),
        maintenance_kcal=round(maintenance),
        deficit_kcal=round(deficit),
        cardio_kcal=round(cardio),
    )


def estimate_from_maintenance(maintenance_kcal: int, sex: Sex, answers: MacroAnswers) -> TargetEstimate:
    """Apply rules 3, 5 and 6 to a given maintenance (the goal change of ``target-check.md``).

    Steps 1-2 and 4 are skipped: the maintenance already holds them.

    @param maintenance_kcal: The maintenance, e.g. the current target minus the planned balance.
    @param sex: Picks the floor of rule 3.
    @param answers: The answers rules 3, 5 and 6 take.
    @return: The target; the steps of rules 1, 2 and 4 are ``None``.
    @throws MacroConstraintError: If even 20 % fat leaves fewer carbs than the minimum (rule 6).
    """
    deficit = deficit_kcal(maintenance_kcal, sex, answers.goal)
    try:
        target = estimate_macros(round(maintenance_kcal - deficit), answers)
    except MacroConstraintError as error:
        raise error.with_maintenance(maintenance_kcal) from None
    return replace(target, maintenance_kcal=maintenance_kcal, deficit_kcal=round(deficit))


def estimate_macros(kcal: int, answers: MacroAnswers) -> TargetEstimate:
    """Apply rules 5 and 6 to given kcal: the last part of every mode, and on its own the
    measurement and reviews of ``target-check.md``.

    @param kcal: The day's kcal; they come out unchanged.
    @param answers: The answers rules 5 and 6 take; the weight is the mean of the last week.
    @return: The target; the steps of rules 1 to 4 are ``None``.
    @throws MacroConstraintError: If even 20 % fat leaves fewer carbs than the minimum (rule 6).
    """
    protein = protein_target(answers.weight_kg, answers.height_cm, answers.goal, answers.lifts_weights)
    split = split_macros(kcal, protein.grams, answers.weight_kg, answers.cardio_hours, answers.fewer)
    return TargetEstimate(
        mifflin_kcal=None,
        resting_kcal=None,
        maintenance_kcal=None,
        deficit_kcal=None,
        cardio_kcal=None,
        kcal=kcal,
        protein_g=protein.grams,
        protein_g_per_kg=protein.g_per_kg,
        protein_weight_kg=protein.weight_kg,
        fat_g=split.fat_g,
        fat_pct=split.fat_pct,
        carb_g=split.carb_g,
        min_carb_g=split.min_carb_g,
    )


def deficit_kcal(maintenance_kcal: float, sex: Sex, goal: Goal) -> float:
    """Rule 3: the kcal taken off the maintenance.

    The floor only shrinks the deficit, down to 0: a maintenance already under the floor
    stays the target, never raised into a surplus while losing fat.

    @param maintenance_kcal: Maintenance without exercise.
    @param sex: Picks the floor.
    @param goal: ``lose`` or ``maintain``.
    @return: kcal per day, unrounded; 0 to maintain.
    """
    if goal == "maintain":
        return 0.0
    deficit = min(maintenance_kcal * DEFICIT_SHARE, MAX_DEFICIT_KCAL)
    return max(0.0, min(deficit, maintenance_kcal - FLOOR_KCAL[sex]))


def cardio_kcal(answers: TargetAnswers) -> float:
    """Rule 4: the cardio kcal added to every day's target.

    Cardio on Garmin adds nothing here: the cardio goal of each cardio day covers it
    (``.claude/skills/ride-goal.md``), so the target is the rest-day one.

    @param answers: The interview answers; at most one of ``cardio_on_garmin``,
        ``device_kcal_per_day`` and ``met`` set.
    @return: kcal per day, unrounded; 0 without cardio or with cardio on Garmin.
    @throws ValueError: If more than one cardio source is set.
    """
    sources = [answers.cardio_on_garmin, answers.device_kcal_per_day is not None, answers.met is not None]
    if sum(sources) > 1:
        raise ValueError("cardio comes from one source: Garmin, another device or MET")
    if answers.device_kcal_per_day is not None:
        return answers.device_kcal_per_day * CARDIO_SHARE
    if answers.met is not None:
        return met_cardio_kcal(answers.met, answers.weight_kg, answers.cardio_hours)
    return 0.0


def met_cardio_kcal(met: float, weight_kg: float, hours_per_week: float) -> float:
    """Rule 4 without a device: the counted share of the week's cardio, per day.

    One MET is about 1 kcal per kg and hour; MET - 1 leaves out the resting energy those
    hours already hold.

    @param met: MET of the activity (Compendium of Physical Activities, Ainsworth 2011, PMID 21681120).
    @param weight_kg: Body weight.
    @param hours_per_week: Hours of that cardio a week.
    @return: kcal per day, unrounded.
    """
    return (met - 1) * weight_kg * hours_per_week * CARDIO_SHARE / DAYS_PER_WEEK


def protein_target(weight_kg: float, height_cm: float, goal: Goal, lifts_weights: bool) -> ProteinTarget:
    """Rule 5: daily protein by goal and weight training.

    @param weight_kg: Body weight.
    @param height_cm: Height.
    @param goal: ``lose`` or ``maintain``.
    @param lifts_weights: True when the person lifts weights.
    @return: Grams, g per kg and the weight they are counted on (to 0.1 kg).
    """
    g_per_kg = PROTEIN_G_PER_KG[(lifts_weights, goal)]
    height_m2 = (height_cm / 100) ** 2
    if weight_kg / height_m2 >= OBESE_BMI:
        weight_kg = PROTEIN_BMI * height_m2
    return ProteinTarget(round(g_per_kg * weight_kg), g_per_kg, round(weight_kg, 1))


def split_macros(
    kcal: int, protein_g: int, weight_kg: float, cardio_hours: float, fewer: FewerMacro | None = None
) -> MacroSplit:
    """Rule 6: fat and carbs of the kcal left by protein.

    Fat starts at the preferred share and goes down, never under 20 %, only as far as the
    carb minimum needs; carbs take the rest.

    @param kcal: The day's kcal.
    @param protein_g: The day's protein.
    @param weight_kg: Body weight, for the carb minimum of more than 5 hours of cardio.
    @param cardio_hours: Hours of cardio a week.
    @param fewer: The macro the person would rather eat less of, or ``None``.
    @return: Fat and carb grams.
    @throws MacroConstraintError: If even 20 % fat leaves fewer carbs than the minimum.
    """
    min_carb_g = MIN_CARB_G
    if cardio_hours > ENDURANCE_HOURS_PER_WEEK:
        min_carb_g = max(MIN_CARB_G, round(ENDURANCE_CARB_G_PER_KG * weight_kg))
    # kcal left for fat and carbs once protein is fixed.
    left = kcal - KCAL_PER_G_PROTEIN * protein_g
    fat_g = round(kcal * FAT_PCT_BY_PREFERENCE[fewer] / 100 / KCAL_PER_G_FAT)
    if left - KCAL_PER_G_FAT * fat_g < KCAL_PER_G_CARB * min_carb_g:
        fat_kcal = left - KCAL_PER_G_CARB * min_carb_g
        if fat_kcal < kcal * MIN_FAT_PCT / 100:
            raise MacroConstraintError(kcal, protein_g, min_carb_g, fat_kcal)
        # Rounded down: rounding up would take the carbs under the minimum.
        fat_g = math.floor(fat_kcal / KCAL_PER_G_FAT)
    carb_g = round((left - KCAL_PER_G_FAT * fat_g) / KCAL_PER_G_CARB)
    return MacroSplit(fat_g, carb_g, round(KCAL_PER_G_FAT * fat_g * 100 / kcal), min_carb_g)


class MacroConstraintError(Exception):
    """Rule 6 cannot hold: the carb minimum leaves fat under 20 % of the kcal. Fat is not
    forced; a smaller deficit (more kcal) is the way out."""

    def __init__(
        self, kcal: int, protein_g: int, min_carb_g: int, fat_kcal: float, maintenance_kcal: int | None = None
    ) -> None:
        """
        @param kcal: The day's kcal.
        @param protein_g: The day's protein.
        @param min_carb_g: The carb minimum.
        @param fat_kcal: kcal left for fat once protein and the carb minimum are in.
        @param maintenance_kcal: The maintenance of the mode that has one, the ceiling of a smaller
            deficit; ``None`` with given kcal.
        """
        self.fat_kcal = fat_kcal
        self.maintenance_kcal = maintenance_kcal
        self.kcal = kcal
        self.protein_g = protein_g
        self.min_carb_g = min_carb_g
        self.fat_g = max(0, round(fat_kcal / KCAL_PER_G_FAT))
        self.fat_pct = max(0, round(fat_kcal * 100 / kcal))
        # Protein and the carb minimum stay fixed as the kcal rise, so the macros fit once they
        # are at most (100 - MIN_FAT_PCT) % of the day.
        fixed_kcal = KCAL_PER_G_PROTEIN * protein_g + KCAL_PER_G_CARB * min_carb_g
        self.min_kcal = math.ceil(fixed_kcal * 100 / (100 - MIN_FAT_PCT))
        super().__init__(
            f"{kcal} kcal with {protein_g} g of protein and at least {min_carb_g} g of carbs leave "
            f"{self.fat_g} g of fat ({self.fat_pct} % of the kcal), under the {MIN_FAT_PCT} % minimum: "
            f"fat is not forced, more kcal are needed (e.g. a smaller deficit); they fit from {self.min_kcal} kcal"
            + ("" if maintenance_kcal is None else f", maintenance {maintenance_kcal} kcal")
        )

    def with_maintenance(self, maintenance_kcal: int) -> MacroConstraintError:
        """The same error, naming the maintenance a smaller deficit cannot go above.

        @param maintenance_kcal: The maintenance of the mode.
        @return: A new error with the maintenance in its message.
        """
        return MacroConstraintError(self.kcal, self.protein_g, self.min_carb_g, self.fat_kcal, maintenance_kcal)
