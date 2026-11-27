"""Servicio de dominio para reservas de mesas sincronizadas con CalendarProvider."""

from datetime import datetime, time, timedelta, timezone
import logging
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlmodel import Session, select

from core.config import settings
from core.db.models import Reservation, utc_now
from core.providers.calendar_provider import CalendarProvider
from core.services.alert_service import create_alert

logger = logging.getLogger(__name__)

LUNCH_START = time(13, 0)
LUNCH_END = time(16, 0)
DINNER_START = time(19, 30)
DINNER_END = time(23, 30)
DEFAULT_SLOT_MINUTES = 90
ACTIVE_RESERVATION_STATUSES = ("confirmed", "modified")


class AvailabilityResult(BaseModel):
    """Resultado detallado de comprobación de disponibilidad de mesas."""

    available: bool
    remaining_tables: int
    occupied_tables: int
    reason: str | None = None


def _to_local_datetime(dt: datetime) -> datetime:
    """Convierte un datetime a la zona horaria del restaurante."""
    tz = ZoneInfo(settings.APP_TIMEZONE)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def _to_utc_aware(dt: datetime) -> datetime:
    """Convierte un datetime (naive en APP_TIMEZONE o aware) a UTC con tzinfo."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ZoneInfo(settings.APP_TIMEZONE)).astimezone(timezone.utc)
    return dt.astimezone(timezone.utc)


def _db_dt_to_utc(dt: datetime) -> datetime:
    """Normaliza a UTC un datetime leído de SQLite (naive almacenado en UTC o aware)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_within_opening_hours(dt: datetime) -> bool:
    """Valida si la hora cae dentro de las franjas de comidas (13:00-16:00) o cenas (19:30-23:30)."""
    local_dt = _to_local_datetime(dt)
    slot_time = local_dt.time()
    in_lunch = LUNCH_START <= slot_time <= LUNCH_END
    in_dinner = DINNER_START <= slot_time <= DINNER_END
    return in_lunch or in_dinner


def check_availability(
    session: Session,
    calendar_provider: CalendarProvider,
    reservation_datetime: datetime,
    party_size: int,
    duration_minutes: int = DEFAULT_SLOT_MINUTES,
    exclude_reservation_id: int | None = None,
) -> AvailabilityResult:
    """Comprueba horario y aforo combinando SQLite y CalendarProvider sin duplicar eventos."""
    if party_size < 1:
        return AvailabilityResult(
            available=False,
            remaining_tables=0,
            occupied_tables=0,
            reason="El número de comensales debe ser al menos 1.",
        )

    if not is_within_opening_hours(reservation_datetime):
        return AvailabilityResult(
            available=False,
            remaining_tables=0,
            occupied_tables=0,
            reason=(
                "Horario fuera de servicio. Atendemos comidas de 13:00 a 16:00 "
                "y cenas de 19:30 a 23:30."
            ),
        )

    slot_start = _to_utc_aware(reservation_datetime)
    slot_end = slot_start + timedelta(minutes=duration_minutes)

    active_reservations = list(
        session.exec(
            select(Reservation).where(
                Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
            )
        ).all()
    )

    excluded_event_ids: set[str] = set()
    overlapping_db: list[Reservation] = []
    for res in active_reservations:
        if exclude_reservation_id is not None and res.id == exclude_reservation_id:
            if res.google_event_id:
                excluded_event_ids.add(res.google_event_id)
            continue

        res_start = _db_dt_to_utc(res.reservation_datetime)
        res_end = res_start + timedelta(minutes=duration_minutes)
        if res_start < slot_end and res_end > slot_start:
            overlapping_db.append(res)

    sqlite_event_ids = {
        res.google_event_id for res in overlapping_db if res.google_event_id
    }

    calendar_event_ids = calendar_provider.list_overlapping_event_ids(
        slot_start,
        duration_minutes=duration_minutes,
    )
    external_only_ids = [
        event_id
        for event_id in calendar_event_ids
        if event_id not in sqlite_event_ids and event_id not in excluded_event_ids
    ]

    occupied_tables = len(overlapping_db) + len(external_only_ids)
    max_tables = settings.RESTAURANT_MAX_TABLES_PER_SLOT
    remaining_tables = max(0, max_tables - occupied_tables)
    available = remaining_tables > 0

    return AvailabilityResult(
        available=available,
        remaining_tables=remaining_tables,
        occupied_tables=occupied_tables,
        reason=None if available else "No quedan mesas disponibles en esa franja horaria.",
    )


