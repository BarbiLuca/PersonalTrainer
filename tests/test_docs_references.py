"""The documents point at sections, rules and README titles that exist (LB-58).

The skills, the README and `CLAUDE.md` itself cite `CLAUDE.md` by section title and rule
number. A renamed section or a renumbered rule leaves those references pointing at the
wrong place, and nothing else reports it: these tests do.

The one form of a reference is `` `CLAUDE.md`, "Section", rule N `` (also `rules N to M`,
`rules N and M`, or the section alone). Inside `CLAUDE.md` the file name is left out:
`"Section", rule N`. A cited rule is a top-level numbered item (`1.` at the start of a
line) of that section.
"""

import argparse
import re
from pathlib import Path

from personal_trainer.cli import build_parser

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAUDE = "CLAUDE.md"
README = "README.md"
HELP = "pt --help"
BY_HAND = ".claude/skills/adopt-report/adopted-rules-by-hand.md"

HEADING = re.compile(r"^(?P<hashes>#{2,3}) (?P<title>.+?)\s*$", re.MULTILINE)
TOP_LEVEL_RULE = re.compile(r"^(\d+)\. ", re.MULTILINE)

# A quoted title never spans more than this many characters: it keeps a quote of one
# reference from pairing with the quote of the next one.
TITLE = r'"(?P<section>[^"]{1,60})"'
RULES = r"rules?\s+(?P<first>\d+)(?:\s+(?P<joint>to|and)\s+(?P<last>\d+))?"
CANONICAL = re.compile(rf"`CLAUDE\.md`,\s+{TITLE}(?:,\s+{RULES})?")
INTERNAL = re.compile(rf"{TITLE},\s+{RULES}")
README_REFERENCE = re.compile(r'README(?:,\s+|\s+\()(?P<titles>"[^"]{1,60}"(?:,\s+"[^"]{1,60}")*)')

# The forms used before LB-58: they name a section and must be rewritten to the canonical
# one, or the check below would not see them.
NON_CANONICAL = (
    re.compile(r'"[^"]{1,60}",\s+rules?\s+\d+'),
    re.compile(r'rules?\s+\d+(?:\s+(?:to|and)\s+\d+)?\s+of\s+"'),
    re.compile(r'"[^"]{1,60}"\s+(?:section\s+)?(?:in|of)\s+`CLAUDE\.md`'),
)


def sections(text: str) -> dict[str, str]:
    """Map each `##` and `###` title to its body, up to the next heading of its level or higher.

    @param text: a Markdown document
    @return: title, whitespace collapsed, to the text of the section
    """
    found = list(HEADING.finditer(text))
    bodies = {}
    for index, heading in enumerate(found):
        level = len(heading["hashes"])
        end = next((h.start() for h in found[index + 1 :] if len(h["hashes"]) <= level), len(text))
        bodies[collapse(heading["title"])] = text[heading.end() : end]
    return bodies


def collapse(text: str) -> str:
    return " ".join(text.split())


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def cited_rules(match: re.Match[str]) -> list[int]:
    if match["first"] is None:
        return []
    first = int(match["first"])
    if match["last"] is None:
        return [first]
    last = int(match["last"])
    return list(range(first, last + 1)) if match["joint"] == "to" else [first, last]


def check_reference(path: str, text: str, match: re.Match[str], claude_sections: dict[str, str]) -> list[str]:
    where = f"{path}:{line_of(text, match.start())}"
    section = collapse(match["section"])
    if section not in claude_sections:
        return [f'{where}: CLAUDE.md has no section "{section}"']
    numbers = {int(n) for n in TOP_LEVEL_RULE.findall(claude_sections[section])}
    return [f'{where}: "{section}" of CLAUDE.md has no rule {rule}' for rule in cited_rules(match) if rule not in numbers]


