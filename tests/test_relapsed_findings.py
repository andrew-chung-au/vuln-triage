"""I-RESCAN and I-OWNER-ONCE: a fixed, then withdrawn finding that relapses (#294).

"Relapse": a re-scan finds a ``withdrawn`` finding whose status before the
withdrawal was ``fixed``, at least one of its advisories is live, and the installed
version is inside a live affected range. It reopens as in E7: ``open``, in a new
lifecycle, with one new owner notification if it is ``P1``
(``docs/specs.md`` § Finding statuses, E4 and E7; US-8).

The scans, advisories and KEV entries come from ``Repo`` in
``test_reinstated_findings.py``. Each package starts at 1.0.0 with one KEV-listed
advisory fixed in 2.0.1, so the first scan makes one ``P1`` finding and one job,
held because the asset has no owner yet.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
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
)
from test_ended_findings import FAILED, new_sink, recipients, set_job
from test_lifecycle import _advisory
from test_metrics_overdue import _isolated_reader_with_overdue_gauge, _read_overdue_points
from test_reinstated_findings import Repo, assert_nothing_sent, audit_count
from vulntriage.db.models import AuditEntry, Base, Finding, Lifecycle, NotificationJob
from vulntriage.ingest import scan as scan_mod
from vulntriage.observability import metrics

pytestmark = pytest.mark.sqlite_integration

FIRST_JOB_STATES = [SENT, OWNERLESS, EMAIL_MISSING, CONFIG_ERROR, PENDING, FAILED]


@pytest.fixture()
def factory(sqlite_engine) -> sessionmaker[Session]:  # type: ignore[no-untyped-def]
    Base.metadata.create_all(sqlite_engine)
    return sessionmaker(sqlite_engine, expire_on_commit=False)


# -- helpers ----------------------------------------------------------------


def lifecycles(factory: sessionmaker[Session], finding_id: int) -> list[dict[str, Any]]:
    with factory() as session:
        rows = session.scalars(
            select(Lifecycle).where(Lifecycle.finding_id == finding_id).order_by(Lifecycle.number)
        )
        return [
            {c.name: getattr(row, c.name) for c in Lifecycle.__table__.columns} for row in rows
        ]


def current_number(repo: Repo) -> int:
    finding = repo.finding()
    with repo.factory() as session:
        return session.get(Lifecycle, finding.current_lifecycle_id).number


def status_entries(factory: sessionmaker[Session], finding_id: int) -> list[dict[str, Any]]:
    with factory() as session:
        rows = session.scalars(
            select(AuditEntry)
            .where(AuditEntry.finding_id == finding_id, AuditEntry.field == "status")
            .order_by(AuditEntry.id)
        )
        return [
            {c.name: getattr(row, c.name) for c in AuditEntry.__table__.columns} for row in rows
        ]


def set_first_job(factory: sessionmaker[Session], repo: Repo, client: TestClient, state: str) -> int:
    """Put the first lifecycle's job in ``state``. ``sent`` means really sent to EMAIL."""
    job = repo.job()
    poll(factory, new_sink())  # the asset has no owner yet, so the job is held
    assert job_row(factory, job)["state"] == OWNERLESS
    if state == SENT:
        patch(client, repo.asset_id, ownerEmail=EMAIL)  # releases the held job
        sink = new_sink()
        assert poll(factory, sink) == 1 and recipients(sink) == [EMAIL]
    elif state == CONFIG_ERROR:
        set_job(factory, job, state=state, last_error_code="mail_config")
    elif state == FAILED:
        set_job(factory, job, state=state, last_error_code="send_failed", attempts=1)
    elif state != OWNERLESS:
        set_job(factory, job, state=state, last_error_code=state if state == EMAIL_MISSING else None)
    assert job_row(factory, job)["state"] == state
    return job


def fix_then_withdraw(repo: Repo) -> None:
    """``fixed`` by an upgrade, then the vulnerable version returns while withdrawn."""
    repo.versions["pkg"] = "2.0.1"
    repo.scan()
    assert repo.finding().status == "fixed"
    repo.withdraw()
    repo.versions["pkg"] = "1.0.0"
    repo.scan()
    assert repo.finding().status == "withdrawn"
    assert repo.finding().status_before_withdrawal == "fixed"


def relapse(repo: Repo) -> None:
    repo.reinstate()
    repo.scan()


def save_email(client: TestClient, repo: Repo) -> None:
    """Save the owner email while the finding is withdrawn (a no-op if already set)."""
    patch(client, repo.asset_id, ownerEmail=EMAIL)


def assert_new_job_sent_once(factory: sessionmaker[Session], repo: Repo, old: int | None) -> int:
    new = repo.job()
    assert new is not None and new != old
    sink = new_sink()
    assert poll(factory, sink) == 1
    assert poll(factory, sink) == 0
    assert recipients(sink) == [EMAIL]
    assert job_row(factory, new)["state"] == SENT
    return new


# -- the finding ------------------------------------------------------------


