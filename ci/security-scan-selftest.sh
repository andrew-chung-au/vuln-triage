#!/usr/bin/env bash
# Security-scan self-test (issue #140: C-FIXTURE-VULN, C-FIXTURE-CLEAN).
#
# Runs ci/security-scan.sh, the same code path as `make security-scan`, on the
# committed fixtures in tests/fixtures/security/ and checks each outcome:
#
#   vuln/      exit 1, with each advisory in vuln/EXPECTED marked [FAIL]
#   clean/     exit 0, no finding
#   low/       exit 0, with each advisory in low/EXPECTED marked [reported-only]
#   dev-only/  exit 0, and no advisory from dev-only/ABSENT appears
#   missing/   exit 2 (no lockfile: fail closed)
#
# A flipped outcome prints what was expected and the scan's output, and fails.
# Needs network, like the scan. Not run by make verify.

set -uo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
fixtures="$here/../tests/fixtures/security"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
failed=0

bad() { echo "SELFTEST FAIL: $1: $2"; sed 's/^/    /' "$work/$1.out"; failed=1; }

# check <fixture> <wanted exit> [<file of advisories> <present-with-mark|absent> [mark]]
check() {
  local name="$1" want="$2" list="${3:-}" mode="${4:-}" mark="${5:-}" code id
  bash "$here/security-scan.sh" "$fixtures/$name" >"$work/$name.out" 2>&1
  code=$?
  if [ "$code" -ne "$want" ]; then
    bad "$name" "exit $code, expected $want"
    return
  fi
  if [ -n "$list" ]; then
    while read -r id _; do
      [ -z "$id" ] || [ "${id:0:1}" = "#" ] && continue
      if [ "$mode" = present ]; then
        grep -F "$id" "$work/$name.out" | grep -qF "[$mark]" \
          || { bad "$name" "$id is not reported as [$mark]"; return; }
      elif grep -qF "$id" "$work/$name.out"; then
        bad "$name" "$id is reported, but it is only a dev dependency"
        return
      fi
    done <"$fixtures/$name/$list"
  fi
  echo "SELFTEST ok: $name (exit $code)"
}

check vuln 1 EXPECTED present FAIL      # C-FIXTURE-VULN
check clean 0                           # C-FIXTURE-CLEAN
grep -q '\[' "$work/clean.out" && bad clean "the clean fixture reports a finding"
check low 0 EXPECTED present reported-only
check dev-only 0 ABSENT absent
check missing 2

if [ "$failed" -ne 0 ]; then
  echo "SECURITY-SCAN-SELFTEST: FAIL"
  exit 1
fi
echo "SECURITY-SCAN-SELFTEST: PASS"
exit 0