def broken_references(claude_md: str, documents: dict[str, str]) -> list[str]:
    """Check every reference to a section or rule of `CLAUDE.md`.

    @param claude_md: the text of `CLAUDE.md`
    @param documents: path to text of the other documents (skills, README)
    @return: one `path:line: problem` per broken or non-canonical reference
    """
    claude_sections = sections(claude_md)
    problems = []
    for match in INTERNAL.finditer(claude_md):
        problems += check_reference(CLAUDE, claude_md, match, claude_sections)
    for path, text in documents.items():
        canonical = list(CANONICAL.finditer(text))
        for match in canonical:
            problems += check_reference(path, text, match, claude_sections)
        # Blank out what was already read, so that one reference is reported once.
        masked = mask(text, canonical)
        for pattern in NON_CANONICAL:
            found = list(pattern.finditer(masked))
            problems += [
                f"{path}:{line_of(text, m.start())}: not the canonical form "
                f'`CLAUDE.md`, "Section", rule N: {collapse(m[0])}'
                for m in found
            ]
            masked = mask(masked, found)
    return problems


def mask(text: str, matches: list[re.Match[str]]) -> str:
    """Replace each match with spaces, keeping every offset and line number."""
    for match in matches:
        text = text[: match.start()] + " " * len(match[0]) + text[match.end() :]
    return text


def missing_readme_titles(claude_md: str, readme: str) -> list[str]:
    """Check the README titles `CLAUDE.md` cites, as `README, "Title"` or `README ("A", "B")`.

    @param claude_md: the text of `CLAUDE.md`
    @param readme: the text of `README.md`
    @return: one `CLAUDE.md:line: problem` per title that is no `##` or `###` of the README
    """
    titles = sections(readme)
    return [
        f'CLAUDE.md:{line_of(claude_md, match.start())}: README has no section "{title}"'
        for match in README_REFERENCE.finditer(claude_md)
        for title in map(collapse, re.findall(r'"([^"]+)"', match["titles"]))
        if title not in titles
    ]


# Facts of `CLAUDE.md` as it was before LB-57 (4933c5e), which moved many of them out:
# each must still be written in one of its places. A regex is matched on the source with
# its whitespace collapsed, so a fact wrapped over two lines still matches.
FACTS: list[tuple[str, tuple[str, ...]]] = [
    (r"under 1000 kcal", (CLAUDE, README, HELP)),
    (r"Pasto non registrato \(stima\)", (CLAUDE, README)),
    (r"when the person logged the food", (CLAUDE, README, HELP)),
    (r"1-2 kcal/g", (CLAUDE, README, HELP)),
    (r"share of the period's kcal", (CLAUDE, README, HELP)),
    (r"Humus di ceci", (CLAUDE, README, HELP)),
    (r"--allow-filled", (CLAUDE, README, HELP)),
    (r"fails halfway", (CLAUDE, README, HELP)),
    (r"UUID", (README, HELP)),
    (r"\$\{=ids\}", (README, HELP)),
    (r"log(?:ging)? out of YAZIO", (CLAUDE, README)),
    (r"about 1 kg", (CLAUDE,)),
    (r"total_kcal", (CLAUDE, README)),
    (r"Mifflin-St Jeor", (CLAUDE, README, HELP)),
    (r"Sites: neck, chest, waist, hips, arm, thigh", (CLAUDE, HELP)),
    (r"same spot every time", (CLAUDE,)),
    (r"PERSONAL_TRAINER_DB", (CLAUDE, README)),
    (r"TLS proxy", (CLAUDE, README)),
    (r"returned 429", (CLAUDE, README)),
    (r"Authentication failed", (CLAUDE, README)),
    (r"TECHNOGYM_LOGIN", (CLAUDE, README)),
    (r"HEVY_API_KEY", (CLAUDE, README)),
    (r"Hevy Pro", (CLAUDE, README)),
    (r"about 10 minutes", (CLAUDE, README, HELP)),
    (r"special_price", (CLAUDE, README, HELP)),
    (r"special_from", (CLAUDE, README, HELP)),
    (r"CREA", (CLAUDE, README)),
    (r"OUT_OF_STOCK", (CLAUDE, README)),
    (r"Emilia 1 Dark Store", (CLAUDE, README)),
    (r"devi andare a fare la spesa", (CLAUDE,)),
    (r"eutils\.ncbi\.nlm\.nih\.gov", (CLAUDE, README)),
    (r"NCBI_API_KEY", (CLAUDE, README)),
    (r"carbs-cycling", (CLAUDE, README, HELP)),
    (r"no abstracts", (CLAUDE, README, HELP)),
    (r"GROCY_SYNC_LOOKBACK_DAYS", (CLAUDE, README, HELP)),
    (r"grocy_consumed", (CLAUDE, README, HELP)),
    (r"2999-12-31", (CLAUDE, README, HELP)),
    (r"drained weight", (CLAUDE, README, HELP)),
    (r"Summernote", (CLAUDE, README)),
    (r"none \(<who asked>, <today>\)", (BY_HAND,)),
    (r"25\(OH\)D", (BY_HAND,)),
]


