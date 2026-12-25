"""I-OWNER-ONCE: an owner email saved during the re-scan that restores the finding (#285).

``PATCH /assets/{id}`` and the re-scan run on two real connections to one
database: Postgres when ``VT_TEST_DATABASE_URL`` is set, else a SQLite file (see
``test_asset_release_race.py``, which also gives every wait its timeout). SQLite
has one write lock for the whole file, so an asset change can complete inside a
re-scan only until the re-scan first writes, which is after it has read GitHub.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from test_asset_release import EMAIL, OWNERLESS, PENDING, job_row, patch
from test_asset_release_race import (  # noqa: F401 - factory is a fixture
    GRACE,
    Side,
    _assert_sent_exactly_once,
    _wait,
    factory,
)
from test_ended_findings import new_sink
from test_reinstated_findings import Repo, held_then_withdrawn
from vulntriage.api import assets as assets_api
from vulntriage.db.models import Asset, Scan
from vulntriage.ingest import scan as scan_mod
from vulntriage.mail.delivery import DeliveryWorker

pytestmark = pytest.mark.sqlite_integration

ON_POSTGRES = bool(os.environ.get("VT_TEST_DATABASE_URL"))


def _assert_both_finished_and_sent_once(
    factory: sessionmaker[Session], repo: Repo, scan: Scan, job: int  # noqa: F811
) -> None:
    """``patch`` has already checked that the ``PATCH`` returned 200."""
    assert (scan.scan_status, scan.failure_reason) == ("scanned, findings", None)
    assert repo.finding().status == "open"
    with factory() as session:
        assert session.get(Asset, repo.asset_id).owner_email == EMAIL
    row = job_row(factory, job)
    assert (row["state"], row["last_error_code"]) == (PENDING, None)
    sink = new_sink()
    _assert_sent_exactly_once(factory, DeliveryWorker(factory, transport=sink), sink, job)


class CallsFirst:
    """A client that runs ``work`` once, inside the first call of ``method``."""

    def __init__(self, client: Any, method: str, work: Callable[[], None]) -> None:
        self._client = client
        self._method = method
        self._work: Callable[[], None] | None = work

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._client, name)
        if name != self._method:
            return attribute

        def call(*args: Any) -> Any:
            if self._work is not None:
                work, self._work = self._work, None
                work()
            return attribute(*args)

        return call


# Every external call of a re-scan. On SQLite only the GitHub ones come before the
# re-scan takes the file's write lock, so the others are Postgres cases.
CALLS = [("reader", "resolve_commit"), ("reader", "read_file")]
if ON_POSTGRES:
    CALLS += [
        ("osv", "query_batch"),
        ("osv", "get_vuln"),
        ("kev", "fetch_catalogue"),
        ("epss", "fetch_scores"),
    ]


@pytest.mark.parametrize(("feed", "method"), CALLS)
def test_email_committed_while_the_rescan_reads_a_feed(factory, feed, method) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Order 1: the re-scan has loaded the asset without an email.

    The ``PATCH`` completes before the call continues, so no lock that it needs is
    held during an external call.
    """
    repo, client, job = held_then_withdrawn(factory, email=None)
    repo.reinstate()
    completed: list[str] = []

    def save_email() -> None:
        Side(lambda: patch(client, repo.asset_id, ownerEmail=EMAIL)).finish()
        completed.append(job_row(factory, job)["state"])

    usual = {"reader": repo.reader(), "osv": repo.osv, "kev": repo, "epss": repo}
    scan = repo.scan(**{feed: CallsFirst(usual[feed], method, save_email)})

    assert completed == [OWNERLESS]  # the asset change saw a withdrawn finding
    _assert_both_finished_and_sent_once(factory, repo, scan, job)


