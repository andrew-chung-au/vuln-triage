#!/usr/bin/env bash
# Light dependency security scan (issue #140, C-SCAN in docs/testing.md).
#
# Audits the application's own PRODUCTION dependencies, from its lockfiles only:
#   - Python: backend/uv.lock and responder/uv.lock, exported with
#     `uv export --frozen --no-dev --no-emit-project`, then `pip-audit` (2.10.1).
#     pip-audit gives no severity, so ci/security_audit.py looks each finding up
#     in OSV; an advisory with no severity counts as high (fail closed).
#   - npm: frontend/package-lock.json with `npm audit --omit=dev` (no node_modules).
# HIGH and CRITICAL fail the scan; MODERATE and LOW are printed, reported only.
#
# Read-only: no --fix, no `npm audit fix`, no install, and each lockfile's checksum
# is the same before and after. Fail closed: a missing or unreadable lockfile, a
# tool or advisory-service error, or malformed output exits non-zero. Secret
# scanning and SAST are out of scope ("light" means dependency auditing only).
#
# Usage: ci/security-scan.sh [TARGET_DIR]
#   No argument: the repository; all three lockfiles must exist.
#   TARGET_DIR (the self-test's fixtures): whichever of backend/uv.lock,
#   responder/uv.lock and frontend/package-lock.json exist, at least one.
#
# Needs network (PyPI's advisory API, OSV and the npm registry) and pip-audit on
# PATH. It runs in the security-scan CI job, not in make verify.

set -uo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/.." && pwd)"
target="${1:-$root}"
strict=0
[ "$#" -eq 0 ] && strict=1

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

declare -A total=([CRITICAL]=0 [HIGH]=0 [MODERATE]=0 [LOW]=0)
summary=()

die() { echo "SECURITY-SCAN ERROR: $*" >&2; exit 2; }
have() { command -v "$1" >/dev/null 2>&1; }

# add_counts <label> <"COUNTS c h m l" line>
add_counts() {
  local label="$1" c h m l
  read -r _ c h m l <<<"$2"
  total[CRITICAL]=$((total[CRITICAL] + c)); total[HIGH]=$((total[HIGH] + h))
  total[MODERATE]=$((total[MODERATE] + m)); total[LOW]=$((total[LOW] + l))
  summary+=("$label: critical $c, high $h, moderate $m, low $l")
}

# run_helper <label> <args...>: run security_audit.py, print its findings, add its counts.
run_helper() {
  local label="$1" out counts
  shift
  out="$(python3 "$here/security_audit.py" "$@")" || die "$label: could not classify the findings"
  counts="$(printf '%s\n' "$out" | tail -n 1)"
  [[ "$counts" =~ ^COUNTS\ [0-9]+\ [0-9]+\ [0-9]+\ [0-9]+$ ]] || die "$label: no counts from the classifier"
  printf '%s\n' "$out" | sed '$d'
  add_counts "$label" "$counts"
}

scan_python() {
  local name="$1" dir="$target/$1" lock="$target/$1/uv.lock" before reqs json code
  if [ ! -e "$lock" ]; then
    [ "$strict" -eq 1 ] && die "$name/uv.lock is missing"
    return 1
  fi
  [ -f "$lock" ] && [ -r "$lock" ] || die "$name/uv.lock is not a readable file"
  have uv || die "uv is not installed"
  have pip-audit || die "pip-audit is not installed (need pip-audit==2.10.1)"
  echo "== PyPI: $name/uv.lock (production dependencies) =="
  before="$(sha256sum "$lock")"
  reqs="$work/$name-requirements.txt"
  (cd "$dir" && uv export --frozen --no-dev --no-emit-project --no-hashes --format requirements-txt \
      --quiet >"$reqs") || die "uv export failed for $name/uv.lock"
  json="$work/$name-pip-audit.json"
  if [ -s "$reqs" ] && grep -qv '^\s*\(#\|$\)' "$reqs"; then
    pip-audit --requirement "$reqs" --no-deps --disable-pip --progress-spinner off \
      --format json --output "$json" 2>"$work/$name-pip-audit.err"
    code=$?
    # pip-audit exits 1 when it found something; any other non-zero is an error.
    if [ "$code" -ne 0 ] && [ "$code" -ne 1 ]; then
      sed 's/^/    /' "$work/$name-pip-audit.err" >&2
      die "pip-audit failed for $name/uv.lock (exit $code)"
    fi
    [ -s "$json" ] || die "pip-audit gave no output for $name/uv.lock"
  else
    printf '{"dependencies": []}\n' >"$json"  # a lockfile with no production dependency
  fi
  run_helper "PyPI $name" pip "$json"
  [ "$(sha256sum "$lock")" = "$before" ] || die "$name/uv.lock changed during the scan"
  return 0
}

scan_npm() {
  local name="$1" dir="$target/$1" lock="$target/$1/package-lock.json" before json
  if [ ! -e "$lock" ]; then
    [ "$strict" -eq 1 ] && die "$name/package-lock.json is missing"
    return 1
  fi
  [ -f "$lock" ] && [ -r "$lock" ] || die "$name/package-lock.json is not a readable file"
  have npm || die "npm is not installed"
  echo "== npm: $name/package-lock.json (production dependencies) =="
  before="$(sha256sum "$lock")"
  json="$work/$name-npm-audit.json"
  # npm audit exits non-zero when it finds something; the JSON decides. An error is
  # an {"error": ...} object, which the classifier refuses.
  (cd "$dir" && npm audit --omit=dev --json >"$json" 2>"$work/$name-npm-audit.err") || true
  [ -s "$json" ] || { sed 's/^/    /' "$work/$name-npm-audit.err" >&2; die "npm audit gave no output for $name"; }
  run_helper "npm $name" npm "$json" "$lock"
  [ "$(sha256sum "$lock")" = "$before" ] || die "$name/package-lock.json changed during the scan"
  return 0
}

found=0
scan_python backend && found=1
scan_python responder && found=1
scan_npm frontend && found=1
[ "$found" -eq 1 ] || die "no backend/uv.lock, responder/uv.lock or frontend/package-lock.json under $target"

echo
echo "== Summary =="
printf '%s\n' "${summary[@]}"
failing=$((total[CRITICAL] + total[HIGH]))
lower=$((total[MODERATE] + total[LOW]))
if [ "$failing" -gt 0 ]; then
  echo "SECURITY-SCAN: FAIL ($failing high or critical finding(s); $lower lower, reported only)"
  exit 1
fi
echo "SECURITY-SCAN: PASS (no high or critical finding; $lower lower, reported only)"
exit 0
