#!/usr/bin/env bash
# Make a throwaway drill branch for the on-call drill (#314): make drill-plant NAME=<name>.
#
# Creates drill/<name> from main with ONE commit that:
#   - plants the defect (ci/drill/notify_no_fix.patch, the reverse of PR #265's code change);
#   - puts back the tests that assert it (ci/drill/notify_no_fix-tests.patch);
#   - removes tests/test_drill_patch.py and tests/test_drill_plant.py, which check main's
#     state and cannot pass there.
# main is not changed and nothing is pushed: the operator pushes the branch. The branch
# is never merged into main; delete it after the drill (docs/responder.md, "Run the drill again").
#
# Refuses an unsafe name (the responder accepts only drill/<1-40 lowercase letters, digits,
# hyphens>), a working tree that is not clean, a current branch other than main, or an
# existing branch.
set -euo pipefail

name="${1-}"
if ! [[ "$name" =~ ^[a-z0-9][a-z0-9-]{0,39}$ ]]; then
  echo "NAME must be 1-40 lowercase letters, digits or hyphens, not starting with '-'; got '$name'" >&2
  exit 2
fi
branch="drill/$name"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
code_patch="$here/notify_no_fix.patch"
tests_patch="$here/notify_no_fix-tests.patch"

if [ -n "$(git status --porcelain)" ]; then
  echo "the working tree is not clean; commit or stash first" >&2
  exit 1
fi
if [ "$(git branch --show-current)" != "main" ]; then
  echo "switch to an up-to-date main first (git switch main; git pull --ff-only)" >&2
  exit 1
fi
if git rev-parse --verify --quiet "refs/heads/$branch" >/dev/null; then
  echo "$branch already exists; pick another NAME or delete it" >&2
  exit 1
fi

# Check both patches against main before creating anything; on a failure nothing has changed.
git apply --check "$code_patch"
git apply --check "$tests_patch"

git switch -q -c "$branch" main
git apply --index "$code_patch"
git apply --index "$tests_patch"
# Both check main's state (that the patches apply, and this script), so they cannot pass here.
git rm -q tests/test_drill_patch.py tests/test_drill_plant.py
git commit -q -m "drill: plant the notify_no_fix defect (#314; never merge into main)"

echo "Created $branch: one commit on main with the planted defect."
echo "Next:"
echo "  git push -u origin $branch"
echo "  set RESPONDER_BASE_BRANCH=$branch for the responder (see docs/responder.md)"
