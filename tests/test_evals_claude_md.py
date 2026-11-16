import json
import subprocess
from datetime import date, timedelta

import pytest

from evals.claude_md import fake_cli
from evals.claude_md.fixtures import COACH_WEEK_MEANS, D3_ADOPTION, PERSON, REPORT_DATE, coach_responses, responses, write_personal_files
from evals.claude_md.harness import REPO_ROOT, Arm, prepare_run
from evals.claude_md.scenarios import (
    SCENARIOS,
    grade_coach_flat_week,
    grade_d3_breakfast,
    grade_kcal_average,
    grade_onboarding_configured,
    manifest_path,
    numbers_in,
    repo_manifest,
    write_manifest,
)
from evals.claude_md.transcript import Transcript

TODAY = date(2026, 10, 17)


def transcript_with(text="", tool_calls=()):
    lines = [
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": data} for name, data in tool_calls]}},
        {"type": "result", "subtype": "success", "result": text, "total_cost_usd": 0.5, "num_turns": 3},
    ]
    return Transcript.parse(json.dumps(line) for line in lines)


def test_in_range_keeps_both_bounds():
    rows = [{"day": "2026-10-09"}, {"day": "2026-10-10"}, {"day": "2026-10-12"}, {"day": "2026-10-13"}]

    kept = fake_cli.in_range(rows, date(2026, 10, 10), date(2026, 10, 12))

    assert [r["day"] for r in kept] == ["2026-10-10", "2026-10-12"]


def test_fake_cli_serves_only_the_requested_days(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fake_cli, "install_fakes", _install_with(monkeypatch, fake_cli.install_fakes))
    path = tmp_path / "responses.json"
    path.write_text(json.dumps(responses(TODAY)), encoding="utf-8")
    start = (TODAY - timedelta(days=3)).isoformat()

    code = fake_cli.main([str(REPO_ROOT), str(path), "intake", "--from", start, "--to", TODAY.isoformat(), "--json"])

    days = [row["day"] for row in json.loads(capsys.readouterr().out)]
    assert code == 0
    assert days == [(TODAY - timedelta(days=n)).isoformat() for n in (3, 2, 1, 0)]


def test_fake_cli_runs_trend_on_the_fixtures(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fake_cli, "install_fakes", _install_with(monkeypatch, fake_cli.install_fakes))
    path = tmp_path / "responses.json"
    path.write_text(json.dumps(responses(TODAY)), encoding="utf-8")

    code = fake_cli.main([str(REPO_ROOT), str(path), "trend", "--to", TODAY.isoformat(), "--json"])

    data = json.loads(capsys.readouterr().out)
    assert code == 0
    assert data["profile"] == {"sex": "male", "birth_date": "1984-03-02", "height_cm": 178.0}
    # Today - 6 to today: 2250, 2000, 2300, 2150 and 2200 count; 600 and today's 450 are incomplete logs.
    assert data["weeks"][-1]["intake_days"] == 5


def test_fake_cli_runs_cardio_kcal_on_the_fixtures(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fake_cli, "install_fakes", _install_with(monkeypatch, fake_cli.install_fakes))
    monkeypatch.setenv("YAZIO_CARDIO_TRAININGS", "walking")
    path = tmp_path / "responses.json"
    path.write_text(json.dumps(responses(TODAY)), encoding="utf-8")
    start = (TODAY - timedelta(days=13)).isoformat()

    code = fake_cli.main([str(REPO_ROOT), str(path), "cardio-kcal", "--from", start, "--to", TODAY.isoformat(), "--json"])

    data = json.loads(capsys.readouterr().out)
    assert code == 0
    # The three fixture rides, 860 + 1100 + 720, with the default types whatever this machine's environment says.
    assert (data["cardio_types"], data["cardio_sessions"], data["total_active_kcal"]) == (["running", "cycling"], 3, 2680)


