"""#256: a reported pull request counts only if this run produced it (R1), and a run that
fails never deletes or damages a branch that existed before it started (R2).

Fake SDK session and fake branch client only: no key, no network.
"""

from __future__ import annotations

import httpx
import pytest

from vt_responder.actlog import ActionLog
from vt_responder.api_client import ResponderApi
from vt_responder.checkout import CheckoutError
from vt_responder.fakes import FakeBranchClient
from vt_responder.installer import InstallError
from vt_responder.real_runner import AgentResult, RealRunner

from conftest import FakeBackend
from test_real_runner_isolation import BRANCH, MODEL, FakeCheckoutGit, Session, events

URL = "https://github.com/owner/repo/pull/7"


def pull(*, state="open", sha=None, ref=BRANCH, repo="owner/repo"):
    return {"number": 7, "state": state, "head": {"ref": ref, "sha": sha, "repo": {"full_name": repo}}}


class Branches(FakeBranchClient):
    """Records every call, so a test can say what the runner did NOT do."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls: list[str] = []

    def get_branch_sha(self, branch):
        self.calls.append("get_branch_sha")
        return super().get_branch_sha(branch)

    def delete_branch_if_exists(self, branch):
        self.calls.append("delete_branch_if_exists")
        return super().delete_branch_if_exists(branch)


def make_runner(behaviour, branches, *, git=None, installer=None, kill=None, make_session=None):
    backend = FakeBackend()
    backend.add_finding("42", ["failed"])
    api = ResponderApi("http://backend.test", "tok", transport=httpx.MockTransport(backend.handler))
    lines: list[str] = []
    kwargs = {"kill_agent": kill} if kill is not None else {}
    runner = RealRunner(api, ActionLog(lines.append), MODEL,
                        make_session or (lambda m, ctx: Session(behaviour)),
                        git=git or FakeCheckoutGit(), branches=branches, timeout_seconds=5,
                        timeout_grace_seconds=0.0, repo="owner/repo", installer=installer, **kwargs)
    return runner, lines


def reasons(lines):
    return [e["reason"] for e in events(lines) if e["event"] == "run_failed"]


def opened(branches, *, push=True, state="open", pr_sha="pushed"):
    """The agent reports PR 7; with ``push`` it first moves the branch. ``pr_sha`` is the PR's
    head: ``"pushed"`` (the branch's head after the session), ``"old"`` (its head before) or a SHA."""
    before = branches.branches.get(BRANCH)

    def behaviour(s):
        if push:
            branches.push(BRANCH)
        sha = {"pushed": branches.branches.get(BRANCH), "old": before}.get(pr_sha, pr_sha)
        branches.pulls[7] = pull(state=state, sha=sha)
        return AgentResult("pull_request_opened", MODEL, pull_request=URL)

    return behaviour


# -- R1: the pull request must be open ----------------------------------------------------

def test_r1_an_open_pull_request_with_this_runs_push_is_accepted():
    branches = Branches()
    runner, lines = make_runner(opened(branches), branches)
    assert runner.run("fp1", "42") == "pull_request_opened"
    assert any(e["event"] == "pull_request_opened" for e in events(lines))
    assert branches.deleted == []


@pytest.mark.parametrize("state", ["closed", "merged"])
def test_r1_a_closed_or_merged_pull_request_is_a_failed_run(state):
    branches = Branches({BRANCH})
    runner, lines = make_runner(opened(branches, state=state), branches)
    assert runner.run("fp1", "42") == "error"
    assert reasons(lines) == ["pull_request_not_open"]


def test_r1_a_pull_request_with_no_state_is_not_open():
    branches = Branches({BRANCH})

    def behaviour(s):
        branches.push(BRANCH)
        branches.pulls[7] = {"number": 7, "head": {"ref": BRANCH, "sha": branches.branches[BRANCH],
                                                   "repo": {"full_name": "owner/repo"}}}
        return AgentResult("pull_request_opened", MODEL, pull_request=URL)

    runner, lines = make_runner(behaviour, branches)
    assert runner.run("fp1", "42") == "error"
    assert reasons(lines) == ["pull_request_not_open"]


# -- R1: the pull request must carry this run's push --------------------------------------

def test_r1_an_old_pull_request_on_a_branch_that_did_not_move_is_not_this_runs():
    branches = Branches({BRANCH})  # an earlier run's branch, head sha-0, with PR 7 open on it
    runner, lines = make_runner(opened(branches, push=False, pr_sha="old"), branches)
    assert runner.run("fp1", "42") == "error"
    assert reasons(lines) == ["pull_request_not_this_runs"]
    assert not any(e["event"] == "pull_request_opened" for e in events(lines))


def test_r1_a_moved_branch_whose_pull_request_head_matches_is_accepted():
    branches = Branches({BRANCH})
    runner, lines = make_runner(opened(branches, pr_sha="pushed"), branches)
    assert runner.run("fp1", "42") == "pull_request_opened"


def test_r1_a_moved_branch_whose_pull_request_head_is_an_older_sha_is_not_this_runs():
    branches = Branches({BRANCH})
    runner, lines = make_runner(opened(branches, pr_sha="old"), branches)
    assert runner.run("fp1", "42") == "error"
    assert reasons(lines) == ["pull_request_not_this_runs"]


def test_r1_a_pull_request_with_no_head_sha_is_not_this_runs():
    branches = Branches()
    runner, lines = make_runner(opened(branches, pr_sha=None), branches)
    assert runner.run("fp1", "42") == "error"
    assert reasons(lines) == ["pull_request_not_this_runs"]


def test_r1_if_the_branch_could_not_be_read_before_the_session_the_pull_request_is_not_accepted():
    class BlindBefore(Branches):
        reads = 0

        def get_branch_sha(self, branch):
            self.reads += 1
            if self.reads == 1:
                raise RuntimeError("network down")
            return super().get_branch_sha(branch)

    branches = BlindBefore({BRANCH})
    runner, lines = make_runner(opened(branches), branches)
    assert runner.run("fp1", "42") == "error"
    assert reasons(lines) == ["pull_request_not_this_runs"]
    assert branches.deleted == []


# -- R2: a branch that existed before the run is never deleted ----------------------------

FAILURES = {
    "error": lambda s: AgentResult("error", MODEL),
    "no_change": lambda s: AgentResult("no_change", MODEL, explanation="not reproducible"),
}


@pytest.mark.parametrize("outcome", sorted(FAILURES))
def test_r2_a_preexisting_unchanged_branch_is_kept(outcome):
    branches = Branches({BRANCH})
    runner, lines = make_runner(FAILURES[outcome], branches)
    runner.run("fp1", "42")
    assert branches.deleted == [] and branches.branches[BRANCH] == "sha-0"
    assert [e["event"] for e in events(lines) if e["event"].startswith("branch_")] == ["branch_preserved"]


@pytest.mark.parametrize("outcome", sorted(FAILURES))
def test_r2_a_preexisting_branch_a_failed_run_moved_is_kept_and_logged(outcome):
    branches = Branches({BRANCH})

    def behaviour(s):
        branches.push(BRANCH)  # the failed run pushed onto an existing branch
        return FAILURES[outcome](s)

    runner, lines = make_runner(behaviour, branches)
    runner.run("fp1", "42")
    assert branches.deleted == [] and branches.branches[BRANCH] == "sha-1"
    changed = [e for e in events(lines) if e["event"] == "branch_changed_by_failed_run"]
    assert len(changed) == 1
    assert (changed[0]["old_sha"], changed[0]["new_sha"], changed[0]["branch"]) == ("sha-0", "sha-1", BRANCH)
    assert not any(e["event"] == "branch_deleted" for e in events(lines))


def test_r2_a_preexisting_branch_with_an_open_pull_request_is_kept_when_the_check_fails():
    branches = Branches({BRANCH}, pulls={7: pull(sha="sha-0")})

    def behaviour(s):
        branches.push(BRANCH)
        branches.pulls[7] = pull(state="closed", sha=branches.branches[BRANCH])
        return AgentResult("pull_request_opened", MODEL, pull_request=URL)

    runner, lines = make_runner(behaviour, branches)
    assert runner.run("fp1", "42") == "error"
    assert branches.deleted == [] and BRANCH in branches.branches
    assert any(e["event"] == "branch_changed_by_failed_run" for e in events(lines))


@pytest.mark.parametrize("raise_", [TimeoutError, RuntimeError])
def test_r2_a_preexisting_branch_is_kept_when_the_session_errors_or_times_out(raise_):
    branches = Branches({BRANCH})

    def behaviour(s):
        branches.push(BRANCH)
        raise raise_("session failed")

    runner, lines = make_runner(behaviour, branches)
    assert runner.run("fp1", "42") == "error"
    assert branches.deleted == [] and branches.branches[BRANCH] == "sha-1"
    assert any(e["event"] == "branch_changed_by_failed_run" for e in events(lines))


# -- R2: only a branch this run created is deleted ----------------------------------------

def test_r2_a_branch_this_failed_run_created_is_deleted():
    branches = Branches()

    def behaviour(s):
        branches.push(BRANCH)
        return AgentResult("error", MODEL)

    runner, lines = make_runner(behaviour, branches)
    assert runner.run("fp1", "42") == "error"
    assert branches.deleted == [BRANCH]
    assert any(e["event"] == "branch_deleted" for e in events(lines))


# -- R2: no cleanup when no session ran ---------------------------------------------------

class FailingGit(FakeCheckoutGit):
    def clone(self, dest):
        raise CheckoutError("clone failed")


class OtherProcessPushes:
    """While this run installs, another process creates responder/<fp>; then the install fails."""

    def __init__(self, branches):
        self.branches = branches

    def install(self, checkout, *, timeout):
        self.branches.push(BRANCH)
        raise InstallError("install failed")


@pytest.mark.parametrize("case", ["install", "checkout", "session_build"])
def test_r2_a_run_that_ends_before_a_session_starts_does_not_touch_the_remote_branch(case):
    branches = Branches()
    kwargs: dict = {}
    if case == "install":
        kwargs["installer"] = OtherProcessPushes(branches)
    elif case == "checkout":
        kwargs["git"] = FailingGit()
    else:
        def broken(model, ctx):
            raise RuntimeError("could not build the session")
        kwargs["make_session"] = broken

    runner, lines = make_runner(lambda s: AgentResult("error", MODEL), branches, **kwargs)
    assert runner.run("fp1", "42") == "error"
    assert branches.calls == ["get_branch_sha"]  # the snapshot before the session, and nothing after
    assert branches.deleted == []
    assert not any(e["event"].startswith("branch_") for e in events(lines))
    if case == "install":
        assert BRANCH in branches.branches  # the other process's branch is left alone


# -- kill logging ---------------------------------------------------------------------------

def test_the_number_of_processes_killed_is_logged():
    branches = Branches()
    runner, lines = make_runner(FAILURES["no_change"], branches, kill=lambda marker: 3)
    runner.run("fp1", "42")
    killed = [e for e in events(lines) if e["event"] == "agent_processes_killed"]
    assert len(killed) == 1 and killed[0]["count"] == 3


def test_a_failed_kill_is_logged_and_the_cleanup_still_runs():
    branches = Branches()

    def behaviour(s):
        branches.push(BRANCH)
        return AgentResult("error", MODEL)

    def kill(marker):
        raise OSError("permission denied")

    runner, lines = make_runner(behaviour, branches, kill=kill)
    assert runner.run("fp1", "42") == "error"
    names = [e["event"] for e in events(lines)]
    assert "agent_kill_failed" in names and "agent_processes_killed" not in names
    assert branches.deleted == [BRANCH]
