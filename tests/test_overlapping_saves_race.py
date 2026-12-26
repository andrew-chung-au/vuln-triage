"""I-ASSET-UPDATE, I-RESCAN and I-RISK: asset changes, re-scans, signal refreshes
and risk acceptances that overlap (#292).

Whatever the order, no side fails, every change is kept, and each finding ends with
the rank its current inputs give. Each side has its own connection. One side is
stopped just before a chosen statement, the others are started until they finish or
wait for a lock, then the first one continues. Every wait and join has a timeout that
fails the test (``Side`` and ``_wait`` from ``test_asset_release_race.py``).
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from auth_helpers import CSRF
from test_asset_release import EMAIL, PENDING, job_count, job_row, lead_client, poll
from test_asset_release_race import (  # noqa: F401 - factory is a fixture
    TIMEOUT,
    Side,
    _wait,
    factory,
)
from test_ended_findings import new_sink, recipients
from test_lifecycle import ProgrammableOsv, _advisory
from test_reinstated_findings import Repo, held_then_withdrawn
from test_reinstated_findings_race import CallsFirst
from test_risk_acceptance_race import ACCEPTED, CREATED, trail
from test_scan_finished_log import FailingOsv
from vulntriage.api.security import COOKIE_NAME
from vulntriage.db.models import Asset, AuditEntry, Finding, NotificationJob, Scan, Signal
from vulntriage.db.queries import current_lifecycle_ids
from vulntriage.ingest import scan as scan_mod
from vulntriage.ingest.osv import FeedUnavailable
from vulntriage.ingest.ranking import rank_asset
from vulntriage.ingest.refresh import refresh_all
from vulntriage.ingest.signals import EpssScore, KevCatalogue

pytestmark = pytest.mark.sqlite_integration

ON_POSTGRES = bool(os.environ.get("VT_TEST_DATABASE_URL"))

N8N_TOKEN = "n8n-secret-token"
FACING_CHANGE = {"internetFacing": False}
CRITICALITY_CHANGE = {"criticality": "low"}


# -- helpers ----------------------------------------------------------------


class SecondRepo(Repo):
    """Another asset, whose CVEs no other asset has."""

    _own_cves = False

    def scan(self, **clients: Any) -> Scan:
        if not self._own_cves:  # the first scan, which Repo runs itself
            self._own_cves = True
            self.cves = {p: cve.replace("2024", "2025") for p, cve in self.cves.items()}
            for package, cve in self.cves.items():
                self.osv.advisories[f"GHSA-{package}"]["aliases"] = [cve]
        return super().scan(**clients)


class Feeds:
    """The app's KEV and EPSS client: every repo's CVEs. ``on_call`` runs in each call."""

    def __init__(self, *repos: Repo) -> None:
        self.repos = repos
        self.on_call: Callable[[str], None] = lambda method: None

    def fetch_catalogue(self) -> KevCatalogue:
        self.on_call("fetch_catalogue")
        listed: dict[str, None] = {}
        for repo in self.repos:
            listed |= repo.fetch_catalogue().date_added  # type: ignore[arg-type]
        return KevCatalogue(dict(listed))

    def fetch_scores(self, cve_ids: list[str]) -> dict[str, EpssScore]:
        self.on_call("fetch_scores")
        return {cve: EpssScore(cve, 0.5, 0.9, None) for cve in cve_ids}


class World:
    """One app over the given assets, with a signed-in client for each request."""

    def __init__(
        self,
        factory: sessionmaker[Session],  # noqa: F811
        monkeypatch: pytest.MonkeyPatch,
        *repos: Repo,
        client: TestClient | None = None,
    ) -> None:
        self.factory, self.repo = factory, repos[0]
        self._client = client or lead_client(factory)
        self.feeds = Feeds(*repos)
        self._client.app.state.kev_client = self.feeds
        self._client.app.state.epss_client = self.feeds
        monkeypatch.setenv("N8N_API_TOKEN", N8N_TOKEN)
        self.finished_logs: list[str] = []
        log_event = scan_mod.log_event

        def count(name: str, attributes: dict[str, str]) -> None:
            self.finished_logs.append(name)
            log_event(name, attributes)

        monkeypatch.setattr(scan_mod, "log_event", count)

    def _lead(self) -> TestClient:
        """A client of its own per request; a failed request gives a 500, not an error."""
        client = TestClient(self._client.app, headers=CSRF, raise_server_exceptions=False)
        token = next(c.value for c in self._client.cookies.jar if c.name == COOKIE_NAME)
        client.cookies.set(COOKIE_NAME, token)
        return client

    def patch(self, body: dict[str, Any], repo: Repo | None = None) -> int:
        asset_id = (repo or self.repo).asset_id
        return self._lead().patch(f"/assets/{asset_id}", json=body).status_code

    def accept(self, finding_id: int) -> int:
        url = f"/findings/{finding_id}/risk-acceptance"
        return self._lead().post(url, json={"reason": "accepted for the pilot"}).status_code

    def refresh(self) -> int:
        n8n = TestClient(
            self._client.app,
            headers={"Authorization": f"Bearer {N8N_TOKEN}"},
            raise_server_exceptions=False,
        )
        return n8n.post("/signals/refresh").status_code

    def scan(self, repo: Repo | None = None, **clients: Any) -> tuple[str, str | None]:
        """The scan's own result; it must also have logged ``scan.finished`` once."""
        logged = len(self.finished_logs)
        done = (repo or self.repo).scan(**{"kev": self.feeds, "epss": self.feeds} | clients)
        assert self.finished_logs[logged:] == ["scan.finished"]
        return done.scan_status, done.failure_reason

    def asset_changes(self) -> list[tuple[str, str | None, str]]:
        with self.factory() as session:
            entries = session.scalars(
                select(AuditEntry).where(AuditEntry.asset_id.is_not(None)).order_by(AuditEntry.id)
            )
            return [(e.field, e.previous_value, e.new_value) for e in entries]

    def check(self, *, jobs: int) -> None:
        """Ranks are correct, previous values are right, and each job is sent once."""
        with self.factory() as session:
            for finding in session.scalars(select(Finding)):
                path = trail(self.factory, finding.id)
                assert [new for _, new in path[:-1]] == [old for old, _ in path[1:]], path
                assert path[-1][1] == finding.status
        assert wrong_ranks(self.factory) == []

        assert job_count(self.factory) == jobs
        with self.factory() as session:
            for asset in session.scalars(select(Asset)):
                asset.owner_email = EMAIL
            session.commit()
            to_send = session.scalar(
                select(func.count())
                .select_from(NotificationJob)
                .where(
                    NotificationJob.state == PENDING,
                    NotificationJob.lifecycle_id.in_(current_lifecycle_ids()),
                )
            )
        sink = new_sink()
        assert poll(self.factory, sink) == to_send
        assert poll(self.factory, sink) == 0
        assert recipients(sink) == [EMAIL] * to_send


