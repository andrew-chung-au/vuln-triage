"""I-ASSET-UPDATE: an owner email saved while the worker is holding the job (#281),
and two asset changes at once (#287).

``PATCH /assets/{id}`` and the delivery worker run here on two real connections
to one database: Postgres when ``VT_TEST_DATABASE_URL`` is set, else a SQLite
file (the shared harness's in-memory SQLite has a single connection). A side that
may wait for the other runs in its own thread, and every wait has a timeout.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from auth_helpers import CSRF
from test_asset_release import (
    EMAIL,
    EMAIL_MISSING,
    OWNERLESS,
    PENDING,
    SENT,
    job_count,
    job_row,
    lead_client,
    patch,
    seed_asset,
    seed_job,
)
from test_notifications import VERIFIED_SENDER
from vulntriage.api import assets as assets_api
from vulntriage.db.models import Asset, Base
from vulntriage.db.session import create_db_engine
from vulntriage.mail import delivery
from vulntriage.mail.delivery import DeliveryWorker
from vulntriage.mail.transport import RecordingTransport

pytestmark = pytest.mark.sqlite_integration

TIMEOUT = 10.0
# How long one side is given to finish while the other holds its lock. A side
# that is really waiting is still running after it. Below SQLite's 5 s lock wait.
GRACE = 0.5


@pytest.fixture()
def factory(db_engine: Engine, tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    own_engine = None
    engine = db_engine
    if engine.dialect.name == "sqlite":
        engine = own_engine = create_db_engine(f"sqlite:///{tmp_path / 'race.db'}")
    Base.metadata.create_all(engine)
    try:
        yield sessionmaker(engine, expire_on_commit=False)
    finally:
        if own_engine is not None:
            own_engine.dispose()


class Side(threading.Thread):
    """One side of the race; ``finish`` re-raises whatever it raised."""

    def __init__(self, work: Callable[[], Any]) -> None:
        super().__init__(daemon=True)
        self._work = work
        self._error: BaseException | None = None
        self.start()

    def run(self) -> None:
        try:
            self._work()
        except BaseException as exc:  # noqa: BLE001 - re-raised in finish()
            self._error = exc

    def finish(self) -> None:
        self.join(TIMEOUT)
        assert not self.is_alive(), "timed out: the two sides are blocking each other"
        if self._error is not None:
            raise self._error


def _wait(signal: threading.Event) -> None:
    assert signal.wait(TIMEOUT), "timed out waiting for the other side"


def _held_owner_case(factory: sessionmaker[Session], owner_name: str | None) -> tuple[int, int]:
    asset_id = seed_asset(factory, name=owner_name)
    return asset_id, seed_job(factory, asset_id, state=PENDING)


def _assert_sent_exactly_once(
    factory: sessionmaker[Session], worker: DeliveryWorker, sink: RecordingTransport, job: int
) -> None:
    worker.deliver_pending()
    worker.deliver_pending()
    row = job_row(factory, job)
    assert row["state"] == SENT, row["state"]
    assert [m.recipient for m in sink.sent] == [EMAIL]
    assert job_count(factory) == 1


OWNERS = pytest.mark.parametrize("owner_name", [None, "Ada"], ids=["ownerless", "name-only"])


@OWNERS
def test_email_committed_between_the_owner_read_and_the_hold(factory, owner_name) -> None:  # type: ignore[no-untyped-def]
    """Order 1: the worker has decided to hold, then the email is committed."""
    asset_id, job = _held_owner_case(factory, owner_name)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    worker = DeliveryWorker(factory, transport=sink)
    read_owner = worker._hold_reason
    decisions: list[Any] = []

    def decide(asset: Asset) -> Any:
        reason = read_owner(asset)
        decisions.append(reason)
        if len(decisions) == 1:
            Side(lambda: patch(client, asset_id, ownerEmail=EMAIL)).finish()
        return reason

    worker._hold_reason = decide  # type: ignore[method-assign]
    Side(worker.deliver_pending).finish()

    assert decisions[0] is not None, "the worker must have read an owner without an email"
    assert job_row(factory, job)["state"] == PENDING  # it was never held
    _assert_sent_exactly_once(factory, worker, sink, job)


@OWNERS
def test_email_change_past_its_release_step_but_not_committed(
    factory, monkeypatch, owner_name
) -> None:  # type: ignore[no-untyped-def]
    """Order 2: the release found nothing to release, then the worker holds."""
    asset_id, job = _held_owner_case(factory, owner_name)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    worker = DeliveryWorker(factory, transport=sink)
    released, commit, writing = threading.Event(), threading.Event(), threading.Event()
    release = assets_api._release_held_jobs

    def release_then_pause(session: Session, asset: Asset) -> None:
        release(session, asset)
        released.set()
        _wait(commit)

    monkeypatch.setattr(assets_api, "_release_held_jobs", release_then_pause)
    change = Side(lambda: patch(client, asset_id, ownerEmail=EMAIL))
    try:
        _wait(released)

        # From here only the worker writes: note its first statement that locks.
        def note_write(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
            sql = " ".join(statement.split()).upper()
            if not sql.startswith("SELECT") or " FOR UPDATE" in sql:
                writing.set()

        engine = factory.kw["bind"]
        event.listen(engine, "before_cursor_execute", note_write)
        try:
            polling = Side(worker.deliver_pending)
            _wait(writing)
            polling.join(GRACE)  # let it finish, unless it is waiting for the change
        finally:
            event.remove(engine, "before_cursor_execute", note_write)
    finally:
        commit.set()
    change.finish()
    polling.finish()

    _assert_sent_exactly_once(factory, worker, sink, job)


@OWNERS
def test_email_change_that_arrives_while_the_hold_is_not_committed(
    factory, monkeypatch, owner_name
) -> None:  # type: ignore[no-untyped-def]
    """The other side of order 2: the change waits for the hold and releases it."""
    asset_id, job = _held_owner_case(factory, owner_name)
    client = lead_client(factory)
    sink = RecordingTransport(VERIFIED_SENDER)
    worker = DeliveryWorker(factory, transport=sink)
    held, commit = threading.Event(), threading.Event()
    emit_held = delivery._emit_held

    def emit_then_pause(*args: Any) -> None:
        emit_held(*args)
        held.set()
        _wait(commit)

    monkeypatch.setattr(delivery, "_emit_held", emit_then_pause)
    polling = Side(worker.deliver_pending)
    try:
        _wait(held)
        change = Side(lambda: patch(client, asset_id, ownerEmail=EMAIL))
        change.join(GRACE)
    finally:
        commit.set()
    polling.finish()
    change.finish()

    row = job_row(factory, job)
    assert row["state"] == PENDING and row["released_at"] is not None
    _assert_sent_exactly_once(factory, worker, sink, job)


OLD_EMAIL = "old.owner@team.example"


@pytest.mark.parametrize(
    ("first", "second", "final_email", "state_after_both", "state_after_polls", "messages"),
    [
        ({"ownerEmail": EMAIL}, {"ownerEmail": None}, None, PENDING, EMAIL_MISSING, []),
        ({"ownerEmail": None}, {"ownerEmail": EMAIL}, EMAIL, PENDING, SENT, [EMAIL]),
        ({"ownerEmail": None}, {"criticality": "low"}, None, EMAIL_MISSING, EMAIL_MISSING, []),
    ],
    ids=["set-then-clear", "clear-then-set", "clear-then-criticality"],
)
def test_two_asset_changes_that_both_read_the_asset_before_either_commits(
    factory, monkeypatch, first, second, final_email, state_after_both, state_after_polls, messages
) -> None:  # type: ignore[no-untyped-def]
    """The second change pauses after it read the asset, until the first has finished (#287).

    So neither waits for SQLite's file lock, and mail is only sent afterwards.
    """
    asset_id = seed_asset(factory, name="Ada", email=OLD_EMAIL)
    job = seed_job(factory, asset_id, state=EMAIL_MISSING)
    before = job_row(factory, job)
    first_client = lead_client(factory)
    second_client = TestClient(first_client.app, headers=CSRF, cookies=first_client.cookies)
    has_read, may_continue = threading.Event(), threading.Event()
    apply_update = assets_api._apply_update
    emails_read: list[str | None] = []

    def pause_the_second(session: Session, asset: Asset, provided: Any, user: Any) -> bool:
        emails_read.append(asset.owner_email)
        if len(emails_read) == 1:  # the second change is started first
            has_read.set()
            _wait(may_continue)
        return apply_update(session, asset, provided, user)

    monkeypatch.setattr(assets_api, "_apply_update", pause_the_second)
    second_change = Side(lambda: patch(second_client, asset_id, **second))
    try:
        _wait(has_read)
        Side(lambda: patch(first_client, asset_id, **first)).finish()
    finally:
        may_continue.set()
    second_change.finish()

    assert emails_read == [OLD_EMAIL, OLD_EMAIL]
    with factory() as session:
        asset = session.get(Asset, asset_id)
        assert asset.owner_email == final_email
        assert asset.criticality == second.get("criticality", "high")
    after = job_row(factory, job)
    assert after["state"] == state_after_both
    if state_after_both == EMAIL_MISSING:
        assert after == before

    sink = RecordingTransport(VERIFIED_SENDER)
    worker = DeliveryWorker(factory, transport=sink)
    worker.deliver_pending()
    worker.deliver_pending()
    assert job_row(factory, job)["state"] == state_after_polls
    assert [m.recipient for m in sink.sent] == messages


def test_the_asset_is_not_locked_while_mail_is_sent(factory) -> None:  # type: ignore[no-untyped-def]
    """The sending transaction writes no asset row; on Postgres its row is free."""
    asset_id = seed_asset(factory, email=EMAIL)
    job = seed_job(factory, asset_id, state=PENDING)
    ownerless_job = seed_job(factory, seed_asset(factory), state=PENDING)
    engine = factory.kw["bind"]
    statements: list[str] = []
    before_each_send: list[list[str]] = []

    def note(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
        statements.append(" ".join(statement.split()).upper())

    class CheckingTransport(RecordingTransport):
        def send(self, message: Any) -> None:
            before_each_send.append(list(statements))
            if engine.dialect.name == "postgresql":
                with engine.connect() as other:
                    other.execute(text("SELECT id FROM assets FOR UPDATE NOWAIT")).all()
            super().send(message)

    worker = DeliveryWorker(factory, transport=CheckingTransport(VERIFIED_SENDER))
    event.listen(engine, "before_cursor_execute", note)
    try:
        assert worker._deliver_one(job) is True
    finally:
        event.remove(engine, "before_cursor_execute", note)

    [executed] = before_each_send
    assert any(s.startswith("UPDATE NOTIFICATION_JOBS") for s in executed)
    assert not [s for s in executed if s.startswith("UPDATE ASSETS") or "FOR UPDATE" in s]

    # Holding a job leaves no lock behind for the sends that follow it.
    worker.deliver_pending()
    assert job_row(factory, ownerless_job)["state"] == OWNERLESS
    seed_job(factory, asset_id, "later", state=PENDING)
    assert worker.deliver_pending() == 1
    assert len(before_each_send) == 2