def missing_facts(facts: list[tuple[str, tuple[str, ...]]], sources: dict[str, str]) -> list[str]:
    """Find the facts written in none of their places.

    @param facts: a regex and the names of the sources it may be in
    @param sources: source name to text
    @return: one message per fact found nowhere
    """
    collapsed = {name: collapse(text) for name, text in sources.items()}
    return [
        f"fact /{pattern}/ is in none of: {', '.join(places)}"
        for pattern, places in facts
        if not any(re.search(pattern, collapsed[place]) for place in places)
    ]


def help_text(parser: argparse.ArgumentParser) -> str:
    """The help of a parser and of every subcommand under it, as `pt <command> --help` prints it."""
    texts = [parser.format_help()]
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            texts += [help_text(sub) for sub in action.choices.values()]
    return "\n".join(texts)


def repo_fact_sources() -> dict[str, str]:
    return {CLAUDE: read(CLAUDE), README: read(README), HELP: help_text(build_parser()), BY_HAND: read(BY_HAND)}


# The byte caps of `CLAUDE.md` (LB-126), written here only: the pantry rules on one side,
# everything else on the other.
PANTRY_SECTIONS = ("Pantry", "Opened packages")
PANTRY_CAP = 9_000
REST_CAP = 18_000
LEVEL_TWO = re.compile(rb"^## (.+)$", re.MULTILINE)


def over_byte_caps(claude_md: bytes) -> list[str]:
    """Measure `CLAUDE.md` against its two byte caps.

    @param claude_md: the bytes of `CLAUDE.md`
    @return: one message per cap exceeded, with the size and the cap
    """
    starts = list(LEVEL_TWO.finditer(claude_md))
    pantry = 0
    found = set()
    for index, heading in enumerate(starts):
        title = heading[1].decode().strip()
        if title in PANTRY_SECTIONS:
            end = starts[index + 1].start() if index + 1 < len(starts) else len(claude_md)
            pantry += end - heading.start()
            found.add(title)
    rest = len(claude_md) - pantry
    # A renamed section would silently move its bytes to the other cap.
    problems = [f'CLAUDE.md has no section "{title}" to measure' for title in PANTRY_SECTIONS if title not in found]
    if rest > REST_CAP:
        problems.append(f"CLAUDE.md without Pantry and Opened packages is {rest} bytes, over its cap of {REST_CAP}")
    if pantry > PANTRY_CAP:
        problems.append(f"Pantry and Opened packages are {pantry} bytes, over their cap of {PANTRY_CAP}")
    return problems


def read_bytes(name: str) -> bytes:
    return (REPO_ROOT / name).read_bytes()


def repo_documents() -> dict[str, str]:
    paths = sorted((REPO_ROOT / ".claude").rglob("*.md")) + [REPO_ROOT / README]
    return {str(p.relative_to(REPO_ROOT)): p.read_text(encoding="utf-8") for p in paths}


def read(name: str) -> str:
    return (REPO_ROOT / name).read_text(encoding="utf-8")


CLAUDE_FIXTURE = """# Project

## Pantry

Intro, and an internal reference ("Pantry", rule 2).

1. First rule.
   1. A nested item, not a rule.
2. Second rule.

### Sandbox

No rules here.
"""


def test_references_to_claude_md_resolve_in_the_repo():
    assert broken_references(read(CLAUDE), repo_documents()) == []


