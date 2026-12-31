#!/usr/bin/env bash
# Run the `responder` workflow once on a branch, then disable it again (#315).
#
# The workflow stays disabled between demo runs. This script enables it, starts
# one run on BRANCH, waits for that run to finish (up to WAIT_MINUTES), and
# disables the workflow on exit, whether the run passed, failed or timed out.
# It waits for the run to finish before disabling because it is not checked
# whether GitHub lets a run in progress finish once its workflow is disabled
# (VERIFY: run behaviour when a workflow is disabled mid-run).
#
# Called by `make responder-ci BRANCH=<branch>`, which validates BRANCH. REST
# only (gh api), because `gh workflow run` fails in the Kiro sandbox.
set -euo pipefail

BRANCH="${BRANCH:?BRANCH is required}"
WORKFLOW="responder.yml"
WAIT_MINUTES="${WAIT_MINUTES:-50}"   # the job's timeout is 45 minutes
POLL_SECONDS=30
API="repos/{owner}/{repo}/actions/workflows/$WORKFLOW"

disable() {
  if gh api -X PUT "$API/disable" >/dev/null; then
    echo "== the $WORKFLOW workflow is disabled again =="
  else
    echo "WARNING: could not disable $WORKFLOW; disable it under Actions -> responder" >&2
  fi
}

echo "== enabling the $WORKFLOW workflow =="
gh api -X PUT "$API/enable" >/dev/null
trap disable EXIT

started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "== starting one run on $BRANCH =="
gh api -X POST "$API/dispatches" -f ref="$BRANCH" >/dev/null

# The dispatch call returns no run id: find the run this call created.
run_id=""
for _ in $(seq 1 20); do
  run_id="$(gh api "$API/runs?branch=$BRANCH&event=workflow_dispatch&per_page=5" \
    --jq "[.workflow_runs[] | select(.created_at >= \"$started\")][0].id // empty")"
  [ -n "$run_id" ] && break
  sleep 6
done
if [ -z "$run_id" ]; then
  echo "no run appeared for $BRANCH within 2 minutes" >&2
  exit 1
fi
echo "== run $run_id: $(gh api "repos/{owner}/{repo}/actions/runs/$run_id" --jq .html_url) =="

deadline=$(( $(date +%s) + WAIT_MINUTES * 60 ))
while :; do
  status="$(gh api "repos/{owner}/{repo}/actions/runs/$run_id" --jq .status)"
  [ "$status" = "completed" ] && break
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "run $run_id is still $status after $WAIT_MINUTES minutes; cancelling it" >&2
    gh api -X POST "repos/{owner}/{repo}/actions/runs/$run_id/cancel" >/dev/null || true
    exit 1
  fi
  sleep "$POLL_SECONDS"
done

conclusion="$(gh api "repos/{owner}/{repo}/actions/runs/$run_id" --jq .conclusion)"
echo "== run $run_id finished: $conclusion =="
[ "$conclusion" = "success" ]
