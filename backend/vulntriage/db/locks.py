"""The rank lock: one transaction at a time changes ranks or what they are made from (#292).

A finding's rank comes from its asset, its own row and its CVE's signal, and assets
share CVEs. A re-scan, a signal refresh and a criticality or exposure change each
write several of these rows, so without one order they can deadlock, or rank from a
value that another of them is replacing.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

# Any fixed number; it is the only advisory lock the application takes.
_RANK_LOCK_KEY = 292


def lock_ranks(session: Session) -> None:
    """Take the rank lock until the transaction ends, and forget what was read before.

    Call it before the transaction's first write to an asset, finding or signal, and
    never before a feed call. Its holders cannot wait for each other, so they may lock
    signals, findings and the asset in any order. The others need no rank lock, because
    none of them holds a row that a holder needs while it waits for one of the holder's:
    a risk acceptance locks one finding and nothing else, and an owner change and the
    delivery worker lock the asset before an existing job, as every holder does.

    Everything loaded is read again afterwards, because the previous holder may have
    changed it. On SQLite this takes no lock: the file lock admits one writer at a time.
    """
    session.flush()
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _RANK_LOCK_KEY})
    session.expire_all()
