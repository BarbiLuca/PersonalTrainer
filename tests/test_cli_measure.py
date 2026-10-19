from datetime import date

from personal_trainer.cli import build_parser


def test_parser_reads_measure_add_tokens():
    args = build_parser().parse_args(["measure", "add", "waist=90", "hips=100", "--date", "2026-09-21"])
    assert (args.command, args.measure_command, args.readings, args.day) == (
        "measure", "add", ["waist=90", "hips=100"], date(2026, 9, 21)
    )


def test_run_measure_add_then_list(tmp_path, capsys):
    from personal_trainer.cli.measure import run_measure
    from personal_trainer.measurements.repository import MeasurementRepository

    repo = MeasurementRepository(tmp_path / "personal_trainer.db")
    parser = build_parser()
    assert run_measure(parser.parse_args(["measure", "add", "waist=90", "--date", "2026-09-21"]), repo) == 0
    assert run_measure(parser.parse_args(["measure", "list"]), repo) == 0
    out = capsys.readouterr().out
    assert "Saved 1 reading(s) for 2026-09-21." in out
    assert "2026-09-21  waist  90.0" in out


def test_run_measure_add_rejects_unknown_site(tmp_path, capsys):
    from personal_trainer.cli.measure import run_measure
    from personal_trainer.measurements.repository import MeasurementRepository

    repo = MeasurementRepository(tmp_path / "personal_trainer.db")
    assert run_measure(build_parser().parse_args(["measure", "add", "ankle=20"]), repo) == 2
    assert "unknown site" in capsys.readouterr().err
    assert repo.list() == []
