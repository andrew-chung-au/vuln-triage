"""I-OWNER-ONCE: a re-scan that restores a withdrawn finding releases its held job (#285).

The owner's email is saved while the finding is ``withdrawn``, so the asset change
does not release the job (#281); the re-scan that restores the finding does. These
cases cover what that re-scan releases, what it leaves alone, and that the owner
gets one message per lifecycle. The two-connection cases are in
``test_reinstated_findings_race.py``.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session, sessionmaker

from test_asset_release import (
    CONFIG_ERROR,
    EMAIL,
    EMAIL_MISSING,
    OWNERLESS,
    PENDING,
    SENT,
    job_count,
    job_row,
    lead_client,
    overdue,
    patch,
    poll,
    seed_asset,
)
from test_ended_findings import CLAIMED, FAILED, new_sink, recipients, set_job
from test_ingest import FakeReader
from test_lifecycle import ProgrammableOsv, _advisory
from vulntriage.db.enums import ScanTrigger
from vulntriage.db.models import Asset, AuditEntry, Base, Finding, NotificationJob, Scan
from vulntriage.ingest import notifications
from vulntriage.ingest import scan as scan_mod
from vulntriage.ingest.osv import FeedUnavailable
from vulntriage.ingest.scan import enqueue_scan, run_pending_scans
from vulntriage.ingest.signals import EpssScore, KevCatalogue

pytestmark = pytest.mark.sqlite_integration


@pytest.fixture()
def factory(sqlite_engine) -> sessionmaker[Session]:  # type: ignore[no-untyped-def]
    Base.metadata.create_all(sqlite_engine)
    return sessionmaker(sqlite_engine, expire_on_commit=False)


# -- helpers ----------------------------------------------------------------


class Repo:
    """An exposed asset whose lockfile, advisories and KEV entries the test sets.

    Each package starts at 1.0.0 with one KEV-listed advisory fixed in 2.0.1, so
    the first scan makes one ``P1`` finding and one job per package. The object is
    also the scan's KEV and EPSS client.
    """

    def __init__(
        self, factory: sessionmaker[Session], *packages: str, name: str | None = None
    ) -> None:
        self.factory = factory
        self.osv = ProgrammableOsv()
        self.versions = {package: "1.0.0" for package in packages or ("pkg",)}
        self.kev_listed = True
        self.cves = {p: f"CVE-2024-{n}" for n, p in enumerate(self.versions, start=1)}
        for package, cve in self.cves.items():
            self.osv.set_advisory(_advisory(f"GHSA-{package}", package, "2.0.1", aliases=[cve]))
        self.asset_id = seed_asset(factory, name=name)
        self.scan()

    def fetch_catalogue(self) -> KevCatalogue:
        return KevCatalogue({cve: None for cve in self.cves.values()} if self.kev_listed else {})

    def fetch_scores(self, cve_ids: list[str]) -> dict[str, EpssScore]:
        return {}

    def withdraw(self, *osv_ids: str) -> None:
        for osv_id in osv_ids or tuple(self.osv.advisories):
            self.osv.advisories[osv_id]["withdrawn"] = "2024-02-01T00:00:00Z"

    def reinstate(self, *osv_ids: str) -> None:
        for osv_id in osv_ids or tuple(self.osv.advisories):
            self.osv.advisories[osv_id].pop("withdrawn", None)

    def reader(self) -> FakeReader:
        lines = [f"{package}=={version}" for package, version in self.versions.items()]
        return FakeReader({"requirements.txt": "\n".join(lines) + "\n"})

    def scan(
        self, *, reader: Any = None, osv: Any = None, kev: Any = None, epss: Any = None
    ) -> Scan:
        """Re-scan the asset; a client given here replaces the usual one."""
        with self.factory() as session:
            scan = enqueue_scan(session, session.get(Asset, self.asset_id), ScanTrigger.PERSON)
            session.commit()
        clients = (reader or self.reader(), osv or self.osv, kev or self, epss or self)
        assert run_pending_scans(self.factory, *clients) == 1
        with self.factory() as session:
            return session.get(Scan, scan.id)

    def finding(self, package: str = "pkg") -> Finding:
        with self.factory() as session:
            return session.scalar(
                select(Finding).where(
                    Finding.asset_id == self.asset_id, Finding.package == package
                )
            )

    def job(self, package: str = "pkg") -> int:
        """The id of the job of the finding's current lifecycle."""
        lifecycle_id = self.finding(package).current_lifecycle_id
        with self.factory() as session:
            return session.scalar(
                select(NotificationJob.id).where(NotificationJob.lifecycle_id == lifecycle_id)
            )


