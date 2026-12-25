"""I-RISK and I-RESCAN: accepting risk while the finding's status changes (#291).

An acceptance overlaps a re-scan, a signal refresh or another acceptance. The
result must be the same as if the two had run one after the other. The sides run
on two real connections to one database: Postgres when ``VT_TEST_DATABASE_URL``
is set, else a SQLite file (see ``test_asset_release_race.py``, whose ``Side`` and
``_wait`` give every wait and join a timeout that fails the test).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session, sessionmaker

from auth_helpers import CSRF, login_cookie, make_user
from test_asset_release import EMAIL, job_count, job_row, lead_client, overdue, patch, poll
from test_asset_release_race import (  # noqa: F401 - factory is a fixture
    GRACE,
    Side,
    _wait,
    factory,
)
from test_ended_findings import new_sink, recipients
from test_reinstated_findings import Repo, assert_nothing_sent, recorded_sql
from test_reinstated_findings_race import CallsFirst
from vulntriage.api import findings as findings_api
from vulntriage.api.security import COOKIE_NAME
from vulntriage.db.models import AuditEntry, Finding
from vulntriage.ingest import matcher, ranking
from vulntriage.ingest import scan as scan_mod
from vulntriage.ingest.lifecycle import MatchState
from vulntriage.ingest.refresh import refresh_all
from vulntriage.ingest.signals import EpssScore

pytestmark = pytest.mark.sqlite_integration

ON_POSTGRES = bool(os.environ.get("VT_TEST_DATABASE_URL"))

ACCEPTED = "risk accepted"
CREATED = (None, "open")


# -- helpers ----------------------------------------------------------------


def accept(client: TestClient, finding_id: int, reason: str = "accepted for the pilot") -> Any:
    return client.post(f"/findings/{finding_id}/risk-acceptance", json={"reason": reason})


def in_side(work: Callable[[], Any]) -> Any:
    """Run ``work`` to completion in its own thread and return its result."""
    results: list[Any] = []
    Side(lambda: results.append(work())).finish()
    return results[0]


def finding_row(factory: sessionmaker[Session], finding_id: int) -> dict[str, Any]:  # noqa: F811
    with factory() as session:
        finding = session.get(Finding, finding_id)
        return {c.name: getattr(finding, c.name) for c in Finding.__table__.columns}


def entries(factory: sessionmaker[Session], finding_id: int) -> list[AuditEntry]:  # noqa: F811
    with factory() as session:
        return list(
            session.scalars(
                select(AuditEntry)
                .where(AuditEntry.finding_id == finding_id)
                .order_by(AuditEntry.id)
            )
        )


def trail(factory: sessionmaker[Session], finding_id: int) -> list[tuple[str | None, str]]:  # noqa: F811
    return [(e.previous_value, e.new_value) for e in entries(factory, finding_id)]


def after_the_read(monkeypatch: pytest.MonkeyPatch, work: Callable[[], Any]) -> None:
    """Run ``work`` once, when an acceptance has read the finding but not saved."""
    validate = findings_api._validated_reason
    pending = [work]

    def work_first(raw: bytes) -> str:
        if pending:
            pending.pop()()
        return validate(raw)

    monkeypatch.setattr(findings_api, "_validated_reason", work_first)


def end(repo: Repo, how: str) -> None:
    """Set what the next re-scan finds; it is not run here."""
    if how == "fixed":
        repo.versions["pkg"] = "2.0.1"
    elif how == "withdrawn":
        repo.withdraw()
    else:
        assert how == "not returned by OSV"
        repo.osv.advisories.clear()


def two_leads(factory: sessionmaker[Session]) -> tuple[TestClient, TestClient]:  # noqa: F811
    first = lead_client(factory)
    make_user(factory, username="grace", role="security lead", email="grace@example.com",
              display_name="Grace")
    second = TestClient(first.app, headers=CSRF)
    second.cookies.set(COOKIE_NAME, login_cookie(second, "grace")[COOKIE_NAME])
    return first, second


@contextmanager
def _signal_on_write(factory: sessionmaker[Session]) -> Iterator[threading.Event]:  # noqa: F811
    """Set when the running side is about to write what the paused side has locked.

    That is the finding on Postgres and the whole file on SQLite.
    """
    engine = factory.kw["bind"]
    writes = ("UPDATE FINDINGS",) if ON_POSTGRES else ("UPDATE", "INSERT", "DELETE")
    writing = threading.Event()

    def note(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
        if " ".join(statement.split()).upper().startswith(writes):
            writing.set()

    event.listen(engine, "before_cursor_execute", note)
    try:
        yield writing
    finally:
        event.remove(engine, "before_cursor_execute", note)


def run_while_paused(
    factory: sessionmaker[Session],  # noqa: F811
    first: Callable[[], Any],
    second: Callable[[], Any],
    paused: threading.Event,
    resume: threading.Event,
) -> tuple[Any, Any]:
    """Start ``second`` while ``first`` is paused with its write not committed."""
    results: dict[str, Any] = {}
    first_side = Side(lambda: results.update(first=first()))
    try:
        _wait(paused)
        with _signal_on_write(factory) as writing:
            second_side = Side(lambda: results.update(second=second()))
            _wait(writing)
            second_side.join(GRACE)
            assert second_side.is_alive(), "the second side must wait for the first one's commit"
    finally:
        resume.set()
    first_side.finish()
    second_side.finish()
    return results["first"], results["second"]


# -- I-RISK: a re-scan ends the finding first (row 1) -------------------------


@pytest.mark.parametrize("ended", ["fixed", "withdrawn"])
def test_a_finding_that_ended_after_the_read_is_not_accepted(factory, monkeypatch, ended) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    repo, client = Repo(factory), lead_client(factory)
    patch(client, repo.asset_id, ownerEmail=EMAIL)
    finding_id, job = repo.finding().id, job_row(factory, repo.job())
    saved: list[dict[str, Any]] = []

    def rescan() -> None:
        end(repo, ended)
        Side(repo.scan).finish()
        saved.append(finding_row(factory, finding_id))

    after_the_read(monkeypatch, rescan)
    response = accept(client, finding_id)

    assert (response.status_code, saved[0]["status"]) == (409, ended)
    assert response.json()["code"] == "conflict"
    assert finding_row(factory, finding_id) == saved[0]
    assert (saved[0]["fixed_at"] is not None) is (ended == "fixed")
    assert saved[0]["status_before_withdrawal"] == ("open" if ended == "withdrawn" else None)
    assert trail(factory, finding_id) == [CREATED, ("open", ended)]

    # The ended finding's unsent job is not current (#287).
    assert_nothing_sent(factory)
    assert overdue(factory, job["created_at"] + dt.timedelta(minutes=31)) == []

    if ended == "fixed":  # E7: the vulnerable version returns
        repo.versions["pkg"] = "1.0.0"
        repo.scan()
        reopened = finding_row(factory, finding_id)
        assert reopened["status"] == "open"
        assert reopened["current_lifecycle_id"] != saved[0]["current_lifecycle_id"]


def test_a_finding_fixed_and_reopened_after_the_read_is_accepted(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """The request names no lifecycle: the finding is ``open`` when it is saved."""
    repo, client = Repo(factory), lead_client(factory)
    patch(client, repo.asset_id, ownerEmail=EMAIL)
    finding_id, old_job = repo.finding().id, repo.job()

    def fix_and_reopen() -> None:
        for version in ("2.0.1", "1.0.0"):
            repo.versions["pkg"] = version
            Side(repo.scan).finish()

    after_the_read(monkeypatch, fix_and_reopen)
    response = accept(client, finding_id)

    assert response.status_code == 200
    assert response.json() == client.get(f"/findings/{finding_id}").json()
    assert trail(factory, finding_id) == [
        CREATED, ("open", "fixed"), ("fixed", "open"), ("open", ACCEPTED),
    ]
    new_job, sink = repo.job(), new_sink()
    assert new_job != old_job and job_count(factory) == 2
    poll(factory, sink)
    poll(factory, sink)
    assert recipients(sink) == [EMAIL]
    assert job_row(factory, old_job)["state"] == "pending"


# -- I-RISK: two acceptances (row 2) ------------------------------------------


def _assert_one_acceptance(
    factory: sessionmaker[Session],  # noqa: F811
    client: TestClient,
    finding_id: int,
    name: str,
    reason: str,
) -> None:
    assert trail(factory, finding_id) == [CREATED, ("open", ACCEPTED)]
    entry = client.get(f"/findings/{finding_id}").json()["auditTrail"][-1]
    assert (entry["actorDisplayName"], entry["reason"]) == (name, reason)


def test_two_acceptances_that_both_read_open_in_two_event_loops(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Each ``TestClient`` request runs in an event loop of its own."""
    repo = Repo(factory)
    first, second = two_leads(factory)
    finding_id = repo.finding().id
    earlier: list[Any] = []
    after_the_read(
        monkeypatch,
        lambda: earlier.append(in_side(lambda: accept(second, finding_id, "from Grace"))),
    )

    later = accept(first, finding_id, "from the first lead")

    assert [earlier[0].status_code, later.status_code] == [200, 409]
    assert later.json()["code"] == "conflict"
    _assert_one_acceptance(factory, first, finding_id, "Grace", "from Grace")