def test_a_relapsed_p1_finding_whose_job_was_sent_reopens_in_a_new_lifecycle(factory) -> None:  # type: ignore[no-untyped-def]
    """I-OWNER-ONCE: the owner is told that the vulnerability is back, once."""
    repo = Repo(factory)
    client = lead_client(factory)
    old = set_first_job(factory, repo, client, SENT)
    fix_then_withdraw(repo)

    relapse(repo)

    assert repo.finding().status == "open"
    assert current_number(repo) == 2
    assert_new_job_sent_once(factory, repo, old)
    assert job_count(factory) == 2


def test_the_api_shows_the_relapse(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    fix_then_withdraw(repo)
    url = f"/findings/{repo.finding().id}"
    withdrawn = client.get(url).json()
    assert (withdrawn["status"], withdrawn["statusBeforeWithdrawal"]) == ("withdrawn", "fixed")
    assert withdrawn["fixedAt"] is not None

    relapse(repo)

    body = client.get(url).json()
    assert body["status"] == "open"
    assert body["fixedAt"] is None
    assert body["statusBeforeWithdrawal"] is None


def test_the_relapse_adds_one_status_audit_entry(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    fix_then_withdraw(repo)
    fid = repo.finding().id
    before = status_entries(factory, fid)

    relapse(repo)

    after = status_entries(factory, fid)
    assert after[: len(before)] == before
    assert len(after) == len(before) + 1
    entry = after[-1]
    assert (entry["previous_value"], entry["new_value"]) == ("withdrawn", "open")
    assert (entry["actor"], entry["source"], entry["restores_entry_id"]) == ("re-scan", "OSV", None)


def test_first_detection_signals_and_the_first_lifecycle_are_unchanged(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    fix_then_withdraw(repo)
    before = repo.finding()
    first = lifecycles(factory, before.id)
    assert len(first) == 1

    started = dt.datetime.now(dt.UTC)
    relapse(repo)
    finished = dt.datetime.now(dt.UTC)

    after = repo.finding()
    assert after.first_detected_at == before.first_detected_at
    assert after.signals_changed == before.signals_changed
    rows = lifecycles(factory, after.id)
    assert rows[0] == first[0]
    assert [r["number"] for r in rows] == [1, 2]
    assert rows[1]["id"] == after.current_lifecycle_id
    assert started <= rows[1]["started_at"] <= finished


def test_an_acceptance_that_ended_with_the_fix_is_not_restored(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    url = f"/findings/{repo.finding().id}/risk-acceptance"
    assert client.post(url, json={"reason": "accepted for the pilot"}).status_code == 200
    assert repo.finding().status == "risk accepted"
    fix_then_withdraw(repo)

    relapse(repo)

    assert repo.finding().status == "open"
    assert current_number(repo) == 2
    assert status_entries(factory, repo.finding().id)[-1]["restores_entry_id"] is None


def test_one_of_two_merged_withdrawn_advisories_is_reinstated(factory) -> None:  # type: ignore[no-untyped-def]
    """E9: both advisories name the same CVE, so they make one finding."""
    repo = Repo(factory)
    repo.osv.set_advisory(_advisory("PYSEC-pkg", "pkg", "2.0.1", aliases=[repo.cves["pkg"]]))
    repo.scan()
    client = lead_client(factory)
    fix_then_withdraw(repo)
    save_email(client, repo)

    repo.reinstate("PYSEC-pkg")
    repo.scan()

    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Finding)) == 1
    assert repo.finding().status == "open"
    assert current_number(repo) == 2
    assert_new_job_sent_once(factory, repo, None)


# -- notifications ----------------------------------------------------------


@pytest.mark.parametrize("state", FIRST_JOB_STATES)
def test_a_p1_relapse_adds_one_job_and_sends_it_once(factory, state) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    old = set_first_job(factory, repo, client, state)
    fix_then_withdraw(repo)
    first = job_row(factory, old)
    save_email(client, repo)
    assert job_row(factory, old) == first  # saving the email while withdrawn

    relapse(repo)
    assert job_row(factory, old) == first  # the relapse

    assert repo.finding().tier == "P1"
    with factory() as session:
        jobs = session.scalars(select(NotificationJob).order_by(NotificationJob.id)).all()
    assert [j.lifecycle_id for j in jobs[1:]] == [repo.finding().current_lifecycle_id]
    assert len(jobs) == 2 and jobs[1].kind == "top tier"
    assert_new_job_sent_once(factory, repo, old)
    assert job_row(factory, old) == first  # later polls


@pytest.mark.parametrize("state", FIRST_JOB_STATES)
def test_a_relapse_below_p1_adds_no_job_until_it_enters_p1(factory, state) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    old = set_first_job(factory, repo, client, state)
    fix_then_withdraw(repo)
    save_email(client, repo)
    first = job_row(factory, old)

    repo.kev_listed = False
    relapse(repo)

    assert repo.finding().status == "open" and repo.finding().tier != "P1"
    assert job_count(factory) == 1
    assert_nothing_sent(factory)

    repo.kev_listed = True
    repo.scan()  # enters P1 later in the same lifecycle
    assert repo.finding().tier == "P1" and current_number(repo) == 2
    assert job_count(factory) == 2
    assert_new_job_sent_once(factory, repo, old)
    assert job_row(factory, old) == first


def test_with_no_owner_email_the_new_job_is_held_until_one_is_saved(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    old = repo.job()
    fix_then_withdraw(repo)
    first = job_row(factory, old)

    relapse(repo)

    new = repo.job()
    assert new is not None and new != old
    assert_nothing_sent(factory)
    assert job_row(factory, new)["state"] == OWNERLESS

    patch(client, repo.asset_id, ownerEmail=EMAIL)
    assert job_row(factory, old) == first
    assert_new_job_sent_once(factory, repo, old)
    assert job_row(factory, old) == first


def test_a_finding_with_no_job_in_its_first_lifecycle(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    with factory() as session:
        session.delete(session.get(NotificationJob, repo.job()))
        session.commit()
    fix_then_withdraw(repo)
    save_email(client, repo)

    relapse(repo)

    assert current_number(repo) == 2 and job_count(factory) == 1
    assert_new_job_sent_once(factory, repo, None)


# -- several withdrawals ----------------------------------------------------


def test_a_second_rescan_while_still_withdrawn_changes_nothing(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    fix_then_withdraw(repo)
    before = repo.finding()
    audits = audit_count(factory)

    repo.scan()

    after = repo.finding()
    assert (after.status, after.status_before_withdrawal) == ("withdrawn", "fixed")
    assert after.current_lifecycle_id == before.current_lifecycle_id
    assert audit_count(factory) == audits

    relapse(repo)
    assert [r["number"] for r in lifecycles(factory, after.id)] == [1, 2]


def test_a_later_withdrawal_and_reinstatement_resumes_the_new_lifecycle(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    fix_then_withdraw(repo)
    save_email(client, repo)
    relapse(repo)
    new = assert_new_job_sent_once(factory, repo, None)
    sent = job_row(factory, new)

    repo.withdraw()
    repo.scan()
    assert repo.finding().status_before_withdrawal == "open"
    relapse(repo)

    assert repo.finding().status == "open"
    assert [r["number"] for r in lifecycles(factory, repo.finding().id)] == [1, 2]
    assert_nothing_sent(factory)
    assert job_row(factory, new) == sent and job_count(factory) == 2


# -- the overdue metric -----------------------------------------------------


def test_only_the_new_lifecycles_unsent_job_has_a_series(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    old = set_first_job(factory, repo, client, PENDING)
    fix_then_withdraw(repo)
    save_email(client, repo)

    relapse(repo)

    new = repo.job()
    assert new is not None and new != old
    created = job_row(factory, new)["created_at"]
    assert job_row(factory, old)["state"] == PENDING
    assert overdue(factory, created + dt.timedelta(minutes=29)) == [0]
    assert overdue(factory, created + dt.timedelta(minutes=31)) == [1]


def test_the_overdue_new_job_wins_over_the_recently_sent_first_job(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    old = set_first_job(factory, repo, client, SENT)
    fix_then_withdraw(repo)
    relapse(repo)
    created = job_row(factory, repo.job())["created_at"]
    now = created + dt.timedelta(minutes=31)
    assert now - job_row(factory, old)["sent_at"] < dt.timedelta(hours=24)

    metrics.set_overdue_source(factory, now=lambda: now)
    reader, provider = _isolated_reader_with_overdue_gauge()
    try:
        points = _read_overdue_points(reader)
    finally:
        provider.shutdown()
        metrics.set_overdue_source(None)

    labels = {"finding_id": str(repo.finding().id), "tier": "P1"}
    assert [value for attrs, value in points if attrs == labels] == [1]


# -- unchanged behaviour ----------------------------------------------------


def test_reinstated_out_of_range_it_is_fixed_and_e7_reopens_it_later(factory) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    fix_then_withdraw(repo)
    fid = repo.finding().id

    repo.versions["pkg"] = "2.0.1"
    relapse(repo)

    assert repo.finding().status == "fixed"
    assert len(lifecycles(factory, fid)) == 1 and job_count(factory) == 1

    repo.versions["pkg"] = "1.0.0"
    repo.scan()  # E7
    assert repo.finding().status == "open"
    assert [r["number"] for r in lifecycles(factory, fid)] == [1, 2]


def test_a_relapse_that_fails_before_its_commit_changes_nothing(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    repo = Repo(factory)
    client = lead_client(factory)
    fix_then_withdraw(repo)
    save_email(client, repo)
    fid = repo.finding().id
    audits, jobs = audit_count(factory), job_count(factory)
    repo.reinstate()

    def fail(*args: Any) -> None:
        raise RuntimeError("fails after the status change, before the commit")

    with monkeypatch.context() as patched:
        patched.setattr(scan_mod, "status_for_result", fail)
        scan = repo.scan()

    assert scan.scan_status == "scan failed"
    assert repo.finding().status == "withdrawn"
    assert len(lifecycles(factory, fid)) == 1
    assert (audit_count(factory), job_count(factory)) == (audits, jobs)

    repo.scan()
    assert [r["number"] for r in lifecycles(factory, fid)] == [1, 2]
    assert_new_job_sent_once(factory, repo, None)