def held_then_withdrawn(
    factory: sessionmaker[Session],
    *,
    name: str | None = None,
    email: str | None = EMAIL,
    accepted: bool = False,
) -> tuple[Repo, TestClient, int]:
    """The job is held, the advisory is withdrawn, then ``email`` (if any) is saved."""
    repo = Repo(factory, name=name)
    client = lead_client(factory)
    poll(factory, new_sink())
    if accepted:
        url = f"/findings/{repo.finding().id}/risk-acceptance"
        assert client.post(url, json={"reason": "accepted for the pilot"}).status_code == 200
    repo.withdraw()
    repo.scan()
    job = repo.job()
    if email is not None:
        patch(client, repo.asset_id, ownerEmail=email)
    assert repo.finding().status == "withdrawn"
    assert job_row(factory, job)["state"] == (EMAIL_MISSING if name else OWNERLESS)
    return repo, client, job


def assert_sent_once(factory: sessionmaker[Session], job: int, *, jobs: int = 1) -> None:
    sink = new_sink()
    assert poll(factory, sink) == 1
    assert job_row(factory, job)["state"] == SENT
    assert poll(factory, sink) == 0
    assert recipients(sink) == [EMAIL]
    assert job_count(factory) == jobs


def assert_nothing_sent(factory: sessionmaker[Session]) -> None:
    sink = new_sink()
    assert poll(factory, sink) == 0 and sink.sent == []


def audit_count(factory: sessionmaker[Session]) -> int:
    with factory() as session:
        return session.scalar(select(func.count()).select_from(AuditEntry))


@contextmanager
def recorded_sql(factory: sessionmaker[Session]) -> Iterator[list[str]]:
    """Every statement executed on the engine, on one line and in upper case."""
    statements: list[str] = []

    def note(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
        statements.append(" ".join(statement.split()).upper())

    engine = factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", note)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", note)


# -- released ---------------------------------------------------------------


@pytest.mark.parametrize("name", [None, "Ada"], ids=["ownerless", "email-missing"])
@pytest.mark.parametrize("accepted", [False, True], ids=["open", "risk-accepted"])
def test_a_restored_findings_held_job_is_sent_once(factory, name, accepted) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory, name=name, accepted=accepted)

    repo.reinstate()
    repo.scan()

    assert repo.finding().status == ("risk accepted" if accepted else "open")
    assert_sent_once(factory, job)


def test_one_of_two_merged_advisories_is_reinstated(factory) -> None:  # type: ignore[no-untyped-def]
    """E9: both advisories name the same CVE, so they make one finding."""
    repo = Repo(factory)
    repo.osv.set_advisory(_advisory("PYSEC-pkg", "pkg", "2.0.1", aliases=[repo.cves["pkg"]]))
    repo.scan()
    client = lead_client(factory)
    poll(factory, new_sink())
    job = repo.job()
    repo.withdraw("GHSA-pkg")
    repo.scan()
    assert repo.finding().status == "open"  # one advisory is still live
    repo.withdraw("PYSEC-pkg")
    repo.scan()
    assert repo.finding().status == "withdrawn"
    patch(client, repo.asset_id, ownerEmail=EMAIL)

    repo.reinstate("PYSEC-pkg")
    repo.scan()

    assert repo.finding().status == "open"
    assert_sent_once(factory, job)


