"""Estado reactivo y DTOs serializables del Dashboard y Centro de Alertas."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel
import reflex as rx
from sqlmodel import select

from core.config import settings
from core.db.database import init_db, session_scope
from core.db.models import Order, Reservation
from core.services.alert_service import (
    count_unread_alerts,
    list_alerts,
    mark_alert_read,
    mark_all_alerts_read,
)
from core.services.prep_time_service import calculate_prep_time
from valhia_comanda.state.auth_state import AuthState


class AlertDTO(BaseModel):
    """DTO plano de alerta para renderizado reactivo."""

    id: int
    alert_type: str
    reference_id: int
    category: str
    target_route: str
    title: str
    message: str
    is_read: bool
    created_at_str: str


_ORDER_ALERT_TYPES = {"new_order", "order_cancelled"}


class OrderSummaryDTO(BaseModel):
    """DTO plano de pedido resumido para el Dashboard."""

    id: int
    customer_name: str
    channel: str
    status: str
    total_str: str
    pickup_str: str


class ReservationSummaryDTO(BaseModel):
    """DTO plano de reserva resumida para el Dashboard."""

    id: int
    customer_name: str
    party_size: int
    datetime_str: str
    status: str


def _to_local(dt: datetime) -> datetime:
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE))


class DashboardState(rx.State):
    """Carga KPIs operativos, alertas y actividad reciente desde core/."""

    active_orders_today: int = 0
    estimated_revenue_today_str: str = "0.00€"
    reservations_today: int = 0
    current_prep_minutes: int = settings.BASE_PREP_MINUTES
    alerts: list[AlertDTO] = []
    recent_orders: list[OrderSummaryDTO] = []
    upcoming_reservations: list[ReservationSummaryDTO] = []
    is_loading: bool = False

    def _populate_from_db(self) -> int:
        """Consulta SQLite y actualiza todas las propiedades del Dashboard."""
        init_db()
        tz = ZoneInfo(settings.APP_TIMEZONE)
        now_local = datetime.now(timezone.utc).astimezone(tz)
        today_date = now_local.date()

        with session_scope() as session:
            all_orders = list(
                session.exec(
                    select(Order).order_by(Order.created_at.desc(), Order.id.desc())
                ).all()
            )
            active_statuses = {"confirmed", "preparing", "ready"}
            revenue_statuses = {"confirmed", "preparing", "ready", "delivered"}

            active_count = 0
            revenue_sum = 0.0
            for order in all_orders:
                order_date = _to_local(order.created_at).date()
                if order_date == today_date:
                    if order.status in active_statuses:
                        active_count += 1
                    if order.status in revenue_statuses:
                        revenue_sum += order.total_amount

            self.active_orders_today = active_count
            self.estimated_revenue_today_str = f"{revenue_sum:.2f}€"

            non_draft_orders = [o for o in all_orders if o.status != "draft"][:5]
            self.recent_orders = [
                OrderSummaryDTO(
                    id=o.id or 0,
                    customer_name=o.customer_name,
                    channel=o.channel,
                    status=o.status,
                    total_str=f"{o.total_amount:.2f}€",
                    pickup_str=_to_local(o.estimated_pickup_time).strftime("%H:%M"),
                )
                for o in non_draft_orders
            ]

            all_reservations = list(
                session.exec(
                    select(Reservation).order_by(Reservation.reservation_datetime.asc())
                ).all()
            )
            active_res_statuses = {"confirmed", "modified"}
            today_res_count = 0
            upcoming: list[ReservationSummaryDTO] = []
            for res in all_reservations:
                local_dt = _to_local(res.reservation_datetime)
                if local_dt.date() == today_date and res.status in active_res_statuses:
                    today_res_count += 1
                if local_dt >= now_local.replace(hour=0, minute=0, second=0, microsecond=0) and res.status in active_res_statuses:
                    if len(upcoming) < 5:
                        upcoming.append(
                            ReservationSummaryDTO(
                                id=res.id or 0,
                                customer_name=res.customer_name,
                                party_size=res.party_size,
                                datetime_str=local_dt.strftime("%d/%m %H:%M"),
                                status=res.status,
                            )
                        )

            self.reservations_today = today_res_count
            self.upcoming_reservations = upcoming

            prep = calculate_prep_time(session)
            self.current_prep_minutes = prep.estimated_minutes

            alert_rows = list_alerts(session, unread_only=False, limit=20)
            self.alerts = [
                AlertDTO(
                    id=a.id or 0,
                    alert_type=a.alert_type,
                    reference_id=a.reference_id,
                    category="order" if a.alert_type in _ORDER_ALERT_TYPES else "reservation",
                    target_route="/pedidos" if a.alert_type in _ORDER_ALERT_TYPES else "/reservas",
                    title=a.title,
                    message=a.message,
                    is_read=a.is_read,
                    created_at_str=_to_local(a.created_at).strftime("%d/%m %H:%M"),
                )
                for a in alert_rows
            ]
            return count_unread_alerts(session)

    @rx.event
    async def load_dashboard(self) -> None:
        """Carga los datos del Dashboard si la sesión está autenticada."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return
        self.is_loading = True
        yield
        try:
            unread = self._populate_from_db()
            auth.unread_alerts_count = unread
        finally:
            self.is_loading = False

    @rx.event
    async def poll_dashboard(self, _ts: str = "") -> None:
        """Refresca periódicamente alertas y KPIs sin interrumpir la UI."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return
        unread = self._populate_from_db()
        auth.unread_alerts_count = unread

    @rx.event
    async def open_alert(self, alert_id: int, target_route: str):
        """Marca la alerta como leída al abrirla y navega a su sección (/pedidos o /reservas)."""
        with session_scope() as session:
            mark_alert_read(session, alert_id)
        unread = self._populate_from_db()
        auth = await self.get_state(AuthState)
        auth.unread_alerts_count = unread
        return rx.redirect(target_route or "/")

    @rx.event
    async def mark_read(self, alert_id: int):
        """Marca una alerta como leída y sincroniza el contador de la topbar."""
        with session_scope() as session:
            mark_alert_read(session, alert_id)
        unread = self._populate_from_db()
        auth = await self.get_state(AuthState)
        auth.unread_alerts_count = unread
        return rx.toast.success("Alerta marcada como leída.")

    @rx.event
    async def mark_all_read(self):
        """Marca todas las alertas pendientes como leídas."""
        with session_scope() as session:
            updated = mark_all_alerts_read(session)
        unread = self._populate_from_db()
        auth = await self.get_state(AuthState)
        auth.unread_alerts_count = unread
        if updated > 0:
            return rx.toast.success(f"{updated} alertas marcadas como leídas.")
        return None