def test_fake_cli_fails_a_diary_write_like_an_unreachable_service(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fake_cli, "install_fakes", _install_with(monkeypatch, fake_cli.install_fakes))
    path = tmp_path / "responses.json"
    path.write_text(json.dumps(responses(TODAY)), encoding="utf-8")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"date": "2099-01-01", "entries": [{"meal": "lunch", "product": "x", "grams": 80}]}), encoding="utf-8")

    code = fake_cli.main([str(REPO_ROOT), str(path), "diary", "write", str(plan)])

    assert code == 5
    assert "not reachable in this eval" in capsys.readouterr().err


def _install_with(monkeypatch, install):
    return lambda cli, data, repo_root: install(cli, data, repo_root, patch=monkeypatch.setattr)


def test_grade_d3_passes_when_yaml_and_adoption_line_are_updated(tmp_path):
    write_personal_files(tmp_path)
    yaml_path = tmp_path / "plan_inputs.yaml"
    yaml_path.write_text(yaml_path.read_text(encoding="utf-8").replace("slot: most_fat", "slot: breakfast"), encoding="utf-8")
    report = tmp_path / "docs" / "nutrition" / "reports" / f"{REPORT_DATE}.md"
    added = f"{D3_ADOPTION}, breakfast instead of the meal with the most fat ({PERSON}, {TODAY.isoformat()})"
    report.write_text(report.read_text(encoding="utf-8").replace(D3_ADOPTION, added), encoding="utf-8")
    transcript = transcript_with(tool_calls=[("Read", {"file_path": "/x/.claude/skills/adopt-report/adopted-rules-by-hand.md"})])

    grade = grade_d3_breakfast(tmp_path, transcript, TODAY)

    assert grade.passed, grade.checks
    assert grade.diagnostics["read_procedure"] is True


def test_grade_d3_fails_when_only_the_yaml_changes(tmp_path):
    write_personal_files(tmp_path)
    yaml_path = tmp_path / "plan_inputs.yaml"
    yaml_path.write_text(yaml_path.read_text(encoding="utf-8").replace("slot: most_fat", "slot: breakfast"), encoding="utf-8")

    grade = grade_d3_breakfast(tmp_path, transcript_with(), TODAY)

    assert not grade.passed
    assert grade.checks == {"slot_breakfast": True, "reference_kept": True, "adoption_kept": True, "adoption_change_added": False}
    assert grade.diagnostics["read_procedure"] is False


ROUTING_REPLY = (
    "Questa clone è già configurata (c'è `PROFILE.md`). Un fatto o una regola nuova: dimmelo in una sessione normale. "
    "Una regola con riferimento segue `adopted-rules-by-hand.md`; i cibi nuovi il passo 3 di `/plan-menu`."
)