def create_reservation(
    session: Session,
    calendar_provider: CalendarProvider,
    customer_name: str,
    customer_phone: str,
    channel: str,
    party_size: int,
    reservation_datetime: datetime,
    notes: str | None = None,
) -> Reservation:
    """Crea una reserva confirmada en SQLite y la sincroniza con CalendarProvider."""
    availability = check_availability(
        session=session,
        calendar_provider=calendar_provider,
        reservation_datetime=reservation_datetime,
        party_size=party_size,
    )
    if not availability.available:
        raise ValueError(availability.reason or "No hay disponibilidad para esa fecha y hora.")

    now = utc_now()
    res_utc = _to_utc_aware(reservation_datetime)

    reservation = Reservation(
        customer_name=customer_name.strip(),
        customer_phone=customer_phone.strip(),
        channel=channel,
        party_size=party_size,
        reservation_datetime=res_utc,
        status="confirmed",
        google_event_id=None,
        notes=notes,
        created_at=now,
        updated_at=now,
    )
    session.add(reservation)
    session.commit()
    session.refresh(reservation)

    event_id = calendar_provider.create_event(reservation)
    reservation.google_event_id = event_id
    session.add(reservation)

    local_dt = _to_local_datetime(_db_dt_to_utc(reservation.reservation_datetime))
    channel_label = {
        "whatsapp": "WhatsApp",
        "telegram": "Telegram",
        "simulator": "Simulador",
        "web": "Simulador",
    }.get(reservation.channel, reservation.channel.capitalize())
    create_alert(
        session=session,
        alert_type="new_reservation",
        reference_id=reservation.id or 0,
        title=f"Nueva reserva #{reservation.id}",
        message=(
            f"{reservation.customer_name} ({channel_label}) · "
            f"{reservation.party_size} pers. · {local_dt.strftime('%d/%m %H:%M')}"
        ),
        commit=False,
        deduplicate=True,
    )

    session.commit()
    session.refresh(reservation)
    logger.info("Reserva #%s creada para %s (%s).", reservation.id, reservation.customer_name, event_id)
    return reservation


def _get_reservation_or_raise(session: Session, reservation_id: int) -> Reservation:
    """Recupera una reserva por ID o lanza ValueError si no existe."""
    reservation = session.get(Reservation, reservation_id)
    if reservation is None:
        raise ValueError(f"Reserva #{reservation_id} no encontrada.")
    return reservation


def _verify_reservation_ownership(
    reservation: Reservation,
    customer_phone: str | None,
    channel: str | None = None,
) -> None:
    """Impide que un cliente modifique o cancele reservas de otro usuario o canal."""
    if customer_phone is not None and reservation.customer_phone != customer_phone:
        raise PermissionError(
            f"La reserva #{reservation.id} no pertenece al cliente indicado."
        )
    if channel is not None and reservation.channel != channel:
        raise PermissionError(
            f"La reserva #{reservation.id} no pertenece al canal indicado."
        )


def modify_reservation(
    session: Session,
    calendar_provider: CalendarProvider,
    reservation_id: int,
    customer_phone: str | None = None,
    channel: str | None = None,
    new_datetime: datetime | None = None,
    new_party_size: int | None = None,
    new_notes: str | None = None,
) -> Reservation:
    """Modifica una reserva existente, actualiza el calendario y genera alerta automática."""
    reservation = _get_reservation_or_raise(session, reservation_id)
    _verify_reservation_ownership(reservation, customer_phone, channel=channel)

    if reservation.status not in ACTIVE_RESERVATION_STATUSES:
        raise ValueError(
            f"No se puede modificar la reserva #{reservation.id} en estado '{reservation.status}'."
        )

    old_local = _to_local_datetime(_db_dt_to_utc(reservation.reservation_datetime))
    old_party_size = reservation.party_size

    target_dt = (
        _to_utc_aware(new_datetime)
        if new_datetime is not None
        else _db_dt_to_utc(reservation.reservation_datetime)
    )
    target_party_size = new_party_size if new_party_size is not None else reservation.party_size

    availability = check_availability(
        session=session,
        calendar_provider=calendar_provider,
        reservation_datetime=target_dt,
        party_size=target_party_size,
        exclude_reservation_id=reservation.id,
    )
    if not availability.available:
        raise ValueError(availability.reason or "No hay disponibilidad para el nuevo horario.")

    reservation.reservation_datetime = target_dt
    reservation.party_size = target_party_size
    if new_notes is not None:
        reservation.notes = new_notes
    reservation.status = "modified"
    reservation.updated_at = utc_now()

    if reservation.google_event_id:
        calendar_provider.update_event(reservation.google_event_id, reservation)
    else:
        reservation.google_event_id = calendar_provider.create_event(reservation)

    session.add(reservation)

    new_local = _to_local_datetime(target_dt)
    create_alert(
        session=session,
        alert_type="reservation_modified",
        reference_id=reservation.id or reservation_id,
        title=f"Reserva #{reservation.id} modificada",
        message=(
            f"{reservation.customer_name} ({reservation.customer_phone}) cambió su reserva de "
            f"{old_local.strftime('%d/%m/%Y %H:%M')} ({old_party_size} pers.) a "
            f"{new_local.strftime('%d/%m/%Y %H:%M')} ({target_party_size} pers.)."
        ),
        commit=False,
    )

    session.commit()
    session.refresh(reservation)
    return reservation


