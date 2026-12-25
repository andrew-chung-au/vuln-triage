"""I-OWNER-ONCE and A-FIRE: the unsent job of a finding that has ended (#287).

A job is *current* when its finding is ``open`` or ``risk accepted`` and the job's
lifecycle is the finding's current one. A job that is not current is not sent,
held, counted or overdue, and keeps its stored state, so a reinstated finding's
job is sent at the next poll. The findings here come from real scans of the
recorded repository; ``rescan`` changes only OSV's answer. The two-connection
cases are in ``test_ended_findings_race.py``.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from test_asset_release import (
    EMAIL,
    OWNERLESS,
    PENDING,
    SENT,
    FailingOnce,
    job_count,
    job_row,
    lead_client,
    overdue,
    patch,
    poll,
)
from test_notifications import (  # noqa: F401 - the captured_* names are fixtures
    VERIFIED_SENDER,
    _deliver_logs,
    _only_job,
    _seed_p1_asset,
    _stub_clients,
    captured_counter,
    captured_logs,
    captured_spans,
)
from vulntriage.db.enums import ScanTrigger
from vulntriage.db.models import Asset, Base, Finding, Lifecycle, NotificationJob
from vulntriage.ingest.scan import enqueue_scan, run_pending_scans
from vulntriage.mail.transport import RecordingTransport

pytestmark = pytest.mark.sqlite_integration

FAILED = "failed"
CLAIMED = "claimed"
OLD_EMAIL = "owner@team.example"  # the owner _seed_p1_asset registers by default

ENDED = pytest.mark.parametrize("ended", ["withdrawn", "fixed"])


@pytest.fixture()
def factory(sqlite_engine) -> sessionmaker[Session]:  # type: ignore[no-untyped-def]
    Base.metadata.create_all(sqlite_engine)
    return sessionmaker(sqlite_engine, expire_on_commit=False)


# -- helpers ----------------------------------------------------------------


class _OsvAnswer:
    """The recorded OSV data, but every advisory is withdrawn or matches nothing."""

    def __init__(self, recorded: Any, answer: str) -> None:
        self._recorded = recorded
        self._answer = answer

    def query_batch(self, queries: list[Any]) -> list[list[Any]]:
        if self._answer == "fixed":
            return [[] for _ in queries]
        return self._recorded.query_batch(queries)

    def get_vuln(self, osv_id: str) -> dict[str, Any]:
        advisory = self._recorded.get_vuln(osv_id)
        if self._answer == "withdrawn":
            return {**advisory, "withdrawn": "2026-01-01T00:00:00Z"}
        return advisory


def rescan(factory: sessionmaker[Session], asset_id: int, expected: str) -> None:
    """Re-scan the asset; ``expected`` (withdrawn, fixed or open) sets OSV's answer."""
    with factory() as session:
        enqueue_scan(session, session.get(Asset, asset_id), ScanTrigger.PERSON)
        session.commit()
    reader, osv, kev, epss = _stub_clients()
    assert run_pending_scans(factory, reader, _OsvAnswer(osv, expected), kev, epss) == 1
    assert notified_finding(factory).status == expected


def notified_finding(factory: sessionmaker[Session]) -> Finding:
    """The finding of the first job."""
    with factory() as session:
        return session.scalar(
            select(Finding)
            .join(Lifecycle, Lifecycle.finding_id == Finding.id)
            .join(NotificationJob, NotificationJob.lifecycle_id == Lifecycle.id)
            .order_by(NotificationJob.id)
        )


def set_job(factory: sessionmaker[Session], job_id: int, **values: Any) -> None:
    with factory() as session:
        job = session.get(NotificationJob, job_id)
        for name, value in values.items():
            setattr(job, name, value)
        session.commit()


def new_sink() -> RecordingTransport:
    return RecordingTransport(VERIFIED_SENDER)


def recipients(sink: Any) -> list[str]:
    return [message.recipient for message in sink.sent]


# -- not sent ---------------------------------------------------------------


@ENDED
def test_a_failed_job_is_not_retried_after_its_finding_ends(factory, ended) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    mail = FailingOnce()
    poll(factory, mail)
    job = _only_job(factory)
    assert job.state == FAILED

    rescan(factory, asset_id, ended)
    sent = poll(factory, mail)  # mail works again

    assert recipients(mail) == [] and sent == 0


@ENDED
def test_a_pending_job_is_not_sent_after_its_finding_ends(factory, ended) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    rescan(factory, asset_id, ended)

    sink = new_sink()
    assert poll(factory, sink) == 0 and sink.sent == []


