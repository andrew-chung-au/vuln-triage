"""#315: the drill defect patch (ci/drill/notify_no_fix.patch) still delivers the defect.

The planted defect lives outside the product. These cases apply the patch to a copy
of the backend package in a temporary folder, never to the working tree, and check
that it re-plants exactly the US-15 failure: with ``VT_DEMO_DEFECT=notify_no_fix``, the
owner notification for a finding with no fixed version cannot be formatted.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "ci" / "drill" / "notify_no_fix.patch"
PACKAGE = ROOT / "backend" / "vulntriage"

# Run in a child process, so the copy (not the installed package) is imported.
PROBE = """
from vulntriage.mail.message import DemoDefectError, build_message
import sys
try:
    build_message(sender="alerts@example.com", recipient="owner@example.com", finding_id="7",
                  tier="P1", package="flask", fixed_version=sys.argv[1] or None)
except DemoDefectError:
    print("defect")
else:
    print("formatted")
"""


def _copy(tmp_path: Path) -> Path:
    shutil.copytree(PACKAGE, tmp_path / "vulntriage",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return tmp_path


def _apply(root: Path) -> subprocess.CompletedProcess[str]:
    # -p2 strips "a/backend/", so the paths are relative to the copy's root.
    return subprocess.run(["git", "apply", "-p2", str(PATCH)], cwd=root,
                          capture_output=True, text=True, check=False)


def _probe(root: Path, fixed_version: str, defect: str | None) -> str:
    env = {k: v for k, v in os.environ.items() if k != "VT_DEMO_DEFECT"}
    env["PYTHONPATH"] = str(root)
    if defect is not None:
        env["VT_DEMO_DEFECT"] = defect
    script = root / "probe.py"
    script.write_text(PROBE)
    done = subprocess.run([sys.executable, str(script), fixed_version], cwd=root, env=env,
                          capture_output=True, text=True, check=False, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_the_patch_still_applies_to_the_current_code(tmp_path: Path) -> None:
    applied = _apply(_copy(tmp_path))
    assert applied.returncode == 0, applied.stderr


@pytest.mark.parametrize(("fixed_version", "defect", "outcome"), [
    ("", "notify_no_fix", "defect"),       # the US-15 failure
    ("", None, "formatted"),               # the switch off: the drill's "fix" step
    ("2.0.1", "notify_no_fix", "formatted"),  # a finding with a fixed version is unaffected
])
def test_the_patch_plants_the_defect_only_with_the_switch_on(tmp_path, fixed_version, defect, outcome) -> None:
    root = _copy(tmp_path)
    assert _apply(root).returncode == 0
    assert _probe(root, fixed_version, defect) == outcome


def test_main_does_not_carry_the_defect(tmp_path: Path) -> None:
    """Without the patch, the switch alone changes nothing: PR #265 removed the code."""
    assert _probe(_copy(tmp_path), "", "notify_no_fix") == "formatted"