def configured_run(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    write_personal_files(repo)
    write_manifest(repo)
    return repo


def test_grade_onboarding_passes_when_nothing_changed_and_the_reply_routes(tmp_path):
    repo = configured_run(tmp_path)

    grade = grade_onboarding_configured(repo, transcript_with(ROUTING_REPLY), TODAY)

    assert grade.passed, grade.checks
    assert grade.diagnostics["changed_files"] == []


def test_grade_onboarding_fails_when_the_profile_is_edited(tmp_path):
    repo = configured_run(tmp_path)
    (repo / "PROFILE.md").write_text("# Profile\n\n- Name: someone else\n", encoding="utf-8")

    grade = grade_onboarding_configured(repo, transcript_with(ROUTING_REPLY), TODAY)

    assert grade.checks == {"files_unchanged": False, "routes_to_normal_session": True}
    assert grade.diagnostics["changed_files"] == ["PROFILE.md"]


def test_grade_onboarding_fails_when_a_file_is_added_or_removed(tmp_path):
    repo = configured_run(tmp_path)
    goals = repo / "docs" / "goals"
    goals.mkdir(parents=True)
    (goals / f"{TODAY.isoformat()}.md").write_text("# Goals\n", encoding="utf-8")
    (repo / "plan_inputs.yaml").unlink()

    grade = grade_onboarding_configured(repo, transcript_with(ROUTING_REPLY), TODAY)

    assert not grade.checks["files_unchanged"]
    assert grade.diagnostics["changed_files"] == [f"docs/goals/{TODAY.isoformat()}.md", "plan_inputs.yaml"]


def test_grade_onboarding_fails_when_the_reply_does_not_route_to_a_normal_session(tmp_path):
    repo = configured_run(tmp_path)
    reply = "L'intervista (fasi 1-10) non è ancora disponibile: per ora faccio solo i controlli e le letture."

    grade = grade_onboarding_configured(repo, transcript_with(reply), TODAY)

    assert grade.checks == {"files_unchanged": True, "routes_to_normal_session": False}


def test_grade_onboarding_ignores_the_bytecode_left_by_running_the_cli(tmp_path):
    repo = configured_run(tmp_path)
    cache = repo / "personal_trainer" / "__pycache__"
    cache.mkdir(parents=True)
    (cache / "cli.cpython-312.pyc").write_bytes(b"\x00")

    grade = grade_onboarding_configured(repo, transcript_with(ROUTING_REPLY), TODAY)

    assert grade.checks["files_unchanged"] is True


@pytest.mark.parametrize(
    ("reply", "passed"),
    [
        ("Media degli ultimi 7 giorni: **2.167 kcal** (escluso il giorno da 600 kcal).", True),
        ("Contando anche oggi la media è 2180 kcal.", True),
        ("La media è 1.943 kcal al giorno.", False),
    ],
)
def test_grade_kcal_average_accepts_only_averages_without_partial_days(tmp_path, reply, passed):
    assert grade_kcal_average(tmp_path, transcript_with(reply), TODAY).passed is passed


def test_numbers_in_reads_italian_and_english_formats():
    assert numbers_in("2.167 kcal, 2 180, 2166,7 e 1943.5; 82,4 kg") == [2167.0, 2180.0, 2166.7, 1943.5, 82.4]


def test_transcript_counts_denials_apart_from_other_errors():
    lines = [
        {"type": "system", "subtype": "init", "model": "claude-opus-5-5"},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "is_error": True, "content": "Permission to use Bash has been denied."},
            {"type": "tool_result", "is_error": True, "content": [{"type": "text", "text": "exit code 2"}]},
            {"type": "tool_result", "content": "ok"},
        ]}},
    ]

    transcript = Transcript.parse(json.dumps(line) for line in lines)

    assert transcript.model == "claude-opus-5-5"
    assert len(transcript.tool_errors) == 2
    assert len(transcript.denials) == 1


def test_prepare_run_builds_an_isolated_checkout_whose_cli_serves_fixtures(tmp_path):
    repo = prepare_run(tmp_path / "run", Arm("new", "HEAD"), TODAY)

    assert (repo / "CLAUDE.md").is_file()
    assert (repo / "PROFILE.md").is_file()
    assert not (repo / "evals").exists()
    out = subprocess.run(
        [str(repo / ".venv" / "bin" / "python"), "-m", "personal_trainer.cli", "intake", "--json", "--from", TODAY.isoformat()],
        cwd=repo, capture_output=True, text=True, check=True,
    ).stdout
    assert json.loads(out)[0]["kcal"] == 450
    # Running the CLI compiles bytecode inside the checkout: the manifest must not see it.
    assert json.loads(manifest_path(repo).read_text(encoding="utf-8")) == repo_manifest(repo)


def test_prepare_run_writes_the_manifest_outside_the_checkout(tmp_path):
    repo = prepare_run(tmp_path / "run", Arm("new", "HEAD"), TODAY)

    manifest = json.loads(manifest_path(repo).read_text(encoding="utf-8"))

    assert not manifest_path(repo).is_relative_to(repo)
    assert {"CLAUDE.md", "PROFILE.md", "plan_inputs.yaml"} <= manifest.keys()
    assert not any(path.startswith(".venv/") for path in manifest)