if ON_POSTGRES:

    def test_email_committed_after_matching_and_before_the_release_step(
        factory, monkeypatch  # noqa: F811
    ) -> None:  # type: ignore[no-untyped-def]
        """Order 1, as late as possible. On SQLite the re-scan has the write lock by then."""
        repo, client, job = held_then_withdrawn(factory, email=None)
        repo.reinstate()
        create_jobs = scan_mod.create_top_tier_jobs
        completed: list[str] = []

        def create_then_save_email(session: Session, asset_id: int) -> int:
            created = create_jobs(session, asset_id)
            Side(lambda: patch(client, repo.asset_id, ownerEmail=EMAIL)).finish()
            completed.append(job_row(factory, job)["state"])
            return created

        monkeypatch.setattr(scan_mod, "create_top_tier_jobs", create_then_save_email)
        scan = repo.scan()

        assert completed == [OWNERLESS]
        _assert_both_finished_and_sent_once(factory, repo, scan, job)


@contextmanager
def _signal_on_write(factory: sessionmaker[Session]) -> Iterator[threading.Event]:  # noqa: F811
    """Set when a statement that can wait for the other side is about to run.

    On Postgres that is a write to the asset row, on SQLite any write. The other
    side is paused, so the statement belongs to the side under test.
    """
    engine = factory.kw["bind"]
    writes = ("UPDATE ASSETS",) if ON_POSTGRES else ("UPDATE", "INSERT", "DELETE")
    writing = threading.Event()

    def note(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
        if " ".join(statement.split()).upper().startswith(writes):
            writing.set()

    event.listen(engine, "before_cursor_execute", note)
    try:
        yield writing
    finally:
        event.remove(engine, "before_cursor_execute", note)


def _run_second_while_first_is_paused(
    factory: sessionmaker[Session],  # noqa: F811
    first: Callable[[], Any],
    second: Callable[[], Any],
    paused: threading.Event,
    resume: threading.Event,
) -> bool:
    """Returns whether the second side was still waiting when the first resumed."""
    first_side = Side(first)
    try:
        _wait(paused)
        with _signal_on_write(factory) as writing:
            second_side = Side(second)
            _wait(writing)
            second_side.join(GRACE)  # let it finish, unless it is waiting for the first
            waited = second_side.is_alive()
    finally:
        resume.set()
    first_side.finish()
    second_side.finish()
    return waited


def test_email_change_that_arrives_after_the_release_step(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Order 2: the re-scan found no email to release for, but has not committed."""
    repo, client, job = held_then_withdrawn(factory, email=None)
    repo.reinstate()
    paused, resume = threading.Event(), threading.Event()
    status_for_result = scan_mod.status_for_result  # the step after the release
    scans: list[Scan] = []

    def pause_then_decide(*args: Any) -> Any:
        paused.set()
        _wait(resume)
        return status_for_result(*args)

    monkeypatch.setattr(scan_mod, "status_for_result", pause_then_decide)
    waited = _run_second_while_first_is_paused(
        factory,
        lambda: scans.append(repo.scan()),
        lambda: patch(client, repo.asset_id, ownerEmail=EMAIL),
        paused,
        resume,
    )

    _assert_both_finished_and_sent_once(factory, repo, scans[0], job)
    assert waited, "the asset change must wait for the re-scan's commit"


def test_email_change_past_its_release_step_but_not_committed(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Order 3: the asset change saw a withdrawn finding, then the re-scan starts."""
    repo, client, job = held_then_withdrawn(factory, email=None)
    repo.reinstate()
    paused, resume = threading.Event(), threading.Event()
    release = assets_api._release_held_jobs
    scans: list[Scan] = []

    def release_then_pause(session: Session, asset: Asset) -> None:
        release(session, asset)
        paused.set()
        _wait(resume)

    monkeypatch.setattr(assets_api, "_release_held_jobs", release_then_pause)
    waited = _run_second_while_first_is_paused(
        factory,
        lambda: patch(client, repo.asset_id, ownerEmail=EMAIL),
        lambda: scans.append(repo.scan()),
        paused,
        resume,
    )

    _assert_both_finished_and_sent_once(factory, repo, scans[0], job)
    assert waited, "the re-scan must wait for the asset change's commit"
