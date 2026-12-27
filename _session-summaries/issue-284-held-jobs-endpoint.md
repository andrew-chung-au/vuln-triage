# Issue #284: Do not return held jobs from GET /responder/notification-jobs

**Date:** 2026-12-27
**Spec version:** 8ee657a

## What changed and why

`GET /responder/notification-jobs` returned held jobs when no `state` filter was given, against `docs/openapi.yaml` (`ResponderJobState`) and `I-RESP-SHAPE`. `responder_list_jobs` now keeps only the four allowed states (`pending`, `claimed`, `sent`, `failed`) before the optional `state` filter. It is an allowlist, so a new internal state stays hidden by default.

Run in Kiro. The PM check found the issue accurate against `main` and changed nothing. The Engineer wrote the tests first and showed them failing (5 failed on the old code), then made the fix. QA ran in a separate sub-agent and returned PASS at `ca86500`. All seven CI jobs passed on that commit.

## Files created or modified

- `backend/vulntriage/api/service.py`: the allowlist filter (+3 lines).
- `tests/test_api_service.py`: four `I-RESP-SHAPE (#284)` tests, eight cases (+118 lines).
- `_session-summaries/issue-284-held-jobs-endpoint.md`: this file.

## Decisions made by the human

- Start #284 first, after the checks. Chosen on the orchestrator's suggestion.
- Try the install with the pyenv Python 3.12.13 selected through `PYENV_VERSION`, after the default `make install` failed. Approved.
- Push `claude/284-held-jobs-endpoint` after the tests passed, and only that branch. Approved.
- QA in a fresh sub-agent context. Approved ("same session is acceptable unless you run a subagent").
- Post the Engineer and QA comments on #284 and write this summary. Approved.

## Mismatches with the spec or design docs

none. `docs/openapi.yaml`, `docs/api.md` and `docs/testing.md` already describe the fixed behaviour.

## Commands to validate

- **Verify:** `PYENV_VERSION=3.12.13 make verify BASE=ea36916` (the default Python in the Kiro sandbox is 3.11, and the project needs 3.12 or later).
- **Test (backend):** `make backend-test`.

## Proposed AGENTS.md changes

none.

## Temporary changes

- `backend/.venv`, `responder/.venv` and `frontend/node_modules` were created by the installs. They are git-ignored and were kept so `make verify` can run again.
- A throwaway git worktree under `.scratch/` was added and removed by QA.
- `.scratch/` held the issue comment drafts; `make clean-scratch` ran at the end of the session.
- No process was started and left running.

## Permission review

Roles' "Commands and changes that required approval" lines: Engineer comment lists the two items below; QA comment says none; PM check posted no comment, and the orchestrator ran no command that matched an `ask` rule other than those listed.

- Read-only (propose allowing): `gh api` GET of the repository, issues, pull requests and check runs (matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none recorded.
- Protected record writes (keep asking): none.
- System and external changes (keep asking): `PYENV_VERSION=3.12.13 make backend-install responder-install` (installs into git-ignored `.venv` folders; merits request, install and environment variable prefix). `git push -u origin claude/284-held-jobs-endpoint` (`AGENTS.md` allows a push only in a Claude Code cloud session; merits request).
- Risky (propose denying): none.

## Interruptions

none.

## Unrelated problems noticed but not fixed

- `make issue-comment` fails in the Kiro sandbox with "unable to expand placeholder in path: none of the git remotes ... correspond to the GH_HOST environment variable". The `{owner}/{repo}` placeholder in `gh api` cannot resolve because the remote is a gateway URL. The two comments on #284 were posted with `gh api repos/andrew-chung-au/vuln-triage/issues/284/comments -F body=@<file>`. The same may affect `make issue-create` (#286) and `make issue-dump`.
- `make tool-versions` exits with an error when Docker is missing, though it still prints the other tools.
- `make verify` needs `PYENV_VERSION=3.12.13` here. `uv` does not find the pyenv 3.12 on its own and tries to download one into a read-only path.
- Held jobs keep their spaced `last_error_code` in the database. Other readers of it (for example `/notification-jobs`) were not checked.

## Follow-ups for the next session

- Open the pull request for `claude/284-held-jobs-endpoint`, then check CI on `main` after the human merges it.
- Close #284 after the summary is pushed and the human approves.
- Next in the handover order: #283 after #280, #286, #294, #293. Ask the human which to start.
