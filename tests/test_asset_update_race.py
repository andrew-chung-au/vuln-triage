"""I-ASSET-UPDATE: two ``PATCH /assets/{id}`` requests that overlap, and a scan that
commits during one (#293).

"Overlap": the second request has read the asset before the first commits, and
commits after it. The result must be the same as running them one after the other:
the stored values, both responses, the audit entries and the finding's rank.

As in ``test_asset_release_race.py``, the requests run on two real connections to
one database: Postgres when ``VT_TEST_DATABASE_URL`` is set, else a SQLite file. A
request that may wait for the other runs in its own thread, and every wait has a
timeout that fails the test.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, update
from sqlalchemy.orm import Session, sessionmaker

from auth_helpers import CSRF, login_cookie, make_user
from test_asset_release import (
    EMAIL,
    EMAIL_MISSING,
    PENDING,
    SENT,
    job_row,
    lead_client,
    seed_asset,
    seed_job,
)
from test_asset_release_race import GRACE, OLD_EMAIL, Side, _wait, factory  # noqa: F401
from test_ingest import FakeReader
from test_notifications import VERIFIED_SENDER
from test_reinstated_findings import Repo
from vulntriage.api import assets as assets_api
from vulntriage.api.security import COOKIE_NAME
from vulntriage.db.models import Asset, AuditEntry, Finding
from vulntriage.ingest.ranking import rank_asset
from vulntriage.mail.delivery import DeliveryWorker
from vulntriage.mail.transport import RecordingTransport

pytestmark = pytest.mark.sqlite_integration

SCAN_FIELDS = ("scanStatus", "scanFailureReason", "lastScanAt", "lastCommitSha", "scanWarnings")


# -- helpers ----------------------------------------------------------------


def kev_asset(factory: sessionmaker[Session]) -> Repo:  # noqa: F811
    """An asset that is not exposed, owned by Ada at OLD_EMAIL, with one KEV-listed
    finding, so the finding is ``P2`` and becomes ``P1`` if the asset is ``critical``."""
    repo = Repo(factory)
    with factory() as session:
        session.execute(
            update(Asset)
            .where(Asset.id == repo.asset_id)
            .values(internet_facing=False, owner_name="Ada", owner_email=OLD_EMAIL)
        )
        session.commit()
    repo.scan()
    assert repo.finding().tier == "P2"
    return repo


def second_client(first: TestClient) -> TestClient:
    return TestClient(first.app, headers=CSRF, cookies=first.cookies)


def overlap(
    monkeypatch: pytest.MonkeyPatch,
    asset_id: int,
    first: tuple[TestClient, dict[str, Any]],
    second: tuple[TestClient, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The second request reads the asset, then waits until the first has committed.

    Returns both responses' bodies; both must be ``200``.
    """
    has_read, may_continue = threading.Event(), threading.Event()
    apply_update = assets_api._apply_update
    calls: list[int] = []

    def pause_the_second(session: Session, asset: Asset, provided: Any, user: Any) -> bool:
        calls.append(1)
        if len(calls) == 1:  # the second request is started first
            has_read.set()
            _wait(may_continue)
        return apply_update(session, asset, provided, user)

    monkeypatch.setattr(assets_api, "_apply_update", pause_the_second)
    responses: dict[str, Any] = {}

    def send(name: str, client: TestClient, body: dict[str, Any]) -> None:
        responses[name] = client.patch(f"/assets/{asset_id}", json=body)

    second_side = Side(lambda: send("second", *second))
    try:
        _wait(has_read)
        Side(lambda: send("first", *first)).finish()
    finally:
        may_continue.set()
    second_side.finish()
    monkeypatch.setattr(assets_api, "_apply_update", apply_update)

    for name in ("first", "second"):
        assert responses[name].status_code == 200, (name, responses[name].text)
    return responses["first"].json(), responses["second"].json()


def asset_changes(factory: sessionmaker[Session], asset_id: int) -> list[tuple[str, Any, Any]]:  # noqa: F811
    with factory() as session:
        rows = session.scalars(
            select(AuditEntry).where(AuditEntry.asset_id == asset_id).order_by(AuditEntry.id)
        )
        return [(r.field, r.previous_value, r.new_value) for r in rows]


def stored(factory: sessionmaker[Session], asset_id: int) -> Asset:  # noqa: F811
    with factory() as session:
        return session.get(Asset, asset_id)


