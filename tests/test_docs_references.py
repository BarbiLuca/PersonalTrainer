"""The documents point at sections, rules and README titles that exist (LB-58).

The skills, the README and `CLAUDE.md` itself cite `CLAUDE.md` by section title and rule
number. A renamed section or a renumbered rule leaves those references pointing at the
wrong place, and nothing else reports it: these tests do.

The one form of a reference is `` `CLAUDE.md`, "Section", rule N `` (also `rules N to M`,
`rules N and M`, or the section alone). Inside `CLAUDE.md` the file name is left out:
`"Section", rule N`. A cited rule is a top-level numbered item (`1.` at the start of a
line) of that section.

Since LB-129 they also check what every clone can read: a `PROFILE.md` section is cited
as `` `PROFILE.md`, "Title" `` and exists in `PROFILE.example.md`; no tracked document cites
a section of a personal file without a tracked template (`CONTEXT.md`, `docs/`); and
`CLAUDE.md` imports only `PROFILE.md`.
"""

import argparse
import re
import subprocess
from pathlib import Path

from personal_trainer.cli import build_parser

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAUDE_MD = "CLAUDE.md"
README = "README.md"
CLI_HELP = "pt --help"
BY_HAND = ".claude/skills/adopt-report/adopted-rules-by-hand.md"

HEADING = re.compile(r"^(?P<hashes>#{2,3}) (?P<title>.+?)\s*$", re.MULTILINE)
TOP_LEVEL_RULE = re.compile(r"^(\d+)\. ", re.MULTILINE)

# A quoted title never spans more than this many characters: it keeps a quote of one
# reference from pairing with the quote of the next one.
TITLE = r'"(?P<section>[^"]{1,60})"'
RULES = r"rules?\s+(?P<first>\d+)(?:\s+(?P<conjunction>to|and)\s+(?P<last>\d+))?"
CANONICAL_REFERENCE = re.compile(rf"`CLAUDE\.md`,\s+{TITLE}(?:,\s+{RULES})?")
INTERNAL_REFERENCE = re.compile(rf"{TITLE},\s+{RULES}")
README_REFERENCE = re.compile(r'README(?:,\s+|\s+\()(?P<titles>"[^"]{1,60}"(?:,\s+"[^"]{1,60}")*)')

# The forms used before LB-58: they name a section and must be rewritten to the canonical
# one, or the check below would not see them.
NON_CANONICAL = (
    re.compile(r'"[^"]{1,60}",\s+rules?\s+\d+'),
    re.compile(r'rules?\s+\d+(?:\s+(?:to|and)\s+\d+)?\s+of\s+"'),
    re.compile(r'"[^"]{1,60}"(?:,\s+"[^"]{1,60}")*,?\s+(?:section\s+)?(?:in|of)\s+`CLAUDE\.md`'),
)


def section_spans(text: str) -> dict[str, tuple[int, int]]:
    """Locate each `##` and `###` section, up to the next heading of its level or higher.

    @param text: a Markdown document
    @return: title, whitespace collapsed, to the offsets where its heading starts and its
        section ends
    """
    headings = list(HEADING.finditer(text))
    spans = {}
    for index, heading in enumerate(headings):
        level = len(heading["hashes"])
        end = next((h.start() for h in headings[index + 1 :] if len(h["hashes"]) <= level), len(text))
        spans[collapse(heading["title"])] = (heading.start(), end)
    return spans


def collapse(text: str) -> str:
    """Join the words of a text with single spaces, so a phrase wrapped over lines matches.

    @param text: any text
    @return: the text on one line
    """
    return " ".join(text.split())


def line_of(text: str, offset: int) -> int:
    """Give the 1-based line of an offset.

    @param text: the whole document
    @param offset: a character offset into it
    @return: the line number
    """
    return text.count("\n", 0, offset) + 1


def cited_rules(match: re.Match[str]) -> list[int]:
    """List the rule numbers a reference cites: none, one, a range (`to`) or a pair (`and`).

    @param match: a match of `CANONICAL_REFERENCE` or `INTERNAL_REFERENCE`
    @return: the rule numbers
    """
    if match["first"] is None:
        return []
    first = int(match["first"])
    if match["last"] is None:
        return [first]
    last = int(match["last"])
    return list(range(first, last + 1)) if match["conjunction"] == "to" else [first, last]


