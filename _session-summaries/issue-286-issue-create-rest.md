# Issue #286: Make issue-create use REST and pass titles unchanged

**Date:** 2026-12-29
**Spec version:** 8ee657a

## What changed and why

`make issue-create` ran `gh issue create`, which uses GraphQL, so it failed where only REST works. `make` also exported `TITLE` and expanded it, so a typed `$(shell ...)` ran, even with `DRY_RUN=1`. The target now posts to `repos/{owner}/{repo}/issues` with `gh api`, sending the title with `-f`. `unexport TITLE` stops the expansion.

This was run in Kiro. The PM check found the issue accurate against `main` (`bccfb57`). The human approved the exact `Makefile` diff. The Engineer showed 9 of 29 stub-`gh` checks failing on the old `Makefile`, including the `$(shell touch …)` marker being created with and without `DRY_RUN=1`. The Engineer then applied the diff and committed it alone with `HUMAN_APPROVED=1`. QA ran in a fresh sub-agent with its own stub checks and passed it at `c847cb8`.

The real target then ran once and created #303. The title and body are byte-for-byte identical to the input.

## Files created or modified

- `Makefile`: the approved diff (+4/−1), commit `c847cb8`.
- `_session-summaries/issue-286-issue-create-rest.md`: this file.

## Decisions made by the human

- Start #286 on `claude/286-issue-create-rest`, after #283.
- Approve the `Makefile` diff in the issue's Constraints.
- Approve the verbatim `git show` text as the approval record's diff. It differs from the issue's text only in the `diff --git`/`index` header lines and one trailing blank context line that the issue body had dropped.
- For criterion 7, file the Kiro `GH_REPO` finding as a real issue (option A, on the orchestrator's recommendation). It became #303.

## Mismatches with the spec or design docs

none.

## Commands to validate

- **Verify:** `make verify BASE=bccfb57 PYENV_VERSION=3.12.13`.
- **Check kit scripts:** `make check-scripts`.
- In the Kiro sandbox, the issue targets need `GH_REPO=andrew-chung-au/vuln-triage` (#303).

## Proposed AGENTS.md changes

none in this issue. #303 records how the `make issue-*` targets run in Kiro.

## Temporary changes

- A stub `gh` and its check script were under `.scratch/`. QA's copies were under `.scratch/qa-286/`, which QA removed.
- `make clean-scratch` ran at the end of the session.
- No process was started.

## Approval records posted

- #286: [Protected-change approval record](https://github.com/andrew-chung-au/vuln-triage/issues/286#issuecomment-8181998549) for `c847cb8` (`Makefile`).

## Permission review

The Engineer comment on #286 lists the items below. The QA comment says none. The PM check posted no comment.

- Read-only (propose allowing): `gh api` GET of issues, pull requests, check runs and the repository (matches the ask rule `Bash(gh api *)`). `make issue-dump N=286 GH_REPO=…`.
- Routine issue writes (already allowed; list only if a role recorded one): none recorded.
- Protected record writes (keep asking): `HUMAN_APPROVED=1 git commit` of `Makefile` (merits request, approved diff).
- System and external changes (keep asking):
  - `make issue-create GH_REPO=… TITLE=… FILE=…`: created #303, a real issue that cannot be undone; merits request.
  - `make verify BASE=bccfb57 PYENV_VERSION=3.12.13`: merits request.
  - `git push -u origin claude/286-issue-create-rest`: `AGENTS.md` allows a push only in a Claude Code cloud session; merits request.
- Risky (propose denying): none.

## Interruptions

none.

## Unrelated problems noticed but not fixed

- `{owner}/{repo}` does not resolve in the Kiro sandbox without `GH_REPO`. This affects `issue-dump`, `issue-comment`, `issue-close` and `issue-create`. Filed as #303.
- A title containing a newline makes `issue-create` fail with a shell quote error and no `gh` call. This was already true before this change.

## Follow-ups for the next session

- Open the pull request for `claude/286-issue-create-rest` after CI passes and the human approves the text. Check CI on `main` after the human merges it.
- #303 is new and not groomed.
- Next in the handover order: #294 (needs approval of the spec wording in the handover note and of editing one existing test), then #293. Ask the human before starting.
