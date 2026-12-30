# Security-scan fixtures (#140)

`make security-scan-selftest` (`ci/security-scan-selftest.sh`) runs the real scanner, `ci/security-scan.sh`, on each folder below and checks the outcome. Each folder looks like the repository: `backend/` holds a `pyproject.toml` and `uv.lock`, and `frontend/` holds a `package.json` and `package-lock.json`. None of them is installed or built. The scanner only reads the lockfiles.

| Fixture | Contents | Expected outcome |
|---|---|---|
| `vuln/` (`C-FIXTURE-VULN`) | PyPI `pyyaml==5.3.1`; npm `lodash@4.17.20`, both production | Exit 1. Every advisory in `vuln/EXPECTED` is marked `[FAIL]`. |
| `clean/` (`C-FIXTURE-CLEAN`) | PyPI `six==1.17.0`; npm `ms@2.1.3` | Exit 0, no finding. |
| `low/` | PyPI `requests==2.31.0`; npm `semver@6.3.1` | Exit 0. Every advisory in `low/EXPECTED` is marked `[reported-only]`. |
| `dev-only/` | The `vuln/` packages, only in the Python `dev` dependency group and npm `devDependencies`; production holds the `clean/` packages | Exit 0. No advisory in `dev-only/ABSENT` appears. |
| `missing/` | No lockfile | Exit 2: the scan fails closed. |

## Recorded advisories

Checked on 2026-12-30 with `pip-audit==2.10.1` and `npm audit --omit=dev`. Each severity is the GitHub advisory's (`gh api /advisories/<id>`). The scanner reads the same label from the advisory's OSV record.

| Fixture | Package | Advisory | Severity |
|---|---|---|---|
| `vuln/` | PyPI `pyyaml` 5.3.1 | GHSA-8q59-q68h-6hv4 (CVE-2020-14343, PYSEC-2021-142) | critical |
| `vuln/` | npm `lodash` 4.17.20 | GHSA-35jh-r3h4-6jhm | high |
| `vuln/` | npm `lodash` 4.17.20 | GHSA-r5fr-rjxr-66jc | high |
| `vuln/` | npm `lodash` 4.17.20 | GHSA-29mw-wpgm-hmr9, GHSA-xxjr-mmjv-4gpg | medium (reported only) |
| `low/` | PyPI `requests` 2.31.0 | GHSA-9wx4-h78v-vm56, GHSA-9hjg-9r4m-mvj7, GHSA-gc5v-m9x4-r6x2 | medium |
| `low/` | npm `semver` 6.3.1 | GHSA-rfgr-cjwv-66j6 | medium |

`low/backend/uv.lock` also pins `requests`' own dependencies (`urllib3` 2.8.1, `idna`, `certifi`, `charset-normalizer`). None of them had an advisory on that date.

## When an advisory changes

Advisories are added, re-rated and withdrawn over time, so a fixture can stop matching. If that happens, update the fixture and this record in the same change:
- If a `vuln/` advisory is withdrawn or rated below high, replace it with another high or critical one.
- If a `low/` or `clean/` package gains a high or critical advisory, replace the package.
- Never skip a fixture case or weaken it.

To regenerate a lockfile after editing its manifest, run these commands (both need network):
- Python: `uv lock` in the fixture's `backend/`.
- npm: `npm install --package-lock-only --ignore-scripts` in the fixture's `frontend/`, with npm 11.19.1, the version CI uses.