def check_reference(path: str, text: str, match: re.Match[str], claude_md: str) -> list[str]:
    """Check one reference against the sections and rules of `CLAUDE.md`.

    @param path: the document holding the reference
    @param text: the text of that document
    @param match: the reference
    @param claude_md: the text of `CLAUDE.md`
    @return: one `path:line: problem` per missing section or rule
    """
    where = f"{path}:{line_of(text, match.start())}"
    section = collapse(match["section"])
    spans = section_spans(claude_md)
    if section not in spans:
        return [f'{where}: CLAUDE.md has no section "{section}"']
    start, end = spans[section]
    numbers = {int(n) for n in TOP_LEVEL_RULE.findall(claude_md[start:end])}
    return [f'{where}: "{section}" of CLAUDE.md has no rule {rule}' for rule in cited_rules(match) if rule not in numbers]


def broken_references(claude_md: str, documents: dict[str, str]) -> list[str]:
    """Check every reference to a section or rule of `CLAUDE.md`.

    @param claude_md: the text of `CLAUDE.md`
    @param documents: path to text of the other documents (skills, README)
    @return: one `path:line: problem` per broken or non-canonical reference
    """
    problems = []
    for match in INTERNAL_REFERENCE.finditer(claude_md):
        problems += check_reference(CLAUDE_MD, claude_md, match, claude_md)
    for path, text in documents.items():
        canonical = list(CANONICAL_REFERENCE.finditer(text))
        for match in canonical:
            problems += check_reference(path, text, match, claude_md)
        # Blank out what was already read, so that one reference is reported once.
        unread = mask(text, canonical)
        for pattern in NON_CANONICAL:
            old_forms = list(pattern.finditer(unread))
            problems += [
                f"{path}:{line_of(text, m.start())}: not the canonical form "
                f'`CLAUDE.md`, "Section", rule N: {collapse(m[0])}'
                for m in old_forms
            ]
            unread = mask(unread, old_forms)
    return problems


def mask(text: str, matches: list[re.Match[str]]) -> str:
    """Replace each match with spaces, keeping every offset.

    @param text: the text the matches were found in
    @param matches: the spans to blank out
    @return: the text without them
    """
    for match in matches:
        text = text[: match.start()] + " " * len(match[0]) + text[match.end() :]
    return text


def missing_readme_titles(claude_md: str, readme: str) -> list[str]:
    """Check the README titles `CLAUDE.md` cites, as `README, "Title"` or `README ("A", "B")`.

    @param claude_md: the text of `CLAUDE.md`
    @param readme: the text of `README.md`
    @return: one `CLAUDE.md:line: problem` per title that is no `##` or `###` of the README
    """
    titles = section_spans(readme)
    return [
        f'CLAUDE.md:{line_of(claude_md, match.start())}: README has no section "{title}"'
        for match in README_REFERENCE.finditer(claude_md)
        for title in map(collapse, re.findall(r'"([^"]+)"', match["titles"]))
        if title not in titles
    ]


PROFILE_TEMPLATE = "PROFILE.example.md"
PROFILE_REFERENCE = re.compile(rf"`PROFILE\.md`,\s+{TITLE}")


def missing_profile_sections(template: str, documents: dict[str, str]) -> list[str]:
    """Check the `PROFILE.md` sections the documents cite, as `` `PROFILE.md`, "Title" ``.

    `PROFILE.md` is git-ignored, so its tracked template stands for every clone's copy.

    @param template: the text of `PROFILE.example.md`
    @param documents: path to text of the documents to check
    @return: one `path:line: problem` per title that is no `##` heading of the template
    """
    titles = section_spans(template)
    return [
        f'{path}:{line_of(text, match.start())}: {PROFILE_TEMPLATE} has no section "{collapse(match["section"])}"'
        for path, text in documents.items()
        for match in PROFILE_REFERENCE.finditer(text)
        if collapse(match["section"]) not in titles
    ]


FILE_SECTION_REFERENCE = re.compile(rf"`(?P<file>[\w./<>-]+\.(?:md|yaml))`,\s+{TITLE}")


