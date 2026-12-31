# Issue #314: Make the on-call drill repeatable on a drill branch

**Date:** 2026-12-31
**Spec version:** f896c58

## What changed and why

The README says an on-call agent can fix a defect and open a pull request. The one live run (PR #265) removed the planted defect from `main`, and the responder could only work against `main`. This issue lets the real agent be drilled again without putting the defect back on `main`. #315 (PR #316) had already re-delivered the defect to the Compose stub loop.

- **Base branch:** `RESPONDER_BASE_BRANCH` points the responder at `main` or `drill/<name>`. It clones that branch and opens its PR into it. It still never pushes to it or to `main`, and never merges.
- **Plant target:** `make drill-plant NAME=<name>` creates the drill branch from `main` with one commit. That commit carries the planted defect, the tests PR #265 changed (back as they were), and the removal of the two tests that check `main`'s state.
- **Runbook:** `docs/responder.md` now has a "Run the drill again" section, written against the recorded run's step list at `v1.0.0`.
- **PM check:** the code patch alone would leave 3 failing tests on a drill branch, and those tests point at the fix. The human approved the tests patch and the removal.
- **QA:** the first QA run failed the work. It found a way to name `--base` as the value of `--title` on a drill base, which would let a PR reach `main`. It also found a test file left on the drill branch, a branch switch before the script's checks, and runbook inaccuracies. All were fixed, and QA in a fresh sub-agent then passed the work at `af8a271`.

## Files created or modified

- `responder/vt_responder/config.py`, `policy.py`, `publisher.py`, `checkout.py`, `real_runner.py`, `app.py`.
- `responder/tests/test_base_branch.py` (new, 58 cases).
- `ci/drill/notify_no_fix-tests.patch`, `ci/drill/plant.sh` (new); `ci/drill/README.md`.
- `tests/test_drill_patch.py` (one new case), `tests/test_drill_plant.py` (new).
- `compose.responder.yaml`, `.env.example`.
- `Makefile`, `AGENTS.md` (`f33e68c`, protected).
- `docs/responder.md`, `docs/architecture.md`, `docs/testing.md`.
- `_session-summaries/issue-314-drill-branch.md`: this file.

## Decisions made by the human

- Build B2 after B1 (#315).
- The PM recommendation: the tests patch, and removing the main-state tests on the drill branch.
- The protected `drill-plant` target and its `AGENTS.md` line, with the diffs approved.
- The `docs/architecture.md` and `docs/testing.md` fixes.
- Earlier in the session: closing #182 (not planned), #163 and #160, and the new repository description, which the human set on GitHub.

## Mismatches with the spec or design docs

none.

## Commands to validate

- **Verify:** `make verify BASE=cae724c PYENV_VERSION=3.12.13 CI=1`.
- **Drill:** the drill itself is operator-run. See `docs/responder.md`, "Run the drill again".

## Proposed AGENTS.md changes

none beyond the approved Commands line.

## Temporary changes

- **Scratch copies:** throwaway repository copies under `.scratch/` (probe and simulation); `make clean-scratch` ran at the end.
- **Processes:** no process was started.

## Approval records posted

- #314: [Protected-change approval record](https://github.com/andrew-chung-au/vuln-triage/issues/314#issuecomment-8247935432) for `f33e68c` (`AGENTS.md`, `Makefile`).

## Permission review

These come from the Engineer comment on #314. The QA comments say none.

- **Read-only (propose allowing):** `git show v1.0.0:…`; `gh api` GETs.
- **Routine issue writes (already allowed; list only if a role recorded one):** none recorded.
- **Protected record writes (keep asking):** `HUMAN_APPROVED=1 git commit` of `Makefile` and `AGENTS.md` (merits request, approved diffs).
- **System and external changes (keep asking):**
  - `git push -u origin claude/314-drill-branch`: pushes are allowed only in a Claude Code cloud session; merits request;
  - `make verify … PYENV_VERSION=3.12.13 CI=1`: merits request.
- **Risky (propose denying):** none.

## Interruptions

- The first QA run failed the work (see above). The fixes are `e34ef85` (policy and script) and `af8a271` (runbook).

## Unrelated problems noticed but not fixed

- **Branch protection:** whether `drill/*` branches have branch protection or required checks is not verified (no admin access). A merge into a drill branch may need no green check.
- **Recorded run:** the recorded run cleared its alert by turning the switch off, not by deploying the merged fix (archived steps B23, B24). The new runbook rebuilds from the merged drill branch instead.
- **Rebuild step:** the runbook's step 6 rebuild omits B24's `--wait-timeout 300` (QA).

## Follow-ups for the next session

- Open the PR for `claude/314-drill-branch` after the human approves the text. Check CI on `main` after the merge.
- Still waiting on the human: #226 (close or not), #228 and #48 (cloud sessions). #181 (T-E6) can be built. #276 is the human's own task.
