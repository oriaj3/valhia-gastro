"""Tests unitarios para reservation_service y MockCalendarProvider."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlmodel import Session

from core.config import settings
from core.providers.calendar_provider import MockCalendarProvider
from core.services.alert_service import (
    count_unread_alerts,
    list_alerts,
    mark_all_alerts_read,
)
from core.services.reservation_service import (
    cancel_reservation,
    check_availability,
    complete_reservation,
    create_reservation,
    get_customer_reservations,
    modify_reservation,
)


def _future_slot(hour: int, minute: int = 0, days_ahead: int = 2) -> datetime:
    """Devuelve un datetime local futuro en la zona del restaurante."""
    tz = ZoneInfo(settings.APP_TIMEZONE)
    base = datetime.now(tz).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return base + timedelta(days=days_ahead)


def test_availability_rejects_outside_opening_hours(db_session: Session) -> None:
    """Rechaza reservas fuera de 13:00-16:00 y 19:30-23:30."""
    calendar = MockCalendarProvider()

    morning = check_availability(db_session, calendar, _future_slot(11, 30), party_size=2)
    afternoon = check_availability(db_session, calendar, _future_slot(17, 30), party_size=4)
    lunch = check_availability(db_session, calendar, _future_slot(14, 0), party_size=4)
    dinner = check_availability(db_session, calendar, _future_slot(21, 0), party_size=2)

    assert morning.available is False
    assert afternoon.available is False
    assert lunch.available is True
    assert dinner.available is True


def test_availability_deduplicates_synced_events_and_counts_external_events(
    db_session: Session,
) -> None:
    """No cuenta dos veces eventos sincronizados, pero sí suma eventos externos de Calendar."""
    calendar = MockCalendarProvider()
    slot = _future_slot(21, 0)

    res = create_reservation(
        session=db_session,
        calendar_provider=calendar,
        customer_name="Laura",
        customer_phone="34611111111",
        channel="whatsapp",
        party_size=4,
        reservation_datetime=slot,
    )
    assert res.google_event_id is not None
    assert res.google_event_id.startswith("mock_evt_")

    # Solo 1 mesa ocupada (aunque el evento exista tanto en SQLite como en MockCalendarProvider)
    avail_after_sync = check_availability(db_session, calendar, slot, party_size=2)
    assert avail_after_sync.occupied_tables == 1
    assert avail_after_sync.remaining_tables == settings.RESTAURANT_MAX_TABLES_PER_SLOT - 1

    # Añadir evento externo manual en CalendarProvider -> ahora deben ser 2 mesas ocupadas
    calendar.add_external_event("manual_gcal_ext_1", slot)
    avail_with_external = check_availability(db_session, calendar, slot, party_size=2)
    assert avail_with_external.occupied_tables == 2
    assert avail_with_external.remaining_tables == settings.RESTAURANT_MAX_TABLES_PER_SLOT - 2


def test_modify_and_cancel_reservation_sync_calendar_and_create_alerts(
    db_session: Session,
) -> None:
    """Modificar o cancelar actualiza MockCalendarProvider y crea alertas no leídas."""
    calendar = MockCalendarProvider()
    slot_1 = _future_slot(20, 30)
    slot_2 = _future_slot(21, 30)

    res = create_reservation(
        session=db_session,
        calendar_provider=calendar,
        customer_name="Carlos",
        customer_phone="user_A",
        channel="telegram",
        party_size=3,
        reservation_datetime=slot_1,
        notes="Trona",
    )
    event_id = res.google_event_id
    assert event_id in calendar.events

    # Usuario B no puede modificar ni cancelar la reserva de A
    with pytest.raises(PermissionError):
        modify_reservation(
            db_session,
            calendar,
            res.id or 0,
            customer_phone="user_B",
            new_party_size=5,
        )
    with pytest.raises(PermissionError):
        cancel_reservation(db_session, calendar, res.id or 0, customer_phone="user_B")

    # Usuario A modifica la reserva
    modified = modify_reservation(
        db_session,
        calendar,
        res.id or 0,
        customer_phone="user_A",
        new_datetime=slot_2,
        new_party_size=5,
    )
    assert modified.status == "modified"
    assert modified.party_size == 5
    assert "5 pers." in calendar.events[event_id]["summary"]
    assert count_unread_alerts(db_session) == 2

    # Usuario A cancela la reserva
    cancelled = cancel_reservation(
        db_session,
        calendar,
        res.id or 0,
        customer_phone="user_A",
        reason="Imprevisto",
    )
    assert cancelled.status == "cancelled"
    assert cancelled.google_event_id is None
    assert event_id not in calendar.events
    assert count_unread_alerts(db_session) == 3

    alerts = list_alerts(db_session)
    assert {a.alert_type for a in alerts} == {
        "new_reservation",
        "reservation_cancelled",
        "reservation_modified",
    }
    assert mark_all_alerts_read(db_session) == 3
    assert count_unread_alerts(db_session) == 0


def test_customer_reservations_and_complete_flow(db_session: Session) -> None:
    """Lista reservas activas futuras del cliente y permite completarlas."""
    calendar = MockCalendarProvider()
    slot = _future_slot(14, 0)
    res = create_reservation(
        session=db_session,
        calendar_provider=calendar,
        customer_name="Elena",
        customer_phone="sim_42",
        channel="simulator",
        party_size=2,
        reservation_datetime=slot,
    )

    active = get_customer_reservations(db_session, "sim_42")
    assert len(active) == 1
    assert active[0].id == res.id

    completed = complete_reservation(db_session, res.id or 0)
    assert completed.status == "completed"
    assert get_customer_reservations(db_session, "sim_42") == []
