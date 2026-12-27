# Planning: handover to the Kiro agent

**Date:** 2026-12-27
**Spec version:** 8ee657a

No issue is in progress. The next agent starts from `main`.

## State

- `main` is `e4a8518`. All seven required CI jobs pass on it: `verify`, `unit`, `frontend`, `sqlite-integration`, `postgres-integration`, `telemetry`, `openapi-validation`.
- Nothing is deployed. The deploy jobs run only when the repository variable `DEPLOY_ENABLED` is `true`. Leave it as it is, and apply no Terraform.
- One older pull request is open: #167 (`feat/140-security-scan`, 2026-10-24). It is not part of this work and was not reviewed. Leave it unless the human asks.

## What was finished

| Issue | Pull request | Result |
|---|---|---|
| #279 | #282 | Every screen follows the designs in `frontend/design/`, in light and dark modes |
| #281 | #288 | Held owner notifications are released when an asset gets an owner email |
| #287 | #290 | Fixed and withdrawn findings no longer email an owner or count as overdue |
| #285 | #295 | The held notification of a reinstated finding is released |
| #291 | #296 | Accepting a risk is refused if the finding is no longer open |
| #292 | #297 | On Postgres, asset changes, acceptances, re-scans and refreshes can overlap |
| #289 | #298 | The browser tab shows the VulnTriage cube |

Each has a summary in `_session-summaries/issue-<number>-*.md`.

## What is left

This lists the follow-ups of the work above. It is not a full list of the open issues.

| Order | Issue | What it does | Before building |
|---|---|---|---|
| 1 | #280 | A security lead can change an asset's owner from the dashboard | Approved text. Check it against `main` first: it was written before #285, #287 and #292. Frontend only |
| 2 | #284 | `GET /responder/notification-jobs` stops returning held jobs | Small backend change |
| 3 | #283 | Tests that a failed refresh keeps loaded data on the Assets page | Tests only. Build after #280, which changes the banner text it quotes |
| 4 | #286 | `make issue-create` works over REST | Changes the protected `Makefile`: the human approves the exact diff first |
| 5 | #294 (low) | A fixed, then withdrawn finding starts a new lifecycle when it is reinstated | Needs approval of the spec wording below and of editing one existing test |
| 6 | #293 (low) | Two overlapping changes to one asset give the same result as one after the other | Cannot happen with one backend process. Its text was written before #292: check it first |

The human has not approved starting any of these. On 2026-12-27 they declined to start #280 in this session. Ask which one to start.

### Proposed spec wording for #294 (not approved)

`docs/specs.md` is protected. Show the human the exact diff before committing it.

- Status table, `open` row: "that was `open` or `fixed` before it was withdrawn".
- Status table, `withdrawn` row, add: "sets `open` if the finding was `fixed` before it was withdrawn".
- E4: "A finding that was `fixed` before it was withdrawn returns to `open` instead and starts a new lifecycle, as in E7, even if a person had accepted its risk before it was fixed."
- E7: "including when the finding was `withdrawn` in between and its advisory is reinstated (E4)".

## How the work is done

Read `AGENTS.md`, then `_docs/agent-kit/process.md`. The human expects these steps for each issue:

1. Start a new branch from the latest `main`.
2. The PM checks or grooms the issue. The human approves any change to its behaviour, scope or criteria.
3. The Engineer builds it, with tests that fail before the change.
4. QA checks that exact commit. The Engineer does not check its own work.
5. Ask the human before pushing. Then wait for the seven CI jobs.
6. With the human's approval, close the issue and open the pull request. The human merges it with a merge commit.
7. Check CI on `main` after the merge.

Rules the human gave for this work:

- Never push `main` and never force-push. Never approve or merge a pull request.
- Show the exact diff of a protected file (listed in `agent-kit.conf`) and wait for a yes.
- Add no dependency without asking. Never remove, skip or weaken a test.
- Say plainly what was not checked. End with one short question when a decision is needed.
- In issues, comments, commits, pull requests and docs, describe only what is wrong and what should be true. Do not comment on why the work is being done now or who might read it.
- Never read `.env` files. Never ask for a token's value in chat.

