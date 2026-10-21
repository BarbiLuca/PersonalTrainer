from datetime import date

from personal_trainer.cli import build_parser


def test_parser_reads_iso_dates():
    args = build_parser().parse_args(["weight", "--from", "2026-09-01", "--to", "2026-09-02", "--json"])
    assert (args.command, args.start, args.end, args.json) == ("weight", date(2026, 9, 1), date(2026, 9, 2), True)
