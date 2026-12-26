# Issue #292: let asset changes, acceptances, re-scans and refreshes overlap

**Date:** 2026-12-26
**Spec version:** 8ee657a

## What changed and why

- On Postgres, re-scans, refreshes and changes to an asset's criticality or exposure could deadlock. An asset change returned `500`, a re-scan lost its result, a refresh failed as a whole, and an acceptance waiting among them could return `500`. Some overlaps left a wrong rank with no error.
- `lock_ranks` (`backend/vulntriage/db/locks.py`) takes one Postgres advisory lock until the transaction ends, then reloads what was read before. Re-scans (including failing ones), each asset's step of a refresh, and any `PATCH` with `criticality` or `internetFacing` take it before their first write. On SQLite it takes no lock.
- Feeds are read before the lock, so no lock is held during a feed call.
- A refresh commits after each asset. If it fails part-way, the assets already done stay saved.
- Accept risk, owner-only changes and the delivery worker do not take the lock. An owner-only change no longer recalculates ranks.
- QA PASS at `28729c5` (comment 8084522035) and at `6d5f526` (comment 8084898144), depending on the `postgres-integration` CI job, which had not run on these commits when this was written.

## Files created or modified

- `4dc7ddc`: `backend/vulntriage/db/locks.py` (new); in `backend/vulntriage/`: `api/assets.py`, `api/findings.py`, `api/service.py`, `ingest/lifecycle.py`, `ingest/matcher.py`, `ingest/notifications.py`, `ingest/ranking.py`, `ingest/refresh.py`, `ingest/scan.py`, `ingest/signals.py`, `scheduler.py`.
- `28729c5`: `tests/test_overlapping_saves_race.py` (new), `docs/testing.md`.
- `6d5f526`: `tests/test_overlapping_saves_race.py`, `docs/testing.md`.
- This summary. No protected file changed.

## Decisions made by the human

- Merged #296 (#291).
- Approved the new text and title of #292, with three choices: two overlapping refreshes are covered, every existing test stays unchanged, and a refresh may save one asset at a time.
- Accepted three side effects:
  - A criticality or exposure change can wait for another asset's save while the backend's other requests are held up. With 300 findings per asset the longest wait was 2.5 s during a re-scan (0.7 s before) and 1.0 s during a refresh (4.0 s before).
  - When a re-scan and a refresh overlap, an older KEV or EPSS answer can be saved last. It stays until the next refresh or re-scan. This was already possible.
  - An owner-only change no longer corrects an outdated rank.
- Approved adding a test for the lock in the failed-scan path.
- Approved pushing the branch, closing #292 and opening the pull request once CI passes.

## Mismatches with the spec or design docs

None found.

## Commands to validate

**Verify:** `make verify BASE=d97478f`
**Postgres:** the `postgres-integration` CI job

## Proposed AGENTS.md changes

None.

## Temporary changes

- The PM, Engineer and QA each ran the installed Postgres 16 binaries as an unprivileged process on `127.0.0.1`, with data under `.scratch/`. All are stopped and their data is removed.
- The Engineer and QA used temporary worktrees under `.scratch/`. They are removed.
- The Engineer ran `make demo` and then `make demo-reset`.
- `make clean-scratch` ran.
- No system change and no new dependency.

## Permission review

- Read-only (propose allowing): `gh api` GET of issues, pull requests and check runs (orchestrator; matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none.
- Protected record writes (keep asking): `gh api -X PATCH` on the text and title of #292 (issue edit); `make issue-close N=292` (matches the ask rule).
- System and external changes (keep asking): `git push -u origin claude/292-asset-save-deadlocks`; opening the pull request (merits requests).
- Risky (propose denying): none.

The PM, Engineer and QA recorded "none".

Rule slips: the PM listed `/usr/lib/postgresql/*/bin` and Python's installed packages. The Engineer used shell `tail`, `ls` and `sleep`, and QA used `tail` and `cp` once each. None changed a tracked file.

## Interruptions

- The Engineer stopped at a usage limit with uncommitted work, and continued from it after the reset. The machine had restarted, so its Postgres servers were started again and the affected tests rerun.

## Unrelated problems noticed but not fixed

- Two overlapping `PATCH` requests can record a wrong previous value (#293).
- When two assets share a CVE, a re-scan of one updates the signal but not the other asset's rank. The rank follows at that asset's next re-scan or refresh.
- `Scheduler.start` does not catch a failed refresh, so a failure at start-up stops the backend from starting.
- The alert test commands in `backend/vulntriage/manage.py` write findings and jobs without the lock. The application does not run them.
- A comment in `tests/test_reinstated_findings_race.py` says that a re-scan on SQLite holds the file lock during its feed calls. That is no longer true.
- In the new failed-scan test, the `Seq Scan` check cannot fail. The test would time out if a `VACUUM` of `findings` ran in the middle of it, which QA does not expect in CI.

## Follow-ups for the next session

- If assets with hundreds of findings are expected: an issue to run these handlers off the event loop, so that only the waiting request is held up.
- #280 and #289 can be built at any time. #293 and #294 are low priority.