@ENDED
def test_a_job_released_from_a_hold_is_not_sent_after_its_finding_ends(
    factory, ended
) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory, owner_name=None, owner_email=None)
    client = lead_client(factory)
    sink = new_sink()
    poll(factory, sink)
    job = _only_job(factory)
    assert job.state == OWNERLESS
    patch(client, asset_id, ownerEmail=EMAIL)
    released = job_row(factory, job.id)
    assert released["state"] == PENDING and released["released_at"] is not None

    rescan(factory, asset_id, ended)

    assert poll(factory, sink) == 0 and sink.sent == []
    assert job_row(factory, job.id) == released


@pytest.mark.parametrize("first_state", [PENDING, FAILED])
@pytest.mark.parametrize("reopens_in_p1", [True, False], ids=["P1", "lower-tier"])
def test_after_a_reopen_the_old_lifecycles_job_is_not_sent(
    factory, first_state, reopens_in_p1
) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    old = _only_job(factory)
    set_job(factory, old.id, state=first_state)
    before = job_row(factory, old.id)
    client = lead_client(factory)

    rescan(factory, asset_id, "fixed")
    if not reopens_in_p1:
        patch(client, asset_id, internetFacing=False)
    rescan(factory, asset_id, "open")
    finding = notified_finding(factory)
    assert (finding.tier == "P1") is reopens_in_p1
    assert finding.current_lifecycle_id != old.lifecycle_id

    sink = new_sink()
    poll(factory, sink)
    poll(factory, sink)

    assert job_row(factory, old.id) == before
    if reopens_in_p1:
        assert recipients(sink) == [OLD_EMAIL]
        with factory() as session:
            new = session.scalar(select(NotificationJob).where(NotificationJob.id != old.id))
        assert (new.state, new.lifecycle_id) == (SENT, finding.current_lifecycle_id)
    else:
        assert sink.sent == [] and job_count(factory) == 1


@pytest.mark.parametrize("owner_email", [OLD_EMAIL, None], ids=["email", "no-email"])
@pytest.mark.parametrize("state", [PENDING, FAILED])
@ENDED
def test_polling_a_job_that_is_not_current_changes_and_records_nothing(
    factory, captured_spans, captured_logs, captured_counter,  # noqa: F811 - pytest fixtures
    ended, state, owner_email,
) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory, owner_email=owner_email)
    job = _only_job(factory)
    code = "send_failed" if state == FAILED else None
    set_job(factory, job.id, state=state, last_error_code=code)
    before = job_row(factory, job.id)
    rescan(factory, asset_id, ended)

    sink = new_sink()
    poll(factory, sink)
    poll(factory, sink)

    assert sink.sent == []
    assert job_row(factory, job.id) == before
    assert [s for s in captured_spans() if s.name == "notification.deliver"] == []
    assert _deliver_logs(captured_logs()) == []
    assert captured_counter() == []


@pytest.mark.parametrize("owner_name", [None, "Ada"], ids=["ownerless", "name-only"])
def test_without_an_owner_email_the_job_stays_pending_and_is_sent_after_reinstatement(
    factory, owner_name
) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory, owner_name=owner_name, owner_email=None)
    client = lead_client(factory)
    job = _only_job(factory)
    sink = new_sink()

    rescan(factory, asset_id, "withdrawn")
    poll(factory, sink)
    assert job_row(factory, job.id)["state"] == PENDING  # not held

    patch(client, asset_id, ownerEmail=EMAIL)
    rescan(factory, asset_id, "open")
    poll(factory, sink)
    poll(factory, sink)

    assert recipients(sink) == [EMAIL]
    assert job_row(factory, job.id)["state"] == SENT and job_count(factory) == 1


# -- still sent -------------------------------------------------------------


@pytest.mark.parametrize("state", [PENDING, FAILED])
def test_a_reinstated_findings_job_is_sent_once(factory, state) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    job = _only_job(factory)
    set_job(factory, job.id, state=state)
    sink = new_sink()
    rescan(factory, asset_id, "withdrawn")
    poll(factory, sink)
    assert sink.sent == []

    rescan(factory, asset_id, "open")
    assert poll(factory, sink) == 1
    assert poll(factory, sink) == 0

    assert recipients(sink) == [OLD_EMAIL]
    assert job_row(factory, job.id)["state"] == SENT and job_count(factory) == 1


