"""Parser tests on real ``valori_nutrizionali`` strings from EasyCoop (downloaded 2026-09-26).

Each sample is the attribute as the shop sent it; a few are trimmed to one
section to build a case the catalogue has only in longer strings.
"""

import pytest

from personal_trainer.easycoop.nutrition import NutritionFacts, parse_nutrition

# sku 3119066, Salame Campagnolo 100 G
SALAME = (
    '{"Per 100 g":[{"Energia":"1461 kJ / 352 kcal"},{"Grassi":"28 g"},{"di cui Acidi grassi saturi":"11 g"},'
    '{"Carboidrati":"0 g"},{"di cui Zuccheri":"0 g"},{"Fibre":"0 g"},{"Proteine":"25 g"},{"Sale":"3,7 g"}]}'
)


def test_parse_reads_every_nutrient_of_a_per_100_g_section():
    assert parse_nutrition(SALAME) == NutritionFacts(
        kcal=352, protein_g=25, carbs_g=0, sugars_g=0, fat_g=28, saturated_fat_g=11, fibre_g=0, salt_g=3.7
    )


def test_parse_reads_a_lowercase_header_and_derives_kcal_from_kj_alone():
    # sku 3941310, Pinoli Sgusciati 40 G
    raw = (
        '{"per 100 g":[{"Energia":"2507 kJ"},{"Grassi":"50 g"},{"di cui Acidi grassi saturi":"5,5 g"},'
        '{"Carboidrati":"4,0 g"},{"di cui Zuccheri":"3,9 g"},{"Fibre":"4,5 g"},{"Proteine":"32 g"},{"Sale":"0,02 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert facts.kcal == pytest.approx(2507 / 4.184, abs=0.1)
    assert (facts.protein_g, facts.saturated_fat_g, facts.salt_g) == (32, 5.5, 0.02)


def test_parse_reads_a_long_header_and_energy_without_spaces():
    # sku 3941110, Noberasco In Cucina Pinoli Sgusciati 70 G
    raw = (
        '{"Valori nutrizionali medi per 100g di prodotto:":[{"Energia":"2498kJ/603kcal"},{"Grassi":"50g"},'
        '{"di cui acidi grassi saturi":"7,4g"},{"Carboidrati":"4g"},{"di cui zuccheri":"3,9g"},{"Fibre":"4,5g"},'
        '{"Proteine":"32g"},{"Sale":"0g"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.fat_g, facts.saturated_fat_g, facts.sugars_g) == (603, 50, 7.4, 3.9)


def test_parse_reads_a_bare_100_g_header_and_energy_with_a_trailing_slash():
    # sku 3380270, San Carlo Crostini Dorati Classici 75 G
    raw = (
        '{"100 g":[{"Energia":"2262 kJ /"},{"Grassi":"33 g"},{"di cui acidi grassi saturi":"15 g"},'
        '{"Carboidrati":"52 g"},{"di cui zuccheri":"1,7 g"},{"Fibre":"2,8 g"},{"Proteine":"7,9 g"},{"Sale":"1,5 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert facts.kcal == pytest.approx(540.6, abs=0.1)
    assert facts.protein_g == 7.9


def test_parse_ignores_the_vnr_section_and_reads_energy_joined_by_a_dash():
    # sku 4407619, Uva Sultanina Biologica 150 G: the VNR section comes first.
    raw = (
        '{"VNR*":[{"Potassio":"43,2%"}],"Per 100 g:":[{"Energia":"1332 kJ - 314 kcal"},'
        '{"di cui acidi grassi saturi":"0 g"},{"Carboidrati":"72 g"},{"di cui zuccheri":"72 g"},{"Fibre":"5,2 g"},'
        '{"Proteine":"1,9 g"},{"Sale":"0,13 g"},{"Potassio":"864,0 mg"},{"Grassi":"1,1 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.protein_g, facts.fat_g, facts.carbs_g) == (314, 1.9, 1.1, 72)


def test_parse_ignores_a_percent_of_reference_intake_section_that_also_says_per_100_g():
    # sku 4893661, Mulino Bianco Sgranocchi: kcal in a row with an empty label.
    raw = (
        '{"%AR* per 100 g":[{"Energia":"22%"},{"Grassi":"21%"},{"di cui acidi grassi saturi":"8%"},'
        '{"Carboidrati":"25%"},{"di cui zuccheri":"3%"},{"Fibre":"-"},{"Proteine":"22%"},{"Sale":"28%"},{"":"22%"}],'
        '"Per 100 g":[{"Energia":"1876 kJ"},{"Grassi":"15 g"},{"di cui acidi grassi saturi":"1,5 g"},'
        '{"Carboidrati":"64 g"},{"di cui zuccheri":"3,0 g"},{"Fibre":"4,9 g"},{"Proteine":"11 g"},{"Sale":"1,7 g"},'
        '{"":"446 kcal"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.protein_g, facts.fibre_g) == (446, 11, 4.9)


def test_parse_normalises_labels_with_colons_lowercase_and_typos():
    # sku 4418663, Fuze Tea 400ml: "proteine:", "Carbidrati:", "Valore energitico:", decimal point.
    raw = (
        '{"400 ml":[{"Valore energitico:":"560 kJ /"},{"Grassi:":"0 g"},{"di cui acidi grassi saturi:":"0 g"},'
        '{"Carbidrati:":"32 g"},{"di cui zuccheri:":"32 g"},{"proteine:":"0 g"},{"Sale:":"0.12 g"}],'
        '"100 ml":[{"Valore energitico:":"140 kJ /"},{"Grassi:":"0 g"},{"di cui acidi grassi saturi:":"0 g"},'
        '{"Carbidrati:":"8 g"},{"di cui zuccheri:":"8 g"},{"proteine:":"0 g"},{"Sale:":"0.03 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert facts.kcal == pytest.approx(33.5, abs=0.1)
    assert (facts.protein_g, facts.carbs_g, facts.sugars_g, facts.salt_g) == (0, 8, 8, 0.03)


def test_parse_reads_labels_with_a_leading_dash():
    # sku 2982773 (Wasa Integrale) and sku 8421150 (I Bibanesi).
    wasa = (
        '{"%VNR***":[{"Ferro":"19%"},{"Zinco":"25%"},{"Magnesio":"25%"}],"100 g":[{"Ferro":"2,6 mg"},'
        '{"Zinco":"2,5 mg"},{"Energia":"1423 kJ/"},{"Grassi":"1,5 g"},{"- di cui acidi grassi saturi":"0,3 g"},'
        '{"Carboidrati":"62 g"},{"- di cui zuccheri":"2,0 g"},{"Fibre":"20 g"},{"Proteine":"9,0 g"},'
        '{"Sale":"1,0 g"},{"Magnesio":"95 mg"}]}'
    )
    bibanesi = (
        '{"Valori nutrizionali medi per 100g":[{"Fibre":"4,1 g"},{"Proteine":"13 g"},'
        '{"Energia":"2011 kJ / 479 kcal"},{"Grassi":"19 g"},{"- acidi grassi saturi":"4,5 g"},'
        '{"Carboidrati":"62 g"},{"- zuccheri":"2,0 g"},{"Sale":"1,9 g"}]}'
    )
    assert (parse_nutrition(wasa).saturated_fat_g, parse_nutrition(wasa).sugars_g) == (0.3, 2.0)
    assert (parse_nutrition(bibanesi).saturated_fat_g, parse_nutrition(bibanesi).sugars_g) == (4.5, 2.0)


def test_parse_reads_a_label_with_a_trailing_star():
    # sku 3774110, Burro 250 G
    raw = (
        '{"VNR**":[{"Vitamina A":"116%"}],"per 100 g":[{"Energia":"3103 kJ"},{"Grassi":"83 g"},'
        '{"di cui Acidi grassi saturi":"59 g"},{"Carboidrati":"1,1 g"},{"di cui Zuccheri":"1,1 g"},{"Fibre":"0 g"},'
        '{"Proteine":"0,8 g"},{"Sale*":"0,01 g"},{"Vitamina A":"930 µg"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.salt_g, facts.fat_g, facts.saturated_fat_g) == (0.01, 83, 59)


def test_parse_reads_grassi_di_cui_and_takes_the_bound_of_a_less_than_value():
    # sku 7041466, Mowi salmon: "Grassi di cui:" then un-prefixed sub-rows; "<0,5 g" stored as 0.5.
    raw = (
        '{"per porzione (110 g)":[{"Energia":"858 kJ"},{"Grassi di cui:":"14 g"},{"acidi grassi saturi":"2,1 g"},'
        '{"Proteine":"20 g"}],'
        '"per 100 g":[{"Energia":"787 kJ"},{"Grassi di cui:":"13 g"},{"acidi grassi saturi":"1,9 g"},'
        '{"acidi grassi monoinsaturi":"5,9 g"},{"acidi grassi polinsaturi":"4,2 g"},{"Carboidrati di cui:":"<0,5 g"},'
        '{"zuccheri":"<0,5 g"},{"Proteine":"18 g"},{"Sale":"1,0 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.fat_g, facts.saturated_fat_g, facts.carbs_g, facts.sugars_g, facts.protein_g) == (
        13, 1.9, 0.5, 0.5, 18
    )


def test_parse_reads_kcal_from_a_second_energy_row():
    # sku 6664062, Madama Oliva Castelvetrano: kJ and kcal in two rows with the same label.
    raw = (
        '{"Valori medi per 100 g":[{"Energia":"776 kJ"},{"Energia":"186 kcal"},{"Grassi":"19,6 g"},'
        '{"di cui saturi":"3,5 g"},{"Carboidrati":"1 g"},{"di cui zuccheri":"0 g"},{"Fibre":"3 g"},'
        '{"Proteine":"0,7 g"},{"Sale":"2 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.saturated_fat_g) == (186, 3.5)


def test_parse_reads_kcal_given_before_kj_and_in_brackets():
    # sku 6922799, Aia Spinacine
    raw = (
        '{"% A.R.*":[{"Energia":"12"},{"Proteine":"26"}],"Valori nutrizionali medi per 100g di prodotto":'
        '[{"Energia":"988kJ (236kcal)"},{"Grassi":"12g"},{"Proteine":"13g"}]}'
    )
    assert parse_nutrition(raw).kcal == 236
    assert parse_nutrition('{"Per 100 g":[{"Valore energetico":"350 Kcal (1464 kJ)"}]}').kcal == 350


@pytest.mark.parametrize(
    "header",
    [
        "Valori nutrizionali per g 100 di prodotto",  # sku 6437703, Filippini Pizzette
        "Dichiarazione nutrizionale g 100:",  # sku 3105597, Barilla Pesto alla Genovese
        "Valori medi per 100 grammi di prodotto",  # sku 7962572, Pasta all'uovo Dallari
        "Valori nutritivi medi per 100",  # sku 3669600, Sagra olio di semi di girasole
    ],
)
def test_parse_reads_per_100_headers_without_a_unit_next_to_the_number(header):
    raw = '{"%s":[{"Energia":"2030 kJ, 492 kcal"},{"Proteine":"4,7 g"}]}' % header
    assert (parse_nutrition(raw).kcal, parse_nutrition(raw).protein_g) == (492, 4.7)


def test_parse_reads_energy_labels_abbreviated_or_with_both_units():
    # sku 4475868 (Zanella Nuvole) and sku 1108903 (Hummus Guru Jalapeno)
    assert parse_nutrition('{"Valori Nutrizionali medi per 100g":[{"Val. energetico":"485 kcal/2038 kJ"}]}').kcal == 485
    assert parse_nutrition('{"Valori medi per 100g":[{"Energia (kj/kcal)":"1248 / 302"}]}').kcal == 302


def test_parse_reads_units_written_before_the_numbers():
    # sku 6627912, Madama Oliva Halkidiki
    raw = (
        '{"Per 100g/100ml":[{"Energia":"kJ/kcal 598/146"},{"Grassi":"g 14,5"},{"Grassi Saturi":"g 2,3"},'
        '{"Carboidrati":"g 0,3"},{"Zuccheri":"g 0"},{"Fibre":"g 4,5"},{"Proteine":"g 1,2"},{"Sale":"g 3"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.fat_g, facts.saturated_fat_g, facts.protein_g) == (146, 14.5, 2.3, 1.2)


def test_parse_reads_kcal_written_before_a_single_number():
    # sku 6630736, Lievital lievito di birra fresco
    raw = (
        '{"g per 100 g di prodotto":[{"Energia":"kcal 110"},{"Grassi":"g 2,0"},{"di cui acidi grassi saturi":"g 0,3"},'
        '{"Carboidrati":"g 2,0"},{"di cui zuccheri":"g 2,0"},{"Fibre":"g 10"},{"Proteine":"g 16,0"},{"Sale":"g 0,05"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.protein_g, facts.fibre_g) == (110, 16, 10)


def test_parse_reads_each_unit_before_its_number():
    # sku 6763628, Le Streghe gallette di pane
    assert parse_nutrition('{"Valori medi 100 g":[{"Valore energetico":"Kcal 435  Kj 1828"}]}').kcal == 435


def test_parse_takes_the_smaller_figure_as_kcal_when_the_label_swaps_the_units():
    # sku 4456816, Prosciutto crudo light: 704 / 168 = 4.19, the kJ/kcal ratio with the units swapped.
    raw = '{"Per 100 g":[{"Energia":"168 kJ / 704 kcal"},{"Proteine":"29 g"}]}'
    assert parse_nutrition(raw).kcal == 168


def test_parse_leaves_kcal_null_when_the_energy_figures_contradict_each_other():
    # sku 7525428, Masina filetto equino: kJ below kcal, and 448 / 149 is not the 4.184 ratio either.
    raw = '{"Informazioni nutrizionali per 100 g di prodotto tal quale":[{"Energia":"149 kJ/448 kcal"},{"Proteine":"23,8 g"}]}'
    assert (parse_nutrition(raw).kcal, parse_nutrition(raw).protein_g) == (None, 23.8)


def test_parse_takes_the_energy_unit_from_the_label_when_the_value_says_grams():
    # sku 1128509, Patate Selenio: Coop own-brand produce, "Per porzione" listed before "Per 100g/100ml".
    raw = (
        '{"Per porzione":[{"Energia (Kj)":"780 g"},{"Energia (Kcal)":"184 g"},{"Proteine":"4,2 g"}],'
        '"Per 100g/100ml":[{"Energia (Kj)":"390 g"},{"Energia (Kcal)":"92 g"},{"Grassi":"1,0 g"},'
        '{"di cui Saturi":"0,0 g"},{"Carboidrati":"17,9 g"},{"di cui Zuccheri":"0,4 g"},{"Fibre":"1,6 g"},'
        '{"Proteine":"2,1 g"},{"Sale":"0,02 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.protein_g, facts.carbs_g) == (92, 2.1, 17.9)


def test_parse_reads_a_thousands_separator_in_energy():
    assert parse_nutrition('{"Per 100 g":[{"Energia":"1.046 kJ / 250 kcal"}]}').kcal == 250
    assert parse_nutrition('{"Per 100 g":[{"Energia":"2.262 kJ"}]}').kcal == pytest.approx(540.6, abs=0.1)


def test_parse_scales_a_per_portion_only_label_to_100_g():
    # sku 7041466 trimmed to its portion section: 110 g portion.
    raw = '{"per porzione (110 g)":[{"Energia":"858 kJ"},{"Grassi di cui:":"14 g"},{"Proteine":"20 g"}]}'
    facts = parse_nutrition(raw)
    assert facts.kcal == pytest.approx(858 / 4.184 * 100 / 110, abs=0.1)
    assert (facts.protein_g, facts.fat_g) == (pytest.approx(18.18, abs=0.01), pytest.approx(12.73, abs=0.01))


def test_parse_scales_a_portion_in_millilitres_as_grams():
    # sku 7045062, The alla pesca deteinato 250 ml, trimmed to its portion section.
    raw = (
        '{"Per porzione (250ml):":[{"Energia":"446 kJ / 105 kcal"},{"Carboidrati":"26,3 g"},'
        '{"di cui Zuccheri":"26,3 g"},{"Proteine":"0 g"},{"Sale":"0 g"},{"Grassi":"0 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.protein_g, facts.carbs_g) == (42, 0, pytest.approx(10.52))


def test_parse_scales_a_30_g_portion_with_kj_only():
    # sku 7859569, Noci sgusciate 250 G, trimmed to its portion section.
    raw = (
        '{"Per porzione (30 g)":[{"Energia":"853 kJ"},{"Grassi":"20 g"},{"di cui Acidi grassi saturi":"1,8 g"},'
        '{"Carboidrati":"2,1 g"},{"di cui Zuccheri":"0,8 g"},{"Fibre":"2,0 g"},{"Proteine":"4,6 g"},{"Sale":"0 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert facts.kcal == pytest.approx(853 / 4.184 / 0.3, abs=0.1)
    assert (facts.protein_g, facts.fat_g) == (pytest.approx(15.33), pytest.approx(66.67))


def test_parse_scales_a_portion_named_in_a_header_row():
    # Coop own-brand produce sometimes states the portion size in a row labelled "HEADER".
    raw = '{"Per porzione":[{"Proteine":"0,9 g"},{"HEADER":"150 g"},{"Energia (Kcal)":"23 g"}]}'
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.protein_g) == (15.3, pytest.approx(0.6))


@pytest.mark.parametrize(
    "header",
    ["Per porzione", "Per porzione (13,5g in 200ml di latte)", "per kit (17 g + 20 g) 37 g", "Analisi chimica"],
)
def test_parse_leaves_values_null_when_the_basis_is_unknown_or_ambiguous(header):
    raw = '{"%s":[{"Energia":"450 kJ / 106 kcal"},{"Proteine":"8,0 g"}]}' % header
    assert parse_nutrition(raw) == NutritionFacts()


def test_parse_keeps_an_incomplete_per_100_section_rather_than_scaling_a_portion():
    raw = (
        '{"Per 100 g":[{"Energia":"314 kJ / 74 kcal"}],'
        '"Per porzione (30 g)":[{"Energia":"94 kJ / 22 kcal"},{"Proteine":"3 g"}]}'
    )
    assert (parse_nutrition(raw).kcal, parse_nutrition(raw).protein_g) == (74, None)


def test_parse_prefers_the_per_100_section_over_a_portion_section_listed_first():
    raw = (
        '{"Per porzione (30 g)":[{"Energia":"600 kJ / 143 kcal"},{"Proteine":"3 g"}],'
        '"Per 100 g":[{"Energia":"2000 kJ / 478 kcal"},{"Proteine":"10 g"}]}'
    )
    assert (parse_nutrition(raw).kcal, parse_nutrition(raw).protein_g) == (478, 10)


def test_parse_leaves_mineral_water_analysis_null():
    # sku 3491570, Uliveto 1,5 L
    raw = '{"Valore":[{"Residuo fisso a 180°C:":"729 mg/L"},{"Sodio":"64"},{"Calcio":"171"}]}'
    assert parse_nutrition(raw) == NutritionFacts()


@pytest.mark.parametrize("value", ["-", "g", "", "22%", "tracce"])
def test_parse_leaves_an_unreadable_value_null(value):
    raw = '{"Per 100 g":[{"Energia":"314 kJ / 74 kcal"},{"Proteine":"%s"}]}' % value
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.protein_g) == (74, None)


def test_parse_ignores_sugar_like_rows_that_are_not_sugars():
    raw = (
        '{"Per 100 g":[{"Carboidrati":"60 g"},{"di cui zuccheri":"5 g"},{"di cui polioli":"20 g"},'
        '{"acidi grassi monoinsaturi":"4 g"},{"di cui saturi":"1 g"}]}'
    )
    facts = parse_nutrition(raw)
    assert (facts.sugars_g, facts.saturated_fat_g) == (5, 1)


def test_parse_reads_salt_in_milligrams():
    assert parse_nutrition('{"Per 100 g":[{"Sale":"300 mg"}]}').salt_g == 0.3


@pytest.mark.parametrize("energy", ["1,046.5 kJ", "kcal 1,234.5", "1.2.3 kcal"])
def test_parse_leaves_a_malformed_energy_number_null_instead_of_failing(energy):
    raw = '{"Per 100 g":[{"Energia":"%s"},{"Proteine":"8 g"}]}' % energy
    assert (parse_nutrition(raw).kcal, parse_nutrition(raw).protein_g) == (None, 8)


def test_parse_keeps_an_oil_whose_kj_figure_gives_just_over_900_kcal():
    assert parse_nutrition('{"Per 100 ml":[{"Energia":"3767 kJ"},{"Grassi":"100 g"}]}').kcal == 900.3


def test_parse_drops_values_impossible_per_100_g():
    raw = '{"Per 100 g":[{"Energia":"12000 kJ / 2868 kcal"},{"Proteine":"250 g"},{"Grassi":"9 g"}]}'
    facts = parse_nutrition(raw)
    assert (facts.kcal, facts.protein_g, facts.fat_g) == (None, None, 9)


@pytest.mark.parametrize("raw", ["not json", "[]", '{"Per 100 g": "x"}', '{"Per 100 g": [1, "a"]}'])
def test_parse_returns_empty_facts_for_malformed_json(raw):
    assert parse_nutrition(raw) == NutritionFacts()


def test_has_kcal_and_protein_is_the_parse_success_rule():
    assert NutritionFacts(kcal=74, protein_g=0).has_kcal_and_protein
    assert not NutritionFacts(kcal=74).has_kcal_and_protein
