# Issue #201: Run the Alembic migration chain on real Postgres in CI

**Date:** 2026-12-30
**Spec version:** f896c58

## What changed and why

The Postgres CI harness builds its schema with `Base.metadata.create_all`, so no Alembic migration had ever run on Postgres. A Postgres-only migration failure would have shipped unnoticed. Five new cases now run the chain (0001, 0002 and 0003) on the `vt-test` Postgres in the `postgres-integration` job:
- upgrade, downgrade and upgrade again;
- no drift between the head schema and the models;
- 0002 widens both failure-reason checks, and its downgrade rewrites the rows and narrows the checks;
- a broken 0002 that widens only `assets` is caught.

This was run in Kiro, the second of the three issues the human ordered (#256, #201, #140).
- **PM check:** the human approved three changes to the issue as written: cover 0003, use the define-only-when-set pattern instead of a skip, and gate from the start. They also signed off the `ci/test-integration.sh` edit.
- **First CI run:** all 5 cases passed on Postgres. No 0001 or 0002 problem turned up.
- **QA:** ran in a fresh sub-agent and passed the work at `259856f`.

## Files created or modified

- `tests/test_migration_postgres.py` (new): 5 cases, marker `postgres_migration`.
- `backend/pyproject.toml`: the marker.
- `ci/test-integration.sh`: a second pytest step, `-m postgres_migration`.
- `_session-summaries/issue-201-postgres-migrations.md`: this file.

## Decisions made by the human

- Order: #256, #201, then #140.
- Cover 0003. Define the cases only when `VT_TEST_DATABASE_URL` is set, with no skip marker. Gate from the start.
- Sign off the `ci/test-integration.sh` edit, and push early so CI can run the cases.

## Mismatches with the spec or design docs

none.

## Commands to validate

- **Verify:** `make verify BASE=924b861 PYENV_VERSION=3.12.13`. In the sandbox the new file collects nothing.
- On Postgres: `make test-integration`, run in CI (the `postgres-integration` job) or on a host with Docker.

## Proposed AGENTS.md changes

none.

## Temporary changes

- A copy of the `postgres-integration` job log was written to `.scratch/`.
- `make clean-scratch` ran at the end of the session.
- No process was started.

## Permission review

These items come from the Engineer comment on #201. The QA comment says none.

- Read-only (propose allowing): `gh api` GET of issues, pull requests, check runs and job logs (matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none recorded.
- Protected record writes (keep asking): none.
- System and external changes (keep asking):
  - editing `ci/test-integration.sh`: merits request (signed off);
  - `make verify BASE=924b861 PYENV_VERSION=3.12.13`: merits request;
  - `git push -u origin claude/201-postgres-migrations`: `AGENTS.md` allows a push only in a Claude Code cloud session; merits request.
- Risky (propose denying): none.

## Interruptions

none.

## Unrelated problems noticed but not fixed

- The header comment of `ci/test-integration.sh` says conftest "builds the schema once with Alembic". It uses `create_all`.
- The schema tests in `tests/test_db_schema.py` still run only on SQLite (the gap moved from #68). Running them on Postgres means changing an existing test file, which is out of scope here.

## Follow-ups for the next session

- Open the pull request for `claude/201-postgres-migrations` after CI passes and the human approves the text. Check CI on `main` after the human merges it.
- Next in the human's order: #140, the security scan.
