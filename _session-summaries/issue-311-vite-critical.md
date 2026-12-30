# Issue #311: Upgrade vite past the critical dev-server advisory GHSA-p4f5-76q4-ffq7

**Date:** 2026-12-30
**Spec version:** f896c58

## What changed and why

The PM check of #140 found that `npm audit --omit=dev` reports a critical finding on `main`: `vite` 8.1.6 is affected by GHSA-p4f5-76q4-ffq7, a network-exposed dev server that permits remote code execution (`>=8.0.0 <8.1.7`). The scan gate in #140 would fail on `main` because of it. The human chose to file a small issue for the fix and do it first (option A). This is that issue.

- **The bump:** `vite` is pinned to 8.1.7, the patched release on the same minor line. The lockfile was regenerated with npm 11.19.1, the version CI uses. Only vite's entry and its own declared rolldown range changed. `rolldown` stays at 1.2.1 through the existing override.
- **QA:** ran in a fresh sub-agent and passed at `6289bbe`.

The same PM check also ran `pip-audit==2.10.1`, with the human's approval, over the production exports of `backend/uv.lock` and `responder/uv.lock`. Each has one finding: `opentelemetry-api` 1.45.1, GHSA-mf5v-w3w3-f6cg (CVE-2026-126360), severity medium (CVSS 5.3), fixed in 1.45.2. It is below the gate, so #140 would report it without failing.

## Files created or modified

- `frontend/package.json`: `vite` 8.1.6 → 8.1.7.
- `frontend/package-lock.json`: vite's entry (+5/−5).
- `_session-summaries/issue-311-vite-critical.md`: this file.

## Decisions made by the human

- Order: #256, #201, then #140.
- On #140's blocker: file a small issue and bump `vite` first (option A).
- Run `pip-audit==2.10.1` on both Python lockfiles.
- Add `responder/uv.lock` to #140's scope.

## Mismatches with the spec or design docs

none.

## Commands to validate

- **Verify:** `make verify BASE=21d4a1b PYENV_VERSION=3.12.13`.
- **Audit frontend:** `make frontend-audit`, or `npm audit --omit=dev` in `frontend/`: no high or critical finding.

## Proposed AGENTS.md changes

none.

## Temporary changes

- **pip-audit:** `uvx` could not use its default tool folder, which is read-only in the sandbox. It was run with `UV_TOOL_DIR=.scratch/uv-tools`, and `make clean-scratch` removed it.
- **npm 11.19.1:** `npx` downloaded it into npm's cache outside the repository. That download was left in place.
- **The sandbox npm's first try:** npm 11.4.2 rewrote the lockfile and dropped every `libc` field. I copied the files back from a backup in `.scratch/` before regenerating them with 11.19.1.
- **Processes:** none were started.

## Permission review

These come from the Engineer comment on #311. The QA comment says none.

- **Read-only (propose allowing):**
  - `gh api` GET of issues, advisories, pull requests and check runs (matches the ask rule `Bash(gh api *)`);
  - `npm audit` and `npm view`;
  - `uvx pip-audit` over the exported Python requirements.
- **Routine issue writes (already allowed; list only if a role recorded one):** none recorded.
- **Protected record writes (keep asking):** none.
- **System and external changes (keep asking):**
  - the `vite` bump: merits request (approved);
  - `npx -y npm@11.19.1`, which downloads into npm's cache: merits request;
  - `uvx pip-audit==2.10.1` with `UV_TOOL_DIR` under `.scratch/`: merits request (approved);
  - `make frontend-install` and `make verify … PYENV_VERSION=3.12.13`: merits request;
  - `git push -u origin claude/311-vite-critical`: `AGENTS.md` allows a push only in a Claude Code cloud session; merits request.
- **Risky (propose denying):** none.

## Interruptions

- **Superseded branch:** the `claude/140-security-scan` branch, created for #140's PM check, had no commits. I deleted it locally when #311 started. It will be created again from `main` after #311 merges.

## Unrelated problems noticed but not fixed

- **npm config warning:** npm warns `Unknown project config "min-release-age"` on every call and says the key will stop working in its next major version. So the release-age guard in `frontend/.npmrc` may not be enforced.
- **Dev-only findings:** `npm audit` without `--omit=dev` reports 1 critical (`cross-spawn`), 3 high and 9 moderate, all in dev dependencies. #140's gate uses `--omit=dev`.
- **Python finding:** `opentelemetry-api` 1.45.1 has a medium ReDoS (GHSA-mf5v-w3w3-f6cg) in both Python lockfiles. The fix is 1.45.2.

## Follow-ups for the next session

- Open the pull request for `claude/311-vite-critical` after the human approves the text. Check CI on `main` after the human merges it.
- Then resume #140 on a new branch from `main`, with `responder/uv.lock` in scope.
