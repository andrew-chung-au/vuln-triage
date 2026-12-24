"""I-OWNER-ONCE: a finding that ends while the delivery worker polls its job (#287).

The re-scan and the worker run on two real connections to one database: Postgres
when ``VT_TEST_DATABASE_URL`` is set, else a SQLite file (see
``test_asset_release_race.py``, which also gives every wait its timeout).
"""

from __future__ import annotations

from typing import Any

import pytest

from test_asset_release import PENDING, SENT, job_row, overdue, poll
from test_asset_release_race import Side, factory  # noqa: F401 - factory is a fixture
from test_ended_findings import ENDED, FAILED, new_sink, recipients, rescan
from test_notifications import VERIFIED_SENDER, _only_job, _seed_p1_asset
from vulntriage.db.models import Asset
from vulntriage.mail.delivery import DeliveryWorker
from vulntriage.mail.transport import RecordingTransport

pytestmark = pytest.mark.sqlite_integration

OWNERS = pytest.mark.parametrize(
    ("owner_name", "owner_email"),
    [("Ada", "ada@team.example"), ("Ada", None), (None, None)],
    ids=["claim", "hold-name-only", "hold-ownerless"],
)


@OWNERS
@ENDED
def test_finding_ends_between_the_workers_read_and_its_claim_or_hold(
    factory, ended, owner_name, owner_email  # noqa: F811 - pytest fixture
) -> None:  # type: ignore[no-untyped-def]
    asset_id = _seed_p1_asset(factory, owner_name=owner_name, owner_email=owner_email)
    before = job_row(factory, _only_job(factory).id)
    sink = new_sink()
    worker = DeliveryWorker(factory, transport=sink)
    read_owner = worker._hold_reason
    decisions: list[Any] = []

    def decide(asset: Asset) -> Any:
        """The worker has read the job, the finding and the owner by now."""
        reason = read_owner(asset)
        decisions.append(reason)
        if len(decisions) == 1:
            Side(lambda: rescan(factory, asset_id, ended)).finish()
        return reason

    worker._hold_reason = decide  # type: ignore[method-assign]
    Side(worker.deliver_pending).finish()

    assert (decisions[0] is None) is (owner_email is not None)
    assert sink.sent == []
    assert before["state"] == PENDING
    assert job_row(factory, before["id"]) == before


@pytest.mark.parametrize("mail_works", [True, False], ids=["send-succeeds", "send-fails"])
@ENDED
def test_finding_ends_while_the_mail_is_being_sent(
    factory, ended, mail_works  # noqa: F811 - pytest fixture
) -> None:  # type: ignore[no-untyped-def]
    """On Postgres the re-scan commits before ``send`` returns, so it does not wait.

    SQLite locks the whole file during a send, so there the re-scan runs right
    after the poll; the result for the job is the same.
    """
    asset_id = _seed_p1_asset(factory)
    job = _only_job(factory)
    during_the_send = factory.kw["bind"].dialect.name == "postgresql"

    class EndingTransport(RecordingTransport):
        def send(self, message: Any) -> None:
            if during_the_send:
                Side(lambda: rescan(factory, asset_id, ended)).finish()
            if not mail_works:
                raise RuntimeError("smtp down")
            super().send(message)

    mail = EndingTransport(VERIFIED_SENDER)
    Side(DeliveryWorker(factory, transport=mail).deliver_pending).finish()
    if not during_the_send:
        rescan(factory, asset_id, ended)

    row = job_row(factory, job.id)
    assert (row["state"], row["attempts"]) == (SENT if mail_works else FAILED, 1)
    assert len(mail.sent) == (1 if mail_works else 0)

    later = new_sink()
    poll(factory, later)
    assert recipients(later) == []
    assert job_row(factory, job.id) == row
    assert overdue(factory, row["sent_at"] or row["created_at"]) == ([0] if mail_works else [])
