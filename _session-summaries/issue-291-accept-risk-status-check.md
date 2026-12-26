# Issue #291: refuse risk acceptance when the finding's status has changed

**Date:** 2026-12-25
**Spec version:** 8ee657a

## What changed and why

- Accepting risk checks that the finding is `open` in the same `UPDATE` that saves the acceptance. If a re-scan has set `fixed` or `withdrawn` in between, the answer is `409` and nothing changes. Before, the acceptance overwrote the new status, and the ended finding's owner could be emailed.
- When two people accept one finding, the second gets `409`.
- `apply_rescan` locks and reloads a finding when its status is about to change, so its audit entry records the value it replaced and an acceptance saved during a re-scan is not lost.
- The `UPDATE` that saves a rank decides `signalsChanged` from the stored status.
- The response to an acceptance is built from freshly read values.
- QA PASS at `63e2605` (comment 8065206948) and, after a docstring correction, at `0a12f56` (comment 8066841982), depending on the `postgres-integration` CI job, which had not run on these commits when this was written.

## Files created or modified

- `b253ab7`: `backend/vulntriage/api/findings.py`, `backend/vulntriage/ingest/lifecycle.py`, `backend/vulntriage/ingest/ranking.py`, `tests/test_risk_acceptance_race.py` (new).
- `63e2605`: `docs/testing.md`.
- `0a12f56`: `backend/vulntriage/api/findings.py` (docstring only).
- This summary. No protected file changed.

## Decisions made by the human

- Merged #295 (#285).
- Approved one change to the text of #291: tests that need Postgres are defined only when `VT_TEST_DATABASE_URL` is set, with no skip marker.
- Accepted until #292 that an acceptance can return `500` on Postgres when it waits while a re-scan and a refresh deadlock. The case is added to the text of #292, which the human approves before that build.
- Approved pushing the branch, closing #291 and opening the pull request once CI passes.
- #292 starts after #291 is merged and CI passes on `main`.

## Mismatches with the spec or design docs

- None new. The text of #291 says that an acceptance cannot be part of a deadlock. That is true only once re-scans, refreshes and asset changes no longer deadlock with each other (#292).

## Commands to validate

**Verify:** `make verify BASE=d54c5c2`
**Postgres:** the `postgres-integration` CI job

## Proposed AGENTS.md changes

None.

## Temporary changes

- The PM, Engineer and QA each ran the installed Postgres 16 binaries as an unprivileged process on `127.0.0.1`, with data under `.scratch/`. All are stopped and their data is removed.
- QA used two temporary worktrees under `.scratch/`. Both are removed.
- `make clean-scratch` ran.
- No system change and no new dependency.

## Permission review

- Read-only (propose allowing): `gh api` GET of issues, comments, pull requests and check runs (orchestrator; matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none.
- Protected record writes (keep asking): `gh api -X PATCH` on the text of #291 (issue edit); `make issue-close N=291` (matches the ask rule).
- System and external changes (keep asking): `git push -u origin claude/291-accept-risk-status-check`; opening the pull request (merits requests).
- Risky (propose denying): none.

The PM, Engineer and QA recorded "none".

Rule slips: the Engineer staged the first commit before reading the output of `git status` and `git diff --check`; both were clean. QA edited its own scratch script once with `sed -i`. Neither changed a tracked file wrongly.

## Interruptions

None.

## Unrelated problems noticed but not fixed

- On Postgres, re-scans, refreshes and asset changes deadlock with each other (#292). In QA's random runs there were 537 deadlocks on the base and 541 on this branch, and each run ended with 1 to 5 findings holding an out-of-date rank.
- The comment in `ci/test-integration.sh` says `conftest.py` builds the schema with Alembic and rolls each test back. It uses `create_all` and `drop_all`.

## Follow-ups for the next session

- After the merge: #292. Its text should say that an acceptance can be cancelled in a deadlock between a re-scan and a refresh, and its random run should count acceptances that return `500`.
- #280 and #289 can be built at any time. #293 and #294 are low priority.
