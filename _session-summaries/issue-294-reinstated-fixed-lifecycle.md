# Issue #294: Start a new lifecycle when a fixed, then withdrawn finding is reinstated

**Date:** 2026-12-29
**Spec version:** f896c58

## What changed and why

A finding that was `fixed`, then `withdrawn`, and whose advisory is reinstated while the installed version is in range, resumed the lifecycle that the fix had closed. So the owner was not told the vulnerability was back, or an old job was released or sent. Such a "relapse" now reopens the finding as in E7: `open`, `fixedAt` cleared, a new lifecycle, and one new owner notification if it is `P1`. An acceptance that ended with the fix is not restored.

This was run in Kiro. The PM check found the issue accurate against `main` (`80f1a1d`). A throwaway prototype showed that only the one existing test the issue names breaks. The human approved the spec wording from the handover note and the edit of that test.

The spec changed first in its own commit, `f896c58`, with an approval record. The Engineer then wrote 26 test cases; 24 failed on the old code, and the 2 that passed check behaviour that doesn't change. The fix reuses the E7 `_reopen` code. QA ran in a fresh sub-agent, broke the fix in seven ways (six were caught), and passed it at `9a3a993`.

## Files created or modified

- `docs/specs.md`: the `open` and `withdrawn` rows of the status table, E4 and E7 (`f896c58`).
- `backend/vulntriage/ingest/lifecycle.py`: `_restore_from_withdrawn` and the module docstring.
- `tests/test_relapsed_findings.py` (new): 26 cases, `I-RESCAN` and `I-OWNER-ONCE`.
- `tests/test_reinstated_findings.py`: the approved edit of `test_a_finding_that_was_fixed_before_it_was_withdrawn`.
- `docs/architecture.md`: the Lifecycle `started_at`, "Idempotency (US-8)" and the overdue-metric sentence.
- `docs/testing.md`: the `I-RESCAN`, `I-OWNER-ONCE`, E4 and E7 rows.
- `_session-summaries/issue-294-reinstated-fixed-lifecycle.md`: this file.

## Decisions made by the human

- Start #294 on `claude/294-reinstated-fixed-lifecycle`, after #286.
- Approve the four spec changes, as proposed in `planning-2026-12-27-kiro-handover.md`.
- Approve editing `test_a_finding_that_was_fixed_before_it_was_withdrawn`, as described in the issue's Constraints.

## Mismatches with the spec or design docs

none after the approved spec change. The issue's out-of-scope list notes one that was already there: E7 says the audit entry gives a reason, and the code records none.

## Commands to validate

- **Verify:** `make verify BASE=80f1a1d PYENV_VERSION=3.12.13`. It passes with one warning: 2 assertion lines were removed, by the approved test edit.
- **Test (backend):** `make backend-test`. On Postgres, the `postgres-integration` CI job runs the same `sqlite_integration` tests.

## Proposed AGENTS.md changes

none.

## Temporary changes

- Throwaway git worktrees under `.scratch/`: the PM prototype and QA's checks. All were removed.
- `make clean-scratch` ran at the end of the session.
- No process was started.

## Approval records posted

- #294: [Protected-change approval record](https://github.com/andrew-chung-au/vuln-triage/issues/294#issuecomment-8183303915) for `f896c58` (`docs/specs.md`).

## Permission review

The Engineer comment on #294 lists the items below. The QA comment says none. The PM check posted no comment.

- Read-only (propose allowing): `gh api` GET of issues, pull requests and check runs (matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none recorded.
- Protected record writes (keep asking): `HUMAN_APPROVED=1 git commit` of `docs/specs.md` (merits request, approved wording).
- System and external changes (keep asking):
  - Editing an existing test: merits request (the issue requires the human's approval).
  - `make verify BASE=80f1a1d PYENV_VERSION=3.12.13`: merits request.
  - `git push -u origin claude/294-reinstated-fixed-lifecycle`: `AGENTS.md` allows a push only in a Claude Code cloud session; merits request.
- Risky (propose denying): none.

## Interruptions

none.

## Unrelated problems noticed but not fixed

- No test checks a new lifecycle's `highest_tier`, after a relapse or after a plain E7 reopen. QA's mutation that set it to `P4` survived.
- In a git worktree, `tests/test_compose_responder_static.py::test_job_responder_no_longer_exits_3` fails. It passes in the main checkout, so it likely depends on the checkout's path or files.

## Follow-ups for the next session

- Open the pull request for `claude/294-reinstated-fixed-lifecycle` after CI passes and the human approves the text. Check CI on `main` after the human merges it.
- Last in the handover order: #293 (low priority; its text predates #292, so check it first). #303 is new and not groomed.