def wrong_ranks(factory: sessionmaker[Session]) -> list[Any]:  # noqa: F811
    """What a new ranking, with nothing else running, would change."""
    wrong = []
    with factory() as session:
        findings = list(session.scalars(select(Finding)))
        before = {f.id: (f.tier, dict(f.rank_inputs), f.rank_reason) for f in findings}
        for asset_id in {f.asset_id for f in findings}:
            rank_asset(session, asset_id)
        for finding in findings:
            after = (finding.tier, dict(finding.rank_inputs), finding.rank_reason)
            if after != before[finding.id]:
                wrong.append((finding.package, before[finding.id], after))
        session.rollback()
    return wrong


# -- a refresh saves one asset at a time --------------------------------------


def test_a_refresh_that_fails_part_way_keeps_the_assets_already_done(factory) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    repos = Repo(factory), SecondRepo(factory, "other")
    for repo in repos:
        repo.kev_listed = False
        repo.scan()
    for repo in repos:
        repo.kev_listed = True
    feeds, calls = Feeds(*repos), []

    def fail_on_the_second_asset(method: str) -> None:
        calls.append(method)
        if calls.count("fetch_catalogue") == 2:
            raise RuntimeError("not a feed failure")

    feeds.on_call = fail_on_the_second_asset
    with factory() as session, pytest.raises(RuntimeError):
        refresh_all(session, feeds, feeds)

    assert [repos[0].finding().tier, repos[1].finding("other").tier] == ["P1", "P3"]
    with factory() as session:
        kev = dict(session.execute(select(Signal.cve_id, Signal.kev_listed)).all())
    assert kev == {"CVE-2024-1": True, "CVE-2025-1": False}
    assert wrong_ranks(factory) == []


