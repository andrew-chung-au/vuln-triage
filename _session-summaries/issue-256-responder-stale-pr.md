# Issue #256: Responder: a stale PR must not pass the PR check, and a failed run must not delete a pre-existing branch

**Date:** 2026-12-30
**Spec version:** f896c58

## What changed and why

The responder's real runner accepted any pull request on `responder/<fp>` in its repository, including a closed or merged one, or an earlier run's PR when this run pushed nothing (R1). A failed run also deleted a pre-existing branch it had pushed to, and a run that ended before its session still read and deleted the branch (R2).

What the runner does now:
- A reported PR must be open, and its head must be the commit this run pushed.
- A branch that existed before the run is never deleted. If the run moved it, the move is logged with both SHAs.
- A run whose session never started does not touch the remote branch.
- The number of agent processes killed is logged.

This was run in Kiro, the first of the three issues the human ordered: #256, then #201, then #140.
- **PM check:** the issue matched the code. A throwaway prototype showed which existing tests would change. The human approved one rule change (an assertion change plus a rename) and fixture-only changes to seven tests, along with three choices the issue does not cover.
- **Engineer:** 22 new cases. 16 failed on the old code, and the 6 that passed cover behaviour that does not change.
- **QA:** ran in a fresh sub-agent. All seven mutations were caught. PASS at `49bc13a`.

## Files created or modified

- `responder/vt_responder/real_runner.py`: the R1 checks, the R2 cleanup rules, and the "session ran" flag and kill count.
- `responder/vt_responder/actlog.py`: the allowlist gains `count`, `old_sha` and `new_sha`.
- `responder/vt_responder/fakes.py`: a PR the fake opens carries the branch's head SHA.
- `responder/tests/test_hardening_256.py` (new): 22 cases.
- `responder/tests/test_hardening_244.py`, `test_real_runner_isolation.py`, `test_background.py`: the approved changes.
- `_session-summaries/issue-256-responder-stale-pr.md`: this file.

## Decisions made by the human

- Order the next work: #256, then #201, then #140.
- Approve the rename and assertion change of `test_s1_a_preexisting_branch_the_run_pushed_to_is_deleted_only_when_its_sha_changed`, and the fixture-only changes to seven tests.
- Approve three choices the issue does not cover:
  - a branch that could not be read before the session means the PR is not accepted;
  - a no-change run that moved a pre-existing branch keeps it and logs it;
  - "no session ran" means any exit before `session.run` starts.

## Mismatches with the spec or design docs

none.

## Commands to validate

- **Verify:** `make verify BASE=af38f7f PYENV_VERSION=3.12.13`. It passes with one warning, "1 assertion removed". That is the approved #244 test change.
- **Test (responder):** `make responder-test`.

## Proposed AGENTS.md changes

none.

## Temporary changes

- Throwaway git worktrees under `.scratch/`, used for the PM prototype and QA's checks. All were removed.
- `make clean-scratch` ran at the end of the session.
- No process was started.

## Permission review

These items come from the Engineer comment on #256. The QA comment says none.

- Read-only (propose allowing): `gh api` GET of issues, pull requests and check runs (matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none recorded.
- Protected record writes (keep asking): none.
- System and external changes (keep asking):
  - Changing existing tests: merits request (approved).
  - `make verify BASE=af38f7f PYENV_VERSION=3.12.13`: merits request.
  - `git push -u origin claude/256-responder-stale-pr`: `AGENTS.md` allows a push only in a Claude Code cloud session; merits request.
- Risky (propose denying): none.

## Interruptions

none.

## Unrelated problems noticed but not fixed

- `_sha_only` logs any 1 to 64 characters of letters, digits, `_` and `-`, not only hex. Real values come from GitHub's ref API.
- No test covers a `get_branch_sha` failure after the session (`pull_request_unreadable`) or a `ToolPolicy` construction failure. QA probed both and they behave correctly.

## Follow-ups for the next session

- Open the pull request for `claude/256-responder-stale-pr` after CI passes and the human approves the text. Check CI on `main` after the human merges it.
- Next in the human's order: #201, then #140.