def test_canonical_references_to_existing_rules_pass():
    skill = 'Text (`CLAUDE.md`, "Pantry", rules 1 to 2) and\n(`CLAUDE.md`, "Sandbox").\n'

    assert broken_references(CLAUDE_FIXTURE, {"skill.md": skill}) == []


def test_missing_section_names_file_and_line():
    skill = 'Line one.\nSee (`CLAUDE.md`,\n"Larder", rule 1).\n'

    assert broken_references(CLAUDE_FIXTURE, {"skill.md": skill}) == ['skill.md:2: CLAUDE.md has no section "Larder"']


def test_rule_past_the_last_names_file_and_line():
    skill = 'Line one.\nLine two (`CLAUDE.md`, "Pantry", rules 2 and 3).\n'

    assert broken_references(CLAUDE_FIXTURE, {"skill.md": skill}) == ['skill.md:2: "Pantry" of CLAUDE.md has no rule 3']


def test_internal_reference_to_a_missing_rule_fails():
    claude_md = CLAUDE_FIXTURE.replace('("Pantry", rule 2)', '("Pantry", rule 4)')

    assert broken_references(claude_md, {}) == ['CLAUDE.md:5: "Pantry" of CLAUDE.md has no rule 4']


def test_non_canonical_forms_fail():
    skill = 'A ("Pantry", rule 1, in `CLAUDE.md`).\nB rule 2 of "Pantry".\nC "Sandbox" in `CLAUDE.md`.\n'

    problems = broken_references(CLAUDE_FIXTURE, {"skill.md": skill})

    assert [p.split(": not the canonical form")[0] for p in problems] == ["skill.md:1", "skill.md:2", "skill.md:3"]


def test_renaming_pantry_breaks_the_repo_references():
    claude_md = read(CLAUDE).replace("## Pantry", "## Larder")

    problems = broken_references(claude_md, repo_documents())

    assert any(p.startswith(".claude/skills/plan-menu/SKILL.md:") and '"Pantry"' in p for p in problems)


def test_dropping_pantry_rule_7_breaks_the_repo_references():
    claude_md = re.sub(r"(?m)^7\. ", "", read(CLAUDE))

    problems = broken_references(claude_md, repo_documents())

    assert any('"Pantry" of CLAUDE.md has no rule 7' in p for p in problems)


def test_readme_titles_cited_by_claude_md_exist():
    assert missing_readme_titles(read(CLAUDE), read(README)) == []


def test_missing_readme_title_names_the_claude_md_line():
    claude_md = 'Intro.\nOne clone per person (README, "One clone per person").\nSee the README ("Usage",\n"Limits").\n'
    readme = "# Tool\n\n## Usage\n\n### Several people\n"

    assert missing_readme_titles(claude_md, readme) == [
        'CLAUDE.md:2: README has no section "One clone per person"',
        'CLAUDE.md:3: README has no section "Limits"',
    ]


def test_facts_of_the_old_claude_md_are_still_documented():
    assert missing_facts(FACTS, repo_fact_sources()) == []


def test_dropping_the_ids_line_of_the_readme_breaks_coverage():
    sources = repo_fact_sources()
    sources[README] = "\n".join(line for line in read(README).splitlines() if "${=ids}" not in line)

    assert missing_facts(FACTS, sources) == [r"fact /\$\{=ids\}/ is in none of: README.md, pt --help"]


def test_claude_md_stays_under_its_byte_caps():
    assert over_byte_caps(read_bytes(CLAUDE)) == []


def test_exceeding_a_cap_gives_the_size_and_the_cap():
    claude_md = b"# P\n\n## Data sources\n\n" + b"x" * 18_000 + b"\n## Pantry\n\n" + b"y" * 9_000 + b"\n## Opened packages\n\nz\n"

    assert over_byte_caps(claude_md) == [
        "CLAUDE.md without Pantry and Opened packages is 18023 bytes, over its cap of 18000",
        "Pantry and Opened packages are 9034 bytes, over their cap of 9000",
    ]


def test_a_renamed_pantry_section_is_reported_not_measured_elsewhere():
    claude_md = read_bytes(CLAUDE).replace(b"## Pantry", b"## Larder")

    assert 'CLAUDE.md has no section "Pantry" to measure' in over_byte_caps(claude_md)
