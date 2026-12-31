"""#314: ``ci/drill/plant.sh`` (``make drill-plant NAME=<name>``) makes a throwaway drill branch.

The script runs in a small git repository built in a temporary folder, never in this
working tree. It must create ``drill/<name>`` from ``main`` with ONE commit that plants
the defect (``ci/drill/notify_no_fix.patch``), puts back the tests that assert it
(``ci/drill/notify_no_fix-tests.patch``) and removes ``tests/test_drill_patch.py`` and this
file, which check ``main``'s state. It leaves ``main`` unchanged, pushes nothing, and
refuses an unsafe name, a dirty tree, a current branch other than main or an existing branch.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "ci" / "drill" / "plant.sh"
FILES = (
    "backend/vulntriage/mail/message.py",
    "tests/test_demo_defect.py",
    "tests/test_notifications.py",
    "tests/test_notify_no_fixed_version.py",
    "tests/test_drill_patch.py",
    "tests/test_drill_plant.py",
    "ci/drill/notify_no_fix.patch",
    "ci/drill/notify_no_fix-tests.patch",
)
_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
}


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True,
                          env={**os.environ, **_ENV})
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repository holding the files the drill touches, with one commit on main."""
    root = tmp_path / "repo"
    for rel in FILES:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, root / rel)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "main")
    return root


def _plant(repo: Path, name: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(SCRIPT), name], cwd=repo, capture_output=True, text=True,
                          check=False, env={**os.environ, **_ENV}, timeout=60)


def test_plant_makes_one_drill_commit_on_main_and_leaves_main_alone(repo: Path) -> None:
    main_before = _git(repo, "rev-parse", "main")
    done = _plant(repo, "notify-2026")
    assert done.returncode == 0, done.stdout + done.stderr

    assert _git(repo, "branch", "--show-current") == "drill/notify-2026"
    assert _git(repo, "rev-parse", "main") == main_before
    assert _git(repo, "rev-parse", "drill/notify-2026^") == main_before  # exactly one commit on main
    assert _git(repo, "status", "--porcelain") == ""

    message = (repo / "backend/vulntriage/mail/message.py").read_text()
    assert "get_demo_defect() == DEMO_DEFECT_NOTIFY_NO_FIX" in message
    assert "with pytest.raises(DemoDefectError)" in (repo / "tests/test_demo_defect.py").read_text()
    assert not (repo / "tests/test_notify_no_fixed_version.py").exists()
    assert not (repo / "tests/test_drill_patch.py").exists()
    assert not (repo / "tests/test_drill_plant.py").exists()  # it copies files the drill removes (QA, #314)
    assert "git push -u origin drill/notify-2026" in done.stdout  # the operator pushes, not the script
    assert _git(repo, "remote") == ""


@pytest.mark.parametrize("name", [
    "", "Notify", "MAIN", "a_b", "a b", "a/b", "../main", "-x", "a.b", "a" * 41, "x;rm", "x\n",
])
def test_plant_refuses_an_unsafe_name(repo: Path, name: str) -> None:
    done = _plant(repo, name)
    assert done.returncode != 0
    assert _git(repo, "branch", "--show-current") == "main"
    assert _git(repo, "branch", "--list", "drill/*") == ""


def test_plant_refuses_a_dirty_tree(repo: Path) -> None:
    (repo / "tests/test_demo_defect.py").write_text("# local edit\n")
    done = _plant(repo, "x")
    assert done.returncode != 0 and "clean" in done.stderr
    assert _git(repo, "branch", "--list", "drill/*") == ""


def test_plant_refuses_when_not_on_main_and_leaves_the_branch_alone(repo: Path) -> None:
    _git(repo, "switch", "-q", "-c", "work")
    done = _plant(repo, "x")
    assert done.returncode != 0 and "main" in done.stderr
    assert _git(repo, "branch", "--show-current") == "work"
    assert _git(repo, "branch", "--list", "drill/*") == ""


def test_plant_refuses_an_existing_branch(repo: Path) -> None:
    _git(repo, "branch", "drill/x")
    done = _plant(repo, "x")
    assert done.returncode != 0 and "exists" in done.stderr
    assert _git(repo, "branch", "--show-current") == "main"
