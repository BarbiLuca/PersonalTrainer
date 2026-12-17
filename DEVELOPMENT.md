# Development

How to change this repo: branches, worktrees, pull requests. Diet sessions never load
this file (`CLAUDE.md` does not import it); open it when you change code, skills or
documents. Setup is in the README ("Setup", "Worktrees"), test commands in its "Tests".

## Branches

- `main` holds what the clones run. `develop` is where changes wait until they are
  verified on real data.
- One branch per ticket, created from `origin/develop`, named after its Linear issue
  (`<user>/lb-<n>-<title>`). After `git switch -c`, check `git branch --show-current`: in a
  worktree the switch can fail and leave you on the previous ticket's branch.
- A ticket's pull request targets `develop`. `develop` reaches `main` through one release
  pull request, after every change in it has been verified on real data.
- Before opening a pull request, `git log origin/develop..origin/main` must be empty.
  When `main` is ahead, merge `main` into `develop` first, in its own pull request;
  otherwise the ticket's pull request carries those commits too.

## Worktrees

Work on a ticket in its own git worktree, set up as the README says ("Worktrees"). Git
commands that rewrite files under `.claude/skills/` (switch, rebase) run outside the
Claude Code sandbox: it denies those writes and the command stops halfway. The other
commands that need it: `CLAUDE.md`, "Sandbox".

## Commits and pull requests

- Small commits with a semantic prefix (`feat:`, `fix:`, `refactor:`, `docs:`, `test:`,
  `chore:`) and the Linear identifier at the end: `docs: rename a section (LB-129)`.
- The pull request title carries the identifier too. CI (`.github/workflows/ci.yml`) runs
  `pytest` on every pull request: merge only when it is green.
- Personal data stays in the git-ignored files of the README ("Your personal files"),
  each clone with its own.

## Documents

- Each kind of fact has one owner (`CLAUDE.md`, "Where each fact lives"); this file owns
  the development rules.
- Terms valid for anyone go in `GLOSSARY.md`.
- Decisions go in `adr/`, numbered `0001-slug.md`: `docs/` is git-ignored, so the usual
  `docs/adr/` would not be tracked.
- `tests/test_docs_references.py` checks the references between documents and the byte
  caps of `CLAUDE.md`; a change to `CLAUDE.md` can also be measured with the eval
  (README, "CLAUDE.md eval").
