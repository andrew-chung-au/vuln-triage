# Issue #315: Re-deliver the planted defect so the Compose stub loop runs

**Date:** 2026-12-31
**Spec version:** f896c58

## What changed and why

The README and docs say the on-call agent has fixed, and can fix, an undelivered-notification defect. The responder's own fix (PR #265) removed that defect from `main`, so the Compose `responder` job, which runs the stub loop `P-DEMO-BE`, had been marked "KNOWN FAILING". The human chose to keep `main` clean and re-deliver the defect as a patch (option B1). The real-agent drill is #314.

- **Patch:** `ci/drill/notify_no_fix.patch` puts back the 8 lines #265 removed. The responder job applies it to `.scratch/drill-backend`, a copy of `backend/`, and builds the stack's backend from that copy.
- **Workflow kept disabled:** the human asked to keep the `responder` workflow disabled until the demo is used. `make responder-ci BRANCH=<branch>` enables it, runs it once and disables it again.
- **Diagnosis:** the first run failed because P-PROD-REFUSAL rebuilt the backend image from `compose.yaml` alone, replacing the patched image. A backend log capture made this visible. The fix builds from the stack's files and runs the refusal with `compose.yaml` alone.
- **Result:** run 52897333073 passed, with 9 cases in 1105 s. P-DEMO-BE took 411 s and 599 s, and the job took 21 minutes.
- **QA:** ran in a fresh sub-agent and passed the work at `a4ceef9`.

## Files created or modified

- `ci/drill/notify_no_fix.patch`, `ci/drill/README.md`, `ci/responder-ci-run.sh` (new).
- `tests/test_drill_patch.py` (new, `unit`, 5 cases).
- `ci/test-compose.sh`, `compose.responder.yaml`.
- `tests/compose_responder.py`, `tests/test_compose_responder.py`.
- `Makefile` (`2b87f72`, protected), `AGENTS.md` (`488a0a4`, protected).
- `.github/workflows/responder.yml` (comments only), `docs/responder.md`, `docs/roadmap.md`, `docs/testing.md`.
- `_session-summaries/issue-315-stub-loop-defect.md`: this file.

## Decisions made by the human

- B1 (a patch outside the product) first, then B2 (#314).
- The five #315 items: the harness change, the build context, removing "KNOWN FAILING" after a pass, one manual run, the doc updates.
- Keep the workflow disabled between demo runs, through a `make responder-ci` target; its `Makefile` diff and `AGENTS.md` line.
- The backend log capture, the two P-PROD-REFUSAL changes, and runs 2 to 4.

## Mismatches with the spec or design docs

none.

## Commands to validate

- **Verify:** `make verify BASE=6651695 PYENV_VERSION=3.12.13`.
- **Compose job:** `make responder-ci BRANCH=claude/315-stub-loop-defect` (enables and disables the workflow; about 21 minutes).

## Proposed AGENTS.md changes

none beyond the approved Commands line.

## Temporary changes

- **Workflow state:** the `responder` workflow was enabled for each of the four runs. It is `disabled_manually` at the end, as at the start. After run 1, whose wrapper was killed when its background shell ended, it was disabled by hand.
- **Scratch files:** `.scratch/drill-backend`, the probe copies and the downloaded run logs; `make clean-scratch` ran at the end.
- **Processes:** no process is left running.

## Approval records posted

- #315: [Protected-change approval records](https://github.com/andrew-chung-au/vuln-triage/issues/315#issuecomment-8244087940) for `2b87f72` (`Makefile`) and `488a0a4` (`AGENTS.md`).

## Permission review

These come from the Engineer comment on #315. The QA comment says none.

- **Read-only (propose allowing):** `gh api` GETs of workflow runs, jobs and artifacts; `gh run view --log`.
- **Routine issue writes (already allowed; list only if a role recorded one):** none recorded.
- **Protected record writes (keep asking):** `HUMAN_APPROVED=1 git commit` of `Makefile` and `AGENTS.md` (merits request, approved diffs).
- **System and external changes (keep asking):**
  - enabling, dispatching and disabling the `responder` workflow, directly and through `make responder-ci`: repository settings; merits request;
  - `git push origin claude/315-stub-loop-defect`: pushes are allowed only in a Claude Code cloud session; merits request;
  - edits to existing tests: merits request;
  - `make verify … PYENV_VERSION=3.12.13`: merits request.
- **Risky (propose denying):** none.

## Interruptions

- Run 1's wrapper was started in the background and killed when its shell call ended, so its exit trap did not disable the workflow. It was disabled by hand. Runs 2 to 4 ran in the foreground.
- **CI-only failure:** the first push of the summary failed the `unit` and `verify` jobs. The log capture keyed on `CI`, so in CI the offline `recreate_backend` checks in `tests/test_compose_demo_be_static.py` saw an extra subprocess call. `make verify` without `CI` had not caught it. The capture now keys on `VT_SAVE_BACKEND_LOGS=1`, which `ci/test-compose.sh` sets in CI only. `make verify … CI=1` passes. In the responder job the behaviour is unchanged, so run 52897333073 still stands.

## Unrelated problems noticed but not fixed

- `ci/responder-ci-run.sh` finds its run by branch, event and a local-clock timestamp, so a second dispatch on the same branch at the same time could be followed instead (QA).
- What GitHub does with a run in progress when its workflow is disabled is not checked (marked `VERIFY:` in the script).
- `P-FLAG-GONE` (`ci/check_flag_gone.py`) still fails on the leftover `VT_DEMO_DEFECT` switch on `main`. It runs only in the production-promotion workflow, and the deployment is down.
- The backend logs warn that the SQLAlchemy OpenTelemetry instrumentation does not support SQLAlchemy 2.1.6, so database spans are not recorded.

## Follow-ups for the next session

- Open the PR for `claude/315-stub-loop-defect` after the human approves the text. Check CI on `main` after the merge.
- #314: the real-agent drill on a `drill/*` branch.
