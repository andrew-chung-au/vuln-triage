"""Query parts that more than one module must agree on."""

from __future__ import annotations

from sqlalchemy import Select, select

from vulntriage.db.enums import FindingStatus
from vulntriage.db.models import Finding


def current_lifecycle_ids() -> Select[tuple[int | None]]:
    """The current lifecycle id of every ``open`` or ``risk accepted`` finding.

    A notification job is *current* when its ``lifecycle_id`` is one of these.
    The job of a ``fixed`` or ``withdrawn`` finding, a job from before a reopen
    (E7) and a job with no lifecycle are not current. Releasing a hold, delivery
    and the overdue metric all use this one definition.
    """
    return select(Finding.current_lifecycle_id).where(
        Finding.status.in_((FindingStatus.OPEN.value, FindingStatus.RISK_ACCEPTED.value))
    )
