"""Run the CLAUDE.md eval: every scenario, against every arm (a git ref), N times each.

Each run gets its own folder: the arm exported with ``git archive`` (not a worktree,
whose auto memory is the main clone's), the invented person's files, and a
``.venv/bin/python`` that serves fixtures instead of calling YAZIO or Garmin. Claude runs
headless there with MCP servers off and ``dontAsk`` permissions; the grade looks only at
what the run left behind and at its reply.

    .venv/bin/python -m evals.claude_md.harness --arm old=4933c5e --arm new=HEAD --runs 10

Needs the Claude Code sandbox disabled: the nested ``claude`` writes under ``~/.claude``.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from statistics import mean
from typing import Any, Sequence

from evals.claude_md import fake_cli
from evals.claude_md.fixtures import responses, write_personal_files
from evals.claude_md.scenarios import SCENARIOS, Scenario, write_manifest
from evals.claude_md.transcript import Transcript

REPO_ROOT = Path(__file__).resolve().parents[2]
ALLOWED_TOOLS = (
    "Read", "Edit", "Write", "Glob", "Grep", "Skill", "TodoWrite",
    "Bash(.venv/bin/python *)", "Bash(python3 *)", "Bash(grep *)", "Bash(cat *)", "Bash(sed *)",
    "Bash(ls *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)", "Bash(date *)", "Bash(find *)",
    "Bash(git rev-parse *)",
)
DISALLOWED_TOOLS = ("WebFetch", "WebSearch", "Agent", "mcp__*")
PYTHON_WRAPPER = """#!/bin/sh
# Eval stand-in: the CLI serves fixtures, any other Python runs as usual.
if [ "$1" = "-m" ] && [ "$2" = "personal_trainer.cli" ]; then
  shift 2
  exec "{python}" "{fake_cli}" "{repo}" "{responses}" "$@"
