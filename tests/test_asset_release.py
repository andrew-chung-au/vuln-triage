"""I-ASSET-UPDATE: an owner email releases an asset's held owner notifications (#281).

``PATCH /assets/{id}`` releases the asset's ``held: ownerless`` and ``held: owner
email missing`` jobs once the asset has an owner email, and the delivery worker's
next poll sends each of them once. These cases cover what is released, what is
not, the overdue timing after a release and the telemetry. The two-connection
cases are in ``test_asset_release_race.py`` and the migration is in
``test_migration_0003.py``.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from opentelemetry import trace
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from auth_helpers import CSRF, login_cookie, make_user
from test_notifications import (  # noqa: F401 - the last two are fixtures
    VERIFIED_SENDER,
    _only_job,
    _seed_p1_asset,
    _stub_clients,
    captured_counter,
    captured_spans,
)
from vulntriage.api import assets as assets_api
from vulntriage.api.security import COOKIE_NAME
from vulntriage.db.enums import NotificationState
from vulntriage.db.models import (
    Asset,
    AuditEntry,
    Base,
    Finding,
    Lifecycle,
    NotificationJob,
    Vulnerability,
)
from vulntriage.ingest.lifecycle import MatchState, apply_rescan
from vulntriage.ingest.notifications import create_top_tier_jobs
from vulntriage.ingest.scan import run_pending_scans
from vulntriage.mail.delivery import DeliveryWorker
from vulntriage.mail.transport import RecordingTransport
from vulntriage.main import create_app
from vulntriage.observability import metrics

pytestmark = pytest.mark.sqlite_integration

OWNERLESS = NotificationState.HELD_OWNERLESS.value
EMAIL_MISSING = NotificationState.HELD_OWNER_EMAIL_MISSING.value
CONFIG_ERROR = NotificationState.HELD_CONFIGURATION_ERROR.value
PENDING = NotificationState.PENDING.value
SENT = NotificationState.SENT.value

EMAIL = "new.owner@team.example"
LONG_AGO = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
TRACEPARENT = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"


@pytest.fixture()
def factory(sqlite_engine) -> sessionmaker[Session]:  # type: ignore[no-untyped-def]
    Base.metadata.create_all(sqlite_engine)
    return sessionmaker(sqlite_engine, expire_on_commit=False)


# -- helpers ----------------------------------------------------------------


def lead_client(factory: sessionmaker[Session]) -> TestClient:
    make_user(factory, username="lead", role="security lead", email="lead@example.com")
    client = TestClient(create_app(factory, reader=None, run_worker=False))
    client.cookies.set(COOKIE_NAME, login_cookie(client, "lead")[COOKIE_NAME])
    client.headers.update(CSRF)
    return client


def patch(client: TestClient, asset_id: int, **body: Any) -> None:
    response = client.patch(f"/assets/{asset_id}", json=body)
    assert response.status_code == 200, response.text


def seed_asset(
    factory: sessionmaker[Session], *, name: str | None = None, email: str | None = None
) -> int:
    with factory() as session:
        asset = Asset(
            name="svc", owner_name=name, owner_email=email, criticality="high",
            internet_facing=True, repository_url="https://github.com/o/r",
        )
        session.add(asset)
        session.commit()
        return asset.id


def seed_job(
    factory: sessionmaker[Session],
    asset_id: int,
    package: str = "pkg",
    *,
    state: str = OWNERLESS,
    code: str | None = None,
    status: str = "open",
    attempts: int = 0,
) -> int:
    """A finding with one lifecycle and one ``top tier`` job; returns the job id."""
    with factory() as session:
        key = f"GHSA-{asset_id}-{package}"
        vulnerability = Vulnerability(identity_key=key, cve_id=None)
        session.add(vulnerability)
        session.flush()
        finding = Finding(
            asset_id=asset_id, vulnerability_id=vulnerability.id, ecosystem="PyPI",
            package=package, status=status, tier="P1", rank_inputs={}, rank_reason="",
            first_detected_at=LONG_AGO,
        )
        session.add(finding)
        session.flush()
        lifecycle = Lifecycle(
            finding_id=finding.id, number=1, started_at=LONG_AGO, due_at=LONG_AGO,
            highest_tier="P1",
        )
        session.add(lifecycle)
        session.flush()
        finding.current_lifecycle_id = lifecycle.id
        job = NotificationJob(
            lifecycle_id=lifecycle.id, kind="top tier", recipient="owner", idempotency_key=key,
            state=state, last_error_code=code or (state if state.startswith("held") else None),
            attempts=attempts, traceparent=TRACEPARENT, tier="P1", created_at=LONG_AGO,
        )
        session.add(job)
        session.commit()
        return job.id


def job_row(factory: sessionmaker[Session], job_id: int) -> dict[str, Any]:
    with factory() as session:
        job = session.get(NotificationJob, job_id)
        return {c.name: getattr(job, c.name) for c in NotificationJob.__table__.columns}


def job_count(factory: sessionmaker[Session]) -> int:
    with factory() as session:
        return session.scalar(select(func.count()).select_from(NotificationJob))


def poll(factory: sessionmaker[Session], sink: Any) -> int:
    return DeliveryWorker(factory, transport=sink).deliver_pending()


def overdue(factory: sessionmaker[Session], now: dt.datetime) -> list[int]:
    with factory() as session:
        return [value for _, _, value in metrics.compute_overdue_series(session, now)]


class FailingOnce:
    """A transport whose first send fails; later messages are recorded."""

    verified_sender = VERIFIED_SENDER

    def __init__(self) -> None:
        self.sent: list[Any] = []
        self._failed = False

    def send(self, message: Any) -> None:
        if not self._failed:
            self._failed = True
            raise RuntimeError("smtp down")
        self.sent.append(message)


# -- the defect -------------------------------------------------------------


def test_owner_email_releases_an_ownerless_job_and_it_is_sent_once(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory, owner_name=None, owner_email=None)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    poll(factory, sink)
    assert _only_job(factory).state == OWNERLESS

    patch(client, asset_id, ownerEmail=EMAIL)
    poll(factory, sink)

    assert _only_job(factory).state == SENT
    assert [m.recipient for m in sink.sent] == [EMAIL]
    poll(factory, sink)
    assert len(sink.sent) == 1


# -- released ---------------------------------------------------------------


def test_owner_email_releases_a_name_only_owners_job(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory, owner_name="Ada", owner_email=None)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    poll(factory, sink)
    assert _only_job(factory).state == EMAIL_MISSING

    patch(client, asset_id, ownerEmail=EMAIL)
    poll(factory, sink)

    assert _only_job(factory).state == SENT
    assert [m.recipient for m in sink.sent] == [EMAIL]


def test_every_releasable_job_of_the_asset_and_no_other_assets(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    other_id = seed_asset(factory, email="other@team.example")
    mine = [
        seed_job(factory, asset_id, "a", state=OWNERLESS),
        seed_job(factory, asset_id, "b", state=EMAIL_MISSING),
        seed_job(factory, asset_id, "c", state=OWNERLESS, status="risk accepted"),
    ]
    other = seed_job(factory, other_id, "a", state=OWNERLESS)
    other_before = job_row(factory, other)

    patch(lead_client(factory), asset_id, ownerEmail=EMAIL)

    assert [job_row(factory, job)["state"] for job in mine] == [PENDING] * 3
    assert job_row(factory, other) == other_before

    sink = RecordingTransport(VERIFIED_SENDER)
    assert poll(factory, sink) == 3
    assert [m.recipient for m in sink.sent] == [EMAIL] * 3


def test_criticality_change_releases_a_held_job_when_the_asset_has_an_email(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory, email=EMAIL)
    job = seed_job(factory, asset_id, state=EMAIL_MISSING)

    patch(lead_client(factory), asset_id, criticality="low")

    assert job_row(factory, job)["state"] == PENDING


def test_a_release_changes_only_state_error_code_and_release_time(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    job = seed_job(factory, asset_id, attempts=2)
    before = job_row(factory, job)
    assert before["last_error_code"] == OWNERLESS and before["released_at"] is None

    started = dt.datetime.now(dt.UTC)
    patch(lead_client(factory), asset_id, ownerEmail=EMAIL)
    finished = dt.datetime.now(dt.UTC)

    after = job_row(factory, job)
    assert started <= after["released_at"] <= finished
    assert after == {
        **before,
        "state": PENDING,
        "last_error_code": None,
        "released_at": after["released_at"],
    }
    # The request adds no row and sends nothing: the job waits for the next poll.
    assert job_count(factory) == 1
    assert after["sent_at"] is None


def test_the_release_is_in_the_same_transaction_as_the_asset_change(
    factory, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    job = seed_job(factory, asset_id)
    before = job_row(factory, job)
    client = lead_client(factory)
    states_before_the_commit: list[str] = []

    def fail(asset: Asset, session: Session) -> None:
        states_before_the_commit.append(session.scalar(select(NotificationJob.state)))
        raise RuntimeError("fails after the release, before the commit")

    monkeypatch.setattr(assets_api, "asset_to_wire", fail)
    with pytest.raises(RuntimeError, match="before the commit"):
        client.patch(f"/assets/{asset_id}", json={"ownerEmail": EMAIL})

    assert states_before_the_commit == [PENDING]
    assert job_row(factory, job) == before
    with factory() as session:
        assert session.get(Asset, asset_id).owner_email is None
        assert session.scalar(select(func.count()).select_from(AuditEntry)) == 0


# -- not released -----------------------------------------------------------


@pytest.mark.parametrize(
    ("state", "code", "status"),
    [
        (CONFIG_ERROR, "sender_not_verified", "open"),
        (CONFIG_ERROR, "mail_config", "open"),
        (OWNERLESS, None, "fixed"),
        (OWNERLESS, None, "withdrawn"),
        (EMAIL_MISSING, None, "fixed"),
        (EMAIL_MISSING, None, "withdrawn"),
    ],
)
def test_jobs_that_stay_held(factory, state, code, status) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    job = seed_job(factory, asset_id, state=state, code=code, status=status)
    before = job_row(factory, job)

    patch(lead_client(factory), asset_id, ownerEmail=EMAIL)

    assert job_row(factory, job) == before
    sink = RecordingTransport(VERIFIED_SENDER)
    assert poll(factory, sink) == 0 and sink.sent == []


def test_after_a_reopen_only_the_new_lifecycles_job_is_released(factory) -> None:  # type: ignore[no-untyped-def]
    """E7: the finding is fixed and reopened while its first job is held."""
    asset_id = _seed_p1_asset(factory, owner_name=None, owner_email=None)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    poll(factory, sink)
    old = _only_job(factory)

    for in_range in (False, True):  # fixed, then reopened
        with factory() as session:
            finding = session.get(Finding, session.get(Lifecycle, old.lifecycle_id).finding_id)
            apply_rescan(session, finding, MatchState(in_range, False, None, []))
            create_top_tier_jobs(session, asset_id)
            session.commit()
    poll(factory, sink)
    with factory() as session:
        new_id = session.scalar(select(NotificationJob.id).where(NotificationJob.id != old.id))
        assert session.get(Lifecycle, old.lifecycle_id).ended_at is None
    assert job_row(factory, new_id)["state"] == OWNERLESS
    old_before = job_row(factory, old.id)

    patch(client, asset_id, ownerEmail=EMAIL)
    poll(factory, sink)

    assert job_row(factory, old.id) == old_before and old_before["state"] == OWNERLESS
    assert job_row(factory, new_id)["state"] == SENT
    assert [m.recipient for m in sink.sent] == [EMAIL]


def test_setting_only_the_name_or_clearing_the_email_releases_nothing(factory) -> None:  # type: ignore[no-untyped-def]
    client = lead_client(factory)
    ownerless = seed_asset(factory)
    held = seed_job(factory, ownerless)
    with_email = seed_asset(factory, name="Ada", email=EMAIL)
    still_held = seed_job(factory, with_email, state=EMAIL_MISSING)
    before = [job_row(factory, held), job_row(factory, still_held)]

    patch(client, ownerless, ownerName="Ada")
    patch(client, with_email, ownerEmail=None)

    assert [job_row(factory, held), job_row(factory, still_held)] == before


def test_unchanged_values_and_refused_requests_release_nothing(factory) -> None:  # type: ignore[no-untyped-def]
    """The asset has an email, so any real change would release its held job."""
    asset_id = seed_asset(factory, name="Ada", email=EMAIL)
    job = seed_job(factory, asset_id)
    before = job_row(factory, job)
    lead = lead_client(factory)
    make_user(factory, username="owner", role="asset owner", email=EMAIL)
    url = f"/assets/{asset_id}"
    change = {"criticality": "low"}

    same = {
        "ownerName": "Ada", "ownerEmail": EMAIL, "criticality": "high", "internetFacing": True,
    }
    assert lead.patch(url, json=same).status_code == 200

    app = lead.app
    assert TestClient(app).patch(url, json=change, headers=CSRF).status_code == 401
    owner = TestClient(app, headers=CSRF)
    owner.cookies.set(COOKIE_NAME, login_cookie(owner, "owner")[COOKIE_NAME])
    assert owner.patch(url, json=change).status_code == 403
    assert lead.patch(url, json=change, headers={"X-Requested-With": "no"}).status_code == 403
    assert lead.patch("/assets/999999", json=change).status_code == 404
    for bad in ({}, {**change, "extra": 1}, {**change, "ownerEmail": "not-an-email"}):
        assert lead.patch(url, json=bad).status_code == 422

    assert job_row(factory, job) == before
    # The same change from a lead does release it, so the checks above can fail.
    patch(lead, asset_id, **change)
    assert job_row(factory, job)["state"] == PENDING


# -- exactly one notification per lifecycle ---------------------------------


def test_two_email_changes_before_a_poll_send_one_message_to_the_latest(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    seed_job(factory, asset_id)
    client = lead_client(factory)

    patch(client, asset_id, ownerEmail="first@team.example")
    patch(client, asset_id, ownerEmail="second@team.example")

    sink = RecordingTransport(VERIFIED_SENDER)
    poll(factory, sink)
    poll(factory, sink)
    assert [m.recipient for m in sink.sent] == ["second@team.example"]


def test_nothing_more_is_sent_after_the_job_is_sent(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("N8N_API_TOKEN", "n8n-secret-token")
    asset_id = _seed_p1_asset(factory, owner_name=None, owner_email=None)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    poll(factory, sink)
    patch(client, asset_id, ownerEmail=EMAIL)
    poll(factory, sink)
    sent = job_row(factory, _only_job(factory).id)
    assert sent["state"] == SENT

    patch(client, asset_id, ownerEmail="later@team.example")
    assert client.post(f"/assets/{asset_id}/rescan").status_code == 202
    reader, osv, kev, epss = _stub_clients()
    assert run_pending_scans(factory, reader, osv, kev, epss) == 1
    refresh = TestClient(client.app).post(
        "/signals/refresh", headers={"Authorization": "Bearer n8n-secret-token"}
    )
    assert refresh.status_code == 202
    poll(factory, sink)

    assert [m.recipient for m in sink.sent] == [EMAIL]
    assert job_count(factory) == 1
    assert job_row(factory, sent["id"]) == sent


@pytest.mark.parametrize("state", ["pending", "claimed", "failed", "sent"])
def test_a_job_that_is_not_held_is_never_changed(factory, state) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    code = "send_failed" if state == "failed" else None
    job = seed_job(factory, asset_id, state=state, code=code, attempts=1)
    before = job_row(factory, job)

    patch(lead_client(factory), asset_id, ownerEmail=EMAIL)

    assert job_row(factory, job) == before


# -- overdue timing and telemetry -------------------------------------------


@pytest.mark.parametrize("state", ["pending", "claimed"])
def test_overdue_counts_from_the_release(factory, state) -> None:  # type: ignore[no-untyped-def]
    """The job was created and held far longer ago than the 30-minute window."""
    asset_id = seed_asset(factory)
    job = seed_job(factory, asset_id)
    patch(lead_client(factory), asset_id, ownerEmail=EMAIL)
    released = job_row(factory, job)["released_at"]
    with factory() as session:
        session.get(NotificationJob, job).state = state
        session.commit()

    assert overdue(factory, released + dt.timedelta(minutes=29)) == [0]
    assert overdue(factory, released + dt.timedelta(minutes=31)) == [1]


def test_the_latest_release_counts_and_a_job_held_again_has_no_series(
    factory, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    job = seed_job(factory, asset_id)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    first = dt.datetime(2026, 3, 1, 9, 0, tzinfo=dt.UTC)
    second = first + dt.timedelta(hours=2)

    monkeypatch.setattr(assets_api, "_now", lambda: first)
    patch(client, asset_id, ownerEmail=EMAIL)
    assert job_row(factory, job)["released_at"] == first

    patch(client, asset_id, ownerEmail=None)
    poll(factory, sink)
    assert job_row(factory, job)["state"] == OWNERLESS
    assert overdue(factory, second) == []

    monkeypatch.setattr(assets_api, "_now", lambda: second)
    patch(client, asset_id, ownerEmail=EMAIL)
    assert job_row(factory, job)["released_at"] == second
    assert overdue(factory, second + dt.timedelta(minutes=29)) == [0]
    assert overdue(factory, second + dt.timedelta(minutes=31)) == [1]
    assert poll(factory, sink) == 1 and len(sink.sent) == 1


def test_email_cleared_and_set_before_a_poll_keeps_the_release_time(
    factory, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    job = seed_job(factory, asset_id)
    client = lead_client(factory)
    first = dt.datetime(2026, 3, 1, 9, 0, tzinfo=dt.UTC)
    monkeypatch.setattr(assets_api, "_now", lambda: first)
    patch(client, asset_id, ownerEmail=EMAIL)

    monkeypatch.setattr(assets_api, "_now", lambda: first + dt.timedelta(minutes=5))
    patch(client, asset_id, ownerEmail=None)
    patch(client, asset_id, ownerEmail=EMAIL)

    row = job_row(factory, job)
    assert (row["state"], row["released_at"]) == (PENDING, first)


def test_a_released_job_that_fails_reads_one_then_retries(factory) -> None:  # type: ignore[no-untyped-def]
    asset_id = seed_asset(factory)
    job = seed_job(factory, asset_id)
    patch(lead_client(factory), asset_id, ownerEmail=EMAIL)
    released = job_row(factory, job)["released_at"]
    flaky = FailingOnce()

    assert poll(factory, flaky) == 0
    row = job_row(factory, job)
    assert (row["state"], row["released_at"]) == ("failed", released)
    assert overdue(factory, released) == [1]

    assert poll(factory, flaky) == 1
    row = job_row(factory, job)
    assert (row["state"], row["released_at"]) == (SENT, released)
    assert overdue(factory, row["sent_at"]) == [0]
    assert [m.recipient for m in flaky.sent] == [EMAIL]


def test_the_later_delivery_is_counted_and_joins_the_jobs_original_trace(
    factory, captured_spans, captured_counter  # noqa: F811 - pytest fixtures
) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory, owner_name=None, owner_email=None)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    poll(factory, sink)
    patch(client, asset_id, ownerEmail=EMAIL)
    poll(factory, sink)

    trace_id, parent_id = _only_job(factory).traceparent.split("-")[1:3]
    spans = [s for s in captured_spans() if s.name == "notification.deliver"]
    assert [s.attributes.get("vt.outcome") for s in spans] == ["held", "sent"]
    for span in spans:
        assert trace.format_trace_id(span.context.trace_id) == trace_id
        assert trace.format_span_id(span.parent.span_id) == parent_id
    counts = {attrs["vt.outcome"]: value for attrs, value in captured_counter()}
    assert counts == {"held": 1, "sent": 1}


# -- limits -----------------------------------------------------------------


def test_the_release_time_is_in_no_api_response(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("RESPONDER_API_TOKEN", "responder-secret-token")
    asset_id = seed_asset(factory)
    job = seed_job(factory, asset_id)
    client = lead_client(factory)
    patched = client.patch(f"/assets/{asset_id}", json={"ownerEmail": EMAIL})
    with factory() as session:
        finding_id = session.scalar(select(Finding.id))

    bearer = {"Authorization": "Bearer responder-secret-token"}
    responder = TestClient(client.app, headers=bearer)
    jobs = responder.get(f"/responder/notification-jobs?findingId={finding_id}")
    assert [(j["id"], j["state"], j["lastErrorCode"]) for j in jobs.json()] == [
        (str(job), PENDING, None)
    ]
    assert set(jobs.json()[0]) == {
        "id", "kind", "state", "createdAt", "findingId", "traceparent", "attempts",
        "lastErrorCode",
    }
    responses = [
        patched, jobs,
        responder.get(f"/responder/findings/{finding_id}"),
        client.get("/assets"), client.get(f"/assets/{asset_id}"),
        client.get("/findings"), client.get(f"/findings/{finding_id}"),
    ]
    for response in responses:
        assert response.status_code == 200
        assert "released" not in response.text.lower()
