"""#140: ci/security_audit.py classifies pip-audit and npm audit findings (C-SCAN).

Offline: the OSV lookup is replaced by a dict, so no network is used. The live scan
and the fixture self-test run in the security-scan CI job.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

_PATH = Path(__file__).resolve().parents[1] / "ci" / "security_audit.py"
_SPEC = importlib.util.spec_from_file_location("security_audit", _PATH)
audit = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(audit)  # type: ignore[union-attr]


def osv(records: dict[str, Any]):
    calls: list[str] = []

    def fetch(advisory_id: str):
        calls.append(advisory_id)
        value = records.get(advisory_id)
        if isinstance(value, Exception):
            raise value
        return value

    fetch.calls = calls  # type: ignore[attr-defined]
    return fetch


def label(level: str) -> dict[str, Any]:
    return {"database_specific": {"severity": level}}


def pip_json(*vulns: dict[str, Any], name: str = "pkg", version: str = "1.0") -> dict[str, Any]:
    return {"dependencies": [{"name": name, "version": version, "vulns": list(vulns)}]}


def vuln(advisory: str, *aliases: str, fixed: tuple[str, ...] = ("2.0",)) -> dict[str, Any]:
    return {"id": advisory, "aliases": list(aliases), "fix_versions": list(fixed)}


# -- Python: severity from OSV -------------------------------------------------------------

@pytest.mark.parametrize(("raw", "level", "mark"), [
    ("CRITICAL", "CRITICAL", "FAIL"),
    ("HIGH", "HIGH", "FAIL"),
    ("MODERATE", "MODERATE", "reported-only"),
    ("MEDIUM", "MODERATE", "reported-only"),
    ("LOW", "LOW", "reported-only"),
])
def test_the_github_records_label_decides(raw, level, mark):
    fetch = osv({"GHSA-aaaa-bbbb-cccc": label(raw)})
    [(got, line)] = audit.python_findings(pip_json(vuln("PYSEC-1", "GHSA-aaaa-bbbb-cccc")), fetch)
    assert got == level
    assert line == f"PyPI pkg 1.0  GHSA-aaaa-bbbb-cccc (PYSEC-1)  severity={level}  fixed=2.0  [{mark}]"


def test_the_reviewed_github_label_wins_over_another_records_label():
    fetch = osv({"GHSA-aaaa-bbbb-cccc": label("MODERATE"), "PYSEC-1": label("CRITICAL")})
    [(level, _)] = audit.python_findings(pip_json(vuln("PYSEC-1", "GHSA-aaaa-bbbb-cccc")), fetch)
    assert level == "MODERATE"


def test_another_records_label_is_used_when_there_is_no_github_one():
    fetch = osv({"PYSEC-1": label("LOW")})
    [(level, _)] = audit.python_findings(pip_json(vuln("PYSEC-1", "CVE-2026-1")), fetch)
    assert level == "LOW"


@pytest.mark.parametrize("records", [{}, {"GHSA-aaaa-bbbb-cccc": {"database_specific": {}}},
                                     {"GHSA-aaaa-bbbb-cccc": label("SEVERE")}])
def test_no_known_severity_counts_as_high(records):
    """Q2, fail closed: an advisory of unknown severity fails the scan."""
    [(level, line)] = audit.python_findings(pip_json(vuln("PYSEC-1", "GHSA-aaaa-bbbb-cccc")), osv(records))
    assert level == "HIGH" and line.endswith("[FAIL]")


def test_a_failed_lookup_stops_the_classification():
    fetch = osv({"GHSA-aaaa-bbbb-cccc": audit.AuditError("OSV lookup failed: HTTP 503")})
    with pytest.raises(audit.AuditError):
        audit.python_findings(pip_json(vuln("PYSEC-1", "GHSA-aaaa-bbbb-cccc")), fetch)


def test_an_advisory_listed_twice_is_counted_once():
    fetch = osv({"GHSA-aaaa-bbbb-cccc": label("HIGH")})
    data = pip_json(vuln("PYSEC-1", "GHSA-aaaa-bbbb-cccc"), vuln("PYSEC-1", "GHSA-aaaa-bbbb-cccc"))
    assert len(audit.python_findings(data, fetch)) == 1


def test_a_finding_with_no_fixed_version_still_fails():
    fetch = osv({"GHSA-aaaa-bbbb-cccc": label("CRITICAL")})
    [(level, line)] = audit.python_findings(pip_json(vuln("GHSA-aaaa-bbbb-cccc", fixed=())), fetch)
    assert level == "CRITICAL" and "fixed=unknown" in line and line.endswith("[FAIL]")


@pytest.mark.parametrize("data", [{}, [], {"dependencies": "x"}, {"dependencies": [3]},
                                  {"dependencies": [{"name": "pkg", "skip_reason": "could not resolve"}]}])
def test_malformed_or_incomplete_pip_audit_output_is_refused(data):
    with pytest.raises(audit.AuditError):
        audit.python_findings(data, osv({}))


@pytest.mark.parametrize("advisory_id", ["GHSA/../x", "a b", "", "x?y=1"])
def test_an_unexpected_advisory_id_is_never_put_in_a_url(advisory_id):
    with pytest.raises(audit.AuditError):
        audit.fetch_osv(advisory_id)


# -- npm --------------------------------------------------------------------------------------

LOCK = {"packages": {"node_modules/lodash": {"version": "4.17.20"}, "node_modules/semver": {"version": "6.3.1"}}}


def npm_json() -> dict[str, Any]:
    return {"vulnerabilities": {
        "lodash": {"nodes": ["node_modules/lodash"], "fixAvailable": {"name": "lodash", "version": "4.17.21"},
                   "via": [{"severity": "high", "url": "https://github.com/advisories/GHSA-35jh-r3h4-6jhm"}]},
        "semver": {"nodes": ["node_modules/semver"], "fixAvailable": True,
                   "via": [{"severity": "moderate", "url": "https://github.com/advisories/GHSA-rfgr-cjwv-66j6"}]},
        "wrapper": {"nodes": ["node_modules/wrapper"], "via": ["lodash"]},
    }}


def test_npm_findings_carry_the_installed_version_severity_and_fix():
    assert audit.npm_findings(npm_json(), LOCK) == [
        ("HIGH", "npm lodash 4.17.20  GHSA-35jh-r3h4-6jhm  severity=HIGH  fixed=4.17.21  [FAIL]"),
        ("MODERATE", "npm semver 6.3.1  GHSA-rfgr-cjwv-66j6  severity=MODERATE  fixed=unknown  [reported-only]"),
    ]


@pytest.mark.parametrize("data", [{"error": {"code": "ENOAUDIT"}}, {}, [], {"vulnerabilities": []}])
def test_an_npm_audit_error_or_malformed_output_is_refused(data):
    with pytest.raises(audit.AuditError):
        audit.npm_findings(data, LOCK)


# -- the report and the command line ------------------------------------------------------------

def test_the_report_ends_with_the_counts_by_severity():
    findings = [("CRITICAL", "a"), ("HIGH", "b"), ("MODERATE", "c"), ("MODERATE", "d"), ("LOW", "e")]
    assert audit.report(findings).splitlines() == ["a", "b", "c", "d", "e", "COUNTS 1 1 2 1"]
    assert audit.report([]) == "COUNTS 0 0 0 0"


def test_the_command_exits_2_on_unreadable_input(tmp_path: Path, capsys):
    bad = tmp_path / "audit.json"
    bad.write_text("not json")
    assert audit.main(["pip", str(bad)]) == 2
    assert audit.main(["npm", str(bad), str(bad)]) == 2
    assert audit.main(["pip", str(tmp_path / "absent.json")]) == 2
    assert audit.main(["what"]) == 2
    assert "COUNTS" not in capsys.readouterr().out


def test_the_npm_command_prints_findings_and_counts(tmp_path: Path, capsys):
    (tmp_path / "audit.json").write_text(json.dumps(npm_json()))
    (tmp_path / "lock.json").write_text(json.dumps(LOCK))
    assert audit.main(["npm", str(tmp_path / "audit.json"), str(tmp_path / "lock.json")]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "COUNTS 0 1 1 0"
