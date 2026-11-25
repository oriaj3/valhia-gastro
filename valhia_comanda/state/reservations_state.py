"""Estado reactivo y DTO serializable para la Agenda de Reservas (/reservas)."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel
import reflex as rx

from core.config import settings
from core.db.database import init_db, session_scope
from core.providers.calendar_provider import get_calendar_provider
from core.services import reservation_service
from core.services.alert_service import count_unread_alerts
from valhia_comanda.state.auth_state import AuthState


class ReservationDTO(BaseModel):
    """DTO plano de reserva para renderizado reactivo."""

    id: int
    customer_name: str
    customer_phone: str
    channel: str
    party_size: int
    datetime_str: str
    status: str
    google_event_id: str
    has_google_event: bool
    is_mock_event: bool
    notes: str
    has_notes: bool
    is_active: bool


def _to_local(dt: datetime) -> datetime:
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE))


class ReservationsState(rx.State):
    """Gestiona filtros por fecha/estado y acciones sobre reservas."""

    reservations: list[ReservationDTO] = []
    date_filter: str = "upcoming"
    status_filter: str = "all"
    is_loading: bool = False

    def _load_from_db(self) -> int:
        init_db()
        tz = ZoneInfo(settings.APP_TIMEZONE)
        now_local = datetime.now(timezone.utc).astimezone(tz)
        today_date = now_local.date()
        today_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)

        with session_scope() as session:
            target_status = None if self.status_filter == "all" else self.status_filter
            rows = reservation_service.list_reservations(
                session,
                status=target_status,
                limit=200,
            )

            dtos: list[ReservationDTO] = []
            for row in rows:
                local_dt = _to_local(row.reservation_datetime)
                if self.date_filter == "today" and local_dt.date() != today_date:
                    continue
                if self.date_filter == "upcoming" and local_dt < today_start:
                    continue

                event_id = (row.google_event_id or "").strip()
                notes_str = (row.notes or "").strip()
                dtos.append(
                    ReservationDTO(
                        id=row.id or 0,
                        customer_name=row.customer_name,
                        customer_phone=row.customer_phone,
                        channel=row.channel,
                        party_size=row.party_size,
                        datetime_str=local_dt.strftime("%d/%m/%Y %H:%M"),
                        status=row.status,
                        google_event_id=event_id,
                        has_google_event=bool(event_id),
                        is_mock_event=event_id.startswith("mock_evt_"),
                        notes=notes_str,
                        has_notes=bool(notes_str),
                        is_active=row.status in {"confirmed", "modified"},
                    )
                )

            self.reservations = dtos
            return count_unread_alerts(session)

    @rx.var
    def reservations_count(self) -> int:
        return len(self.reservations)

    @rx.event
    async def load_reservations(self) -> None:
        """Carga las reservas y sincroniza el contador de alertas."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return
        self.is_loading = True
        yield
        try:
            unread = self._load_from_db()
            auth.unread_alerts_count = unread
        finally:
            self.is_loading = False

    @rx.event
    async def set_date_filter(self, value: str) -> None:
        self.date_filter = value
        unread = self._load_from_db()
        auth = await self.get_state(AuthState)
        auth.unread_alerts_count = unread

    @rx.event
    async def set_status_filter(self, value: str) -> None:
        self.status_filter = value
        unread = self._load_from_db()
        auth = await self.get_state(AuthState)
        auth.unread_alerts_count = unread

    @rx.event
    async def complete(self, reservation_id: int):
        """Marca una reserva activa como completada."""
        try:
            with session_scope() as session:
                reservation_service.complete_reservation(session, reservation_id)
            unread = self._load_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
            return rx.toast.success(f"Reserva #{reservation_id} completada.")
        except ValueError as exc:
            return rx.toast.error(str(exc))

    @rx.event
    async def cancel(self, reservation_id: int):
        """Cancela la reserva en SQLite + CalendarProvider y actualiza alertas."""
        try:
            calendar = get_calendar_provider()
            with session_scope() as session:
                reservation_service.cancel_reservation(
                    session,
                    calendar_provider=calendar,
                    reservation_id=reservation_id,
                    reason="Cancelada desde el panel web",
                )
            unread = self._load_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
            return rx.toast.success(f"Reserva #{reservation_id} cancelada y sincronizada.")
        except Exception as exc:
            return rx.toast.error(f"Error cancelando reserva: {exc}")
