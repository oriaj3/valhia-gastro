"""Proveedor de calendario desacoplado (Google Calendar API y Mock automático)."""

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from typing import Any
import uuid
from zoneinfo import ZoneInfo

from core.config import settings
from core.db.models import Reservation

logger = logging.getLogger(__name__)


def _to_utc_aware(dt: datetime) -> datetime:
    """Convierte un datetime (naive en APP_TIMEZONE o aware) a UTC con tzinfo."""
    if dt.tzinfo is None:
        local_dt = dt.replace(tzinfo=ZoneInfo(settings.APP_TIMEZONE))
        return local_dt.astimezone(timezone.utc)
    return dt.astimezone(timezone.utc)


class CalendarProvider(ABC):
    """Contrato abstracto para sincronizar reservas con un calendario externo."""

    @abstractmethod
    def list_overlapping_event_ids(
        self,
        start_dt: datetime,
        duration_minutes: int = 90,
    ) -> list[str]:
        """Devuelve los IDs de eventos que se solapan con la franja indicada."""

    @abstractmethod
    def check_availability(
        self,
        start_dt: datetime,
        duration_minutes: int = 90,
    ) -> int:
        """Devuelve el número de eventos solapados en la franja horaria indicada."""

    @abstractmethod
    def create_event(self, reservation: Reservation) -> str:
        """Crea un evento para la reserva y devuelve su ID externo."""

    @abstractmethod
    def update_event(self, event_id: str, reservation: Reservation) -> None:
        """Actualiza un evento existente en el calendario."""

    @abstractmethod
    def delete_event(self, event_id: str) -> None:
        """Elimina un evento del calendario."""


class MockCalendarProvider(CalendarProvider):
    """Implementación en memoria para desarrollo local y tests sin credenciales."""

    def __init__(self) -> None:
        self.events: dict[str, dict[str, Any]] = {}

    def add_external_event(
        self,
        event_id: str,
        start_dt: datetime,
        duration_minutes: int = 90,
        summary: str = "Reserva externa",
    ) -> str:
        """Registra un evento externo simulado (útil en tests de deduplicación)."""
        start_utc = _to_utc_aware(start_dt)
        self.events[event_id] = {
            "id": event_id,
            "summary": summary,
            "start_dt": start_utc,
            "end_dt": start_utc + timedelta(minutes=duration_minutes),
        }
        return event_id

    def list_overlapping_event_ids(
        self,
        start_dt: datetime,
        duration_minutes: int = 90,
    ) -> list[str]:
        """Lista IDs de eventos en memoria que solapan con [start_dt, start_dt + duration)."""
        slot_start = _to_utc_aware(start_dt)
        slot_end = slot_start + timedelta(minutes=duration_minutes)
        overlapping: list[str] = []
        for event_id, payload in self.events.items():
            ev_start: datetime = payload["start_dt"]
            ev_end: datetime = payload["end_dt"]
            if ev_start < slot_end and ev_end > slot_start:
                overlapping.append(event_id)
        return overlapping

    def check_availability(
        self,
        start_dt: datetime,
        duration_minutes: int = 90,
    ) -> int:
        """Devuelve el total de eventos solapados en el calendario simulado."""
        return len(self.list_overlapping_event_ids(start_dt, duration_minutes))

    def create_event(self, reservation: Reservation) -> str:
        """Crea un evento simulado y devuelve un ID mock_evt_*."""
        event_id = f"mock_evt_{uuid.uuid4().hex[:12]}"
        start_utc = _to_utc_aware(reservation.reservation_datetime)
        self.events[event_id] = {
            "id": event_id,
            "summary": f"Reserva {reservation.customer_name} ({reservation.party_size} pers.)",
            "start_dt": start_utc,
            "end_dt": start_utc + timedelta(minutes=90),
            "description": reservation.notes or "",
        }
        logger.info("[MockCalendar] Evento creado: %s (%s)", event_id, start_utc.isoformat())
        return event_id

    def update_event(self, event_id: str, reservation: Reservation) -> None:
        """Actualiza un evento simulado existente."""
        start_utc = _to_utc_aware(reservation.reservation_datetime)
        if event_id not in self.events:
            logger.warning("[MockCalendar] Evento %s no encontrado al actualizar; se recrea.", event_id)
        self.events[event_id] = {
            "id": event_id,
            "summary": f"Reserva {reservation.customer_name} ({reservation.party_size} pers.)",
            "start_dt": start_utc,
            "end_dt": start_utc + timedelta(minutes=90),
            "description": reservation.notes or "",
        }
        logger.info("[MockCalendar] Evento actualizado: %s", event_id)

    def delete_event(self, event_id: str) -> None:
        """Elimina un evento simulado del almacenamiento en memoria."""
        removed = self.events.pop(event_id, None)
        if removed is None:
            logger.warning("[MockCalendar] Evento %s no existía al intentar eliminar.", event_id)
        else:
            logger.info("[MockCalendar] Evento eliminado: %s", event_id)