def test_a_finding_restored_below_p1_is_still_notified(factory) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)

    repo.kev_listed = False
    repo.reinstate()
    repo.scan()

    assert repo.finding().tier == "P3"
    assert job_row(factory, job)["tier"] == "P1"
    assert_sent_once(factory, job)


def test_a_finding_that_was_fixed_before_it_was_withdrawn(factory) -> None:  # type: ignore[no-untyped-def]
    """It relapses (#294): ``open`` in a new lifecycle, so only the new job is sent."""
    repo = Repo(factory)
    client = lead_client(factory)
    poll(factory, new_sink())
    job, lifecycle_id = repo.job(), repo.finding().current_lifecycle_id
    repo.versions["pkg"] = "2.0.1"
    repo.scan()
    assert repo.finding().status == "fixed"
    repo.withdraw()
    repo.scan()
    assert repo.finding().status == "withdrawn"
    patch(client, repo.asset_id, ownerEmail=EMAIL)
    before = job_row(factory, job)
    assert before["state"] == OWNERLESS

    repo.versions["pkg"] = "1.0.0"
    repo.reinstate()
    repo.scan()

    assert repo.finding().status == "open"
    assert repo.finding().current_lifecycle_id != lifecycle_id
    new = repo.job()
    assert new != job
    assert_sent_once(factory, new, jobs=2)
    assert job_row(factory, job) == before


def test_a_release_changes_only_state_error_code_and_release_time(factory) -> None:  # type: ignore[no-untyped-def]
    """The re-scan adds no job and sends nothing: the job waits for the next poll."""
    repo, _, job = held_then_withdrawn(factory)
    set_job(factory, job, attempts=2)
    before = job_row(factory, job)
    assert before["last_error_code"] == OWNERLESS and before["released_at"] is None
    audits = audit_count(factory)

    repo.reinstate()
    started = dt.datetime.now(dt.UTC)
    repo.scan()
    finished = dt.datetime.now(dt.UTC)

    after = job_row(factory, job)
    assert after == {
        **before,
        "state": PENDING,
        "last_error_code": None,
        "released_at": after["released_at"],
    }
    assert started <= after["released_at"] <= finished
    assert after["sent_at"] is None and job_count(factory) == 1
    assert audit_count(factory) == audits + 1  # the finding's status, not the release


def test_the_overdue_window_starts_at_the_release_not_at_the_scans_own_time(
    factory, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)
    scan_time = dt.datetime(2026, 3, 1, 9, 0, tzinfo=dt.UTC)
    clock = [scan_time]
    monkeypatch.setattr(scan_mod, "_now", lambda: clock[0])
    monkeypatch.setattr(notifications, "_now", lambda: clock[0])

    class SlowOsv(ProgrammableOsv):
        def query_batch(self, queries: list[Any]) -> list[list[Any]]:
            clock[0] += dt.timedelta(minutes=31)
            return super().query_batch(queries)

    slow = SlowOsv()
    slow.advisories = repo.osv.advisories
    repo.reinstate()
    scan = repo.scan(osv=slow)

    released = scan_time + dt.timedelta(minutes=31)
    assert scan.finished_at == scan_time
    assert job_row(factory, job)["released_at"] == released
    assert overdue(factory, released + dt.timedelta(minutes=29)) == [0]
    assert overdue(factory, released + dt.timedelta(minutes=31)) == [1]


def test_a_rescan_that_fails_before_its_commit_releases_nothing(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)
    before = job_row(factory, job)
    repo.reinstate()

    def fail(*args: Any) -> None:
        raise RuntimeError("fails after the release step, before the commit")

    with monkeypatch.context() as patched, recorded_sql(factory) as statements:
        patched.setattr(scan_mod, "status_for_result", fail)
        scan = repo.scan()

    assert [s for s in statements if s.startswith("UPDATE NOTIFICATION_JOBS")]  # it was released
    assert (scan.scan_status, scan.failure_reason) == ("scan failed", "internal error")
    assert repo.finding().status == "withdrawn"
    assert job_row(factory, job) == before
    assert_nothing_sent(factory)

    repo.scan()
    assert_sent_once(factory, job)


