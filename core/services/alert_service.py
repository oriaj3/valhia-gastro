"""Servicio de gestión de alertas internas para el panel del restaurante."""

import logging

from sqlmodel import Session, select

from core.db.models import Alert

logger = logging.getLogger(__name__)


def create_alert(
    session: Session,
    alert_type: str,
    reference_id: int,
    title: str,
    message: str,
    commit: bool = True,
    deduplicate: bool = False,
) -> Alert:
    """Crea una nueva alerta no leída en la base de datos (opcionalmente idempotente)."""
    if deduplicate:
        existing = session.exec(
            select(Alert).where(
                Alert.alert_type == alert_type,
                Alert.reference_id == reference_id,
            )
        ).first()
        if existing is not None:
            logger.debug(
                "Alerta duplicada omitida [%s] ref=%s (id=%s)",
                alert_type,
                reference_id,
                existing.id,
            )
            return existing

    alert = Alert(
        alert_type=alert_type,
        reference_id=reference_id,
        title=title,
        message=message,
        is_read=False,
    )
    session.add(alert)
    if commit:
        session.commit()
        session.refresh(alert)
    logger.info("Alerta creada [%s] ref=%s: %s", alert_type, reference_id, title)
    return alert


def list_alerts(
    session: Session,
    unread_only: bool = False,
    limit: int = 50,
) -> list[Alert]:
    """Lista las alertas ordenadas de más reciente a más antigua."""
    stmt = select(Alert)
    if unread_only:
        stmt = stmt.where(Alert.is_read.is_(False))
    stmt = stmt.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit)
    return list(session.exec(stmt).all())


def count_unread_alerts(session: Session) -> int:
    """Cuenta cuántas alertas permanecen sin leer."""
    unread = session.exec(select(Alert).where(Alert.is_read.is_(False))).all()
    return len(unread)


def mark_alert_read(session: Session, alert_id: int) -> Alert | None:
    """Marca una alerta específica como leída."""
    alert = session.get(Alert, alert_id)
    if alert is None:
        return None
    if not alert.is_read:
        alert.is_read = True
        session.add(alert)
        session.commit()
        session.refresh(alert)
    return alert


def mark_all_alerts_read(session: Session) -> int:
    """Marca todas las alertas pendientes como leídas y devuelve el total actualizado."""
    unread_alerts = list(
        session.exec(select(Alert).where(Alert.is_read.is_(False))).all()
    )
    for alert in unread_alerts:
        alert.is_read = True
        session.add(alert)
    if unread_alerts:
        session.commit()
    return len(unread_alerts)
