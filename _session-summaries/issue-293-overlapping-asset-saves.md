# Issue #293: Overlapping PATCH /assets/{id} requests can return, audit or rank from an old copy of the asset

**Date:** 2026-12-30
**Spec version:** f896c58

## What changed and why

`update_asset` read the asset once and kept using that copy. When two changes overlapped, a change could be lost, audited from the wrong previous value, audited twice, or leave a finding wrongly ranked. A scan that committed during a change was also missing from the response, and that one can happen in today's single-process deployment. `_apply_update` now locks the asset row and reads it again before it compares, audits and returns values. It does this after the rank lock, if the change takes one.

This was run in Kiro.
- **PM check:** the issue still holds after #292, which re-reads only for rank-changing requests. The human chose to build it as groomed (option A, on the orchestrator's recommendation).
- **Engineer:** wrote 12 cases first. 6 failed on the old code.
- **First QA:** FAIL at `47858a4`. Row 1 had no test that fails first, and QA showed that one could be written.
- **Engineer, second round:** moved row 1's stop point to just before the second request's first `UPDATE assets`, and made the scan case change every scan field. 7 cases then failed on the old code.
- **QA re-check:** PASS at `ec0a0b1`.

## Files created or modified

- `backend/vulntriage/api/assets.py`: `_lock_and_reload`, called from `_apply_update`.
- `tests/test_asset_update_race.py` (new): 12 cases, `I-ASSET-UPDATE`.
- `docs/testing.md`: the `I-ASSET-UPDATE` row.
- `_session-summaries/issue-293-overlapping-asset-saves.md`: this file.

## Decisions made by the human

- Start #293 on `claude/293-overlapping-asset-saves`, after #294.
- Build it as groomed, rather than closing it or building only the scan case.

## Mismatches with the spec or design docs

none.

## Commands to validate

- **Verify:** `make verify BASE=11d125b PYENV_VERSION=3.12.13`.
- On Postgres, the `postgres-integration` CI job runs the new `sqlite_integration` tests.

## Proposed AGENTS.md changes

none.

## Temporary changes

- Throwaway git worktrees under `.scratch/`, for the old-code runs and QA's mutations. All were removed.
- `make clean-scratch` ran at the end of the session.
- No process was started.

## Permission review

The Engineer comment on #293 lists the items below. Both QA comments say none. The PM check posted no comment.

- Read-only (propose allowing): `gh api` GET of issues, pull requests and check runs (matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none recorded.
- Protected record writes (keep asking): none.
- System and external changes (keep asking):
  - `make verify BASE=11d125b PYENV_VERSION=3.12.13`: merits request.
  - `git push -u origin claude/293-overlapping-asset-saves`: `AGENTS.md` allows a push only in a Claude Code cloud session; merits request.
- Risky (propose denying): none.

## Interruptions

- **First QA FAIL at `47858a4`:** row 1 had no failing-first test. The Engineer fixed it in `ec0a0b1`, and QA re-checked only that commit.
- **Early push:** the branch was pushed before QA so that `postgres-integration` could run, because no Postgres is available here.

## Unrelated problems noticed but not fixed

- Every `PATCH /assets/{id}` now locks the asset row, also when nothing changes. On SQLite it needs the write lock, and a long scan could make it fail after the 5 s timeout. On Postgres the backend sets no `lock_timeout`, so the wait has no limit.
- While a `PATCH` waits for a lock, the single backend process answers no other request, because the handler is `async` with synchronous database calls.
- On SQLite, the sign-in session write (`last_seen_at`) at the start of each request already waits for another request's write lock. So SQLite cannot show some overlaps that Postgres can.
- Two lines were edited with `sed -i` instead of the editing tool, against `AGENTS.md`. They are in the diff.

## Follow-ups for the next session

- Open the pull request for `claude/293-overlapping-asset-saves` after the human approves the text. Check CI on `main` after the human merges it.
- The handover order is complete. #303 is new and not groomed. Ask the human what to do next.
