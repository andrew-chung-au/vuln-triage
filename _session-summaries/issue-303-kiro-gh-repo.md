# Issue #303: make issue-* targets fail in the Kiro sandbox unless GH_REPO is set

**Date:** 2026-12-29
**Spec version:** f896c58

## What changed and why

In the Kiro sandbox the `origin` remote is a gateway URL, so `gh` could not resolve `{owner}/{repo}` or a base repository. As a result `make issue-dump`, `issue-comment`, `issue-close`, `issue-create`, `ci` and `ci-run` failed. When `origin` is a Kiro gateway URL, the `Makefile` now sets and exports `GH_REPO` from it. A `GH_REPO` from the command line or the environment still wins. With any other remote, `GH_REPO` stays unset.

This was run in Kiro. #303 was filed in this session, as the real-issue check of #286.
- The PM check found that `ci` and `ci-run` fail too.
- The human chose to fix the targets rather than document a workaround, and approved the exact `Makefile` diff. The criteria were posted as a PM comment, and the issue body was not edited.
- The Engineer's check script failed 6 of 12 checks on the old `Makefile` and passed all 12 on the new one.
- QA ran in a fresh sub-agent with its own checks and passed it at `bc58166`.
- The Engineer and QA comments were posted with plain `make issue-comment`, with no extra variable.

## Files created or modified

- `Makefile`: the approved diff (+9), commit `bc58166`.
- `_session-summaries/issue-303-kiro-gh-repo.md`: this file.

## Decisions made by the human

- Continue with #303 after the handover list.
- Option A, making the targets work with no extra variable, with the exact `Makefile` diff (on the orchestrator's recommendation). Documenting a Kiro environment is out of scope.
- Approve the verbatim `git show` text as the approval record's diff.

## Mismatches with the spec or design docs

none.

## Commands to validate

- **Verify:** `make verify BASE=af104a9 PYENV_VERSION=3.12.13`.
- **Check kit scripts:** `make check-scripts`.
- In the Kiro sandbox, run `make issue-dump N=303` and `make ci LIMIT=1`, with no `GH_REPO`.

## Proposed AGENTS.md changes

none. `AGENTS.md` and `_docs/agent-kit/environments.md` don't describe a Kiro environment, including which branch Kiro may push. Every push in this session needed the human's approval. That is a separate decision for the human.

## Temporary changes

- Throwaway git repos and a worktree under `.scratch/`, used for the checks. All were removed.
- `make clean-scratch` ran at the end of the session.
- No process was started.

## Approval records posted

- #303: [Protected-change approval record](https://github.com/andrew-chung-au/vuln-triage/issues/303) for `bc58166` (`Makefile`). The link is to the issue; the record is its latest comment before this summary.

## Permission review

These items come from the Engineer comment on #303. The QA comment records none. The PM comment records none for grooming.

- Read-only (propose allowing): `gh api` GET of issues, pull requests and check runs (matches the ask rule `Bash(gh api *)`). `make issue-dump`, `make ci` and `make ci-run`.
- Routine issue writes (already allowed; list only if a role recorded one): none recorded.
- Protected record writes (keep asking): `HUMAN_APPROVED=1 git commit` of `Makefile` (merits request, approved diff).
- System and external changes (keep asking):
  - `make verify BASE=af104a9 PYENV_VERSION=3.12.13`: merits request.
  - `git push -u origin claude/303-kiro-gh-repo`: `AGENTS.md` allows a push only in a Claude Code cloud session; merits request.
- Risky (propose denying):
  - `git config --list --show-origin` printed the machine's global git config (`/root/.gitconfig`), which `AGENTS.md` says not to read. The orchestrator ran it while looking for the cause of a failed check. Basis: a merits request that was not made.
  - QA ran one real `make issue-create`, on the old `Makefile` and against its instructions. It failed at `gh`, and GitHub shows no new issue.

## Interruptions

- **Stash slip:** the orchestrator ran a stray `git stash -q -- Makefile` (the same slip as in #280). That stashed the uncommitted `Makefile` change. It was restored with `git stash pop` straight away. The diff was checked against the approved diff, and the stash list is empty.

## Unrelated problems noticed but not fixed

- This sandbox's global git config rewrites `https://github.com/` to the Kiro gateway (`url.insteadOf`). So any github.com https remote is reported as a gateway URL here.
- `GH_REPO` comes from a substring match on `.kiro.dev/github/`. An odd URL gives a malformed value, for example one with a trailing slash, a query string or extra path segments. An empty `GH_REPO=` is kept by `?=`.

## Follow-ups for the next session

- Open the pull request for `claude/303-kiro-gh-repo` after CI passes and the human approves the text. Check CI on `main` after the human merges it.
- The human may want an issue to describe a Kiro environment in `AGENTS.md` and `_docs/agent-kit/environments.md`: the Python 3.12 workaround, `GH_REPO`, the browser check, and which branch Kiro may push.
