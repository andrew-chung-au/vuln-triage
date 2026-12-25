# Issue #287: do not send or count an unsent notification of an ended finding

**Date:** 2026-12-24
**Spec version:** 8ee657a

## What changed and why

- An unsent owner notification is not emailed while its finding is `fixed` or `withdrawn`, or after the finding has moved on to a later lifecycle. Before, delivery checked the job and the asset's owner, not the finding.
- Such a job has no overdue series. Before, a `failed` one read 1 until it was sent, and a `pending` one read 1 after 30 minutes.
- The job keeps its state, so an advisory that is reinstated has its job sent at the next poll with no release step.
- `current_lifecycle_ids()` in `backend/vulntriage/db/queries.py` is the only definition of a current job. Release (#281), delivery and the overdue metric use it.
- The claim and the owner hold each check it in their own `UPDATE`, so a re-scan that commits after the worker's read also stops the email. The worker takes no lock on the finding.
- A test covers two asset changes that both read the asset before either commits.
- QA PASS at `925a75d` (comment 8049019960), depending on the `postgres-integration` CI job, which had not run on these commits when this was written.

## Files created or modified

- `10144a9`: `backend/vulntriage/db/queries.py` (new), `backend/vulntriage/api/assets.py`, `backend/vulntriage/mail/delivery.py`, `backend/vulntriage/observability/metrics.py`, `tests/test_ended_findings.py` (new), `tests/test_ended_findings_race.py` (new).
- `30af3d5`: `tests/test_asset_release_race.py`.
- `925a75d`: `docs/architecture.md`, `docs/testing.md`, `observability/grafana/provisioning/alerting/us14-overdue.yaml` (comment only).
- This summary. No protected file changed.

## Decisions made by the human

- Approved the groomed text, including the third row of the asset-change table.
- Approved pushing the branch, closing #287 and opening the pull request once CI passes.
- Merged #288 (#281). Closed #278 without merging; its branch stays.
- Filed #289 (the logo in the browser tab), replacing `favicon.ico` only, to be built after #287.
- Asked for a draft issue on overlapping asset changes; its text needs approval before it is filed.

## Mismatches with the spec or design docs

- `docs/specs.md` says no notification is sent for a `risk accepted` finding that becomes `withdrawn` (E4) or `fixed` (E8). It does not cover an unsent notification of an `open` finding. Proposed for US-8: "An unsent notification is not sent while its finding is `fixed` or `withdrawn`, or after a new lifecycle has started."

## Commands to validate

**Verify:** `make verify BASE=0244725`
**Postgres:** the `postgres-integration` CI job

## Proposed AGENTS.md changes

None.

## Temporary changes

- The Engineer and QA each ran the installed Postgres 16 binaries as an unprivileged process, with data under `.scratch/`. Both are stopped and their data is removed.
- QA used two temporary worktrees under `.scratch/`. Both are removed.
- `make clean-scratch` ran.
- No system change and no new dependency.

## Permission review

- Read-only (propose allowing): `gh api` GET of issues, comments, pull requests and check runs (orchestrator and PM; matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none.
- Protected record writes (keep asking): `gh api -X PATCH` on the text of #287 (issue edit); `make issue-close N=287` (matches the ask rule).
- System and external changes (keep asking): `gh api -X PATCH` to close pull request #278; `git push -u origin claude/287-ended-finding-notifications`; opening the pull request (merits requests).
- Risky (propose denying): none.

The Engineer and QA recorded "none". #289 was created with `gh api -X POST`, because `make issue-create` fails in a cloud session (#286).

Rule slip: the Engineer read `tests/test_lifecycle.py` once with shell `sed`. It changed nothing.

## Interruptions

- QA stopped at a usage limit before giving a verdict, and the container restarted. HEAD and the tree were unchanged. The same role resumed and repeated every check without a recorded result.

## Unrelated problems noticed but not fixed

- When two changes to one asset overlap, the second response can show an owner email the database no longer has (confirmed by QA on both databases), and the second audit entry can record an older previous value (seen by the PM on SQLite). The base commit does the same.
- No test covers the `pending`/`failed` condition in `_update_if_current`. It matters only with more than one delivery process.

## Follow-ups for the next session

- After the merge: #285, #280 and #289.
- The human decides the two questions on the deadlock draft before it is filed.