class GoogleCalendarProvider(CalendarProvider):
    """Implementación real contra Google Calendar API v3 usando Service Account."""

    SCOPES = ["https://www.googleapis.com/auth/calendar"]

    def __init__(self, calendar_id: str, service_account_json: str) -> None:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        self.calendar_id = calendar_id
        self.timezone = settings.APP_TIMEZONE

        raw_value = service_account_json.strip()
        if raw_value.startswith("{"):
            info = json.loads(raw_value)
            credentials = service_account.Credentials.from_service_account_info(
                info,
                scopes=self.SCOPES,
            )
        else:
            credentials = service_account.Credentials.from_service_account_file(
                raw_value,
                scopes=self.SCOPES,
            )

        self._service = build("calendar", "v3", credentials=credentials, cache_discovery=False)

    def _build_event_body(self, reservation: Reservation) -> dict[str, Any]:
        """Construye el cuerpo de evento esperado por Google Calendar API."""
        start_utc = _to_utc_aware(reservation.reservation_datetime)
        end_utc = start_utc + timedelta(minutes=90)
        notes = reservation.notes or "Sin notas adicionales"
        return {
            "summary": f"Mesa {reservation.party_size}p — {reservation.customer_name}",
            "description": (
                f"Cliente: {reservation.customer_name}\n"
                f"Teléfono/ID: {reservation.customer_phone}\n"
                f"Canal: {reservation.channel}\n"
                f"Comensales: {reservation.party_size}\n"
                f"Notas: {notes}"
            ),
            "start": {
                "dateTime": start_utc.isoformat(),
                "timeZone": self.timezone,
            },
            "end": {
                "dateTime": end_utc.isoformat(),
                "timeZone": self.timezone,
            },
        }

    def list_overlapping_event_ids(
        self,
        start_dt: datetime,
        duration_minutes: int = 90,
    ) -> list[str]:
        """Consulta en Google Calendar los IDs de eventos activos solapados."""
        slot_start = _to_utc_aware(start_dt)
        slot_end = slot_start + timedelta(minutes=duration_minutes)
        response = (
            self._service.events()
            .list(
                calendarId=self.calendar_id,
                timeMin=slot_start.isoformat(),
                timeMax=slot_end.isoformat(),
                singleEvents=True,
            )
            .execute()
        )
        items = response.get("items", [])
        return [
            str(ev["id"])
            for ev in items
            if ev.get("id") and ev.get("status") != "cancelled"
        ]

    def check_availability(
        self,
        start_dt: datetime,
        duration_minutes: int = 90,
    ) -> int:
        """Devuelve el conteo de eventos solapados en Google Calendar."""
        return len(self.list_overlapping_event_ids(start_dt, duration_minutes))

    def create_event(self, reservation: Reservation) -> str:
        """Crea un evento en Google Calendar y devuelve su ID."""
        body = self._build_event_body(reservation)
        created = (
            self._service.events()
            .insert(calendarId=self.calendar_id, body=body)
            .execute()
        )
        event_id = str(created["id"])
        logger.info("Evento creado en Google Calendar: %s", event_id)
        return event_id

    def update_event(self, event_id: str, reservation: Reservation) -> None:
        """Actualiza un evento existente en Google Calendar."""
        body = self._build_event_body(reservation)
        (
            self._service.events()
            .update(calendarId=self.calendar_id, eventId=event_id, body=body)
            .execute()
        )
        logger.info("Evento actualizado en Google Calendar: %s", event_id)

    def delete_event(self, event_id: str) -> None:
        """Elimina un evento de Google Calendar."""
        (
            self._service.events()
            .delete(calendarId=self.calendar_id, eventId=event_id)
            .execute()
        )
        logger.info("Evento eliminado en Google Calendar: %s", event_id)


def get_calendar_provider() -> CalendarProvider:
    """Devuelve GoogleCalendarProvider si hay credenciales válidas o MockCalendarProvider."""
    calendar_id = settings.GOOGLE_CALENDAR_ID.strip()
    sa_value = settings.GOOGLE_SERVICE_ACCOUNT_JSON.strip()

    if not calendar_id or not sa_value:
        logger.info("Credenciales de Google Calendar no configuradas; usando MockCalendarProvider.")
        return MockCalendarProvider()

    if not sa_value.startswith("{") and not Path(sa_value).exists():
        logger.warning(
            "Archivo Service Account no encontrado (%s); usando MockCalendarProvider.",
            sa_value,
        )
        return MockCalendarProvider()

    return GoogleCalendarProvider(calendar_id=calendar_id, service_account_json=sa_value)
