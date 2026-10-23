from datetime import date

import pytest

from personal_trainer.plan_inputs import InvalidPlanInputsError, PantryEntry, PantryStock, read_pantry, read_supplement_ids


def write(tmp_path, text):
    path = tmp_path / "plan_inputs.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_read_pantry_reads_entries_with_and_without_stock(tmp_path):
    path = write(
        tmp_path,
        """
diet_rules: []
pantry:
  - name: Olio EVO
    yazio: "OLIO EVO (Olio Extravergine D'oliva)"
    yazio_id: de0134f0-8436-4f21-9b97-5062d9a08c82
    note: >-
      Il prodotto più registrato
      del diario (P2, report 2026-10-12)
  - name: Sciroppo Zero Prozis
    yazio: "Zero Choco Caramel Syrup (Prozis)"
    yazio_id: a1
    stock:
      packages: 1.5
      package_g: 355
      counted: 2026-10-13
      use_by: "2027-03-01"
  - name: Sale
supplements: []
""",
    )
    assert read_pantry(path) == [
        PantryEntry(
            name="Olio EVO",
            yazio="OLIO EVO (Olio Extravergine D'oliva)",
            yazio_id="de0134f0-8436-4f21-9b97-5062d9a08c82",
            note="Il prodotto più registrato del diario (P2, report 2026-10-12)",
        ),
        PantryEntry(
            name="Sciroppo Zero Prozis",
            yazio="Zero Choco Caramel Syrup (Prozis)",
            yazio_id="a1",
            stock=PantryStock(packages=1.5, package_g=355, counted=date(2026, 10, 13), use_by=date(2027, 3, 1)),
        ),
        PantryEntry(name="Sale"),
    ]


@pytest.mark.parametrize("text", ["diet_rules: []\n", "pantry: []\n", "pantry:\n", ""])
def test_read_pantry_without_entries_returns_an_empty_list(tmp_path, text):
    assert read_pantry(write(tmp_path, text)) == []


def test_read_pantry_reports_every_problem_at_once(tmp_path):
    path = write(
        tmp_path,
        """
pantry:
  - name: " "
  - name: Ceci
    yazio: "Ceci (Coop)"
  - name: Piselli
    yazio: "Piselli (Bonduelle)"
    yazio_id: p1
    stock:
      packages: 0
      package_g: -140
      counted: ieri
      use_by: "2026-13-01"
  - name: piselli
  - name: Fagioli
    stock:
      packages: 2
""",
    )
    with pytest.raises(InvalidPlanInputsError) as error:
        read_pantry(path)
    assert error.value.problems == [
        "pantry entry 1: the name is empty",
        "pantry entry 2 'Ceci': yazio and yazio_id go together: give both or neither",
        "pantry entry 3 'Piselli': stock packages must be a number above 0, got 0",
        "pantry entry 3 'Piselli': stock package_g must be a number above 0, got -140",
        "pantry entry 3 'Piselli': stock counted must be a date YYYY-MM-DD, got 'ieri'",
        "pantry entry 3 'Piselli': stock use_by must be a date YYYY-MM-DD, got '2026-13-01'",
        "pantry entry 4 'piselli': the name repeats entry 3 'Piselli'",
        "pantry entry 5 'Fagioli': stock package_g must be a number above 0, got None",
        "pantry entry 5 'Fagioli': stock counted must be a date YYYY-MM-DD, got None",
    ]


@pytest.mark.parametrize(
    "text, problem",
    [
        ("pantry: Olio\n", "pantry must be a list of entries"),
        ("pantry:\n  - Olio\n", "pantry entry 1: must be a mapping with at least a name"),
        ("- a\n- b\n", "the file must be a mapping of sections"),
        ("pantry: [\n", "the file is not valid YAML"),
    ],
)
def test_read_pantry_rejects_a_malformed_file(tmp_path, text, problem):
    with pytest.raises(InvalidPlanInputsError) as error:
        read_pantry(write(tmp_path, text))
    assert error.value.problems[0].startswith(problem)


def test_read_pantry_of_a_missing_file_raises(tmp_path):
    with pytest.raises(InvalidPlanInputsError) as error:
        read_pantry(tmp_path / "plan_inputs.yaml")
    assert error.value.problems[0].startswith("cannot read")


def test_read_supplement_ids_returns_the_yazio_ids_and_skips_supplements_without_one(tmp_path):
    path = write(
        tmp_path,
        """
supplements:
  - name: Creatina monoidrato
    yazio: "Creatina Monoidrata Bandini"
    yazio_id: c014be63-dc1a-4f97-a31f-6c01b9145ff5
    dose: 6 g
    grams: 6
  - name: Omega 3
    dose: 2 capsule
  - name: Vitamina D3 Bandini 2000 UI
    yazio_id: " 6ba0ec1b-14e6-469a-9f0a-406a9d056417 "
""",
    )
    assert read_supplement_ids(path) == frozenset({"c014be63-dc1a-4f97-a31f-6c01b9145ff5", "6ba0ec1b-14e6-469a-9f0a-406a9d056417"})


@pytest.mark.parametrize("text", ["diet_rules: []\n", "supplements: []\n", "supplements:\n", ""])
def test_read_supplement_ids_without_supplements_returns_an_empty_set(tmp_path, text):
    assert read_supplement_ids(write(tmp_path, text)) == frozenset()


@pytest.mark.parametrize(
    "text, problem",
    [
        ("supplements: Creatina\n", "supplements must be a list of entries"),
        ("supplements:\n  - Creatina\n", "supplement entry 1: must be a mapping with at least a name"),
        ("supplements: [\n", "the file is not valid YAML"),
    ],
)
def test_read_supplement_ids_rejects_a_malformed_file(tmp_path, text, problem):
    with pytest.raises(InvalidPlanInputsError) as error:
        read_supplement_ids(write(tmp_path, text))
    assert error.value.problems[0].startswith(problem)


def test_read_supplement_ids_and_read_pantry_ignore_an_onboarding_block(tmp_path):
    # The onboarding block is read only by /plan-menu and /chef: the code must not trip on it.
    path = write(
        tmp_path,
        """
onboarding:
  until: 2026-11-20
  declared_foods:
    - name: Skyr bianco
      yazio_id: 3f2a9c1e-0b7d-4e61-9a55-2c8d7e4f1b02
      slot: breakfast
    - name: Kefir bianco
      yazio_id:
      slot: snack
  meal_split:
    breakfast: 20
    lunch: 35
    snack: 10
    dinner: 35
pantry:
  - name: Sale
supplements:
  - name: Creatina monoidrato
    yazio_id: c014be63-dc1a-4f97-a31f-6c01b9145ff5
""",
    )
    assert read_supplement_ids(path) == frozenset({"c014be63-dc1a-4f97-a31f-6c01b9145ff5"})
    assert read_pantry(path) == [PantryEntry(name="Sale")]