def test_a_restore_that_job_creation_rolls_back_releases_nothing(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """``create_top_tier_jobs`` rolls the session back when a job's key already exists."""
    repo, _, job = held_then_withdrawn(factory)
    before = job_row(factory, job)
    create_jobs = scan_mod.create_top_tier_jobs
    repo.reinstate()

    def create_then_roll_back(session: Session, asset_id: int) -> int:
        created = create_jobs(session, asset_id)
        assert session.scalar(select(Finding.status)) == "open"
        session.rollback()
        return created

    with monkeypatch.context() as patched:
        patched.setattr(scan_mod, "create_top_tier_jobs", create_then_roll_back)
        repo.scan()

    assert repo.finding().status == "withdrawn"
    assert job_row(factory, job) == before

    repo.scan()
    assert_sent_once(factory, job)


# -- not released -----------------------------------------------------------


@pytest.mark.parametrize("name", [None, "Ada"], ids=["ownerless", "name-only"])
def test_without_an_owner_email_the_job_stays_held_until_one_is_set(factory, name) -> None:  # type: ignore[no-untyped-def]
    repo, client, job = held_then_withdrawn(factory, name=name, email=None)
    before = job_row(factory, job)

    repo.reinstate()
    repo.scan()
    assert repo.finding().status == "open"
    assert job_row(factory, job) == before
    assert_nothing_sent(factory)

    patch(client, repo.asset_id, ownerEmail=EMAIL)
    assert_sent_once(factory, job)


def test_a_finding_reinstated_out_of_range_becomes_fixed(factory) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)
    before = job_row(factory, job)

    repo.versions["pkg"] = "2.0.1"
    repo.reinstate()
    repo.scan()

    assert repo.finding().status == "fixed"
    assert job_row(factory, job) == before
    assert_nothing_sent(factory)


def test_a_reopened_finding_sends_only_its_new_lifecycles_job(factory) -> None:  # type: ignore[no-untyped-def]
    """E7: ``fixed`` to ``open`` starts a new lifecycle; it is not a restore."""
    repo = Repo(factory)
    client = lead_client(factory)
    poll(factory, new_sink())
    old = repo.job()
    repo.versions["pkg"] = "2.0.1"
    repo.scan()
    patch(client, repo.asset_id, ownerEmail=EMAIL)
    before = job_row(factory, old)
    assert before["state"] == OWNERLESS

    repo.versions["pkg"] = "1.0.0"
    repo.scan()

    new = repo.job()
    assert repo.finding().status == "open" and new != old
    assert_sent_once(factory, new, jobs=2)
    assert job_row(factory, old) == before


@pytest.mark.parametrize("code", ["mail_config", "sender_not_verified"])
def test_a_configuration_error_hold_is_not_released(factory, code) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)
    set_job(factory, job, state=CONFIG_ERROR, last_error_code=code)
    before = job_row(factory, job)

    repo.reinstate()
    repo.scan()

    assert repo.finding().status == "open"
    assert job_row(factory, job) == before
    assert_nothing_sent(factory)


def test_a_finding_that_is_still_withdrawn_keeps_its_hold(factory) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)
    before = job_row(factory, job)

    repo.scan()

    assert repo.finding().status == "withdrawn"
    assert job_row(factory, job) == before
    assert_nothing_sent(factory)


def test_a_rescan_that_ends_feed_unavailable_releases_nothing(factory) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)
    before = job_row(factory, job)

    class DownOsv(ProgrammableOsv):
        def query_batch(self, queries: list[Any]) -> list[list[Any]]:
            raise FeedUnavailable("OSV is down")

    repo.reinstate()
    scan = repo.scan(osv=DownOsv())

    assert scan.failure_reason == "feed unavailable"
    assert repo.finding().status == "withdrawn"
    assert job_row(factory, job) == before
    assert_nothing_sent(factory)