def assert_rank_is_current(factory: sessionmaker[Session], repo: Repo, tier: str) -> None:  # noqa: F811
    """The finding has ``tier``, and ranking the asset again changes nothing."""
    before = repo.finding()
    assert before.tier == tier
    with factory() as session:
        rank_asset(session, repo.asset_id)
        again = session.scalar(select(Finding).where(Finding.id == before.id))
        assert (again.tier, again.rank_inputs, again.rank_reason) == (
            before.tier, before.rank_inputs, before.rank_reason,
        )
        session.rollback()


# -- two overlapping changes -------------------------------------------------


def overlap_at_the_asset_write(
    factory: sessionmaker[Session],  # noqa: F811
    asset_id: int,
    first: tuple[TestClient, dict[str, Any]],
    second: tuple[TestClient, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The second request stops just before its first ``UPDATE assets``, until the
    first has committed.

    A criticality or exposure change reads the asset again after the rank lock
    (#292), so ``overlap``, which stops it before that, cannot show a stale copy. Here
    it has taken the rank lock and read the asset; the first request must not need
    the rank lock, or it would wait for the second on Postgres.
    """
    engine = factory.kw["bind"]
    stopped, resume = threading.Event(), threading.Event()
    responses: dict[str, Any] = {}

    def note(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
        if not stopped.is_set() and " ".join(statement.split()).upper().startswith("UPDATE ASSETS"):
            stopped.set()  # only the second request runs until it has stopped
            _wait(resume)

    def send(name: str, client: TestClient, body: dict[str, Any]) -> None:
        responses[name] = client.patch(f"/assets/{asset_id}", json=body)

    event.listen(engine, "before_cursor_execute", note)
    try:
        second_side = Side(lambda: send("second", *second))
        try:
            _wait(stopped)
            Side(lambda: send("first", *first)).finish()
        finally:
            resume.set()
        second_side.finish()
    finally:
        event.remove(engine, "before_cursor_execute", note)

    for name in ("first", "second"):
        assert responses[name].status_code == 200, (name, responses[name].text)
    return responses["first"].json(), responses["second"].json()


def test_clear_the_email_then_lower_criticality(factory) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Row 1: the second response shows the cleared email and the new criticality."""
    repo = kev_asset(factory)
    client = lead_client(factory)

    first, second = overlap_at_the_asset_write(
        factory, repo.asset_id,
        (client, {"ownerEmail": None}), (second_client(client), {"criticality": "low"}),
    )

    assert (first["ownerEmail"], first["criticality"]) == (None, "high")
    assert (second["ownerEmail"], second["criticality"]) == (None, "low")
    asset = stored(factory, repo.asset_id)
    assert (asset.owner_email, asset.criticality) == (None, "low")
    assert asset_changes(factory, repo.asset_id) == [
        ("ownerEmail", OLD_EMAIL, ""), ("criticality", "high", "low"),
    ]
    assert_rank_is_current(factory, repo, "P2")


def test_change_the_email_then_clear_it(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Row 2: the second audit entry starts from the first request's email."""
    repo = kev_asset(factory)
    client = lead_client(factory)

    first, second = overlap(
        monkeypatch, repo.asset_id,
        (client, {"ownerEmail": EMAIL}), (second_client(client), {"ownerEmail": None}),
    )

    assert (first["ownerEmail"], second["ownerEmail"]) == (EMAIL, None)
    assert stored(factory, repo.asset_id).owner_email is None
    assert asset_changes(factory, repo.asset_id) == [
        ("ownerEmail", OLD_EMAIL, EMAIL), ("ownerEmail", EMAIL, ""),
    ]
    assert_rank_is_current(factory, repo, "P2")


def test_change_the_email_then_set_the_old_one_again(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Row 3: the second change is not lost."""
    repo = kev_asset(factory)
    client = lead_client(factory)

    first, second = overlap(
        monkeypatch, repo.asset_id,
        (client, {"ownerEmail": EMAIL}), (second_client(client), {"ownerEmail": OLD_EMAIL}),
    )

    assert (first["ownerEmail"], second["ownerEmail"]) == (EMAIL, OLD_EMAIL)
    assert stored(factory, repo.asset_id).owner_email == OLD_EMAIL
    assert asset_changes(factory, repo.asset_id) == [
        ("ownerEmail", OLD_EMAIL, EMAIL), ("ownerEmail", EMAIL, OLD_EMAIL),
    ]
    assert_rank_is_current(factory, repo, "P2")


@pytest.mark.parametrize(
    ("body", "change"),
    [
        ({"ownerEmail": EMAIL}, ("ownerEmail", OLD_EMAIL, EMAIL)),
        ({"criticality": "critical"}, ("criticality", "high", "critical")),
        ({"internetFacing": True}, ("internetFacing", "False", "True")),
    ],
    ids=["owner-email", "criticality", "internet-facing"],
)
def test_the_same_change_twice_writes_one_audit_entry(factory, monkeypatch, body, change) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Row 4: the second request finds the value already stored."""
    repo = kev_asset(factory)
    client = lead_client(factory)

    first, second = overlap(
        monkeypatch, repo.asset_id, (client, body), (second_client(client), body),
    )

    (key, value), = body.items()
    assert first[key] == second[key] == value
    assert asset_changes(factory, repo.asset_id) == [change]
    assert_rank_is_current(factory, repo, "P2" if key == "ownerEmail" else "P1")


def test_raise_criticality_then_change_only_the_owner_name(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Row 5: the finding of the now critical asset is ranked ``P1``."""
    repo = kev_asset(factory)
    client = lead_client(factory)

    first, second = overlap(
        monkeypatch, repo.asset_id,
        (client, {"criticality": "critical"}), (second_client(client), {"ownerName": "Bea"}),
    )

    assert (first["criticality"], first["ownerName"]) == ("critical", "Ada")
    assert (second["criticality"], second["ownerName"]) == ("critical", "Bea")
    asset = stored(factory, repo.asset_id)
    assert (asset.criticality, asset.owner_name) == ("critical", "Bea")
    assert asset_changes(factory, repo.asset_id) == [
        ("criticality", "high", "critical"), ("ownerName", "Ada", "Bea"),
    ]
    assert_rank_is_current(factory, repo, "P1")


def test_clear_the_email_then_set_the_old_one_again_sends_once(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """The old email is stored again, and the held notification is sent once to it."""
    asset_id = seed_asset(factory, name="Ada", email=OLD_EMAIL)
    job = seed_job(factory, asset_id, state=EMAIL_MISSING)
    client = lead_client(factory)

    first, second = overlap(
        monkeypatch, asset_id,
        (client, {"ownerEmail": None}), (second_client(client), {"ownerEmail": OLD_EMAIL}),
    )

    assert (first["ownerEmail"], second["ownerEmail"]) == (None, OLD_EMAIL)
    assert stored(factory, asset_id).owner_email == OLD_EMAIL
    assert asset_changes(factory, asset_id) == [
        ("ownerEmail", OLD_EMAIL, ""), ("ownerEmail", None, OLD_EMAIL),
    ]
    assert job_row(factory, job)["state"] == PENDING
    sink = RecordingTransport(VERIFIED_SENDER)
    worker = DeliveryWorker(factory, transport=sink)
    worker.deliver_pending()
    worker.deliver_pending()
    assert job_row(factory, job)["state"] == SENT
    assert [m.recipient for m in sink.sent] == [OLD_EMAIL]


def test_a_change_that_waits_for_the_first_to_commit(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """The first has written and not committed; the second waits, then starts from its result."""
    repo = kev_asset(factory)
    client = lead_client(factory)
    written, commit = threading.Event(), threading.Event()
    release = assets_api._release_held_jobs

    def release_then_pause(session: Session, asset: Asset) -> None:
        release(session, asset)
        if not written.is_set():
            written.set()
            _wait(commit)

    monkeypatch.setattr(assets_api, "_release_held_jobs", release_then_pause)
    responses: dict[str, Any] = {}

    def send(name: str, c: TestClient, body: dict[str, Any]) -> None:
        responses[name] = c.patch(f"/assets/{repo.asset_id}", json=body)

    first = Side(lambda: send("first", client, {"ownerEmail": EMAIL}))
    try:
        _wait(written)
        second = Side(lambda: send("second", second_client(client), {"criticality": "low"}))
        second.join(GRACE)
        assert second.is_alive(), "the second change must wait for the first to commit"
    finally:
        commit.set()
    first.finish()
    second.finish()

    assert [responses[n].status_code for n in ("first", "second")] == [200, 200]
    assert responses["second"].json()["ownerEmail"] == EMAIL
    assert asset_changes(factory, repo.asset_id) == [
        ("ownerEmail", OLD_EMAIL, EMAIL), ("criticality", "high", "low"),
    ]


# -- a scan that finishes during a change -----------------------------------


class NewCommitReader(FakeReader):
    """A later commit whose lockfile has a line the scan cannot read as a pin."""

    def resolve_commit(self, owner: str, repo: str) -> str | None:
        return "f" * 40


def test_a_scan_that_commits_during_a_change_is_in_the_response(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    repo = Repo(factory)
    client = lead_client(factory)
    before = client.get(f"/assets/{repo.asset_id}").json()
    apply_update = assets_api._apply_update
    reader = NewCommitReader({"requirements.txt": "pkg==2.0.1\nother\n"})

    def scan_then_apply(session: Session, asset: Asset, provided: Any, user: Any) -> bool:
        Side(lambda: repo.scan(reader=reader)).finish()
        return apply_update(session, asset, provided, user)

    monkeypatch.setattr(assets_api, "_apply_update", scan_then_apply)
    response = client.patch(f"/assets/{repo.asset_id}", json={"ownerName": "Bea"})
    monkeypatch.setattr(assets_api, "_apply_update", apply_update)

    assert response.status_code == 200
    body = response.json()
    after = client.get(f"/assets/{repo.asset_id}").json()
    assert {k: body[k] for k in SCAN_FIELDS} == {k: after[k] for k in SCAN_FIELDS}
    for key in ("scanStatus", "lastScanAt", "lastCommitSha", "scanWarnings"):
        assert body[key] != before[key], key
    assert body["lastCommitSha"] == "f" * 40 and body["scanWarnings"]
    assert body["ownerName"] == after["ownerName"] == "Bea"


# -- unchanged behaviour ----------------------------------------------------


def test_setting_only_stored_values_changes_nothing(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    repo = kev_asset(factory)
    client = lead_client(factory)
    job = repo.job()
    calls: list[str] = []
    monkeypatch.setattr(assets_api, "rank_asset", lambda *a: calls.append("rank"))
    monkeypatch.setattr(assets_api, "_release_held_jobs", lambda *a: calls.append("release"))
    job_before, finding_before = job_row(factory, job), repo.finding()

    response = client.patch(
        f"/assets/{repo.asset_id}",
        json={"ownerName": "Ada", "ownerEmail": OLD_EMAIL, "criticality": "high", "internetFacing": False},
    )

    assert response.status_code == 200
    assert asset_changes(factory, repo.asset_id) == []
    assert calls == []
    assert job_row(factory, job) == job_before
    assert repo.finding().tier == finding_before.tier


def test_refused_requests_keep_their_order_and_take_no_lock(factory) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """401, CSRF 403, 404, role 403, 422: nothing changes, and no asset row is written or locked."""
    repo = kev_asset(factory)
    lead = lead_client(factory)
    make_user(factory, username="owner", role="asset owner", email=OLD_EMAIL)
    owner = TestClient(lead.app, headers=CSRF)
    owner.cookies.set(COOKIE_NAME, login_cookie(owner, "owner")[COOKIE_NAME])
    no_csrf = TestClient(lead.app, cookies=lead.cookies)
    anonymous = TestClient(lead.app, headers=CSRF)
    url = f"/assets/{repo.asset_id}"
    cases = [
        (anonymous, url, {"ownerEmail": EMAIL}, 401),
        (anonymous, "/assets/999999", {}, 401),
        (no_csrf, url, {"ownerEmail": EMAIL}, 403),
        (no_csrf, "/assets/999999", {"ownerEmail": EMAIL}, 403),  # CSRF before 404
        (lead, "/assets/999999", {"ownerEmail": EMAIL}, 404),
        (owner, "/assets/999999", {}, 404),  # 404 before the role check
        (owner, url, {"ownerEmail": EMAIL}, 403),
        (owner, url, {}, 403),  # the role check before validation
        (lead, url, {}, 422),
        (lead, url, {"name": "renamed"}, 422),
        (lead, url, {"ownerEmail": "not an email"}, 422),
    ]
    engine = factory.kw["bind"]
    statements: list[str] = []

    def note(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
        statements.append(" ".join(statement.split()).upper())

    before = stored(factory, repo.asset_id)
    for client, path, body, code in cases:
        statements.clear()
        event.listen(engine, "before_cursor_execute", note)
        try:
            response = client.patch(path, json=body)
        finally:
            event.remove(engine, "before_cursor_execute", note)
        assert response.status_code == code, (path, body, response.text)
        locks = [s for s in statements if s.startswith("UPDATE ASSETS") or "FOR UPDATE" in s]
        assert locks == [], (path, body, locks)

    after = stored(factory, repo.asset_id)
    columns = [c.name for c in Asset.__table__.columns]
    assert {c: getattr(after, c) for c in columns} == {c: getattr(before, c) for c in columns}
    assert asset_changes(factory, repo.asset_id) == []