def test_a_job_already_sent_is_not_sent_again_after_reinstatement(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    sink = new_sink()
    poll(factory, sink)
    sent = job_row(factory, _only_job(factory).id)

    for status in ("withdrawn", "open"):
        rescan(factory, asset_id, status)
        poll(factory, sink)

    assert recipients(sink) == [OLD_EMAIL]
    assert job_row(factory, sent["id"]) == sent and job_count(factory) == 1


@pytest.mark.parametrize("case", ["open, no longer P1", "risk accepted"])
def test_these_findings_are_still_notified(factory, case) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    if case == "risk accepted":
        with factory() as session:
            session.get(Finding, notified_finding(factory).id).status = "risk accepted"
            session.commit()
    else:
        patch(lead_client(factory), asset_id, internetFacing=False)
        finding = notified_finding(factory)
        assert finding.status == "open" and finding.tier != "P1"

    sink = new_sink()
    assert poll(factory, sink) == 1
    assert recipients(sink) == [OLD_EMAIL]


# -- A-FIRE: the overdue metric ---------------------------------------------


@ENDED
@pytest.mark.parametrize("state", [PENDING, CLAIMED, FAILED])
def test_a_job_that_is_not_current_has_no_overdue_series(factory, ended, state) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    job = _only_job(factory)
    set_job(factory, job.id, state=state)
    later = job_row(factory, job.id)["created_at"] + dt.timedelta(minutes=31)
    assert overdue(factory, later) == [1]

    rescan(factory, asset_id, ended)

    assert overdue(factory, later) == []


@ENDED
def test_a_sent_jobs_series_does_not_change_when_its_finding_ends(factory, ended) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    poll(factory, new_sink())
    sent_at = job_row(factory, _only_job(factory).id)["sent_at"]

    rescan(factory, asset_id, ended)

    assert overdue(factory, sent_at + dt.timedelta(hours=23)) == [0]
    assert overdue(factory, sent_at + dt.timedelta(hours=25)) == []


def test_after_a_reopen_only_the_new_lifecycles_job_has_a_series(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    old = _only_job(factory)
    set_job(factory, old.id, state=FAILED)
    rescan(factory, asset_id, "fixed")
    rescan(factory, asset_id, "open")
    with factory() as session:
        new = session.scalar(select(NotificationJob).where(NotificationJob.id != old.id))

    assert overdue(factory, new.created_at) == [0]
    assert overdue(factory, new.created_at + dt.timedelta(minutes=31)) == [1]


def test_a_reinstated_findings_failed_job_reads_one_until_it_is_sent(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    job = _only_job(factory)
    set_job(factory, job.id, state=FAILED)
    rescan(factory, asset_id, "withdrawn")
    rescan(factory, asset_id, "open")

    assert overdue(factory, job.created_at) == [1]
    poll(factory, new_sink())
    assert overdue(factory, job_row(factory, job.id)["sent_at"]) == [0]


@pytest.mark.parametrize("released", [False, True], ids=["never-released", "released"])
def test_a_reinstated_findings_pending_job_keeps_its_time(factory, released) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory)
    job = _only_job(factory)
    since = job.created_at
    if released:
        since += dt.timedelta(hours=2)
        set_job(factory, job.id, released_at=since)
    rescan(factory, asset_id, "withdrawn")
    assert overdue(factory, since + dt.timedelta(minutes=31)) == []
    rescan(factory, asset_id, "open")

    assert overdue(factory, since + dt.timedelta(minutes=29)) == [0]
    assert overdue(factory, since + dt.timedelta(minutes=31)) == [1]
    poll(factory, new_sink())
    assert overdue(factory, job_row(factory, job.id)["sent_at"]) == [0]


# -- limits -----------------------------------------------------------------


@ENDED
def test_the_responder_still_reads_a_job_that_is_not_current(
    factory, monkeypatch, ended
) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("RESPONDER_API_TOKEN", "responder-secret-token")
    asset_id = _seed_p1_asset(factory)
    poll(factory, FailingOnce())
    job = _only_job(factory)
    rescan(factory, asset_id, ended)
    poll(factory, new_sink())

    client = TestClient(
        lead_client(factory).app, headers={"Authorization": "Bearer responder-secret-token"}
    )
    finding_id = notified_finding(factory).id
    response = client.get(f"/responder/notification-jobs?findingId={finding_id}")

    assert response.status_code == 200, response.text
    assert [(j["id"], j["state"], j["attempts"], j["lastErrorCode"]) for j in response.json()] == [
        (str(job.id), FAILED, 1, "send_failed")
    ]