def template_of(path: str) -> str:
    """Name the tracked template of a personal file: `PROFILE.md` has `PROFILE.example.md`.

    @param path: a file path relative to the repo
    @return: the path its template would have
    """
    stem, dot, extension = path.rpartition(".")
    return f"{stem}.example{dot}{extension}"


def sections_of_untracked_files(documents: dict[str, str], tracked: set[str]) -> list[str]:
    """Find the references to a section of a file that neither git nor a tracked template holds.

    Such a file (`CONTEXT.md`, the goals documents under `docs/`) is one person's, so the
    reference points at nothing in another clone.

    @param documents: path to text of the tracked documents
    @param tracked: the paths git tracks
    @return: one `path:line: problem` per such reference
    """
    return [
        f"{path}:{line_of(text, match.start())}: cites a section of {match['file']}, a file another clone may lack"
        for path, text in documents.items()
        for match in FILE_SECTION_REFERENCE.finditer(text)
        if match["file"] not in tracked and template_of(match["file"]) not in tracked
    ]


IMPORT = re.compile(r"^@(\S+)\s*$", re.MULTILINE)


def imports(claude_md: str) -> list[str]:
    """List the files `CLAUDE.md` imports: Claude Code loads each one into every session.

    @param claude_md: the text of `CLAUDE.md`
    @return: the imported paths, in order
    """
    return IMPORT.findall(claude_md)


