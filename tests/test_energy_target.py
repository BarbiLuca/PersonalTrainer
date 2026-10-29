from dataclasses import replace

import pytest

from personal_trainer.energy.models import TargetAnswers
from personal_trainer.energy.service import mifflin_st_jeor
from personal_trainer.energy.target import (
    MacroConstraintError,
    deficit_kcal,
    estimate_from_maintenance,
    estimate_macros,
    estimate_target,
    met_cardio_kcal,
    protein_target,
    split_macros,
)

# The calibration case of LB-92: male, 185 cm, 43 years, 89.2 kg (Mifflin-St Jeor 1838),
# mostly seated (PAL 1.4), losing fat, lifting weights, cardio recorded on Garmin.
LUCA = TargetAnswers(
    sex="male", age=43, height_cm=185, weight_kg=89.2, pal=1.4, goal="lose", lifts_weights=True,
    cardio_hours=3, cardio_on_garmin=True,
)


def test_mifflin_st_jeor_takes_age_instead_of_a_birth_date():
    assert mifflin_st_jeor("male", 185, 43, 89.2) == 1838.25


def test_estimate_target_gives_1968_kcal_and_161_g_of_protein_in_the_calibration_case():
    target = estimate_target(LUCA)

    # LB-92: 1968 kcal on a rest day, 161 g of protein (1.8 g/kg with weights, losing fat).
    assert abs(target.kcal - 1968) <= 1
    assert target.protein_g == 161
    # Fat at 30 % of the kcal, carbs the rest: within a gram of rounding each.
    assert abs(target.fat_g * 9 - 0.30 * target.kcal) <= 9
    assert abs(4 * target.protein_g + 9 * target.fat_g + 4 * target.carb_g - target.kcal) <= 2
    # Cardio on Garmin adds nothing: the cardio goal of a cardio day comes from ride-goal.md.
    assert target.cardio_kcal == 0


def test_deficit_is_15_percent_of_the_maintenance_up_to_500_kcal():
    assert deficit_kcal(2000, "male", "lose") == 300
    assert deficit_kcal(4000, "male", "lose") == 500


def test_deficit_stops_at_the_floor_of_1200_kcal_for_women_and_1500_for_men():
    # 1350 - 15 % = 1147.5, under 1200: the deficit shrinks to 150.
    assert deficit_kcal(1350, "female", "lose") == 150
    # 1700 - 15 % = 1445, under 1500.
    assert deficit_kcal(1700, "male", "lose") == 200


def test_the_floor_never_raises_the_target_above_the_maintenance():
    # A maintenance of 1104 is under the 1200 floor already: no deficit, never a surplus.
    assert deficit_kcal(1104, "female", "lose") == 0


def test_deficit_is_0_to_maintain():
    assert deficit_kcal(4000, "male", "maintain") == 0


def test_protein_target_goes_from_1_2_to_1_8_g_per_kg_by_goal_and_weight_training():
    def grams(lifts_weights, goal):
        return protein_target(70, 175, goal, lifts_weights).grams

    assert (grams(False, "lose"), grams(False, "maintain"), grams(True, "maintain"), grams(True, "lose")) == (
        112, 84, 112, 126
    )


def test_protein_from_bmi_30_up_is_counted_on_the_weight_at_bmi_25():
    # 110 kg at 175 cm is BMI 35.9; BMI 25 is 76.5625 kg, x 1.8 = 137.8 g.
    protein = protein_target(110, 175, "lose", True)
    assert (protein.grams, protein.weight_kg) == (138, 76.6)
    # 91.875 kg at 175 cm is BMI 30 exactly: already the weight at BMI 25.
    assert protein_target(91.875, 175, "lose", True).weight_kg == 76.6
    # Just under BMI 30, the body weight.
    assert protein_target(91.8, 175, "lose", True).weight_kg == 91.8


def test_cardio_on_another_device_adds_half_its_daily_mean_to_every_day():
    on_garmin = estimate_target(LUCA)
    on_watch = estimate_target(replace(LUCA, cardio_on_garmin=False, device_kcal_per_day=300))

    assert on_watch.cardio_kcal == 150
    assert abs(on_watch.kcal - on_garmin.kcal - 150) <= 1


