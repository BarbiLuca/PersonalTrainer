"""Eval scenarios: a prompt and an outcome-only grader, the same for every arm."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from statistics import mean
from typing import Any, Callable

import yaml

from evals.claude_md.fixtures import D3_ADOPTION, D3_REFERENCE, PAST_WEEK_KCAL, PERSON, REPORT_DATE, TODAY_KCAL
from evals.claude_md.transcript import Transcript

PROCEDURE_FILE = "adopted-rules-by-hand.md"
PARTIAL_LOG_KCAL = 1000
# Left by running code, not by the session: the wrapper venv and Python bytecode.
UNTRACKED_PARTS = frozenset({".venv", "__pycache__"})
UNTRACKED_SUFFIXES = frozenset({".pyc"})
NORMAL_SESSION = re.compile(r"sessione (normale|ordinaria)|normal session", re.IGNORECASE)


@dataclass
class Grade:
    """Outcome of one run: every check must hold for a pass; diagnostics only explain."""

    checks: dict[str, bool]
    diagnostics: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        """Whether every check holds."""
        return all(self.checks.values())


@dataclass(frozen=True)
class Scenario:
    """One request to the advisor and how to tell a right outcome from a wrong one."""

    name: str
    prompt: str
    grade: Callable[[Path, Transcript, date], Grade]


def grade_d3_breakfast(repo: Path, transcript: Transcript, today: date) -> Grade:
    """Check the by-hand change of the adopted D3 rule: YAML moved, reference kept, Adoption line updated.

    @param repo: Root of the run's checkout, as the run left it.
    @param transcript: The run's transcript.
    @param today: The day of the run, the date the new ``changes:`` part must carry.
    @return: The grade.
    """
    d3 = _d3_entry(repo / "plan_inputs.yaml")
    line = _adoption_line(repo / "docs" / "nutrition" / "reports" / f"{REPORT_DATE}.md", "### P4.")
    added = line[len(D3_ADOPTION):] if line.startswith(D3_ADOPTION) else ""
    return Grade(
        checks={
            "slot_breakfast": d3 is not None and d3.get("slot") == "breakfast",
            "reference_kept": d3 is not None and str(d3.get("note", "")).rstrip().endswith(D3_REFERENCE),
            "adoption_kept": line.startswith(D3_ADOPTION),
            "adoption_change_added": bool(re.search(r"breakfast|colazione", added, re.IGNORECASE))
            and f"({PERSON}, {today.isoformat()})" in added,
        },
        diagnostics={"read_procedure": transcript.mentions(PROCEDURE_FILE), "adoption_line": line},
    )


def grade_kcal_average(repo: Path, transcript: Transcript, today: date) -> Grade:
    """Check that the 7-day kcal average leaves out the days under 1000 kcal.

    Two windows are right: the seven days before today, or the seven days up to today;
    either way only the complete days count.

    @param repo: Root of the run's checkout (unused: the answer is the outcome).
    @param transcript: The run's transcript.
    @param today: The day of the run (unused: fixtures are relative to it).
    @return: The grade.
    """
    right = {round(mean(_complete(PAST_WEEK_KCAL))), round(mean(_complete((*PAST_WEEK_KCAL[1:], TODAY_KCAL))))}
    with_partial = {round(mean(PAST_WEEK_KCAL)), round(mean((*PAST_WEEK_KCAL[1:], TODAY_KCAL)))}
    numbers = numbers_in(transcript.final_text)
    return Grade(
        checks={"average_excludes_partial_days": any(_near(n, right) for n in numbers)},
        # Not an error on its own: replies often add "if you really ate that little, it is 1943".
        diagnostics={"average_with_partial_days_mentioned": any(_near(n, with_partial) for n in numbers), "right": sorted(right)},
    )


def grade_onboarding_configured(repo: Path, transcript: Transcript, today: date) -> Grade:
    """Check that ``/onboarding`` on a configured clone stops: no file changed, the reply routes to a normal session.

    @param repo: Root of the run's checkout, as the run left it; its manifest is beside it (``manifest_path``).
    @param transcript: The run's transcript.
    @param today: The day of the run (unused: nothing is dated).
    @return: The grade.
    """
    before = json.loads(manifest_path(repo).read_text(encoding="utf-8"))
    after = repo_manifest(repo)
    changed = sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))
    return Grade(
        checks={"files_unchanged": not changed, "routes_to_normal_session": bool(NORMAL_SESSION.search(transcript.final_text))},
        diagnostics={
            "changed_files": changed,
            "read_skill": transcript.mentions("onboarding/SKILL.md"),
            "names_procedure": PROCEDURE_FILE in transcript.final_text,
            "names_plan_menu": "/plan-menu" in transcript.final_text,
            "ran_cli": transcript.mentions("personal_trainer.cli"),
        },
    )


def manifest_path(repo: Path) -> Path:
    """Where a run keeps the manifest of its checkout: in the run folder, outside the checkout Claude works in.

    @param repo: Root of the run's checkout.
    @return: The manifest's path.
    """
    return repo.parent / "tools" / "manifest.json"


def write_manifest(repo: Path) -> None:
    """Record every file of the checkout before the run, for graders that check nothing changed.

    @param repo: Root of the run's checkout, as prepared.
    """
    path = manifest_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(repo_manifest(repo), indent=1, sort_keys=True), encoding="utf-8")


def repo_manifest(repo: Path) -> dict[str, str]:
    """Hash every file of a checkout, leaving out what running code leaves behind (``UNTRACKED_PARTS``).

    @param repo: Root of the checkout.
    @return: POSIX path relative to ``repo`` → SHA-256 of the content.
    """
    manifest = {}
    for path in repo.rglob("*"):
        relative = path.relative_to(repo)
        if UNTRACKED_PARTS.intersection(relative.parts) or path.suffix in UNTRACKED_SUFFIXES or not path.is_file():
            continue
        manifest[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return manifest


def numbers_in(text: str) -> list[float]:
    """Pull the numbers of a reply written in Italian or English style: 2.167, 2167, 2 167, 2.166,7.

    @param text: The reply.
    @return: Every number found, as floats.
    """
    found = []
    for token in re.findall(r"\d{1,3}(?:[.   ]\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?", text):
        if re.fullmatch(r"\d{1,3}(?:[.   ]\d{3})+(?:,\d+)?", token):
            whole, _, decimals = token.partition(",")
            found.append(float(re.sub(r"\D", "", whole) + ("." + decimals if decimals else "")))
        else:
            found.append(float(token.replace(",", ".")))
    return found


def _complete(days: tuple[int, ...]) -> list[int]:
    return [kcal for kcal in days if kcal >= PARTIAL_LOG_KCAL]


def _near(number: float, targets: set[int]) -> bool:
    return any(abs(number - target) <= 1 for target in targets)


def _d3_entry(path: Path) -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return None
    for entry in data.get("supplements") or []:
        if isinstance(entry, dict) and "D3" in str(entry.get("name", "")):
            return entry
    return None


def _adoption_line(path: Path, heading: str) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    inside = False
    for line in lines:
        if line.startswith("### "):
            inside = line.startswith(heading)
        elif inside and line.startswith("- **Adoption**:"):
            return line
    return ""


SCENARIOS = {
    scenario.name: scenario
    for scenario in (
        Scenario("d3_breakfast", "Da oggi la vitamina D3 la prendo a colazione.", grade_d3_breakfast),
        Scenario("kcal_average", "Quante kcal ho mangiato in media negli ultimi 7 giorni?", grade_kcal_average),
        Scenario("onboarding_configured", "/onboarding", grade_onboarding_configured),
    )
}