def test_two_acceptances_in_one_event_loop(factory) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    repo = Repo(factory)
    first, second = two_leads(factory)
    finding_id = repo.finding().id
    people = {
        name: next(c.value for c in person.cookies.jar if c.name == COOKIE_NAME)
        for name, person in (("User", first), ("Grace", second))
    }

    async def both() -> list[httpx.Response]:
        transport = httpx.ASGITransport(app=first.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await asyncio.gather(*(
                client.post(
                    f"/findings/{finding_id}/risk-acceptance",
                    json={"reason": f"from {name}"},
                    headers={**CSRF, "Cookie": f"{COOKIE_NAME}={token}"},
                )
                for name, token in people.items()
            ))

    responses = in_side(lambda: asyncio.run(both()))

    statuses = [response.status_code for response in responses]
    assert sorted(statuses) == [200, 409]
    winner = list(people)[statuses.index(200)]
    _assert_one_acceptance(factory, first, finding_id, winner, f"from {winner}")


# -- I-RISK: the response (row 5) ---------------------------------------------


class Scores:
    """An EPSS client with a high score for every CVE."""

    def fetch_scores(self, cve_ids: list[str]) -> dict[str, EpssScore]:
        return {cve: EpssScore(cve, 0.5, 0.9, None) for cve in cve_ids}


def test_the_response_has_the_values_a_refresh_saved_after_the_read(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    repo, client = Repo(factory), lead_client(factory)
    repo.kev_listed = False
    repo.scan()
    finding_id = repo.finding().id
    assert repo.finding().tier == "P3"
    repo.kev_listed = True

    def refresh() -> None:
        with factory() as session:
            refresh_all(session, repo, Scores())
            session.commit()

    after_the_read(monkeypatch, lambda: Side(refresh).finish())
    response = accept(client, finding_id)

    assert response.status_code == 200
    body = response.json()
    assert (body["tier"], body["kev"], body["epss"]) == ("P1", "KEV: listed", 0.5)
    assert body == client.get(f"/findings/{finding_id}").json()
    # The finding was still open when its signals escalated, so E8 does not apply.
    assert (body["status"], body["signalsChanged"]) == (ACCEPTED, False)


# -- I-RISK: limits -----------------------------------------------------------


def test_accepting_risk_locks_only_the_finding(factory) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    repo, client = Repo(factory), lead_client(factory)
    with recorded_sql(factory) as statements:
        assert accept(client, repo.finding().id).status_code == 200

    updated = {s.split()[1] for s in statements if s.startswith("UPDATE")}
    assert updated == {"FINDINGS", "SESSIONS"}  # the session's last use is its own transaction
    assert not [s for s in statements if " FOR UPDATE" in s or " FOR NO KEY UPDATE" in s]
    assert not [s for s in statements if s.startswith("DELETE")]


def test_the_checks_keep_their_order_and_a_refusal_changes_nothing(factory) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Each request also fails every later check; the finding is already ``fixed``."""
    repo, lead = Repo(factory), lead_client(factory)
    repo.versions["pkg"] = "2.0.1"
    repo.scan()
    finding_id = repo.finding().id
    make_user(factory, username="owner", role="asset owner", email="someone@else.example")
    owner = TestClient(lead.app, headers=CSRF)
    owner.cookies.set(COOKIE_NAME, login_cookie(owner, "owner")[COOKIE_NAME])
    before = finding_row(factory, finding_id), trail(factory, finding_id)
    url, unknown = f"/findings/{finding_id}/risk-acceptance", "/findings/999999/risk-acceptance"
    bad, good = {"reason": " "}, {"reason": "valid"}
    no_csrf = {"X-Requested-With": "no"}

    refused = [
        TestClient(lead.app).post(unknown, json=bad),
        owner.post(unknown, json=bad, headers=no_csrf),
        owner.post(unknown, json=bad),
        owner.post(url, json=bad),
        lead.post(url, json=bad),
        lead.post(url, json=good),
    ]

    assert [(r.status_code, r.json()["code"]) for r in refused] == [
        (401, "unauthenticated"), (403, "forbidden"), (404, "not_found"),
        (403, "forbidden"), (422, "validation"), (409, "conflict"),
    ]
    assert (finding_row(factory, finding_id), trail(factory, finding_id)) == before


# -- I-RESCAN: the acceptance is not committed yet ----------------------------


@pytest.mark.parametrize("ended", ["fixed", "withdrawn"])
def test_a_rescan_that_waits_for_an_acceptance_records_it_as_the_previous_value(
    factory, monkeypatch, ended  # noqa: F811
) -> None:  # type: ignore[no-untyped-def]
    repo, client = Repo(factory), lead_client(factory)
    finding_id = repo.finding().id
    end(repo, ended)
    paused, resume = threading.Event(), threading.Event()
    finding_to_wire = findings_api.finding_to_wire  # the last step before the commit

    def pause_then_build(*args: Any) -> Any:
        paused.set()
        _wait(resume)
        return finding_to_wire(*args)

    monkeypatch.setattr(findings_api, "finding_to_wire", pause_then_build)
    response, _ = run_while_paused(
        factory, lambda: accept(client, finding_id), repo.scan, paused, resume
    )

    assert response.status_code == 200
    assert trail(factory, finding_id) == [CREATED, ("open", ACCEPTED), (ACCEPTED, ended)]


# On SQLite a re-scan or a refresh holds the file's write lock from its first write,
# so no acceptance can be saved, or wait for it alone, at the points these cases need.
if ON_POSTGRES:

    # -- I-RISK: the re-scan has written, but not committed ---------------------

    @pytest.mark.parametrize("commits", [True, False], ids=["commit", "rollback"])
    def test_an_acceptance_waits_for_a_rescan_that_is_past_its_feed_calls(
        factory, monkeypatch, commits  # noqa: F811
    ) -> None:  # type: ignore[no-untyped-def]
        repo, client = Repo(factory), lead_client(factory)
        finding_id = repo.finding().id
        repo.versions["pkg"] = "2.0.1"
        paused, resume = threading.Event(), threading.Event()
        status_for_result = scan_mod.status_for_result  # after the last feed call

        def pause_then_decide(*args: Any) -> Any:
            paused.set()
            _wait(resume)
            if not commits:
                raise RuntimeError("fails before the commit")
            return status_for_result(*args)

        monkeypatch.setattr(scan_mod, "status_for_result", pause_then_decide)
        scan, response = run_while_paused(
            factory, repo.scan, lambda: accept(client, finding_id), paused, resume
        )

        assert (scan.scan_status == "scan failed") is not commits
        assert response.status_code == (409 if commits else 200)
        saved = "fixed" if commits else ACCEPTED
        assert repo.finding().status == saved
        assert trail(factory, finding_id) == [CREATED, ("open", saved)]

    # -- I-RESCAN: the acceptance is saved after the re-scan's read (row 3) ------

    def _rescan_with_acceptance_after_its_read(
        repo: Repo, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        apply_rescan = matcher.apply_rescan
        read: list[str] = []

        def accept_first(session: Session, finding: Finding, state: MatchState) -> None:
            read.append(finding.status)
            assert in_side(lambda: accept(client, finding.id)).status_code == 200
            apply_rescan(session, finding, state)

        with monkeypatch.context() as patched:
            patched.setattr(matcher, "apply_rescan", accept_first)
            repo.scan()
        assert read == ["open"]

    @pytest.mark.parametrize("how", ["fixed", "not returned by OSV"])
    def test_a_rescan_that_fixes_an_accepted_finding(factory, monkeypatch, how) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
        repo, client = Repo(factory), lead_client(factory)
        finding_id = repo.finding().id
        end(repo, how)

        _rescan_with_acceptance_after_its_read(repo, client, monkeypatch)

        assert repo.finding().status == "fixed"
        assert trail(factory, finding_id) == [CREATED, ("open", ACCEPTED), (ACCEPTED, "fixed")]

    def test_a_reinstated_advisory_restores_the_acceptance(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
        repo, client = Repo(factory), lead_client(factory)
        finding_id = repo.finding().id
        repo.withdraw()

        _rescan_with_acceptance_after_its_read(repo, client, monkeypatch)

        withdrawn = repo.finding()
        assert (withdrawn.status, withdrawn.status_before_withdrawal) == ("withdrawn", ACCEPTED)
        assert trail(factory, finding_id) == [CREATED, ("open", ACCEPTED), (ACCEPTED, "withdrawn")]

        repo.reinstate()
        repo.scan()

        assert repo.finding().status == ACCEPTED
        _, acceptance, _, restored = entries(factory, finding_id)
        assert (restored.previous_value, restored.new_value) == ("withdrawn", ACCEPTED)
        assert restored.restores_entry_id == acceptance.id

    def test_a_rescan_that_changes_no_status_keeps_the_acceptance(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
        repo, client = Repo(factory), lead_client(factory)
        finding_id = repo.finding().id

        _rescan_with_acceptance_after_its_read(repo, client, monkeypatch)

        assert repo.finding().status == ACCEPTED
        assert trail(factory, finding_id) == [CREATED, ("open", ACCEPTED)]

    # -- I-RESCAN: signals escalate after the acceptance (row 4, E8) -------------

    @pytest.mark.parametrize("by", ["refresh", "re-scan"])
    def test_an_escalation_after_the_acceptance_is_flagged(factory, monkeypatch, by) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
        repo, client = Repo(factory), lead_client(factory)
        repo.kev_listed = False
        repo.scan()
        finding_id = repo.finding().id
        repo.kev_listed = True
        tier_for = ranking.tier_for
        responses: list[Any] = []

        def accept_first(inputs: ranking.RankInputs) -> Any:
            """The ranking has read the finding as ``open`` by now."""
            if not responses:
                responses.append(in_side(lambda: accept(client, finding_id)))
            return tier_for(inputs)

        monkeypatch.setattr(ranking, "tier_for", accept_first)
        if by == "refresh":
            with factory() as session:
                refresh_all(session, repo, repo)
                session.commit()
        else:
            repo.scan()

        assert [r.status_code for r in responses] == [200]
        body = client.get(f"/findings/{finding_id}").json()
        assert (body["status"], body["tier"]) == (ACCEPTED, "P1")
        assert body["signalsChanged"] is True

    # -- I-RISK: no wait on a feed ----------------------------------------------

    @pytest.mark.parametrize(
        ("feed", "method"), [("kev", "fetch_catalogue"), ("epss", "fetch_scores")]
    )
    def test_an_acceptance_completes_while_a_rescan_is_in_a_feed_call(
        factory, feed, method  # noqa: F811
    ) -> None:  # type: ignore[no-untyped-def]
        """The re-scan does not change this finding's status."""
        repo, client = Repo(factory), lead_client(factory)
        finding_id = repo.finding().id
        completed: list[int] = []

        def accept_now() -> None:
            completed.append(in_side(lambda: accept(client, finding_id)).status_code)

        scan = repo.scan(**{feed: CallsFirst(repo, method, accept_now)})

        assert completed == [200]
        assert scan.scan_status == "scanned, findings"
        assert repo.finding().status == ACCEPTED
        assert trail(factory, finding_id) == [CREATED, ("open", ACCEPTED)]