def test_cardio_without_a_device_is_half_of_met_minus_1_x_kg_x_hours_spread_over_the_week():
    # (7 - 1) x 60 kg x 3 h a week = 1080 kcal, x 50 % = 540, / 7 days = 77.1 kcal a day.
    assert round(met_cardio_kcal(7, 60, 3), 1) == 77.1
    no_device = estimate_target(replace(LUCA, cardio_on_garmin=False, met=7, weight_kg=60))
    assert no_device.cardio_kcal == 77


def test_preference_moves_fat_to_35_or_25_percent():
    # Luca's day, 1969 kcal with 161 g of protein: neutral 30 %, 66 g of fat and 183 g of carbs.
    assert (split_macros(1969, 161, 89.2, 3).fat_g, split_macros(1969, 161, 89.2, 3).carb_g) == (66, 183)
    fewer_carbs = split_macros(1969, 161, 89.2, 3, fewer="carbs")
    assert (fewer_carbs.fat_g, fewer_carbs.carb_g, fewer_carbs.fat_pct) == (77, 158, 35)
    fewer_fat = split_macros(1969, 161, 89.2, 3, fewer="fat")
    assert (fewer_fat.fat_g, fewer_fat.carb_g, fewer_fat.fat_pct) == (55, 208, 25)


def test_fat_goes_down_to_keep_130_g_of_carbs():
    # 1400 kcal, 120 g of protein: 30 % fat leaves 124 g of carbs; 44 g of fat leaves 131.
    split = split_macros(1400, 120, 70, 0)
    assert (split.fat_g, split.carb_g, split.min_carb_g) == (44, 131, 130)


def test_more_than_5_hours_of_cardio_keeps_5_g_of_carbs_per_kg():
    # 60 kg, 6 h a week: at least 300 g of carbs. 2200 kcal with 96 g of protein: 30 % fat
    # leaves 290 g of carbs, so fat goes down to 68 g (28 %).
    split = split_macros(2200, 96, 60, 6)
    assert (split.fat_g, split.carb_g, split.min_carb_g) == (68, 301, 300)
    # 5 hours is not more than 5: the minimum stays 130 g.
    assert split_macros(2200, 96, 60, 5).min_carb_g == 130


def test_constraints_that_cannot_hold_together_are_not_forced():
    # LB-92: 60 kg, 6 h of cardio a week, 1650 kcal, 96 g of protein (1.6 g/kg): 300 g of carbs
    # leave 7 g of fat, 4 % of the kcal, under the 20 % minimum.
    with pytest.raises(MacroConstraintError) as error:
        split_macros(1650, 96, 60, 6)

    assert (error.value.fat_g, error.value.fat_pct) == (7, 4)


def test_constraints_that_cannot_hold_name_the_least_kcal_where_they_do():
    # 96 g of protein and 300 g of carbs are 1584 kcal; fat at 20 % leaves them 80 % of the
    # day, so the macros fit from 1584 / 0.8 = 1980 kcal.
    with pytest.raises(MacroConstraintError) as error:
        split_macros(1650, 96, 60, 6)

    assert error.value.min_kcal == 1980
    assert split_macros(1980, 96, 60, 6).fat_pct == 20
    with pytest.raises(MacroConstraintError):
        split_macros(1979, 96, 60, 6)


def test_the_three_modes_give_the_same_day_from_the_same_numbers():
    rest_day = estimate_target(LUCA)
    assert rest_day.maintenance_kcal is not None

    from_maintenance = estimate_from_maintenance(rest_day.maintenance_kcal, "male", LUCA.macro_answers)
    from_kcal = estimate_macros(rest_day.kcal, LUCA.macro_answers)

    # The answers mode rounds the target from the unrounded maintenance: within 1 kcal.
    assert abs(from_maintenance.kcal - rest_day.kcal) <= 1
    assert from_maintenance.deficit_kcal == rest_day.deficit_kcal
    macros = ("protein_g", "fat_g", "carb_g", "min_carb_g")
    assert [getattr(from_kcal, name) for name in macros] == [getattr(rest_day, name) for name in macros]
    assert from_kcal.kcal == rest_day.kcal and from_kcal.maintenance_kcal is None
