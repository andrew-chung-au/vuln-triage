"""RESPONDER_BASE_BRANCH (#314): the responder can work against a throwaway drill branch.

Default ``main``. The only other accepted form is ``drill/<lowercase letters, digits, hyphens>``;
every other value stops start-up. The checkout clones the base branch, the pull request goes
into it, and the agent may name only it as ``gh pr create --base``. The responder still pushes
only ``responder/<fingerprint>``: never the base branch, never ``main``, and it never merges.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from vt_responder import checkout as checkout_mod
from vt_responder.actlog import ActionLog
from vt_responder.api_client import ResponderApi
from vt_responder.cli_session import CliSession
from vt_responder.config import DEFAULT_BASE_BRANCH, ConfigError, Settings, check_base_branch
from vt_responder.fakes import FakeBranchClient
from vt_responder.policy import ToolPolicy
from vt_responder.prompt import CLI_SYSTEM_PROMPT, build_cli_task
from vt_responder.publisher import GitPublisher
from vt_responder.real_runner import RealRunner, RunContext

from vt_responder.app import create_app

from conftest import FakeBackend, make_settings
from fake_claude import host_env, install
from test_cli_runtime import CLI_ENV, RESULT_FIXED
from test_publisher import FakePublishGit
from test_real_runner_isolation import MODEL, FakeCheckoutGit

DRILL = "drill/notify-2026"
REFUSED = [
    "master", "develop", "feature/x", "refs/heads/main", "origin/main", "Main", "main ", " drill/x",
    "drill/", "drill", "drill/x/y", "drill/../main", "drill/X", "drill/a_b", "drill/a b", "drill/-x",
    "drill/a.b", "drill/" + "a" * 41, "-x", "--base=main", "drill/x\n", "drill/x;rm",
]


# -- start-up --------------------------------------------------------------------------------------------

def test_the_base_branch_defaults_to_main():
    assert DEFAULT_BASE_BRANCH == "main"
    assert Settings.from_env(CLI_ENV).base_branch == "main"
    assert Settings.from_env({**CLI_ENV, "RESPONDER_BASE_BRANCH": ""}).base_branch == "main"


@pytest.mark.parametrize("value", ["main", "drill/x", DRILL, "drill/" + "a" * 40, "drill/0-a"])
def test_main_or_a_safe_drill_branch_is_accepted(value):
    assert Settings.from_env({**CLI_ENV, "RESPONDER_BASE_BRANCH": value}).base_branch == value
    assert check_base_branch(value) == value


@pytest.mark.parametrize("value", REFUSED)
def test_any_other_base_branch_stops_start_up(value):
    with pytest.raises(ConfigError, match="RESPONDER_BASE_BRANCH"):
        Settings.from_env({**CLI_ENV, "RESPONDER_BASE_BRANCH": value})


def test_stub_mode_refuses_a_bad_base_branch_too():
    stub = {"RESPONDER_MODE": "stub", "RESPONDER_WEBHOOK_SECRET": "w", "RESPONDER_API_TOKEN": "t"}
    assert Settings.from_env(stub).base_branch == "main"
    with pytest.raises(ConfigError, match="RESPONDER_BASE_BRANCH"):
        Settings.from_env({**stub, "RESPONDER_BASE_BRANCH": "master"})


# -- the agent's tool policy -----------------------------------------------------------------------------

def _gh(base: str) -> str:
    return f"gh pr create --title Fix --head responder/fp1 --base {base}"


def test_the_policy_allows_a_pull_request_only_into_its_base_branch(tmp_path: Path):
    default = ToolPolicy(tmp_path, "fp1")
    assert default.check_command(_gh("main")).allowed
    assert not default.check_command(_gh(DRILL)).allowed

    drill = ToolPolicy(tmp_path, "fp1", base_branch=DRILL)
    assert drill.check_command(_gh(DRILL)).allowed
    for other in ("main", "drill/other", "master"):
        assert not drill.check_command(_gh(other)).allowed, other
    # Without --base, gh would target the default branch (main): refused on a drill base.
    no_base = "gh pr create --title Fix --head responder/fp1"
    assert default.check_command(no_base).allowed
    assert not drill.check_command(no_base).allowed
    # "--base" as the VALUE of --title or --body is not a --base flag (QA finding, #314).
    for hidden in ("gh pr create --title --base --head responder/fp1",
                   "gh pr create --title Fix --body --base --head responder/fp1",
                   f"gh pr create --title --base --body {DRILL} --head responder/fp1"):
        assert not drill.check_command(hidden).allowed, hidden
    # A second --base cannot switch the target.
    assert not drill.check_command(f"gh pr create --base {DRILL} --base main --head responder/fp1").allowed
    assert not drill.check_command(f"gh pr create --base={DRILL} --head responder/fp1").allowed


def test_the_policy_never_allows_a_push_to_the_base_branch_or_main(tmp_path: Path):
    drill = ToolPolicy(tmp_path, "fp1", base_branch=DRILL)
    for ref in (DRILL, f"refs/heads/{DRILL}", f"HEAD:{DRILL}", f"responder/fp1:{DRILL}"):
        decision = drill.check_command(f"git push origin {ref}")
        assert not decision.allowed and decision.reason == "push_base", ref
    for ref in ("main", "HEAD:main", "refs/heads/master"):
        decision = drill.check_command(f"git push origin {ref}")
        assert not decision.allowed and decision.reason == "push_main", ref
    assert drill.check_command("git push -u origin responder/fp1").allowed


@pytest.mark.parametrize("value", REFUSED)
def test_the_policy_refuses_an_unsafe_base_branch(tmp_path: Path, value):
    with pytest.raises(ValueError):
        ToolPolicy(tmp_path, "fp1", base_branch=value)


# -- the runner's publisher, the checkout and the runner -------------------------------------------------

def test_the_publisher_opens_the_pull_request_into_its_base_branch(tmp_path: Path):
    branches = FakeBranchClient()
    git = FakePublishGit(branches=branches)
    publisher = GitPublisher(git, branches, base_branch=DRILL)
    snapshot = publisher.snapshot(tmp_path)
    publisher.publish(tmp_path, snapshot, "fp1", "42", "fixed")
    (created,) = branches.created
    assert created["base"] == DRILL and created["head"] == "responder/fp1"
    assert [branch for _sha, branch in git.pushed] == ["responder/fp1"]


def test_the_publisher_defaults_to_main_and_refuses_an_unsafe_base(tmp_path: Path):
    branches = FakeBranchClient()
    publisher = GitPublisher(FakePublishGit(branches=branches), branches)
    publisher.publish(tmp_path, publisher.snapshot(tmp_path), "fp1", "42", "fixed")
    assert branches.created[0]["base"] == "main"
    with pytest.raises(ValueError):
        GitPublisher(FakePublishGit(), FakeBranchClient(), base_branch="master")


def test_the_checkout_clones_its_base_branch(monkeypatch, tmp_path: Path):
    seen: list[list[str]] = []
    monkeypatch.setattr(checkout_mod.SubprocessGit, "_run", lambda self, args, cwd=None: seen.append(args) or "")
    checkout_mod.SubprocessGit("o/r", "t").clone(tmp_path / "a")
    checkout_mod.SubprocessGit("o/r", "t", branch=DRILL).clone(tmp_path / "b")
    assert seen[0] == ["clone", "--depth", "1", "--branch", "main", "--", "https://github.com/o/r.git",
                       str(tmp_path / "a")]
    assert seen[1][:5] == ["clone", "--depth", "1", "--branch", DRILL]
    with pytest.raises(ValueError):
        checkout_mod.SubprocessGit("o/r", "t", branch="--upload-pack=x")


def test_create_app_passes_the_base_branch_to_the_checkout_publisher_and_runner(tmp_path: Path, monkeypatch):
    import vt_responder.checkout
    import vt_responder.publisher
    import vt_responder.real_runner

    seen: dict[str, object] = {}

    def capture(name, real):
        def build(*args, **kwargs):
            seen[name] = kwargs.get("branch", kwargs.get("base_branch"))
            return real(*args, **kwargs)
        return build

    monkeypatch.setattr(vt_responder.checkout, "SubprocessGit", capture("checkout", checkout_mod.SubprocessGit))
    monkeypatch.setattr(vt_responder.publisher, "GitPublisher", capture("publisher", GitPublisher))
    monkeypatch.setattr(vt_responder.real_runner, "RealRunner", capture("runner", RealRunner))
    monkeypatch.setenv("PATH", str(install(tmp_path)))
    settings = make_settings(tmp_path, mode="real", model=MODEL, repo="o/r", github_token="t", runtime="cli",
                             base_branch=DRILL)
    assert create_app(settings) is not None
    assert seen == {"checkout": DRILL, "publisher": DRILL, "runner": DRILL}


def _drill_runner(tmp_path: Path):
    """The CLI runner flow of test_cli_runtime.runner_rig, with a drill base branch."""
    bin_dir = install(tmp_path, stdout=RESULT_FIXED)
    backend = FakeBackend()
    backend.add_finding("42", ["failed"])
    api = ResponderApi("http://backend.test", "tok", transport=httpx.MockTransport(backend.handler))
    branches = FakeBranchClient()
    publisher = GitPublisher(FakePublishGit(branches=branches), branches, base_branch=DRILL)
    sessions: list[RunContext] = []

    def make(model, ctx):
        sessions.append(ctx)
        return CliSession(model, ctx, environ=host_env(bin_dir))

    runner = RealRunner(api, ActionLog([].append), MODEL, make, git=FakeCheckoutGit(), branches=branches,
                        timeout_seconds=20, timeout_grace_seconds=0.0, repo="owner/repo", publisher=publisher,
                        system_prompt=CLI_SYSTEM_PROMPT, task_builder=build_cli_task, base_branch=DRILL)
    return runner, branches, sessions


def test_the_runner_gives_the_agent_a_policy_for_its_base_branch(tmp_path: Path):
    runner, branches, sessions = _drill_runner(tmp_path)
    assert runner.run("fp1", "42") == "pull_request_opened"
    assert sessions[0].policy is not None and sessions[0].policy.base_branch == DRILL
    assert branches.created[0]["base"] == DRILL