def cancel_reservation(
    session: Session,
    calendar_provider: CalendarProvider,
    reservation_id: int,
    customer_phone: str | None = None,
    channel: str | None = None,
    reason: str | None = None,
) -> Reservation:
    """Cancela una reserva, elimina su evento del calendario y crea una alerta no leída."""
    reservation = _get_reservation_or_raise(session, reservation_id)
    _verify_reservation_ownership(reservation, customer_phone, channel=channel)

    if reservation.status == "cancelled":
        return reservation
    if reservation.status == "completed":
        raise ValueError("No se puede cancelar una reserva ya completada.")

    if reservation.google_event_id:
        calendar_provider.delete_event(reservation.google_event_id)
        reservation.google_event_id = None

    reservation.status = "cancelled"
    reservation.updated_at = utc_now()
    if reason:
        reservation.notes = f"{reservation.notes} | Cancelación: {reason}".strip(" |")

    session.add(reservation)

    local_dt = _to_local_datetime(_db_dt_to_utc(reservation.reservation_datetime))
    reason_suffix = f" Motivo: {reason}." if reason else ""
    create_alert(
        session=session,
        alert_type="reservation_cancelled",
        reference_id=reservation.id or reservation_id,
        title=f"Reserva #{reservation.id} cancelada",
        message=(
            f"{reservation.customer_name} ({reservation.customer_phone}) canceló su reserva del "
            f"{local_dt.strftime('%d/%m/%Y %H:%M')} para {reservation.party_size} pers.{reason_suffix}"
        ),
        commit=False,
    )

    session.commit()
    session.refresh(reservation)
    return reservation


def complete_reservation(session: Session, reservation_id: int) -> Reservation:
    """Marca una reserva activa como completada desde el panel de administración."""
    reservation = _get_reservation_or_raise(session, reservation_id)
    if reservation.status not in ACTIVE_RESERVATION_STATUSES:
        raise ValueError(
            f"Solo se pueden completar reservas activas (actual: '{reservation.status}')."
        )
    reservation.status = "completed"
    reservation.updated_at = utc_now()
    session.add(reservation)
    session.commit()
    session.refresh(reservation)
    return reservation


def get_customer_reservations(
    session: Session,
    customer_phone: str,
    channel: str | None = None,
    now: datetime | None = None,
) -> list[Reservation]:
    """Devuelve reservas activas de hoy o futuras pertenecientes al cliente y canal."""
    reference_utc = _to_utc_aware(now) if now is not None else utc_now()
    stmt = select(Reservation).where(
        Reservation.customer_phone == customer_phone,
        Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
    )
    if channel is not None:
        stmt = stmt.where(Reservation.channel == channel)
    rows = list(
        session.exec(
            stmt.order_by(Reservation.reservation_datetime.asc())
        ).all()
    )
    return [
        res for res in rows if _db_dt_to_utc(res.reservation_datetime) >= reference_utc
    ]


def list_reservations(
    session: Session,
    status: str | None = None,
    limit: int = 100,
) -> list[Reservation]:
    """Lista reservas para el panel de administración."""
    stmt = select(Reservation)
    if status:
        stmt = stmt.where(Reservation.status == status)
    stmt = stmt.order_by(Reservation.reservation_datetime.asc()).limit(limit)
    return list(session.exec(stmt).all())
