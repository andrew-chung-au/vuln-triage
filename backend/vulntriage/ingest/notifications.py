"""Top-tier notification jobs: creation (issue #83, task 10a) and release from a hold.

When a finding is ``open`` and in the top tier (``P1``, US-8), the backend
creates exactly one ``top tier`` ``NotificationJob`` per finding lifecycle, with
the idempotency key from ``docs/architecture.md`` § Routing and notifications:
``(lifecycle id, kind)`` for ``top tier``. A second refresh or a retry creates
no duplicate (the ``idempotency_key`` unique constraint enforces it). Delivery
(claim, email, ``sent``/``failed``) is the task-37 worker; this module creates
the job, marks the lifecycle's P1 entry, and releases a job held for a missing
owner email (``release_held_jobs``: #281, #285).

``due_at`` follows the A27 windows (P1 7 days, P2 14, P3 30, P4 90) from the
lifecycle start. The ``traceparent`` is the W3C context of the
``notification.enqueue`` span this module opens (task 23); it is a valid
non-zero value, never null, and never changes once set.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vulntriage.observability.tracing import current_traceparent, span

from vulntriage.db.enums import (
    FindingStatus,
    NotificationKind,
    NotificationRecipient,
    NotificationState,
    Tier,
)
from vulntriage.db.models import Asset, Finding, Lifecycle, NotificationJob
from vulntriage.db.queries import current_lifecycle_ids

# A27 US-9 windows from the lifecycle start, by the finding's tier.
_DUE_WINDOW = {
    Tier.P1.value: dt.timedelta(days=7),
    Tier.P2.value: dt.timedelta(days=14),
    Tier.P3.value: dt.timedelta(days=30),
    Tier.P4.value: dt.timedelta(days=90),
}

TOP_TIER = Tier.P1.value

# Holds caused by a missing owner email, so an owner email releases them. A
# ``held: configuration error`` job is not one of them.
_RELEASABLE_STATES = (
    NotificationState.HELD_OWNERLESS.value,
    NotificationState.HELD_OWNER_EMAIL_MISSING.value,
)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def due_at_for(tier: str, started_at: dt.datetime) -> dt.datetime:
    return started_at + _DUE_WINDOW.get(tier, _DUE_WINDOW[Tier.P4.value])


def idempotency_key(lifecycle_id: int, kind: str) -> str:
    """The (lifecycle id, kind) key for top tier / signals changed / issue close."""
    return f"{lifecycle_id}:{kind}"


def create_top_tier_jobs(session: Session, asset_id: int) -> int:
    """Create a ``top tier`` job for each P1 ``open`` finding of the asset.

    Returns how many jobs were created this call. Idempotent per lifecycle: a
    finding already holding a ``top tier`` job for its current lifecycle creates
    none. Called on the scan/refresh path after ranking, with the rank lock held
    (``vulntriage.db.locks``): on Postgres no other scan or refresh can then add the
    same job after the check below, so the rollback for an existing job, which would
    also lose the caller's work and its lock, is not reached.

    Runs inside a ``notification.enqueue`` span: each job created this call
    stores that span's W3C ``traceparent`` (task 23), so the backend's later
    ``notification.deliver`` (task 37) is a child of it and the US-13 journey
    shares one trace id. The span is opened even when no job is created; its
    ``traceparent`` is a valid non-zero value in every configuration (A40).
    """
    with span("notification.enqueue", {"vt.asset.id": str(asset_id)}):
        return _create_top_tier_jobs(session, asset_id, current_traceparent())


def _create_top_tier_jobs(session: Session, asset_id: int, traceparent: str) -> int:
    created = 0
    findings = session.scalars(
        select(Finding).where(
            Finding.asset_id == asset_id,
            Finding.status == FindingStatus.OPEN.value,
            Finding.tier == TOP_TIER,
        )
    )
    for finding in findings:
        if finding.current_lifecycle_id is None:
            continue
        lifecycle = session.get(Lifecycle, finding.current_lifecycle_id)
        if lifecycle is None:
            continue
        key = idempotency_key(lifecycle.id, NotificationKind.TOP_TIER.value)
        if session.scalar(
            select(NotificationJob).where(NotificationJob.idempotency_key == key)
        ) is not None:
            continue  # one job per lifecycle (US-8)

        # Mark the lifecycle's P1 entry and set the real US-9 due date.
        if lifecycle.entered_p1_at is None:
            lifecycle.entered_p1_at = _now()
        lifecycle.due_at = due_at_for(TOP_TIER, lifecycle.started_at)
        lifecycle.highest_tier = TOP_TIER

        job = NotificationJob(
            lifecycle_id=lifecycle.id,
            kind=NotificationKind.TOP_TIER.value,
            recipient=NotificationRecipient.OWNER.value,  # top tier -> the asset owner
            idempotency_key=key,
            state=NotificationState.PENDING.value,
            traceparent=traceparent,
            tier=TOP_TIER,
        )
        session.add(job)
        try:
            session.flush()  # surface the unique-key violation now
        except IntegrityError:
            session.rollback()
            continue
        created += 1
    return created


def release_held_jobs(
    session: Session,
    asset_id: int,
    released_at: dt.datetime,
    *,
    finding_ids: Sequence[int] | None = None,
) -> None:
    """Release the asset's owner holds to ``pending`` if it has an owner email.

    The one release rule, used by ``PATCH /assets/{id}`` for the whole asset and by
    a re-scan for only the given ``finding_ids``. Only a current job
    (``current_lifecycle_ids``) held for a missing owner or owner email is released;
    a ``held: configuration error`` job is not. A released job has no error code and
    the given ``released_at``. Nothing is sent here: the delivery worker's next poll
    does that.

    The caller already holds the asset's row lock (on SQLite, the write lock) in
    this transaction. The worker takes the same lock before it writes a hold
    (``DeliveryWorker._confirm_hold``), so a hold is either committed and seen here,
    or checked against the stored owner afterwards.
    """
    # Read the column, not a loaded asset: a concurrent update may have changed the
    # email before this transaction got the lock.
    email = session.scalar(select(Asset.owner_email).where(Asset.id == asset_id))
    if not (email or "").strip():
        return
    lifecycle_ids = current_lifecycle_ids().where(Finding.asset_id == asset_id)
    if finding_ids is not None:
        lifecycle_ids = lifecycle_ids.where(Finding.id.in_(finding_ids))
    session.execute(
        update(NotificationJob)
        .where(
            NotificationJob.state.in_(_RELEASABLE_STATES),
            NotificationJob.lifecycle_id.in_(lifecycle_ids),
        )
        .values(
            state=NotificationState.PENDING.value, last_error_code=None, released_at=released_at
        )
        .execution_options(synchronize_session=False)
    )


def withdrawn_finding_ids(session: Session, asset_id: int) -> list[int]:
    """The asset's ``withdrawn`` findings: those a re-scan could restore."""
    return list(
        session.scalars(
            select(Finding.id).where(
                Finding.asset_id == asset_id, Finding.status == FindingStatus.WITHDRAWN.value
            )
        )
    )


def release_restored_jobs(
    session: Session, asset_id: int, withdrawn_before: Sequence[int]
) -> None:
    """Release the held jobs of the findings this re-scan restored (E4).

    ``withdrawn_before`` are the findings that were ``withdrawn`` when the re-scan
    began matching. Which of them are restored is read from the database, because
    ``create_top_tier_jobs`` can roll the restore back. If there are none, the asset
    is not locked.

    Call this after the last feed call, since the asset stays locked until the
    commit. The lock waits for an asset change that is not committed yet, so the
    email read after it is that change's; a later asset change waits for this
    re-scan, then sees the restored finding and releases the job itself. The lock is
    an ``UPDATE`` that changes nothing because SQLite ignores ``FOR UPDATE``.
    """
    restored = current_lifecycle_ids().where(Finding.id.in_(withdrawn_before))
    if not withdrawn_before or session.scalar(restored.limit(1)) is None:
        return
    session.execute(
        update(Asset)
        .where(Asset.id == asset_id)
        .values(owner_email=Asset.owner_email)
        .execution_options(synchronize_session=False)
    )
    # The findings among these that are still withdrawn have no current job.
    release_held_jobs(session, asset_id, _now(), finding_ids=withdrawn_before)