def test_only_the_restored_findings_job_is_released(factory) -> None:  # type: ignore[no-untyped-def]
    """The asset's other finding stays ``open``, and another asset's job is not touched."""
    other = Repo(factory)
    repo = Repo(factory, "pkg", "still-open")
    poll(factory, new_sink())
    repo.withdraw("GHSA-pkg")
    repo.scan()
    with factory() as session:  # not through PATCH, which would release "still-open"
        for asset in session.scalars(select(Asset)):
            asset.owner_email = EMAIL
        session.commit()
    restored = repo.job("pkg")
    held = [repo.job("still-open"), other.job()]
    before = [job_row(factory, job) for job in held]
    assert [row["state"] for row in before] == [OWNERLESS, OWNERLESS]

    repo.reinstate("GHSA-pkg")
    repo.scan()

    assert repo.finding("pkg").status == repo.finding("still-open").status == "open"
    assert [job_row(factory, job) for job in held] == before
    assert_sent_once(factory, restored, jobs=3)


def test_a_signal_refresh_releases_nothing(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("N8N_API_TOKEN", "n8n-secret-token")
    repo, client, job = held_then_withdrawn(factory)
    before = job_row(factory, job)
    repo.reinstate()  # a refresh does not ask OSV, so it cannot see this

    n8n = TestClient(client.app, headers={"Authorization": "Bearer n8n-secret-token"})
    assert n8n.post("/signals/refresh").status_code == 202

    assert repo.finding().status == "withdrawn"
    assert job_row(factory, job) == before
    assert_nothing_sent(factory)


# -- one notification per lifecycle -----------------------------------------


@pytest.mark.parametrize("state", [PENDING, CLAIMED, FAILED, SENT])
def test_a_job_that_is_not_held_is_never_changed(factory, state) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)
    code = "send_failed" if state == FAILED else None
    set_job(factory, job, state=state, last_error_code=code)
    before = job_row(factory, job)

    repo.reinstate()
    repo.scan()

    assert repo.finding().status == "open"
    assert job_row(factory, job) == before


def test_a_job_sent_before_the_withdrawal_is_not_sent_again(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    patch(lead_client(factory), repo.asset_id, ownerEmail=EMAIL)
    job = repo.job()
    assert_sent_once(factory, job)
    before = job_row(factory, job)

    repo.withdraw()
    repo.scan()
    repo.reinstate()
    repo.scan()

    assert repo.finding().status == "open"
    assert_nothing_sent(factory)
    assert job_row(factory, job) == before


def test_a_released_and_sent_job_is_not_sent_after_another_reinstatement(factory) -> None:  # type: ignore[no-untyped-def]
    repo, _, job = held_then_withdrawn(factory)
    repo.reinstate()
    repo.scan()
    assert_sent_once(factory, job)
    before = job_row(factory, job)

    repo.withdraw()
    repo.scan()
    assert_nothing_sent(factory)
    repo.reinstate()
    repo.scan()

    assert repo.finding().status == "open"
    assert_nothing_sent(factory)
    assert job_row(factory, job) == before and job_count(factory) == 1


# -- the asset lock ---------------------------------------------------------


def test_the_asset_is_locked_only_when_a_finding_was_restored(factory) -> None:  # type: ignore[no-untyped-def]
    """The lock is an ``UPDATE`` of the asset's email; every scan also writes its scan time."""
    repo, _, _ = held_then_withdrawn(factory)
    lock, read, release = (
        "UPDATE ASSETS SET OWNER_EMAIL=",
        "SELECT ASSETS.OWNER_EMAIL FROM ASSETS",
        "UPDATE NOTIFICATION_JOBS",
    )

    def release_steps() -> list[str]:
        with recorded_sql(factory) as statements:
            repo.scan()
        assert [s for s in statements if s.startswith("UPDATE ASSETS") and "LAST_SCAN_AT=" in s]
        return [p for s in statements for p in (lock, read, release) if s.startswith(p)]

    assert release_steps() == []  # still withdrawn
    repo.reinstate()
    assert release_steps() == [lock, read, release]
    assert release_steps() == []  # already open
