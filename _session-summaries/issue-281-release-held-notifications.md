# Issue #281: release held owner notifications when an asset gets an owner email

**Date:** 2026-12-24
**Spec version:** 8ee657a

## What changed and why

- `PATCH /assets/{id}` releases the asset's held owner notifications after a real change, if the asset has an owner email. Before, the release step was an empty placeholder and held jobs stayed held forever.
- Jobs of `fixed` and `withdrawn` findings, of earlier lifecycles, and `held: configuration error` jobs stay held. A `risk accepted` finding's job is released.
- Before the delivery worker writes an owner hold, it locks the asset and reads the owner again, so an email saved at that moment is not missed.
- The overdue window runs from the latest release, stored in the new nullable `notification_jobs.released_at` (migration `0003`), or from `created_at` if the job was never released.
- QA FAIL at `a0adf4b` (comment 8037172518) on one criterion: on SQLite, the existing claim step locks the whole database file while the worker sends mail. The base commit does the same.
- The human accepted that on SQLite and the criterion was reworded. QA PASS at `a0adf4b` (comment 8037303602), depending on the `postgres-integration` CI job, which had not run on these commits when this was written.

## Files created or modified

- `9549769`: `backend/migrations/versions/0003_notification_job_released_at.py`, `backend/vulntriage/db/models.py`, `tests/test_db_schema.py`.
- `587293d`: `backend/vulntriage/api/assets.py`, `backend/vulntriage/observability/metrics.py`, `tests/test_asset_release.py`, `tests/test_migration_0003.py`.
- `4ca2b64`: `backend/vulntriage/mail/delivery.py`, `tests/test_asset_release_race.py`.
- `a0adf4b`: `docs/architecture.md`, `docs/testing.md`, `observability/grafana/provisioning/alerting/us14-overdue.yaml` (comment only).
- This summary. No protected file changed.

## Decisions made by the human

- Approved the groomed text, with one edit to an existing test: `released_at` in `EXPECTED_COLUMNS["notification_jobs"]`.
- The Assets banner wording is corrected in #280, not here. #280's text was updated.
- Accepted SQLite's file lock during a send. The criterion now covers Postgres, and says this change must not make SQLite's lock last longer.
- Filed #283, #284, #285 and #286 as drafted, and #287 (no email about a finding that is already fixed or withdrawn). For #287: cover withdrawn, fixed and superseded findings, and keep sending for accepted risks.
- Approved closing #281, pushing the branch, and opening the pull request once CI passes.
- #287 starts after #281 is merged, and also gets a test for two asset changes at once where one clears the email.

## Mismatches with the spec or design docs

- `docs/openapi.yaml` and `docs/api.md` name only an ended lifecycle as not released, not a withdrawn finding.
- `docs/specs.md` E2 does not mention the release.
- `docs/architecture.md` (A34) says failed jobs are retried for up to 7 days. `backend/vulntriage/mail/delivery.py` has no limit.

## Commands to validate

**Verify:** `make verify BASE=2cfdb0b`
**Postgres:** the `postgres-integration` CI job

## Proposed AGENTS.md changes

None.

## Temporary changes

- The Engineer and QA each ran the installed Postgres 16 binaries as an unprivileged process on `127.0.0.1`, with data under `.scratch/`. Both are stopped and their data is removed.
- `make clean-scratch` ran.
- No system change and no new dependency.

## Permission review

- Read-only (propose allowing): `gh api` GET of issues, comments and workflow runs (orchestrator and PM; matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none.
- Protected record writes (keep asking): `gh api -X PATCH` on the text of #281, twice, and of #280 (issue edits); `make issue-close N=281` (matches the ask rule).
- System and external changes (keep asking): `git push -u origin claude/281-release-held-notifications` (merits request).
- Risky (propose denying): none.

Every role comment on #281 records "none". New issues were created with `gh api -X POST`, because `make issue-create` fails in a cloud session (#286).

## Interruptions

- The PM stopped at a usage limit before writing the follow-up drafts, and finished them after being resumed.
- QA stopped at a usage limit part-way. HEAD and the tree were unchanged, nothing was left running and no verdict was posted. The same role resumed and repeated any check without a recorded result.

## Unrelated problems noticed but not fixed

- On Postgres, a criticality change during a re-scan that also changes a finding's rank can deadlock and return `500`. `main` does the same. The PM has drafted an issue.
- On SQLite, a `PATCH` during a send longer than about 5 seconds returns `500`, as on the base commit.

## Follow-ups for the next session

- After the merge: groom and build #287, then #285 and #280.
- The human decides the two questions on the deadlock draft before it is filed.