## Check these first in Kiro

- **Can it install and test?** In earlier Kiro sessions the sandbox had no Docker and could not reach PyPI or npm, so `make verify` did not run (see `planning-2026-11-09-portfolio-tidy.md`). Try `make install`, then `make verify` on the unchanged `main`. If they fail, tell the human and use CI as the evidence. Do not work around it.
- **Which branch may it push?** `AGENTS.md` allows an agent push only for a `claude/*` branch in a Claude Code cloud session. The human decides the branch name and whether Kiro may push.
- **Role agents:** `.claude/agents/` and `.opencode/agents/` define the roles for those two tools, and there is no Kiro version. The role instructions are in `_docs/agent-kit/team/`. Use a separate session for QA if Kiro cannot start one agent from another.
- **Git hooks:** run `make hooks` once in the checkout where Kiro commits. The pre-push hook runs `make verify`, so it blocks a push where the tests cannot run. Do not bypass it with `--no-verify`: ask the human.
- **GitHub access:** in the Claude Code cloud session only REST worked, so `make issue-create` failed (#286). This may differ in Kiro.

## Facts that save time

- **Rank lock (#292):** `lock_ranks` in `backend/vulntriage/db/locks.py`. A re-scan, a refresh step and any `PATCH` with `criticality` or `internetFacing` take it before their first write, and never before a feed call. New code that writes ranks or what they are made from needs it too.
- **Current notification job (#287):** a job counts only if its finding is `open` or `risk accepted` and its lifecycle is the finding's current one. See `current_lifecycle_ids()` in `backend/vulntriage/db/queries.py`.
- **Lock order:** the asset before its notification jobs. Accepting a risk locks only its finding.
- **Postgres-only tests:** define them only when `VT_TEST_DATABASE_URL` is set, with no skip marker, because `make verify` fails on an added one. Mark them `sqlite_integration`, the marker that the `postgres-integration` job runs.
- **Browser check:** `make demo` runs the app with recorded data and no network. `make demo-reset` stops it and deletes the dev database.

## Known limits

Accepted by the human:

- A criticality or exposure change can wait for another asset's save, and the backend's other requests are held up meanwhile. The longest wait measured was 2.5 s with 300 findings per asset.
- When a re-scan and a refresh overlap, an older KEV or EPSS answer can be saved last. It stays until the next refresh or re-scan.
- Changing only an asset's owner does not recalculate its ranks.

Noticed, with no issue filed:

- When two assets share a CVE, a re-scan of one does not update the other's rank until that asset's next re-scan or refresh.
- `Scheduler.start` does not catch a failed refresh, so a failure at start-up stops the backend from starting.
- `signalsChanged` stays `true` after a finding reopens.
- E7 in the spec says the audit entry gives a reason. The code records none.
- Failed email is retried with no time limit. The architecture (A34) says 7 days.
- The comment in `ci/test-integration.sh` about how `conftest.py` builds the schema is wrong.
- A comment in `tests/test_reinstated_findings_race.py` about SQLite's file lock during feed calls is out of date.

Not checked:

- The new tab icon in Safari and Firefox, and served by nginx.
- Whether the AWS secret `vuln-triage/dev` holds the regenerated `GITHUB_READ_TOKEN`. The local copy is in `.env`, which agents do not read. This matters only if the app is deployed again.

## First message for Kiro

> Read `AGENTS.md`, `_docs/agent-kit/process.md` and `_session-summaries/planning-2026-12-27-kiro-handover.md`. Then do the checks under "Check these first in Kiro". Change nothing and push nothing. Tell me what works, what does not, and which issue you suggest starting. Wait for my yes.

## Permission review

- Read-only (propose allowing): `gh api` GET of issues, pull requests and check runs (orchestrator; matches the ask rule `Bash(gh api *)`).
- Routine issue writes: none.
- Protected record writes: none.
- System and external changes: none in this note.
- Risky: none.
