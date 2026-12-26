# Issue #289: show the VulnTriage cube in the browser tab

**Date:** 2026-12-26
**Spec version:** 8ee657a

## What changed and why

- `frontend/public/favicon.ico` was a multicoloured heart that appears nowhere else in the app. It now shows the cube from `frontend/design/Brand-Logo-Mark.svg`, without the "P1" text and with a light outline that is visible on dark tabs.
- The file holds 16, 32 and 48 px images with transparent backgrounds. A Vitest case checks the sizes and the corner pixels.
- The edited SVG, the script and the commands that make the icon are in the Engineer's comment (8089996393).
- QA PASS at `a64015c` (comment 8090076719).

## Files created or modified

- `a64015c`: `frontend/public/favicon.ico`, `frontend/src/test/favicon.test.ts` (new).
- This summary. No protected file changed.

## Decisions made by the human

- Merged #297 (#292).
- Approved writing `favicon.ico` from a script in `.scratch/`.
- Approved the icon after seeing it beside the old one and in a Chromium tab, light and dark.
- Approved pushing the branch, closing #289 and opening the pull request once CI passes.

## Mismatches with the spec or design docs

None found.

## Commands to validate

**Verify:** `make verify BASE=6a132c9`
**Build:** `make frontend-build`

## Proposed AGENTS.md changes

None.

## Temporary changes

- The Engineer and QA each ran `make demo` and then `make demo-reset`, which deleted the dev database it had created. None existed before.
- The Engineer and QA ran the installed Xvfb and a preview server. All are stopped.
- `make clean-scratch` ran.
- No system change and no new dependency.

## Permission review

- Read-only (propose allowing): `gh api` GET of issues, pull requests and check runs (orchestrator; matches the ask rule `Bash(gh api *)`).
- Routine issue writes (already allowed; list only if a role recorded one): none.
- Protected record writes (keep asking): `make issue-close N=289` (matches the ask rule).
- System and external changes (keep asking): writing the binary `frontend/public/favicon.ico` from a `.scratch/` script (merits request); `git push -u origin claude/289-tab-icon`; opening the pull request (merits requests).
- Risky (propose denying): none.

Rule slips: the Engineer used one `which` command, and Xvfb kept its display socket under `/tmp` while it ran. QA ran one inline `node -p` command. None changed a tracked file.

## Interruptions

None.

## Unrelated problems noticed but not fixed

- `frontend/nginx.conf` sets no caching rule for the icon, so a browser that has stored the old one may show it for a while.

## Follow-ups for the next session

- Not checked: Safari, Firefox, and nginx serving the icon.
- #280 can be built at any time. #293 and #294 are low priority.
