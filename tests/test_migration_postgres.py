"""#201: the Alembic chain (0001, 0002, 0003) on real Postgres.

The Postgres harness builds its schema with ``Base.metadata.create_all``, so without
these cases no migration ever runs on Postgres. They drive ``alembic upgrade`` and
``downgrade`` against the ``vt-test`` database, in the style of
``test_db_migration.py`` and ``test_migration_0002.py``.

They are marked ``postgres_migration`` and run in the ``postgres-integration`` CI job
(``ci/test-integration.sh``). They are defined only when ``VT_TEST_DATABASE_URL`` is
set, with no skip marker (an added skip fails ``make verify``): without Postgres this
file collects nothing. ``conftest.pytest_configure`` applies E-GUARD to the URL before
anything connects.
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from conftest import TEST_DATABASE_URL_ENV

ON_POSTGRES = bool(os.environ.get(TEST_DATABASE_URL_ENV))

if ON_POSTGRES:
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from sqlalchemy import MetaData, Table, create_engine, inspect, insert, select, text
    from sqlalchemy.engine import Connection, Engine
    from sqlalchemy.exc import IntegrityError

    from test_db_migration import ALEMBIC_INI, EXPECTED_TABLES
    from vulntriage.db.models import Base

    pytestmark = pytest.mark.postgres_migration

    MIGRATIONS = ALEMBIC_INI.parent / "migrations"
    REASON_COLUMNS = (("assets", "scan_failure_reason"), ("scans", "failure_reason"))

    # -- helpers --------------------------------------------------------------

    def _drop_everything(engine: Engine) -> None:
        """Every application table and ``alembic_version``: ``drop_all`` keeps the latter."""
        with engine.begin() as conn:
            for table in sorted(EXPECTED_TABLES | {"alembic_version"}):
                conn.execute(text(f'DROP TABLE IF EXISTS "{table}" CASCADE'))

    @pytest.fixture()
    def engine() -> Iterator[Engine]:
        """The ``vt-test`` database, empty before and after the case."""
        eng = create_engine(os.environ[TEST_DATABASE_URL_ENV])
        _drop_everything(eng)
        try:
            yield eng
        finally:
            _drop_everything(eng)
            eng.dispose()

    def _config(connection: Connection, script_location: Path | None = None) -> Config:
        config = Config(str(ALEMBIC_INI))
        config.attributes["connection"] = connection
        if script_location is not None:
            config.set_main_option("script_location", str(script_location))
        return config

    def _migrate(engine: Engine, step: str, revision: str, script_location: Path | None = None) -> None:
        """One Alembic command, committed, on its own connection (Postgres DDL is transactional)."""
        with engine.connect() as connection:
            getattr(command, step)(_config(connection, script_location), revision)
            connection.commit()

    def _app_tables(engine: Engine) -> set[str]:
        return set(inspect(engine).get_table_names()) - {"alembic_version"}

    def _columns(engine: Engine, table: str) -> set[str]:
        return {c["name"] for c in inspect(engine).get_columns(table)}

    def _insert_asset(engine: Engine, reason: str | None) -> int:
        with engine.begin() as conn:
            assets = Table("assets", MetaData(), autoload_with=conn)
            return conn.execute(
                insert(assets).values(
                    name="svc", criticality="low", internet_facing=False,
                    repository_url="https://github.com/o/r", scan_status="scan failed",
                    scan_failure_reason=reason,
                ).returning(assets.c.id)
            ).scalar_one()

    def _insert_scan(engine: Engine, asset_id: int, reason: str | None) -> None:
        with engine.begin() as conn:
            scans = Table("scans", MetaData(), autoload_with=conn)
            conn.execute(
                insert(scans).values(
                    asset_id=asset_id, trigger="person",
                    started_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC), scan_status="scan failed",
                    failure_reason=reason, warnings=[], trace_id="t",
                )
            )

    def _accepts(engine: Engine, table: str, reason: str, asset_id: int | None = None) -> bool:
        """Whether a row with this failure reason can be inserted into ``table``."""
        try:
            if table == "assets":
                _insert_asset(engine, reason)
            else:
                _insert_scan(engine, asset_id if asset_id is not None else _insert_asset(engine, None), reason)
        except IntegrityError:
            return False
        return True

    # -- the chain ------------------------------------------------------------

    def test_the_chain_upgrades_downgrades_and_upgrades_again(engine: Engine) -> None:
        _migrate(engine, "upgrade", "head")
        assert _app_tables(engine) == EXPECTED_TABLES
        assert "released_at" in _columns(engine, "notification_jobs")  # 0003

        _migrate(engine, "downgrade", "0001")
        assert _app_tables(engine) == EXPECTED_TABLES
        assert "released_at" not in _columns(engine, "notification_jobs")

        _migrate(engine, "upgrade", "head")
        assert _app_tables(engine) == EXPECTED_TABLES
        assert "released_at" in _columns(engine, "notification_jobs")

        _migrate(engine, "downgrade", "base")
        assert _app_tables(engine) == set()

    def test_the_schema_at_head_has_no_drift_from_the_models(engine: Engine) -> None:
        _migrate(engine, "upgrade", "head")
        with engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []

    # -- 0002: the widened failure-reason checks ------------------------------

    def _check_reasons(engine: Engine, *, internal_error: bool) -> None:
        asset_id = _insert_asset(engine, None)
        for table, _ in REASON_COLUMNS:
            assert _accepts(engine, table, "internal error", asset_id) is internal_error, table
            assert _accepts(engine, table, "feed unavailable", asset_id) is True, table
            assert _accepts(engine, table, "something else", asset_id) is False, table

    def test_0002_widens_both_failure_reason_checks(engine: Engine) -> None:
        _migrate(engine, "upgrade", "0001")
        _check_reasons(engine, internal_error=False)
        _migrate(engine, "upgrade", "head")
        _check_reasons(engine, internal_error=True)

    def test_downgrading_0002_rewrites_internal_error_and_narrows_the_checks(engine: Engine) -> None:
        _migrate(engine, "upgrade", "head")
        asset_id = _insert_asset(engine, "internal error")
        _insert_scan(engine, asset_id, "internal error")

        _migrate(engine, "downgrade", "0001")

        with engine.connect() as conn:
            assert conn.execute(text("SELECT scan_failure_reason FROM assets WHERE id = :i"),
                                {"i": asset_id}).scalar_one() == "feed unavailable"
            assert conn.execute(text("SELECT failure_reason FROM scans")).scalars().all() == [
                "feed unavailable"]
        for table, _ in REASON_COLUMNS:
            assert _accepts(engine, table, "internal error", asset_id) is False, table

    # -- refused: a 0002 that widens only one table is caught -----------------

    def test_a_0002_that_widens_only_assets_fails_the_scans_check(engine: Engine, tmp_path: Path) -> None:
        """The check must fail when a migration leaves a constraint unwidened (#201 refused case)."""
        broken = tmp_path / "migrations"
        shutil.copytree(MIGRATIONS, broken, ignore=shutil.ignore_patterns("__pycache__"))
        revision = broken / "versions" / "0002_internal_error_failure_reason.py"
        source = revision.read_text()
        targets = 'TARGETS = (("assets", "scan_failure_reason"), ("scans", "failure_reason"))'
        assert targets in source
        revision.write_text(source.replace(targets, 'TARGETS = (("assets", "scan_failure_reason"),)'))

        _migrate(engine, "upgrade", "head", broken)

        with pytest.raises(AssertionError) as caught:
            _check_reasons(engine, internal_error=True)
        assert str(caught.value).startswith("scans"), str(caught.value)  # the scans assertion tripped
        with engine.connect() as conn:
            current = conn.execute(select(text("version_num")).select_from(text("alembic_version"))).scalar_one()
        assert current == "0003"
