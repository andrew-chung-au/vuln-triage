#!/usr/bin/env python3
"""Turn pip-audit and npm audit JSON into findings with a severity (issue #140).

Used by ``ci/security-scan.sh``. It prints one line per finding:

    <ecosystem> <package> <version>  <advisory>  severity=<LEVEL>  fixed=<versions>  [FAIL|reported-only]

then a last line ``COUNTS <critical> <high> <moderate> <low>``. HIGH and CRITICAL
are ``FAIL``; MODERATE and LOW are ``reported-only``. It exits 0 when it could read
everything, and 2 when the input is malformed or a lookup fails (fail closed).

Python (``pip <pip-audit json>``): pip-audit 2.10.1 JSON carries no severity, so each
finding's advisory and its aliases are looked up in OSV (``https://api.osv.dev/v1/vulns/<id>``,
public, no key; human decision Q1, #140). The GitHub-reviewed record's
``database_specific.severity`` label wins; otherwise any record's label. An advisory
with no label is treated as HIGH (Q2, fail closed). A lookup that fails stops the scan.
VERIFY: OSV serves GHSA records with ``database_specific.severity`` set to LOW,
MODERATE, HIGH or CRITICAL.

npm (``npm <npm audit --json> <package-lock.json>``): npm audit already gives each
advisory's severity; the installed version is read from the lockfile.

Standard library only: no new dependency.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from typing import Any

OSV_URL = "https://api.osv.dev/v1/vulns/{id}"
LEVELS = ("CRITICAL", "HIGH", "MODERATE", "LOW")
FAILING = {"CRITICAL", "HIGH"}
_ALIASES = {"MEDIUM": "MODERATE", "INFO": "LOW", "NONE": "LOW"}


class AuditError(Exception):
    """The input could not be read, or a severity lookup failed: the scan must fail."""


def normalise(label: Any) -> str | None:
    if not isinstance(label, str) or not label.strip():
        return None
    up = label.strip().upper()
    up = _ALIASES.get(up, up)
    return up if up in LEVELS else None


def fetch_osv(advisory_id: str) -> dict[str, Any] | None:
    """The OSV record for one id; None if OSV does not know it. Any other error raises."""
    safe = "".join(c for c in advisory_id if c.isalnum() or c in "-_.:")
    if safe != advisory_id or not safe:
        raise AuditError(f"refusing an unexpected advisory id: {advisory_id!r}")
    try:
        with urllib.request.urlopen(OSV_URL.format(id=safe), timeout=30) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise AuditError(f"OSV lookup of {advisory_id} failed: HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise AuditError(f"OSV lookup of {advisory_id} failed: {type(exc).__name__}") from None


def python_severity(ids: Iterable[str], fetch: Callable[[str], dict[str, Any] | None]) -> str:
    """The severity of one finding from its advisory id and aliases (Q2: unknown is HIGH)."""
    reviewed: str | None = None
    other: str | None = None
    for advisory_id in ids:
        record = fetch(advisory_id)
        if not record:
            continue
        label = normalise((record.get("database_specific") or {}).get("severity"))
        if label is None:
            continue
        if advisory_id.startswith("GHSA-") and reviewed is None:
            reviewed = label
        elif other is None:
            other = label
    return reviewed or other or "HIGH"


def _line(ecosystem: str, name: str, version: str, advisory: str, level: str, fixed: str) -> str:
    mark = "FAIL" if level in FAILING else "reported-only"
    return f"{ecosystem} {name} {version}  {advisory}  severity={level}  fixed={fixed or 'unknown'}  [{mark}]"


def python_findings(data: Any, fetch: Callable[[str], dict[str, Any] | None]) -> list[tuple[str, str]]:
    """``(level, line)`` for each finding in pip-audit JSON."""
    deps = data.get("dependencies") if isinstance(data, dict) else None
    if not isinstance(deps, list):
        raise AuditError("pip-audit JSON has no 'dependencies' list")
    out: list[tuple[str, str]] = []
    for dep in deps:
        if not isinstance(dep, dict):
            raise AuditError("pip-audit JSON has a malformed dependency")
        if dep.get("skip_reason"):
            raise AuditError(f"pip-audit skipped {dep.get('name')}: {dep['skip_reason']}")
        seen: set[str] = set()
        for vuln in dep.get("vulns") or []:
            advisory = vuln.get("id")
            if not isinstance(advisory, str) or advisory in seen:
                continue  # pip-audit can list the same advisory twice
            seen.add(advisory)
            aliases = [a for a in vuln.get("aliases") or [] if isinstance(a, str)]
            # The GitHub record first, so its reviewed label is the one used.
            ids = sorted({advisory, *aliases}, key=lambda i: (not i.startswith("GHSA-"), i))
            level = python_severity(ids, fetch)
            fixed = ", ".join(vuln.get("fix_versions") or [])
            shown = next((i for i in ids if i.startswith("GHSA-")), advisory)
            label = shown if shown == advisory else f"{shown} ({advisory})"
            out.append((level, _line("PyPI", str(dep.get("name")), str(dep.get("version")), label, level, fixed)))
    return out


def _lock_version(lock: dict[str, Any], node: str) -> str:
    entry = (lock.get("packages") or {}).get(node) or {}
    return str(entry.get("version") or "?")


def npm_findings(data: Any, lock: dict[str, Any]) -> list[tuple[str, str]]:
    """``(level, line)`` for each advisory in ``npm audit --json`` output."""
    if not isinstance(data, dict):
        raise AuditError("npm audit JSON is not an object")
    if "error" in data:
        error = data["error"] if isinstance(data["error"], dict) else {}
        raise AuditError(f"npm audit failed: {error.get('code') or error.get('summary') or 'error'}")
    vulns = data.get("vulnerabilities")
    if not isinstance(vulns, dict):
        raise AuditError("npm audit JSON has no 'vulnerabilities' object")
    out: list[tuple[str, str]] = []
    for name, vuln in sorted(vulns.items()):
        nodes = vuln.get("nodes") or []
        version = _lock_version(lock, nodes[0]) if nodes else "?"
        fix = vuln.get("fixAvailable")
        fixed = fix.get("version", "") if isinstance(fix, dict) and fix.get("name") == name else ""
        for via in vuln.get("via") or []:
            if not isinstance(via, dict):
                continue  # a package that is vulnerable only through another one
            level = normalise(via.get("severity")) or "HIGH"
            url = str(via.get("url") or "")
            advisory = url.rsplit("/", 1)[-1] if url else str(via.get("source") or "?")
            out.append((level, _line("npm", name, version, advisory, level, fixed)))
    return out


def report(findings: list[tuple[str, str]]) -> str:
    counts = {level: 0 for level in LEVELS}
    lines = []
    for level, line in findings:
        counts[level] += 1
        lines.append(line)
    lines.append("COUNTS " + " ".join(str(counts[level]) for level in LEVELS))
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    try:
        if len(argv) == 2 and argv[0] == "pip":
            with open(argv[1], encoding="utf-8") as handle:
                findings = python_findings(json.load(handle), fetch_osv)
        elif len(argv) == 3 and argv[0] == "npm":
            with open(argv[1], encoding="utf-8") as handle:
                data = json.load(handle)
            with open(argv[2], encoding="utf-8") as handle:
                findings = npm_findings(data, json.load(handle))
        else:
            print("usage: security_audit.py pip <json> | npm <json> <package-lock.json>", file=sys.stderr)
            return 2
    except (AuditError, OSError, ValueError) as exc:
        print(f"security_audit: {exc}", file=sys.stderr)
        return 2
    print(report(findings))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
