"""Tests for bin/worktree, run against a throwaway git repository (no network)."""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "bin" / "worktree"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def _run_setup(main: Path, target: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(main / "bin" / "worktree"), "setup", str(target)],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, Path]:
    """A main checkout holding the script and some personal files, plus one worktree."""
    main = tmp_path / "main"
    (main / "bin").mkdir(parents=True)
    shutil.copy2(SCRIPT, main / "bin" / "worktree")
    # The real .gitignore: the links must be ignored like the files they replace.
    shutil.copy2(REPO_ROOT / ".gitignore", main / ".gitignore")
    _git(main, "init", "-q", "-b", "main")
    _git(main, "add", ".")
    _git(main, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")

    (main / ".env").write_text("HEVY_API_KEY=x\n")
    (main / "PROFILE.md").write_text("# Profile\n")
    (main / "personal_chef_resources.md").write_text("# Personal chef resources\n")
    (main / ".venv" / "bin").mkdir(parents=True)
    (main / ".garmin_tokens").mkdir()
    (main / ".ai").mkdir()
    (main / "docs" / "gym").mkdir(parents=True)
    (main / ".claude").mkdir()
    (main / ".claude" / "settings.local.json").write_text("{}\n")

    worktree = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", "-b", "feature", str(worktree))
    return main, worktree


def test_setup_links_existing_personal_files(repo: tuple[Path, Path], tmp_path: Path) -> None:
    main, worktree = repo

    result = _run_setup(main, worktree, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    for name in (".env", "PROFILE.md", "personal_chef_resources.md", ".venv", "docs", ".claude/settings.local.json"):
        link = worktree / name
        assert link.is_symlink(), name
        assert link.resolve() == (main / name).resolve()


def test_setup_leaves_worktree_clean(repo: tuple[Path, Path], tmp_path: Path) -> None:
    main, worktree = repo

    _run_setup(main, worktree, cwd=tmp_path)

    status = subprocess.run(
        ["git", "-C", str(worktree), "status", "--porcelain"], check=True, capture_output=True, text=True
    )
    assert status.stdout == ""


def test_setup_skips_files_missing_from_main_checkout(repo: tuple[Path, Path], tmp_path: Path) -> None:
    main, worktree = repo

    result = _run_setup(main, worktree, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert not (worktree / "plan_inputs.yaml").exists()
    assert not (worktree / "plan_inputs.yaml").is_symlink()


def test_setup_leaves_existing_worktree_files_alone(repo: tuple[Path, Path], tmp_path: Path) -> None:
    main, worktree = repo
    (worktree / "PROFILE.md").write_text("worktree copy\n")

    result = _run_setup(main, worktree, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert not (worktree / "PROFILE.md").is_symlink()
    assert (worktree / "PROFILE.md").read_text() == "worktree copy\n"


def test_setup_twice_succeeds(repo: tuple[Path, Path], tmp_path: Path) -> None:
    main, worktree = repo

    assert _run_setup(main, worktree, cwd=tmp_path).returncode == 0
    result = _run_setup(main, worktree, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert (worktree / ".env").is_symlink()


def test_setup_refuses_main_checkout(repo: tuple[Path, Path], tmp_path: Path) -> None:
    main, _ = repo

    result = _run_setup(main, main, cwd=tmp_path)

    assert result.returncode != 0
    assert "main checkout" in result.stderr


def test_setup_refuses_unregistered_directory(repo: tuple[Path, Path], tmp_path: Path) -> None:
    main, _ = repo
    stray = tmp_path / "stray"
    stray.mkdir()

    result = _run_setup(main, stray, cwd=tmp_path)

    assert result.returncode != 0
    assert "not a registered worktree" in result.stderr
    assert not any(stray.iterdir())


def test_removing_worktree_keeps_main_files(repo: tuple[Path, Path], tmp_path: Path) -> None:
    # Orca removes an archived worktree through git: the links must go, not their targets.
    main, worktree = repo
    _run_setup(main, worktree, cwd=tmp_path)

    _git(main, "worktree", "remove", str(worktree))

    assert not worktree.exists()
    assert (main / "PROFILE.md").read_text() == "# Profile\n"
    assert (main / ".claude" / "settings.local.json").exists()
    assert (main / "docs" / "gym").is_dir()
