# Issue #279: restyle the frontend to match the designs in `frontend/design`

**Date:** 2026-12-24
**Spec version:** 8ee657a

## What changed and why

- Every screen uses the mockups' palette, borders, shadows and type, in light and dark modes, from shared theme tokens. Every page has a theme toggle, and the right theme shows from first paint.
- Findings has count tiles, search, a tier filter and a stale-data banner, all from data the app already loads. Assets has a banner naming ownerless assets. Both show cards below 1024 px and tables from there up.
- A failed findings or assets request shows an error with a retry. Before, it showed "No findings" or an empty table.
- Inter and JetBrains Mono are self-hosted. The app makes no request to another origin.
- QA FAIL at `08e3adc` (comment 8019549419) on two low-severity Look points: the back-link arrow drew in a system font, and accept risk differed from its mockup. Fixed in `d3e2f11`; the register labels were matched to the mockup in `00b4018`.
- QA PASS at `00b4018` on the whole issue (comment 8027100407).

## Files created or modified

- `1cee09f`: `frontend/package.json`, `frontend/package-lock.json` (the two font packages).
- `89c78ef`, `471048c`, `d3e2f11`, `00b4018`: `frontend/index.html`, `frontend/src/` (styles, theme, routes, components).
- `563f4f6`, `78034d8`: `frontend/src/test/screens.test.tsx`, `frontend/src/test/theme.test.tsx` (new).
- `08e3adc`: `frontend/README.md`, `docs/images/dashboard.png`, `docs/images/assets.png`.
- This summary. No protected file changed.

## Decisions made by the human

- Approved the issue text and two dependencies: `@fontsource-variable/inter` and `@fontsource-variable/jetbrains-mono`.
- Approved the groomed text, and filing #280 (change an asset's owner from the dashboard) and #281 (held owner notifications are not released).
- #281: jobs of fixed, superseded and withdrawn findings stay held, and accepted risks are released. A released job is timed from its release, using a new timestamp.
- Decision point, kept as built: the full header on every signed-in mobile page; cards below 1024 px; EPSS never ticked and criticality ticked only when `critical`; a light logo outline in dark mode; sign out handles a failed logout request.
- Approved closing #279, pushing `claude/279-frontend-restyle`, and three follow-up drafts (see Follow-ups).

## Mismatches with the spec or design docs

- The mockups' "Mark fixed", "Reassign owner", sync time, EPSS percentile and banner Retry are left out, as the issue says.
- Mockup colours that failed contrast are adjusted. The Engineer's comment (8019079069) lists them.
- The Assets banner says notifications are held until an owner is set. Setting an owner does not release them until #281 is fixed.

## Commands to validate

**Verify:** `make verify BASE=e37f2a9`
**Build frontend:** `make frontend-build`
**Demo:** `make demo`, then sign in at `127.0.0.1:5173`

## Proposed AGENTS.md changes

None.

## Temporary changes

- Demo servers and dev databases created for checks: stopped, and deleted with `make demo-reset`.
- `make clean-scratch` ran.
- No system change and no install outside the two approved packages.

## Permission review

- Read-only (propose allowing): `gh api` GET of issues, comments and repository data (matches the ask rule `Bash(gh api *)`; PM and orchestrator). The Engineer could not confirm whether they ran a `gh api` read of PR #278's diff.
- Routine issue writes (already allowed; list only if a role recorded one): none.
- Protected record writes (keep asking): `gh api -X PATCH` to put the approved groomed text in the body of #279 (an issue edit); `make issue-close N=279` (matches the ask rule).
- System and external changes (keep asking): `make demo-reset`, on dev databases created by this task (deletes data; Engineer and QA); the two font packages (merits request); `git push -u origin claude/279-frontend-restyle` (merits request).
- Risky (propose denying): `curl https://cdn.tailwindcss.com`, run once by the Engineer against the project rules. The proxy blocked it.

`make issue-create` failed because it uses GraphQL, so #279, #280 and #281 were created with `gh api -X POST`.

## Interruptions

- The Engineer stopped at a usage limit while fixing the QA defects. The uncommitted changes to eight files were read in full, found in scope, and finished by the same role.
- The session's worker restarted once after grooming. No work was lost.

## Unrelated problems noticed but not fixed

- `make issue-create` does not work in a cloud session, because `gh issue create` uses GraphQL.
- `make frontend-audit` lists 14 advisories, 2 of them critical (#140, PR #167).
- `GET /responder/notification-jobs` returns held jobs, although the contract says held states are never sent.
- A held job stays held when a withdrawn advisory is reinstated on an asset that already has an email.

## Follow-ups for the next session

- The PM drafts three issues for approval: tests for a failed refresh on Assets; the two backend gaps above; `make issue-create` over REST.
- Build #281, then #280.
- PR #278 overlaps this work and is still open. The human decides whether to close it.
- Not checked: browsers other than Chromium, a real phone, a real screen reader, and icon shapes against the mockups.