# Facts of `CLAUDE.md` as it was before LB-57 (4933c5e), which moved many of them out:
# each must still be written in one of its places. A regex is matched on the source with
# its whitespace collapsed, so a fact wrapped over two lines still matches.
FACTS: list[tuple[str, tuple[str, ...]]] = [
    (r"under 1000 kcal", (CLAUDE_MD, README, CLI_HELP)),
    (r"Pasto non registrato \(stima\)", (CLAUDE_MD, README)),
    (r"when the person logged the food", (CLAUDE_MD, README, CLI_HELP)),
    (r"1-2 kcal/g", (CLAUDE_MD, README, CLI_HELP)),
    (r"share of the period's kcal", (CLAUDE_MD, README, CLI_HELP)),
    (r"Humus di ceci", (CLAUDE_MD, README, CLI_HELP)),
    (r"--allow-filled", (CLAUDE_MD, README, CLI_HELP)),
    (r"fails halfway", (CLAUDE_MD, README, CLI_HELP)),
    (r"UUID", (README, CLI_HELP)),
    (r"\$\{=ids\}", (README, CLI_HELP)),
    (r"log(?:ging)? out of YAZIO", (CLAUDE_MD, README)),
    (r"about 1 kg", (CLAUDE_MD,)),
    (r"total_kcal", (CLAUDE_MD, README)),
    (r"Mifflin-St Jeor", (CLAUDE_MD, README, CLI_HELP)),
    (r"Sites: neck, chest, waist, hips, arm, thigh", (CLAUDE_MD, CLI_HELP)),
    (r"same spot every time", (CLAUDE_MD,)),
    (r"PERSONAL_TRAINER_DB", (CLAUDE_MD, README)),
    (r"TLS proxy", (CLAUDE_MD, README)),
    (r"returned 429", (CLAUDE_MD, README)),
    (r"Authentication failed", (CLAUDE_MD, README)),
    (r"TECHNOGYM_LOGIN", (CLAUDE_MD, README)),
    (r"HEVY_API_KEY", (CLAUDE_MD, README)),
    (r"Hevy Pro", (CLAUDE_MD, README)),
    (r"about 10 minutes", (CLAUDE_MD, README, CLI_HELP)),
    (r"special_price", (CLAUDE_MD, README, CLI_HELP)),
    (r"special_from", (CLAUDE_MD, README, CLI_HELP)),
    (r"CREA", (CLAUDE_MD, README)),
    (r"OUT_OF_STOCK", (CLAUDE_MD, README)),
    (r"Emilia 1 Dark Store", (CLAUDE_MD, README)),
    (r"devi andare a fare la spesa", (CLAUDE_MD,)),
    (r"eutils\.ncbi\.nlm\.nih\.gov", (CLAUDE_MD, README)),
    (r"NCBI_API_KEY", (CLAUDE_MD, README)),
    (r"carbs-cycling", (CLAUDE_MD, README, CLI_HELP)),
    (r"no abstracts", (CLAUDE_MD, README, CLI_HELP)),
    (r"GROCY_SYNC_LOOKBACK_DAYS", (CLAUDE_MD, README, CLI_HELP)),
    (r"grocy_consumed", (CLAUDE_MD, README, CLI_HELP)),
    (r"2999-12-31", (CLAUDE_MD, README, CLI_HELP)),
    (r"drained weight", (CLAUDE_MD, README, CLI_HELP)),
    (r"Summernote", (CLAUDE_MD, README)),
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
    """Collect the help of a parser and of every subcommand under it, as `--help` prints it.

    argparse has no public way to list subcommands: `_actions` and `_SubParsersAction` are
    the ones its own help uses (the CLI modules type with `_SubParsersAction` too).

    @param parser: the parser of `pt` or of one of its commands
    @return: the help texts, one after the other
    """
    texts = [parser.format_help()]
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            texts += [help_text(sub) for sub in action.choices.values()]
    return "\n".join(texts)


def repo_fact_sources() -> dict[str, str]:
    """Read the places a fact may be in.

    @return: source name to text
    """
    return {CLAUDE_MD: read(CLAUDE_MD), README: read(README), CLI_HELP: help_text(build_parser()), BY_HAND: read(BY_HAND)}


# The byte caps of `CLAUDE.md` (LB-126), written here only: the pantry rules on one side,
# everything else on the other.
PANTRY_SECTIONS = ("Pantry", "Opened packages")
PANTRY_CAP = 9_000
REST_CAP = 18_000


def over_byte_caps(claude_md: str) -> list[str]:
    """Measure `CLAUDE.md`, in UTF-8 bytes, against its two byte caps.

    @param claude_md: the text of `CLAUDE.md`
    @return: one message per section missing or cap exceeded, with the size and the cap
    """
    spans = section_spans(claude_md)
    # A renamed section would silently move its bytes to the other cap.
    problems = [f'CLAUDE.md has no section "{title}" to measure' for title in PANTRY_SECTIONS if title not in spans]
    pantry = sum(len(claude_md[slice(*spans[title])].encode()) for title in PANTRY_SECTIONS if title in spans)
    rest = len(claude_md.encode()) - pantry
    if rest > REST_CAP:
        problems.append(f"CLAUDE.md without Pantry and Opened packages is {rest} bytes, over its cap of {REST_CAP}")
    if pantry > PANTRY_CAP:
        problems.append(f"Pantry and Opened packages are {pantry} bytes, over their cap of {PANTRY_CAP}")
    return problems


def repo_documents() -> dict[str, str]:
    """Read the documents that cite `CLAUDE.md`: every Markdown file of `.claude/` and the README.

    @return: path relative to the repo to text
    """
    paths = sorted((REPO_ROOT / ".claude").rglob("*.md")) + [REPO_ROOT / README]
    return {str(p.relative_to(REPO_ROOT)): p.read_text(encoding="utf-8") for p in paths}


def tracked_paths() -> list[str]:
    """List the files git tracks, as every clone has them.

    @return: paths relative to the repo
    """
    listed = subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    return listed.stdout.splitlines()


def tracked_documents() -> dict[str, str]:
    """Read every tracked Markdown file: what any clone of the repo reads.

    Wider than `repo_documents`, which reads only the documents that cite `CLAUDE.md`.

    @return: path relative to the repo to text
    """
    return {path: read(path) for path in tracked_paths() if path.endswith(".md")}


def read(name: str) -> str:
    """Read a file of the repo.

    @param name: its path relative to the repo
    @return: its text
    """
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
    assert broken_references(read(CLAUDE_MD), repo_documents()) == []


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
    skill = (
        'A ("Pantry", rule 1, in `CLAUDE.md`).\nB rule 2 of "Pantry".\nC "Sandbox" in `CLAUDE.md`.\n'
        'D ("Pantry", "double deduction", in `CLAUDE.md`).\n'
    )

    problems = broken_references(CLAUDE_FIXTURE, {"skill.md": skill})

    assert [p.split(": not the canonical form")[0] for p in problems] == ["skill.md:1", "skill.md:2", "skill.md:3", "skill.md:4"]


def test_renaming_pantry_breaks_the_repo_references():
    claude_md = read(CLAUDE_MD).replace("## Pantry", "## Larder")

    problems = broken_references(claude_md, repo_documents())

    assert any(p.startswith(".claude/skills/plan-menu/SKILL.md:") and '"Pantry"' in p for p in problems)


def test_dropping_pantry_rule_7_breaks_the_repo_references():
    claude_md = re.sub(r"(?m)^7\. ", "", read(CLAUDE_MD))

    problems = broken_references(claude_md, repo_documents())

    assert any('"Pantry" of CLAUDE.md has no rule 7' in p for p in problems)


def test_readme_titles_cited_by_claude_md_exist():
    assert missing_readme_titles(read(CLAUDE_MD), read(README)) == []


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
    assert over_byte_caps(read(CLAUDE_MD)) == []


def test_exceeding_a_cap_gives_the_size_and_the_cap():
    # "è" is one character and two bytes: the caps count bytes.
    claude_md = "# P\n\n## Data sources\n\n" + "x" * 17_999 + "è" + "\n## Pantry\n\n" + "y" * 9_000 + "\n## Opened packages\n\nz\n"

    assert over_byte_caps(claude_md) == [
        "CLAUDE.md without Pantry and Opened packages is 18024 bytes, over its cap of 18000",
        "Pantry and Opened packages are 9034 bytes, over their cap of 9000",
    ]


def test_a_renamed_pantry_section_is_reported_not_measured_elsewhere():
    claude_md = read(CLAUDE_MD).replace("## Pantry", "## Larder")

    assert 'CLAUDE.md has no section "Pantry" to measure' in over_byte_caps(claude_md)


PROFILE_TEMPLATE_FIXTURE = """# Profile: <name>

## Body

## Data notes
"""


def test_profile_section_references_resolve_in_the_template():
    skill = 'Line one.\nSee `PROFILE.md`, "Data notes", and\n`PROFILE.md`, "Data history".\n'

    assert missing_profile_sections(PROFILE_TEMPLATE_FIXTURE, {"skill.md": skill}) == [
        'skill.md:3: PROFILE.example.md has no section "Data history"'
    ]


def test_profile_section_references_in_the_repo_resolve():
    assert missing_profile_sections(read(PROFILE_TEMPLATE), tracked_documents()) == []


def test_no_tracked_document_uses_the_old_data_history_name():
    # Renamed "Data notes" in LB-129: the "history" of a topic is a history file (GLOSSARY.md).
    assert [path for path, text in tracked_documents().items() if "Data history" in collapse(text)] == []


def test_a_section_of_a_personal_file_without_template_is_reported():
    skill = (
        'Terms in `CONTEXT.md`, "Nutrition review".\nRules in `CLAUDE.md`, "Pantry", and '
        '`PROFILE.md`, "Body".\nGoals in `docs/goals/x.md`, "Diet".\n'
    )

    problems = sections_of_untracked_files({"skill.md": skill}, {"CLAUDE.md", "PROFILE.example.md"})

    assert problems == [
        'skill.md:1: cites a section of CONTEXT.md, a file another clone may lack',
        'skill.md:3: cites a section of docs/goals/x.md, a file another clone may lack',
    ]


def test_tracked_documents_cite_no_section_of_a_personal_file():
    assert sections_of_untracked_files(tracked_documents(), set(tracked_paths())) == []


def test_imports_lists_the_files_claude_md_loads():
    claude_md = "# P\n\n@PROFILE.md\n\nMail me at x@y.z, see `@DEVELOPMENT.md` in a code span.\n@DEVELOPMENT.md\n"

    assert imports(claude_md) == ["PROFILE.md", "DEVELOPMENT.md"]


def test_claude_md_loads_only_the_profile():
    # Every import is read in every diet session: the development rules stay out (LB-129).
    assert imports(read(CLAUDE_MD)) == ["PROFILE.md"]
