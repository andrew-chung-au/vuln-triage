"""I-ASSET-UPDATE (#281): migration 0003 adds ``notification_jobs.released_at``.

Drives Alembic with job rows already stored, on SQLite and, under
``make test-integration``, on Postgres. The Postgres test database is shared and
the harness does not drop ``alembic_version``, so the fixture here does.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from test_asset_release import EMAIL, job_row, lead_client, patch
from test_db_migration import alembic_config

pytestmark = pytest.mark.sqlite_integration

STATES = [
    "pending", "claimed", "sent", "failed", "held: ownerless", "held: owner email missing",
    "held: configuration error",
]
CHECKS = {f"ck_notification_jobs_{c}" for c in ("kind", "recipient", "state", "tier")}


def _drop_version_table(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))


@pytest.fixture()
def engine(db_engine: Engine) -> Iterator[Engine]:
    _drop_version_table(db_engine)
    try:
        yield db_engine
    finally:
        _drop_version_table(db_engine)


def _migrate(engine: Engine, step: Any, revision: str) -> None:
    with engine.connect() as connection:
        step(alembic_config(connection), revision)
        connection.commit()


def _insert(engine: Engine, table: str, **values: Any) -> int:
    columns = ", ".join(values)
    names = ", ".join(f":{name}" for name in values)
    with engine.begin() as connection:
        return connection.execute(
            text(f"INSERT INTO {table} ({columns}) VALUES ({names}) RETURNING id"), values
        ).scalar_one()


def _insert_job(engine: Engine, lifecycle_id: int, key: str, state: str, **extra: Any) -> int:
    values: dict[str, Any] = {
        "lifecycle_id": lifecycle_id, "kind": "top tier", "recipient": "owner",
        "idempotency_key": key, "state": state, "attempts": 1,
        "last_error_code": state if state.startswith("held") else None,
        "traceparent": "00-x", "tier": "P1", "created_at": "2026-01-01 00:00:00.000000+00:00",
        **extra,
    }
    return _insert(engine, "notification_jobs", **values)


def _seed_finding(engine: Engine) -> tuple[int, int]:
    """An asset with no owner and one open finding; returns asset and lifecycle ids."""
    when = "2026-01-01 00:00:00.000000+00:00"
    asset = _insert(
        engine, "assets", name="svc", criticality="high", internet_facing=True,
        repository_url="https://github.com/o/r", scan_status="scanned, findings",
    )
    vulnerability = _insert(engine, "vulnerabilities", identity_key="GHSA-1")
    finding = _insert(
        engine, "findings", asset_id=asset, vulnerability_id=vulnerability, ecosystem="PyPI",
        package="p", status="open", tier="P1", rank_inputs="{}", rank_reason="",
        first_detected_at=when, stale=False, signals_changed=False,
    )
    lifecycle = _insert(
        engine, "lifecycles", finding_id=finding, number=1, started_at=when, due_at=when,
        highest_tier="P1",
    )
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE findings SET current_lifecycle_id = :l WHERE id = :f"),
            {"l": lifecycle, "f": finding},
        )
    return asset, lifecycle


def _jobs(engine: Engine) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT * FROM notification_jobs ORDER BY id"))
        return [dict(row) for row in rows.mappings()]


def _columns(engine: Engine) -> dict[str, bool]:
    return {c["name"]: c["nullable"] for c in inspect(engine).get_columns("notification_jobs")}


def _assert_constraints(engine: Engine, lifecycle_id: int) -> None:
    inspector = inspect(engine)
    checks = {c["name"] for c in inspector.get_check_constraints("notification_jobs")}
    assert checks == CHECKS
    uniques = {u["name"] for u in inspector.get_unique_constraints("notification_jobs")}
    assert uniques == {"uq_notification_jobs_idempotency_key"}
    foreign_keys = {f["name"] for f in inspector.get_foreign_keys("notification_jobs")}
    assert foreign_keys == {"fk_notification_jobs_lifecycle_id_lifecycles"}
    # They are enforced, not only listed.
    with pytest.raises(IntegrityError):
        _insert_job(engine, lifecycle_id, "key-0", "pending")
    for column in ("kind", "recipient", "state", "tier"):
        with pytest.raises(IntegrityError):
            _insert_job(engine, lifecycle_id, "new", **{"state": "pending", column: "nope"})


def test_upgrade_and_downgrade_keep_the_job_rows_and_constraints(engine: Engine) -> None:
    _migrate(engine, command.upgrade, "0002")
    _, lifecycle = _seed_finding(engine)
    for number, state in enumerate(STATES):
        _insert_job(engine, lifecycle, f"key-{number}", state)
    before, columns = _jobs(engine), _columns(engine)
    assert len(before) == len(STATES) and "released_at" not in columns

    _migrate(engine, command.upgrade, "0003")
    assert _columns(engine) == {**columns, "released_at": True}
    assert _jobs(engine) == [{**row, "released_at": None} for row in before]
    _assert_constraints(engine, lifecycle)

    with engine.begin() as connection:
        connection.execute(
            text("UPDATE notification_jobs SET released_at = :t WHERE idempotency_key = 'key-0'"),
            {"t": "2026-02-01 00:00:00.000000+00:00"},
        )
    _migrate(engine, command.downgrade, "0002")
    assert _columns(engine) == columns
    assert _jobs(engine) == before  # created_at included, which times the job again
    _assert_constraints(engine, lifecycle)


def test_a_job_held_before_the_upgrade_is_released_by_the_next_real_change(engine: Engine) -> None:
    _migrate(engine, command.upgrade, "0002")
    asset, lifecycle = _seed_finding(engine)
    with engine.begin() as connection:
        connection.execute(text("UPDATE assets SET owner_email = :e"), {"e": EMAIL})
    job = _insert_job(engine, lifecycle, "key", "held: ownerless")

    _migrate(engine, command.upgrade, "head")
    factory = sessionmaker(engine, expire_on_commit=False)
    held = job_row(factory, job)
    assert (held["state"], held["released_at"]) == ("held: ownerless", None)
    assert held["created_at"] == dt.datetime(2026, 1, 1, tzinfo=dt.UTC)

    patch(lead_client(factory), asset, criticality="low")
    released = job_row(factory, job)
    assert released["state"] == "pending" and released["released_at"] is not None