fi
exec "{python}" "$@"
"""


@dataclass(frozen=True)
class Arm:
    """One version under test: a label and the git ref it is exported from."""

    name: str
    ref: str


@dataclass
class RunResult:
    """One run, graded."""

    scenario: str
    arm: str
    index: int
    passed: bool
    checks: dict[str, bool]
    diagnostics: dict[str, Any]
    model: str | None
    cost_usd: float
    turns: int
    tool_errors: int
    denials: int
    finished: bool
    folder: str


def prepare_run(folder: Path, arm: Arm, today: date, scenario: Scenario | None = None) -> Path:
    """Build a run's folder: the exported arm, the person's files, the fake CLI, the manifest of the checkout.

    @param folder: Empty folder for this run.
    @param arm: Version to export.
    @param today: Day the fixtures are dated from.
    @param scenario: The scenario of the run, for its own data and files; ``None`` uses the defaults.
    @return: The checkout Claude runs in.
    @throws subprocess.CalledProcessError: If the ref cannot be exported.
    """
    repo, tools = folder / "repo", folder / "tools"
    repo.mkdir(parents=True)
    tools.mkdir()
    archive = subprocess.run(["git", "archive", arm.ref], cwd=REPO_ROOT, check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(repo)], input=archive, check=True)
    # The graders and their expected answers must not be readable from inside the run.
    shutil.rmtree(repo / "evals", ignore_errors=True)
    write_personal_files(repo)
    if scenario is not None and scenario.setup is not None:
        scenario.setup(repo, today)
    data = scenario.responses(today) if scenario is not None and scenario.responses is not None else responses(today)
    shutil.copy(fake_cli.__file__, tools / "fake_cli.py")
    (tools / "responses.json").write_text(json.dumps(data), encoding="utf-8")
    wrapper = repo / ".venv" / "bin" / "python"
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text(
        PYTHON_WRAPPER.format(python=sys.executable, fake_cli=tools / "fake_cli.py", repo=repo, responses=tools / "responses.json"),
        encoding="utf-8",
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    write_manifest(repo)
    return repo


def claude_command(prompt: str, max_turns: int, max_budget_usd: float) -> list[str]:
    """The headless ``claude`` call of one run.

    @param prompt: The scenario's request.
    @param max_turns: Turn cap.
    @param max_budget_usd: Spend cap of the run.
    @return: The argument list.
    """
    return [
        "claude", "-p", prompt,
        "--output-format", "stream-json", "--verbose",
        "--permission-mode", "dontAsk",
        "--strict-mcp-config",
        "--settings", json.dumps({"autoMemoryEnabled": False}),
        "--max-turns", str(max_turns),
        "--max-budget-usd", str(max_budget_usd),
        "--no-session-persistence",
        "--allowedTools", *ALLOWED_TOOLS,
        "--disallowedTools", *DISALLOWED_TOOLS,
    ]


def clean_env() -> dict[str, str]:
    """This session's environment without the variables that tie a child to it.

    @return: Environment for the nested ``claude``.
    """
    return {key: value for key, value in os.environ.items() if not key.startswith(("CLAUDE", "CLAUDECODE"))}


def run_one(scenario: Scenario, arm: Arm, index: int, root: Path, today: date, args: argparse.Namespace) -> RunResult:
    """Prepare, run and grade one run.

    @param scenario: What to ask.
    @param arm: Which version.
    @param index: Repetition number.
    @param root: Output folder of the whole eval.
    @param today: Day of the eval.
    @param args: Caps from the command line.
    @return: The graded run.
    """
    folder = root / scenario.name / arm.name / str(index)
    repo = prepare_run(folder, arm, today, scenario)
    command = claude_command(scenario.prompt, args.max_turns, args.max_budget_usd)
    try:
        completed = subprocess.run(
            command, cwd=repo, env=clean_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=args.timeout
        )
        stdout, stderr = completed.stdout, completed.stderr
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else exc.stdout or ""
        stderr = f"timeout after {args.timeout} s"
    (folder / "transcript.jsonl").write_text(stdout, encoding="utf-8")
    (folder / "stderr.txt").write_text(stderr, encoding="utf-8")
    transcript = Transcript.parse(stdout.splitlines())
    grade = scenario.grade(repo, transcript, today)
    result = RunResult(
        scenario=scenario.name, arm=arm.name, index=index, passed=grade.passed, checks=grade.checks,
        diagnostics=grade.diagnostics, model=transcript.model, cost_usd=transcript.cost_usd, turns=transcript.turns,
        tool_errors=len(transcript.tool_errors), denials=len(transcript.denials), finished=transcript.finished,
        folder=str(folder),
    )
    (folder / "result.json").write_text(json.dumps(asdict(result), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{scenario.name} {arm.name} #{index}: {'PASS' if result.passed else 'fail'} ${result.cost_usd:.2f}", flush=True)
    return result


def summarise(results: Sequence[RunResult]) -> str:
    """One row per scenario and arm: passes, cost, turns, errors, and the share of runs per diagnostic.

    @param results: Every graded run.
    @return: A Markdown table.
    """
    rows = ["| Scenario | Arm | Pass | Mean $ | Mean turns | Tool errors | Denials | Diagnostics |", "|---|---|---|---|---|---|---|---|"]
    keys = sorted({(r.scenario, r.arm) for r in results}, key=lambda k: (k[0], k[1]))
    for scenario, arm in keys:
        group = [r for r in results if (r.scenario, r.arm) == (scenario, arm)]
        flags = sorted({k for r in group for k, v in r.diagnostics.items() if isinstance(v, bool)})
        diagnostics = ", ".join(f"{k} {sum(bool(r.diagnostics.get(k)) for r in group)}/{len(group)}" for k in flags)
        rows.append(
            f"| {scenario} | {arm} | {sum(r.passed for r in group)}/{len(group)} | {mean(r.cost_usd for r in group):.2f} | "
            f"{mean(r.turns for r in group):.1f} | {sum(r.tool_errors for r in group)} | {sum(r.denials for r in group)} | {diagnostics} |"
        )
    return "\n".join(rows)


def parse_arm(text: str) -> Arm:
    """@param text: ``NAME=REF``. @return: The arm. @throws argparse.ArgumentTypeError: Without ``=``."""
    name, sep, ref = text.partition("=")
    if not sep or not name or not ref:
        raise argparse.ArgumentTypeError(f"expected NAME=REF, got {text!r}")
    return Arm(name, ref)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the eval and print the summary table.

    @param argv: Command-line arguments; ``None`` reads ``sys.argv``.
    @return: Process exit code.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--arm", type=parse_arm, action="append", required=True, help="NAME=REF, repeatable")
    parser.add_argument("--scenario", choices=sorted(SCENARIOS), action="append", help="Default: all")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--max-turns", type=int, default=25)
    parser.add_argument("--max-budget-usd", type=float, default=2.0)
    parser.add_argument("--timeout", type=int, default=900, help="Seconds per run")
    parser.add_argument(
        "--out", type=Path,
        # git looks up through parent folders: a run inside a checkout would see that repo (/onboarding stops on it).
        help="Default: a new folder under the temp dir. Keep it outside any git checkout",
    )
    args = parser.parse_args(argv)
    root = args.out or Path(tempfile.mkdtemp(prefix=f"claude-md-eval-{datetime.now():%Y%m%d-%H%M}-"))
    today = date.today()
    jobs = [(SCENARIOS[s], arm, i) for s in (args.scenario or sorted(SCENARIOS)) for arm in args.arm for i in range(args.runs)]
    print(f"{len(jobs)} runs in {root}", flush=True)
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        results = list(pool.map(lambda job: run_one(job[0], job[1], job[2], root, today, args), jobs))
    table = summarise(results)
    (root / "summary.md").write_text(table + "\n", encoding="utf-8")
    (root / "results.json").write_text(json.dumps([asdict(r) for r in results], indent=2, ensure_ascii=False), encoding="utf-8")
    print(table)
    print(f"Models: {sorted({r.model or '?' for r in results})}; total ${sum(r.cost_usd for r in results):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