def test_a_rescan_looks_up_only_the_cves_of_the_assets_findings(factory) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """The feeds are read before the findings are saved, for the same CVEs as after."""
    repo = Repo(factory, "stays", "is-fixed")
    looked_up: list[list[str]] = []

    class Epss:
        def fetch_scores(self, cve_ids: list[str]) -> dict[str, EpssScore]:
            looked_up.append(cve_ids)
            return {}

    for package, cve, fixed, withdrawn in (
        ("new", "CVE-2024-3", "2.0.1", None),
        ("not-affected", "CVE-2024-4", "0.9.0", None),
        ("withdrawn", "CVE-2024-5", "2.0.1", "2024-02-01T00:00:00Z"),
        ("no-cve", None, "2.0.1", None),
    ):
        repo.versions[package] = "1.0.0"
        repo.osv.set_advisory(
            _advisory(f"GHSA-{package}", package, fixed, aliases=[cve] if cve else [],
                      withdrawn=withdrawn)
        )
    repo.versions["is-fixed"] = "2.0.1"
    repo.scan(epss=Epss())

    assert looked_up == [["CVE-2024-1", "CVE-2024-2", "CVE-2024-3"]]
    with factory() as session:
        signals = session.scalars(select(Signal.cve_id).order_by(Signal.cve_id)).all()
        findings = session.scalars(select(Finding.package).order_by(Finding.package)).all()
    assert signals == looked_up[0]
    assert findings == ["is-fixed", "new", "no-cve", "stays"]


