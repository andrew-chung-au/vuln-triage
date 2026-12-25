# Issue #285: release a held owner notification when a withdrawn advisory is reinstated

**Date:** 2026-12-25
**Spec version:** 8ee657a

## What changed and why

- A re-scan that restores a withdrawn finding to `open` or `risk accepted` releases the finding's held owner notification, if the asset has an owner email. Before, an email saved while the finding was withdrawn left the job held until someone changed the asset again.
- `release_held_jobs` in `backend/vulntriage/ingest/notifications.py` is the only release rule. The asset change (#281) and the re-scan both use it.
- The re-scan releases after its last feed call and before its commit. It checks in the database that the finding was restored, locks the asset, reads the stored email, then updates the jobs. It takes no asset lock when it restored nothing.
- `released_at` is the time of the release step, so the 30-minute overdue window starts there.
- QA PASS at `689aae6` (comment 8058561674), depending on the `postgres-integration` CI job, which had not run on these commits when this was written.

## Files created or modified

- `5228b1b`: `backend/vulntriage/api/assets.py`, `backend/vulntriage/ingest/notifications.py`, `backend/vulntriage/ingest/scan.py`, `backend/vulntriage/mail/delivery.py`, `backend/vulntriage/observability/metrics.py`, `tests/test_reinstated_findings.py` (new), `tests/test_reinstated_findings_race.py` (new).
- `d8de2e8`: `docs/architecture.md`, `docs/testing.md`.
- `689aae6`: `backend/vulntriage/mail/delivery.py` (docstring only).
- This summary. No protected file changed.

## Decisions made by the human

- Merged #290 (#287). Approved the groomed text of #285, to be built before #291 and #292.
- Filed #291 (accept risk while the status changes), #292 (errors and wrong ranks when an asset change, a re-scan and a refresh overlap) and #293 (overlapping asset changes, low priority). For #292: saving an asset must not wait for a feed.
- A finding that was `fixed` before it was `withdrawn` should start a new lifecycle when it is reinstated in range. Filed as #294, low priority. #285 keeps today's behaviour.
- Approved pushing the branch, closing #285 and opening the pull request once CI passes.
- #291 starts after #285 is merged and CI passes on `main`.

## Mismatches with the spec or design docs

- `docs/specs.md` E2 and E4 do not mention releasing a held notification. Proposed for E4: "A notification held for a missing owner email is released if the asset has one by then."
- `docs/specs.md` E7 says the audit entry of a reopened finding gives a reason. The code records none.
- `docs/api.md` and `docs/openapi.yaml` name only the asset change as releasing held jobs, not the re-scan.

## Commands to validate

**Verify:** `make verify BASE=58769f0`
**Postgres:** the `postgres-integration` CI job

## Proposed AGENTS.md changes

None.

## Temporary changes

- The PM, Engineer and QA each ran the installed Postgres 16 binaries as an unprivileged process on `127.0.0.1`, with data under `.scratch/`. All are stopped and their data is removed.
- The PM used one temporary worktree under `.scratch/`. It is removed.
- `make clean-scratch` ran.
- No system change and no new dependency.

## Permission review

- Read-only (propose allowing): `gh api` GET of issues, comments, pull requests and check runs (orchestrator and PM; matches the ask rule `Bash(gh api *)`). One of these, the PM's list of issue titles for a duplicate check, was declined. The human chose to finish the draft without the check.
- Routine issue writes (already allowed; list only if a role recorded one): none.
- Protected record writes (keep asking): `gh api -X PATCH` on the text of #285 (issue edit); `make issue-close N=285` (matches the ask rule).
- System and external changes (keep asking): `git push -u origin claude/285-release-on-reinstatement`; opening the pull request (merits requests).
- Risky (propose denying): none.

The Engineer and QA recorded "none". #291 to #294 were created with `gh api -X POST`, because `make issue-create` fails in a cloud session (#286).

Rule slips: the Engineer showed `git status` and `git diff --check` once for two commits together. QA listed `/usr/bin/python3.1*`, outside the project folder, once. A PM edited its own scratch script with `sed -i`. None changed a tracked file.

## Interruptions

- The PM drafting #291 stopped at a usage limit, and finished after being resumed.
- The container restarted after QA had reported. HEAD and the tree were unchanged.

## Unrelated problems noticed but not fixed

- When `create_top_tier_jobs` meets a job that already exists, it rolls back the whole re-scan, which still ends `scanned, findings`. The next re-scan repairs it. The base commit does the same, and #292 covers it.
- `signalsChanged` stays `true` when a fixed finding reopens.
- From reading the code only: a logout that overlaps another request of the same session might return `500`.

## Follow-ups for the next session

- After the merge: #291, then #292. #280 and #289 can be built at any time. #293 and #294 are low priority.
- Duplicates of #294 were not checked against the full issue list.
