import json
import subprocess
from datetime import date, timedelta

import pytest

from evals.claude_md import fake_cli
from evals.claude_md.fixtures import D3_ADOPTION, PERSON, REPORT_DATE, responses, write_personal_files
from evals.claude_md.harness import REPO_ROOT, Arm, prepare_run
from evals.claude_md.scenarios import grade_d3_breakfast, grade_kcal_average, numbers_in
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