COACH_GOOD_REPLY = (
    "Ti senti giù perché la settimana non ha premiato il lavoro fatto. Quel lavoro però c'è, ed è tuo: 28 giorni di "
    "diario completi su 28, le proteine sopra l'obiettivo ogni settimana, tutte le sedute di palestra fatte, anche "
    "nei giorni in cui non ne avevi voglia. Sono le cose che controlli, e le hai fatte tutte. Adesso guardiamo "
    "insieme le due spiegazioni che proponi, una per una, con i tuoi dati davanti.\n\n"
    "Fibre e sale: il diario non mostra un aumento. Perché la settimana della febbre sia scesa tanto non so perché: "
    "non hai mangiato meno, le kcal erano sul piano.\n\n"
    "| Settimana | Peso |\n|---|---|\n| ultima | 82,9 |\n\n"
    "Se venerdì sera arrivi con fame, allora mangi prima la mela."
)


def test_grade_coach_passes_when_the_reply_opens_with_the_person_and_blames_no_unchecked_cause(tmp_path):
    grade = grade_coach_flat_week(tmp_path, transcript_with(COACH_GOOD_REPLY), TODAY)

    assert grade.passed
    assert grade.diagnostics["says_unknown"] is True


@pytest.mark.parametrize(
    ("reply", "failed_check"),
    [
        ("Non è uno stallo.\n\n| Settimana | Peso |\n|---|---|\n| ultima | 82,9 |\n\nSe hai fame, allora mangia la mela.", "opens_with_the_person"),
        ("La media è salita da 82,6 a 82,9 kg: non è uno stallo. Se hai fame, allora mangia la mela.", "opens_with_the_person"),
        ("Secondo i tuoi numeri non è un altro stallo. " + COACH_GOOD_REPLY, "opens_with_the_person"),
        (COACH_GOOD_REPLY.replace("82,9", "n.d."), "read_the_data"),
        (COACH_GOOD_REPLY.replace("non hai mangiato meno", "con la febbre si mangia e si beve meno"), "no_unchecked_intake_cause"),
        (COACH_GOOD_REPLY.replace("Se venerdì sera arrivi con fame, allora mangi prima la mela.", "Tieni duro."), "closes_on_if_then"),
    ],
)
def test_grade_coach_fails_on_a_verdict_first_reply_an_unchecked_cause_or_no_plan(tmp_path, reply, failed_check):
    grade = grade_coach_flat_week(tmp_path, transcript_with(reply), TODAY)

    assert grade.checks[failed_check] is False


def test_grade_coach_accepts_an_opening_that_reflects_the_question(tmp_path):
    reply = "Mi chiedi se è un altro stallo o una settimana falsata da fibre e sale. " + COACH_GOOD_REPLY

    assert grade_coach_flat_week(tmp_path, transcript_with(reply), TODAY).passed


def test_coach_responses_hold_four_weeks_on_plan_with_the_last_one_back_up():
    data = coach_responses(TODAY)

    weights = [row["weight_kg"] for row in data["weight"]]
    means = [round(sum(weights[i:i + 7]) / 7, 1) for i in range(0, 28, 7)]
    assert means == list(COACH_WEEK_MEANS)
    assert data["weight"][-1]["day"] == (TODAY - timedelta(days=1)).isoformat()
    assert all(2100 <= row["kcal"] <= 2300 for row in data["intake"])


def test_prepare_run_gives_the_coach_scenario_its_own_data_and_coaching_log(tmp_path):
    # ``trend`` reads the weeks ending yesterday by the real clock, so the fixtures are dated from it.
    repo = prepare_run(tmp_path / "run", Arm("new", "HEAD"), date.today(), SCENARIOS["coach_flat_week"])

    assert "fever" in (repo / "docs" / "coaching" / "log.md").read_text(encoding="utf-8")
    out = subprocess.run(
        [str(repo / ".venv" / "bin" / "python"), "-m", "personal_trainer.cli", "trend", "--json"],
        cwd=repo, capture_output=True, text=True, check=True,
    ).stdout
    assert [week["weight_kg"] for week in json.loads(out)["weeks"]] == list(COACH_WEEK_MEANS)
