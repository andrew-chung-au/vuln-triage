"""The owner-notification delivery worker (task 37).

Claims each pending ``top tier`` notification job, formats the plain-text
labelled-field owner message, sends it through the configured mail transport,
and records the outcome on the job. The US-13 journey is completed in the
backend: ``notification.deliver`` is recorded as a child of the job's stored
``notification.enqueue`` ``traceparent`` (task 23), so both spans share one
trace id.

Shape (modelled on the scheduler, task 38): the work is a public
``deliver_pending`` method and the time source is an injected ``now`` callable,
so a test drives delivery directly with no thread and no sleep. The thread form
(``start``/``stop``) is for production; it polls on a cadence.

Job state transitions (``NotificationState``):

- ``pending`` -> ``claimed`` -> ``sent`` on a successful send; ``Lifecycle``
  's ``owner_notified_at`` is stamped so a re-enqueue or retry sends no second
  email (``I-OWNER-ONCE``). ``sent_at`` is set.
- ``pending`` -> ``failed`` on a transport error; ``attempts`` is incremented and
  ``last_error_code`` recorded. A failed job is retried on the next poll.
- ``pending`` -> ``held: ownerless`` when the asset has neither an owner name nor
  an owner email; the asset's ownerless flag is set and nothing is sent (E2).
- ``pending`` -> ``held: owner email missing`` when the asset has a name but no
  email (A21): the owner cannot be reached, so the job is held, not failed.
- ``pending`` -> ``held: configuration error`` when the mail route is
  misconfigured (no verified sender) or the send is refused because the sender
  is not the verified sender (``I-OWNER-SENDER``): nothing is delivered and the
  job is held rather than retried against the same bad configuration.

A ``held: ownerless`` or ``held: owner email missing`` job is released to
``pending`` once the asset has an owner email: by ``PATCH /assets/{id}``
(``I-ASSET-UPDATE``), or, if the finding was ``withdrawn`` then, by the re-scan
that restores it (``I-OWNER-ONCE``). This worker's next poll then sends it. The
worker releases no held job itself. An email can be saved while the worker is
about to hold the job, so before writing one of these two holds it locks the
asset and reads the owner again (``_confirm_hold``); if there is an email by
then, the job stays as it was and the next poll sends it. The asset row is not
locked during a send.

Only a *current* job is claimed or given an owner hold
(``db.queries.current_lifecycle_ids``): its finding is ``open`` or ``risk
accepted`` and has not moved on to a later lifecycle. A poll leaves any other
unsent job as it is and records nothing, so if the finding is reinstated the next
poll handles the job. The claim and the hold repeat this check in their own
``UPDATE`` (``_update_if_current``), because a re-scan can end the finding after
the job was read. The finding is never locked: a re-scan that commits after the
claim does not wait for the send and does not recall it.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
from collections.abc import Callable

from opentelemetry.trace import Span
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from vulntriage.db.enums import NotificationKind, NotificationState
from vulntriage.db.models import Advisory, Asset, Finding, Lifecycle, NotificationJob
from vulntriage.db.queries import current_lifecycle_ids
from vulntriage.mail import settings as mail_settings
from vulntriage.mail.message import DemoDefectError, HeaderInjectionError, build_message
from vulntriage.mail.transport import (
    MailConfigurationError,
    MailTransport,
    SenderNotVerifiedError,
    build_transport,
)
from vulntriage.observability import metrics
from vulntriage.observability.logs import log_event
from vulntriage.observability.metrics import setup_metrics
from vulntriage.observability.tracing import set_span_attributes, span_from_traceparent

log = logging.getLogger(__name__)

# How often the production thread polls for deliverable jobs.
_POLL_INTERVAL = dt.timedelta(seconds=30)

# A job the worker will try to deliver on a poll: never sent, not held. A
# `failed` job retries on the next poll (the task-37 acceptance criterion).
_DELIVERABLE_STATES = (
    NotificationState.PENDING.value,
    NotificationState.FAILED.value,
)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _log_delivery_outcome(
    job: NotificationJob, finding: Finding | None, *, outcome: str, error_code: str | None
) -> None:
    """Emit the US-13 structured delivery-outcome log (#177).

    Called INSIDE the ``notification.deliver`` span (the child of the job's
    stored ``traceparent``), so the log carries the journey trace id and the
    metric/trace/log share it. Ids and outcome codes only — the attributes go
    through the allowlist in ``log_event``, so no advisory text, contact, URL or
    credential can leak. Every outcome is logged (``sent``, ``failed``,
    ``held``); the ``failed`` log is what the US-15 responder reads from Loki to
    find the failing finding (task 28 / #160). ``finding`` is None for a
    ``no_target`` hold (#193): ``vt.finding.id`` is then omitted, not invented.
    """
    attributes: dict[str, str] = {
        "vt.tier": job.tier,
        "vt.notification.kind": job.kind,
        "vt.outcome": outcome,
    }
    if finding is not None:
        attributes["vt.finding.id"] = str(finding.id)
    if error_code is not None:
        attributes["vt.error.code"] = error_code
    log_event("notification.deliver", attributes)


def _span_attributes(job: NotificationJob, finding: Finding | None) -> dict[str, str]:
    attributes = {"vt.tier": job.tier, "vt.notification.kind": job.kind}
    if finding is not None:
        attributes["vt.finding.id"] = str(finding.id)
    return attributes


def _emit_held(
    current: Span, job: NotificationJob, finding: Finding | None, error_code: str
) -> None:
    """Span outcome, one ``vt_notifications_total`` increment and the log (#193).

    The counter carries only ``vt.notification.kind`` and ``vt.outcome`` so its
    cardinality stays flat. Call INSIDE the ``notification.deliver`` span.
    """
    set_span_attributes(current, {"vt.outcome": "held", "vt.error.code": error_code})
    metrics.notifications_total.add(1, {"vt.notification.kind": job.kind, "vt.outcome": "held"})
    _log_delivery_outcome(job, finding, outcome="held", error_code=error_code)


# Telemetry `vt.error.code` for the pre-send holds; `last_error_code` on the job
# keeps the stored `held: ...` values (the dashboard and existing tests read it).
_HOLD_TELEMETRY_CODES = {
    NotificationState.HELD_OWNERLESS: "ownerless",
    NotificationState.HELD_OWNER_EMAIL_MISSING: "owner_email_missing",
}


class DeliveryWorker:
    """Delivers pending ``top tier`` owner notifications (task 37).

    ``transport`` is the mail transport; when None it is built from the mail
    settings on first use (``build_transport``), so a misconfigured route holds
    the job rather than crashing the worker. ``now`` is the injected time source.
    """

    def __init__(
        self,
        factory: sessionmaker[Session],
        transport: MailTransport | None = None,
        now: Callable[[], dt.datetime] = _now,
    ) -> None:
        self._factory = factory
        self._transport = transport
        self._now = now
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        # Metrics must exist before the first add/record; idempotent.
        setup_metrics()

    # -- the work ----------------------------------------------------------

    def deliver_pending(self) -> int:
        """Deliver every deliverable ``top tier`` job. Returns how many sent.

        Deliverable means ``pending`` or ``failed``: a failed job retries on the
        next poll (the acceptance criterion). Each job is handled in its own
        transaction so one bad job does not roll back another. Safe to call
        repeatedly: a ``sent`` job is never re-selected, a ``held`` job stays held
        until an asset change or a re-scan releases it, and a job that is not
        current is left as it is.
        """
        sent = 0
        with self._factory() as session:
            job_ids = list(
                session.scalars(
                    select(NotificationJob.id).where(
                        NotificationJob.kind == NotificationKind.TOP_TIER.value,
                        NotificationJob.state.in_(_DELIVERABLE_STATES),
                    )
                )
            )
        for job_id in job_ids:
            if self._deliver_one(job_id):
                sent += 1
        return sent

    def _deliver_one(self, job_id: int) -> bool:
        """Deliver a single job by id in its own transaction. Returns True if sent.

        A job that is not current is left unchanged, with no span, log or count.
        """
        with self._factory() as session:
            job = session.get(NotificationJob, job_id)
            if job is None or job.state not in _DELIVERABLE_STATES:
                return False  # claimed or finished by a concurrent poll

            context = self._load_context(session, job)
            if context is None:
                # No lifecycle/finding/asset: nothing deliverable; hold as a
                # configuration error so it is visible, not silently retried.
                # No finding exists, so vt.finding.id is omitted (#193).
                with span_from_traceparent(
                    "notification.deliver", job.traceparent, _span_attributes(job, None)
                ) as current:
                    self._mark_held(
                        session, job, NotificationState.HELD_CONFIGURATION_ERROR, "no_target"
                    )
                    _emit_held(current, job, None, "no_target")
                    session.commit()
                return False

            # After the check above, so a job with no lifecycle is still held. It
            # only avoids needless locks: the claim and the hold check again.
            if not self._is_current(session, job):
                return False

            asset, finding, advisory = context
            hold = self._hold_reason(asset)
            if hold is not None:
                hold = self._confirm_hold(session, job, asset)
                if hold is None or not self._update_if_current(
                    session, job, state=hold.value, last_error_code=hold.value
                ):
                    # An owner email was saved, or the finding ended, after the
                    # first read. End the transaction (it holds the asset lock);
                    # the next poll looks at the job again.
                    session.rollback()
                    return False
                with span_from_traceparent(
                    "notification.deliver", job.traceparent, _span_attributes(job, finding)
                ) as current:
                    if hold == NotificationState.HELD_OWNERLESS:
                        _set_ownerless_flag(asset)
                    _emit_held(current, job, finding, _HOLD_TELEMETRY_CODES[hold])
                    session.commit()
                return False

            # Claim, then send, then record. The stored traceparent makes
            # notification.deliver a child of the enqueue span (US-13).
            if not self._update_if_current(session, job, state=NotificationState.CLAIMED.value):
                session.rollback()  # the finding ended after the job was read
                return False

            return self._send_and_record(session, job, asset, finding, advisory)

    def _send_and_record(
        self,
        session: Session,
        job: NotificationJob,
        asset: Asset,
        finding: Finding,
        advisory: Advisory | None,
    ) -> bool:
        with span_from_traceparent(
            "notification.deliver",
            job.traceparent,
            {
                "vt.finding.id": str(finding.id),
                "vt.tier": job.tier,
                "vt.notification.kind": job.kind,
            },
        ) as current:
            start = time.monotonic()
            try:
                transport = self._get_transport()
            except MailConfigurationError as exc:
                self._mark_held(
                    session, job, NotificationState.HELD_CONFIGURATION_ERROR, "mail_config"
                )
                _emit_held(current, job, finding, "mail_config")
                session.commit()
                log.warning("notification job %s held: %s", job.id, exc)
                return False

            try:
                message = build_message(
                    sender=transport.verified_sender,
                    recipient=asset.owner_email or "",
                    finding_id=str(finding.id),
                    tier=job.tier,
                    package=finding.package,
                    fixed_version=finding.fixed_version,
                    advisory_text=advisory.summary if advisory is not None else None,
                )
            except DemoDefectError:
                # The deliberate US-15 demo defect (task 28a / #218): the job
                # fails, nothing is sent, and the log carries ids and the code
                # only (never advisory text). It retries on the next poll.
                job.state = NotificationState.FAILED.value
                job.attempts += 1
                job.last_error_code = "format_failed"
                set_span_attributes(
                    current, {"vt.outcome": "failed", "vt.error.code": "format_failed"}
                )
                metrics.notifications_total.add(
                    1, {"vt.notification.kind": job.kind, "vt.outcome": "failed"}
                )
                _log_delivery_outcome(job, finding, outcome="failed", error_code="format_failed")
                session.commit()
                log.warning("notification job %s failed to format (demo defect)", job.id)
                return False

            try:
                transport.send(message)
            except SenderNotVerifiedError:
                # The route refused the sender: hold, do not retry the same
                # configuration (I-OWNER-SENDER). Nothing was delivered.
                self._mark_held(
                    session, job, NotificationState.HELD_CONFIGURATION_ERROR, "sender_not_verified"
                )
                _emit_held(current, job, finding, "sender_not_verified")
                session.commit()
                return False
            except HeaderInjectionError:
                self._mark_held(
                    session, job, NotificationState.HELD_CONFIGURATION_ERROR, "header_injection"
                )
                _emit_held(current, job, finding, "header_injection")
                session.commit()
                return False
            except Exception as exc:  # noqa: BLE001 - a transport failure retries
                job.state = NotificationState.FAILED.value
                job.attempts += 1
                job.last_error_code = "send_failed"
                set_span_attributes(
                    current, {"vt.outcome": "failed", "vt.error.code": "send_failed"}
                )
                metrics.notifications_total.add(
                    1, {"vt.notification.kind": job.kind, "vt.outcome": "failed"}
                )
                _log_delivery_outcome(job, finding, outcome="failed", error_code="send_failed")
                session.commit()
                log.warning("notification job %s failed to send: %s", job.id, exc)
                return False

            # Sent. Stamp the lifecycle so no second email is sent for it, and
            # record the outcome metric and latency.
            job.state = NotificationState.SENT.value
            job.sent_at = self._now()
            job.attempts += 1
            lifecycle = session.get(Lifecycle, job.lifecycle_id)
            if lifecycle is not None and lifecycle.owner_notified_at is None:
                lifecycle.owner_notified_at = job.sent_at
            set_span_attributes(current, {"vt.outcome": "sent"})
            metrics.notifications_total.add(
                1, {"vt.notification.kind": job.kind, "vt.outcome": "sent"}
            )
            metrics.notification_delivery_seconds.record(
                time.monotonic() - start, {"vt.notification.kind": job.kind}
            )
            _log_delivery_outcome(job, finding, outcome="sent", error_code=None)
            session.commit()
            return True

    # -- helpers -----------------------------------------------------------

    def _get_transport(self) -> MailTransport:
        if self._transport is not None:
            return self._transport
        return build_transport()

    def _load_context(
        self, session: Session, job: NotificationJob
    ) -> tuple[Asset, Finding, Advisory | None] | None:
        """Resolve the job's lifecycle -> finding -> asset, and the advisory."""
        if job.lifecycle_id is None:
            return None
        lifecycle = session.get(Lifecycle, job.lifecycle_id)
        if lifecycle is None:
            return None
        finding = session.get(Finding, lifecycle.finding_id)
        if finding is None:
            return None
        asset = session.get(Asset, finding.asset_id)
        if asset is None:
            return None
        # A vulnerability may carry more than one advisory (merged aliases, E9);
        # order by osv_id so the delivered notification is deterministic across
        # runs and backends rather than whatever row the DB returns first.
        advisory = session.scalar(
            select(Advisory)
            .where(Advisory.vulnerability_id == finding.vulnerability_id)
            .order_by(Advisory.osv_id)
        )
        return asset, finding, advisory

    @staticmethod
    def _is_current(session: Session, job: NotificationJob) -> bool:
        return (
            session.scalar(
                select(NotificationJob.id).where(
                    NotificationJob.id == job.id,
                    NotificationJob.lifecycle_id.in_(current_lifecycle_ids()),
                )
            )
            is not None
        )

    @staticmethod
    def _update_if_current(session: Session, job: NotificationJob, **values: str) -> bool:
        """Write ``values`` to the job if it is still current and deliverable.

        Returns whether it was written. One ``UPDATE`` checks and writes, so a
        re-scan committed after the job was read is seen, with no lock on the
        finding.
        """
        result = session.execute(
            update(NotificationJob)
            .where(
                NotificationJob.id == job.id,
                NotificationJob.state.in_(_DELIVERABLE_STATES),
                NotificationJob.lifecycle_id.in_(current_lifecycle_ids()),
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            return False
        session.refresh(job)
        return True

    @staticmethod
    def _hold_reason(asset: Asset) -> NotificationState | None:
        """The hold state for this asset's owner, or None when it can be sent."""
        has_name = bool((asset.owner_name or "").strip())
        has_email = bool((asset.owner_email or "").strip())
        if not has_name and not has_email:
            return NotificationState.HELD_OWNERLESS  # E2
        if not has_email:
            return NotificationState.HELD_OWNER_EMAIL_MISSING  # A21
        return None

    def _confirm_hold(
        self, session: Session, job: NotificationJob, asset: Asset
    ) -> NotificationState | None:
        """Lock the asset, read it again and return the hold to write, or None.

        The lock is an ``UPDATE`` that changes nothing, because it works on both
        databases: Postgres takes the row lock and SQLite, which ignores ``FOR
        UPDATE``, takes its write lock. Either one waits for an asset change that
        is not committed yet, so the read after it sees that change; a later asset
        change waits for this transaction, then finds the committed hold and
        releases it. The caller must end the transaction promptly.

        It cannot deadlock with an asset change or a re-scan's release: they lock
        the asset before the job too, and this transaction holds no other lock when
        it waits here.
        """
        session.execute(
            update(Asset)
            .where(Asset.id == asset.id)
            .values(owner_email=Asset.owner_email)
            .execution_options(synchronize_session=False)
        )
        session.refresh(asset)
        session.refresh(job)
        if job.state not in _DELIVERABLE_STATES:
            return None  # finished by a concurrent poll while this one waited
        return self._hold_reason(asset)

    @staticmethod
    def _mark_held(
        session: Session, job: NotificationJob, state: NotificationState, code: str
    ) -> None:
        job.state = state.value
        job.last_error_code = code

    # -- the production thread --------------------------------------------

    def start(self) -> None:
        """Deliver once, then a daemon thread that polls on a cadence."""
        if self._thread is not None:
            return
        self._deliver_pending_safely()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="delivery", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(_POLL_INTERVAL.total_seconds())
            if self._stop.is_set():
                break
            self._deliver_pending_safely()

    def _deliver_pending_safely(self) -> None:
        try:
            self.deliver_pending()
        except Exception:  # noqa: BLE001 - a bad poll must not kill the loop
            log.exception("delivery poll failed")

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None


def _set_ownerless_flag(asset: Asset) -> None:
    """Flag the asset ownerless (E2).

    The asset model carries no dedicated ownerless boolean; an asset with
    neither owner name nor owner email *is* ownerless, which the API surfaces as
    a warning. This hook exists so the flag has one home if a column is added; it
    is a no-op today because the ownerless condition is derived from the empty
    owner fields.
    """
    return None
