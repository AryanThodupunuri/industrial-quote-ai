"""Append-only audit trail, written inside the caller's transaction."""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AuditEvent

log = logging.getLogger("industrial_quote")


def record(session: Session, rfq_id: int | None, event: str, actor: str = "system", **detail) -> None:
    session.add(AuditEvent(rfq_id=rfq_id, event=event, actor=actor, detail=detail))
    log.info("audit rfq=%s event=%s actor=%s", rfq_id, event, actor)


def history(session: Session, rfq_id: int) -> list[AuditEvent]:
    return list(session.scalars(
        select(AuditEvent).where(AuditEvent.rfq_id == rfq_id).order_by(AuditEvent.id)))