# Only Postgres locks rows. SQLite locks the whole file, so on SQLite two sides cannot
# each hold a lock that the other needs, and a side that writes would only wait for the
# file lock or fail with "database is locked" (out of scope in #292).
if ON_POSTGRES:
    Stop = Callable[[str, Any], bool]

    def before(prefix: str) -> Stop:
        return lambda sql, parameters: sql.startswith(prefix)

    def before_writing(finding_id: int) -> Stop:
        """The ORM names the key ``findings_id``, the re-scan's lock ``id_1``."""

        def stop(sql: str, parameters: Any) -> bool:
            rows = parameters if isinstance(parameters, list) else [parameters]
            return sql.startswith("UPDATE FINDINGS") and any(
                finding_id in (row.get("findings_id"), row.get("id_1")) for row in rows
            )

        return stop

    def _until_it_waits(engine: Engine, side: Side, waiting: int) -> bool:
        """Whether ``side`` waits for a lock (``waiting`` sides do); False if it finished."""
        deadline = time.monotonic() + TIMEOUT
        count = text(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE datname = current_database() AND wait_event_type = 'Lock'"
        )
        while side.is_alive():
            with engine.connect() as connection:
                if connection.scalar(count) >= waiting:
                    return True
            assert time.monotonic() < deadline, "timed out: the side neither finished nor waits"
            side.join(0.02)
        return False

    def overlap(
        factory: sessionmaker[Session],  # noqa: F811
        stop: Stop,
        first: Callable[[], Any],
        *others: Callable[[], Any],
    ) -> list[Any]:
        """Stop ``first`` before a statement, start each other side, then let it continue."""
        engine = factory.kw["bind"]
        stopped, resume = threading.Event(), threading.Event()
        results: list[Any] = [None] * (1 + len(others))

        def note(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
            if stopped.is_set():
                return  # only the first side runs until it has stopped
            if stop(" ".join(statement.split()).upper(), parameters):
                stopped.set()
                _wait(resume)

        def start(index: int, work: Callable[[], Any]) -> Side:
            return Side(lambda: results.__setitem__(index, work()))

        event.listen(engine, "before_cursor_execute", note)
        sides = [start(0, first)]
        try:
            _wait(stopped)
            waiting = 0
            for index, work in enumerate(others, start=1):
                sides.append(start(index, work))
                waiting += _until_it_waits(engine, sides[-1], waiting + 1)
        finally:
            resume.set()
            for side in sides:
                side.join(TIMEOUT)
            event.remove(engine, "before_cursor_execute", note)
        for side in sides:
            side.finish()
        return results

    def check_acceptance(world: World, finding_id: int, status: int | None) -> None:
        """``status`` is None if the case has no acceptance."""
        saved = ("open", ACCEPTED) in trail(world.factory, finding_id)
        assert (status, saved) in [(200, True), (409, False), (None, False)]

    accepting = pytest.mark.parametrize(
        "accepting", [False, True], ids=["no-acceptance", "and-an-acceptance"]
    )

    @pytest.fixture()
    def world(factory, monkeypatch) -> Iterator[World]:  # type: ignore[no-untyped-def]  # noqa: F811
        """One asset with two ``P1`` findings, each with a job."""
        yield World(factory, monkeypatch, Repo(factory, "pkg", "kept"))

    def acceptance(world: World, finding_id: int, wanted: bool) -> list[Callable[[], int]]:
        return [lambda: world.accept(finding_id)] if wanted else []

    # -- I-ASSET-UPDATE and I-RESCAN: an asset change during a re-scan ------------

    @accepting
    @pytest.mark.parametrize(
        ("body", "change"),
        [
            (CRITICALITY_CHANGE, ("criticality", "high", "low")),
            (FACING_CHANGE, ("internetFacing", "True", "False")),
        ],
        ids=["criticality", "internet-facing"],
    )
    @pytest.mark.parametrize("patch_first", [False, True], ids=["rescan-first", "patch-first"])
    def test_an_asset_change_and_a_rescan(  # type: ignore[no-untyped-def]
        world, body, change, patch_first, accepting
    ) -> None:
        """Stopped after its first lock: the re-scan before the asset, the change before a finding."""
        finding_id = world.repo.finding().id
        world.repo.versions["pkg"] = "2.0.1"
        accept = acceptance(world, finding_id, accepting)
        if patch_first:
            changed, *accepted, scanned = overlap(
                world.factory, before("UPDATE FINDINGS"),
                lambda: world.patch(body), *accept, world.scan,
            )
        else:
            scanned, *accepted, changed = overlap(
                world.factory, before("UPDATE ASSETS"),
                world.scan, *accept, lambda: world.patch(body),
            )

        assert (changed, scanned) == (200, ("scanned, findings", None))
        check_acceptance(world, finding_id, *(accepted or [None]))
        assert world.repo.finding().status == "fixed"
        assert world.asset_changes() == [change]
        world.check(jobs=2)

    @accepting
    @pytest.mark.parametrize("patch_first", [False, True], ids=["rescan-first", "patch-first"])
    def test_an_asset_change_and_a_rescan_that_fails(world, patch_first, accepting) -> None:  # type: ignore[no-untyped-def]
        class DownOsv(ProgrammableOsv):
            def query_batch(self, queries: list[Any]) -> list[list[Any]]:
                raise FeedUnavailable("OSV is down")

        finding_id = world.repo.finding().id
        accept = acceptance(world, finding_id, accepting)
        sides = [lambda: world.scan(osv=DownOsv()), lambda: world.patch(CRITICALITY_CHANGE)]
        if patch_first:
            sides.reverse()
        first, *accepted, second = overlap(
            world.factory, before("UPDATE FINDINGS"), sides[0], *accept, sides[1]
        )

        scanned, changed = (second, first) if patch_first else (first, second)
        assert (changed, scanned) == (200, ("scan failed", "feed unavailable"))
        check_acceptance(world, finding_id, *(accepted or [None]))
        assert world.repo.finding().stale is True
        assert world.asset_changes() == [("criticality", "high", "low")]
        world.check(jobs=2)

    def test_an_asset_change_and_a_rescan_that_writes_the_findings_in_the_other_order(world) -> None:  # type: ignore[no-untyped-def]
        first_id, last_id = world.repo.finding("pkg").id, world.repo.finding("kept").id
        assert first_id < last_id
        world.repo.versions = {"kept": "2.0.1", "pkg": "2.0.1"}

        scanned, changed = overlap(
            world.factory, before_writing(first_id),
            world.scan, lambda: world.patch(CRITICALITY_CHANGE),
        )

        assert (changed, scanned) == (200, ("scanned, clean", None))
        for finding_id in (first_id, last_id):
            assert trail(world.factory, finding_id) == [CREATED, ("open", "fixed")]
        world.check(jobs=2)

    # -- I-RESCAN: a re-scan and a refresh ----------------------------------------

    @accepting
    @pytest.mark.parametrize("refresh_first", [False, True], ids=["rescan-first", "refresh-first"])
    def test_a_rescan_and_a_refresh(world, refresh_first, accepting) -> None:  # type: ignore[no-untyped-def]
        """One finding is fixed; the other becomes ``P1`` again, with its one job."""
        world.repo.kev_listed = False
        world.scan()
        finding_id = world.repo.finding().id
        world.repo.kev_listed = True
        world.repo.versions["pkg"] = "2.0.1"
        accept = acceptance(world, finding_id, accepting)
        if refresh_first:
            refreshed, *accepted, scanned = overlap(
                world.factory, before("UPDATE FINDINGS"), world.refresh, *accept, world.scan
            )
        else:
            scanned, *accepted, refreshed = overlap(
                world.factory, before("UPDATE SIGNALS"), world.scan, *accept, world.refresh
            )

        assert (refreshed, scanned) == (202, ("scanned, findings", None))
        check_acceptance(world, finding_id, *(accepted or [None]))
        assert world.repo.finding().status == "fixed"
        assert world.repo.finding("kept").tier == "P1"
        world.check(jobs=2)

    def test_a_rescan_that_fails_and_a_refresh_that_writes_the_findings_in_the_other_order(world) -> None:  # type: ignore[no-untyped-def]
        """The refresh has written one finding and stops before the other.

        It writes them in the order it read them. A failed scan marks both stale in one
        ``UPDATE``, in table order. An acceptance saved after the refresh's read moves
        the finding that the refresh writes first behind the other one.
        """
        world.repo.kev_listed = False
        world.scan()
        world.repo.kev_listed = True

        def in_table_order() -> list[int]:
            with world.factory() as session:
                return list(session.scalars(text("SELECT id FROM findings ORDER BY ctid")))

        with world.factory() as session:
            session.execute(text("ANALYZE findings"))
            session.commit()
            plan = session.scalars(text("EXPLAIN UPDATE findings SET stale = true")).all()
        assert any("Seq Scan" in line for line in plan)  # so both sides read in table order
        moved, other = in_table_order()
        accepted: list[int] = []

        def stop(sql: str, parameters: Any) -> bool:
            if not accepted and before_writing(moved)(sql, parameters):
                accepted.append(0)  # the acceptance writes this finding too
                Side(lambda: accepted.append(world.accept(moved))).finish()
                assert in_table_order() == [other, moved]
            return before_writing(other)(sql, parameters)

        refreshed, scanned = overlap(
            world.factory, stop, world.refresh, lambda: world.scan(osv=FailingOsv())
        )

        assert (refreshed, scanned) == (202, ("scan failed", "feed unavailable"))
        assert accepted == [0, 200]
        assert trail(world.factory, moved) == [CREATED, ("open", ACCEPTED)]
        assert trail(world.factory, other) == [CREATED]
        for package in ("pkg", "kept"):
            finding = world.repo.finding(package)
            assert (finding.tier, finding.stale) == ("P1", True)
            assert finding.stale_since is not None
            assert finding.signals_changed is (finding.id == moved)
        assert world.asset_changes() == []
        world.check(jobs=2)

    @pytest.mark.parametrize("refresh_first", [False, True], ids=["rescan-first", "refresh-first"])
    def test_a_rescan_and_a_refresh_that_both_find_a_new_p1(factory, monkeypatch, refresh_first) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
        """Each would create the lifecycle's job; it gets one and nothing is rolled back."""
        repo = Repo(factory)
        with factory() as session:  # as if the finding had never been P1
            session.execute(text("DELETE FROM notification_jobs"))
            session.commit()
        world = World(factory, monkeypatch, repo)
        repo.versions["new"] = "1.0.0"
        repo.osv.set_advisory(_advisory("GHSA-new", "new", "2.0.1"))
        sides = [world.scan, world.refresh]
        if refresh_first:
            sides.reverse()

        results = overlap(factory, before("INSERT INTO NOTIFICATION_JOBS"), *sides)

        assert set(results) == {202, ("scanned, findings", None)}
        assert repo.finding("new").status == "open"
        world.check(jobs=1)

    def test_a_refresh_and_a_rescan_of_two_assets_that_share_a_cve(factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
        """The refresh has written the shared signal and stops in the second asset."""
        one, two = Repo(factory, "pkg", "shared"), Repo(factory, "other", "shared")
        assert one.cves["shared"] == two.cves["shared"]
        world = World(factory, monkeypatch, one, two)
        two.versions["shared"] = "2.0.1"
        last = two.finding("other").id

        refreshed, scanned, changed = overlap(
            factory, before_writing(last), world.refresh,
            lambda: world.scan(two), lambda: world.patch(CRITICALITY_CHANGE, two),
        )

        assert (refreshed, scanned, changed) == (202, ("scanned, findings", None), 200)
        assert two.finding("shared").status == "fixed"
        world.check(jobs=4)

    # -- I-ASSET-UPDATE: an asset change and a refresh ----------------------------

    @accepting
    @pytest.mark.parametrize("patch_first", [False, True], ids=["refresh-first", "patch-first"])
    def test_an_asset_change_and_a_refresh(world, patch_first, accepting) -> None:  # type: ignore[no-untyped-def]
        """Both findings change rank, because their KEV and EPSS values change."""
        world.repo.kev_listed = False
        world.scan()
        finding_id = world.repo.finding().id
        world.repo.kev_listed = True
        accept = acceptance(world, finding_id, accepting)
        sides = [world.refresh, lambda: world.patch(CRITICALITY_CHANGE)]
        if patch_first:
            sides.reverse()
        first, *accepted, second = overlap(
            world.factory, before("UPDATE FINDINGS"), sides[0], *accept, sides[1]
        )

        assert (first, second) == ((200, 202) if patch_first else (202, 200))
        check_acceptance(world, finding_id, *(accepted or [None]))
        for package in ("pkg", "kept"):
            finding = world.repo.finding(package)
            assert finding.rank_inputs["kev"] == "KEV: listed"
            assert finding.rank_inputs["criticality"] == "low"
        assert world.asset_changes() == [("criticality", "high", "low")]
        world.check(jobs=2)

    # -- I-RESCAN: two refreshes --------------------------------------------------

    @accepting
    def test_two_refreshes_that_read_the_assets_in_opposite_orders(  # type: ignore[no-untyped-def]
        factory, monkeypatch, accepting  # noqa: F811
    ) -> None:
        """Without an ``ORDER BY``, an asset row that was updated is read last."""
        repos = Repo(factory), SecondRepo(factory, "other")
        for repo in repos:
            repo.kev_listed = False
            repo.scan()
            repo.kev_listed = True
        world = World(factory, monkeypatch, *repos)
        finding_id = repos[0].finding().id
        calls: dict[int, int] = {}
        in_second_asset = [threading.Event(), threading.Event()]
        resume = threading.Event()

        def stop_in_the_second_asset(method: str) -> None:
            if method != "fetch_catalogue":
                return
            thread = threading.get_ident()
            calls[thread] = calls.get(thread, 0) + 1
            if calls[thread] == 2:
                in_second_asset[list(calls).index(thread)].set()
                _wait(resume)

        world.feeds.on_call = stop_in_the_second_asset
        results: dict[str, int] = {}
        first = Side(lambda: results.update(first=world.refresh()))
        sides = [first]
        try:
            _wait(in_second_asset[0])
            with factory() as session:  # as a re-scan or an asset change would
                session.execute(
                    text("UPDATE assets SET last_scan_at = now() WHERE id = :id"),
                    {"id": repos[0].asset_id},
                )
                session.commit()
            sides.append(Side(lambda: results.update(second=world.refresh())))
            _wait(in_second_asset[1])
            if accepting:
                sides.append(Side(lambda: results.update(accepted=world.accept(finding_id))))
                _until_it_waits(factory.kw["bind"], sides[-1], 1)
        finally:
            resume.set()
        for side in sides:
            side.finish()

        assert (results["first"], results["second"]) == (202, 202)
        check_acceptance(world, finding_id, results.get("accepted"))
        world.check(jobs=2)

    # -- I-RISK: an acceptance that waits among sides that need the same rows ------

    @pytest.mark.parametrize("other", ["refresh", "asset change"])
    def test_an_acceptance_of_a_finding_that_a_rescan_fixes(world, other) -> None:  # type: ignore[no-untyped-def]
        """The re-scan has fixed the finding and stops before it writes the signals."""
        finding_id = world.repo.finding().id
        world.repo.versions["pkg"] = "2.0.1"
        work = {
            "refresh": world.refresh, "asset change": lambda: world.patch(CRITICALITY_CHANGE)
        }[other]

        scanned, accepted, status = overlap(
            world.factory, before("UPDATE SIGNALS"),
            world.scan, lambda: world.accept(finding_id), work,
        )

        assert accepted in (200, 409)
        assert (status, scanned) == (
            202 if other == "refresh" else 200, ("scanned, findings", None)
        )
        assert trail(world.factory, finding_id) == (
            [CREATED, ("open", ACCEPTED), (ACCEPTED, "fixed")]
            if accepted == 200
            else [CREATED, ("open", "fixed")]
        )
        world.check(jobs=2)

    # -- I-ASSET-UPDATE: a held job is released once --------------------------------

    @pytest.mark.parametrize("patch_first", [False, True], ids=["rescan-first", "patch-first"])
    def test_a_held_job_is_released_once(factory, monkeypatch, patch_first) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
        """The change sets the owner email too; the re-scan restores the finding (#285)."""
        repo, client, job = held_then_withdrawn(factory, email=None)
        world = World(factory, monkeypatch, repo, client=client)
        repo.reinstate()
        body = CRITICALITY_CHANGE | {"ownerEmail": EMAIL}
        sides = [world.scan, lambda: world.patch(body)]
        stop = before("UPDATE ASSETS")
        if patch_first:
            sides.reverse()
            stop = before("UPDATE FINDINGS")
        releases: list[str] = []

        def note(conn, cursor, statement, parameters, context, many) -> None:  # type: ignore[no-untyped-def]
            if statement.startswith("UPDATE notification_jobs"):
                releases.append(statement)

        event.listen(factory.kw["bind"], "after_cursor_execute", note)
        results = overlap(factory, stop, *sides)
        event.remove(factory.kw["bind"], "after_cursor_execute", note)

        assert set(results) == {200, ("scanned, findings", None)}
        assert repo.finding().status == "open"
        row = job_row(factory, job)
        assert (row["state"], row["last_error_code"]) == (PENDING, None)
        assert row["released_at"] is not None
        assert sorted(world.asset_changes(), key=str) == [
            ("criticality", "high", "low"), ("ownerEmail", None, EMAIL),
        ]
        world.check(jobs=1)

    # -- no lock while a feed is read -----------------------------------------------

    def nothing_is_locked(factory: sessionmaker[Session]) -> None:  # noqa: F811
        """``FOR UPDATE`` conflicts with every row lock, also a foreign key check's."""
        with factory() as session:
            for table in ("assets", "findings", "signals"):
                session.execute(text(f"SELECT 1 FROM {table} FOR UPDATE NOWAIT")).all()

    @pytest.mark.parametrize(
        ("feed", "method"),
        [
            ("reader", "resolve_commit"),
            ("reader", "read_file"),
            ("osv", "query_batch"),
            ("osv", "get_vuln"),
            ("kev", "fetch_catalogue"),
            ("epss", "fetch_scores"),
        ],
    )
    def test_a_rescan_in_a_feed_call_makes_no_one_wait(world, feed, method) -> None:  # type: ignore[no-untyped-def]
        """The accepted finding is one whose status this re-scan changes."""
        finding_id = world.repo.finding().id
        world.repo.versions["pkg"] = "2.0.1"
        completed: list[int] = []

        def save() -> None:
            nothing_is_locked(world.factory)
            Side(lambda: completed.append(world.patch(CRITICALITY_CHANGE))).finish()
            Side(lambda: completed.append(world.accept(finding_id))).finish()

        usual = {
            "reader": world.repo.reader(), "osv": world.repo.osv,
            "kev": world.feeds, "epss": world.feeds,
        }
        scanned = world.scan(**{feed: CallsFirst(usual[feed], method, save)})

        assert completed == [200, 200]
        assert scanned == ("scanned, findings", None)
        assert trail(world.factory, finding_id) == [
            CREATED, ("open", ACCEPTED), (ACCEPTED, "fixed"),
        ]
        assert world.repo.finding("kept").rank_inputs["criticality"] == "low"
        world.check(jobs=2)

    @pytest.mark.parametrize("target", [0, 1], ids=["first-asset", "second-asset"])
    @pytest.mark.parametrize("call", [1, 2], ids=["in-the-first", "in-the-second"])
    @pytest.mark.parametrize("method", ["fetch_catalogue", "fetch_scores"])
    def test_a_refresh_in_a_feed_call_makes_no_one_wait(  # type: ignore[no-untyped-def]
        factory, monkeypatch, method, call, target  # noqa: F811
    ) -> None:
        repos = Repo(factory), SecondRepo(factory, "other")
        for repo in repos:
            repo.kev_listed = False
            repo.scan()
            repo.kev_listed = True
        world = World(factory, monkeypatch, *repos)
        repo, package = repos[target], ("pkg", "other")[target]
        finding_id = repo.finding(package).id
        calls: list[str] = []
        completed: list[int] = []

        def save(called: str) -> None:
            calls.append(called)
            if called == method and calls.count(method) == call:
                nothing_is_locked(factory)
                Side(lambda: completed.append(world.patch(CRITICALITY_CHANGE, repo))).finish()
                Side(lambda: completed.append(world.accept(finding_id))).finish()

        world.feeds.on_call = save

        assert world.refresh() == 202
        assert completed == [200, 200]
        assert calls == ["fetch_catalogue", "fetch_scores"] * 2
        assert repo.finding(package).rank_inputs["criticality"] == "low"
        assert trail(factory, finding_id) == [CREATED, ("open", ACCEPTED)]
        world.check(jobs=2)
