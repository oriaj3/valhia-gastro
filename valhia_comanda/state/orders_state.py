"""Estado reactivo y DTOs serializables para la Gestión de Pedidos (/pedidos)."""

from datetime import datetime, timezone
import json
from zoneinfo import ZoneInfo

from pydantic import BaseModel
import reflex as rx

from core.config import settings
from core.db.database import init_db, session_scope
from core.services import order_service
from core.services.alert_service import count_unread_alerts
from core.services.message_router import notify_order_ready
from valhia_comanda.state.auth_state import AuthState


class OrderItemDTO(BaseModel):
    """Artículo individual serializable dentro de una tarjeta de pedido."""

    name: str
    qty: int
    unit_price_str: str
    notes: str


class OrderCardDTO(BaseModel):
    """DTO plano de pedido para renderizado reactivo en Reflex."""

    id: int
    customer_name: str
    customer_phone: str
    channel: str
    status: str
    order_items: list[OrderItemDTO]
    total_str: str
    prep_minutes: int
    pickup_str: str
    notes: str
    has_notes: bool
    created_at_str: str


def _to_local(dt: datetime) -> datetime:
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE))


class OrdersState(rx.State):
    """Gestiona listado, filtrado y transiciones de estado de pedidos."""

    orders: list[OrderCardDTO] = []
    status_filter: str = "all"
    processing_order_id: int | None = None
    is_loading: bool = False

    def _load_from_db(self) -> int:
        init_db()
        with session_scope() as session:
            target_status = None if self.status_filter == "all" else self.status_filter
            rows = order_service.list_orders(
                session,
                status=target_status,
                include_drafts=(self.status_filter == "draft"),
                limit=100,
            )
            dtos: list[OrderCardDTO] = []
            for row in rows:
                parsed_items: list[OrderItemDTO] = []
                try:
                    raw_items = json.loads(row.items_json)
                    if isinstance(raw_items, list):
                        for it in raw_items:
                            if isinstance(it, dict):
                                price = float(it.get("unit_price", 0.0))
                                parsed_items.append(
                                    OrderItemDTO(
                                        name=str(it.get("name", "")),
                                        qty=int(it.get("qty", 1)),
                                        unit_price_str=f"{price:.2f}€",
                                        notes=str(it.get("notes") or ""),
                                    )
                                )
                except (TypeError, json.JSONDecodeError):
                    parsed_items = []

                notes_str = (row.notes or "").strip()
                dtos.append(
                    OrderCardDTO(
                        id=row.id or 0,
                        customer_name=row.customer_name,
                        customer_phone=row.customer_phone,
                        channel=row.channel,
                        status=row.status,
                        order_items=parsed_items,
                        total_str=f"{row.total_amount:.2f}€",
                        prep_minutes=row.estimated_prep_minutes,
                        pickup_str=_to_local(row.estimated_pickup_time).strftime("%H:%M"),
                        notes=notes_str,
                        has_notes=bool(notes_str),
                        created_at_str=_to_local(row.created_at).strftime("%d/%m %H:%M"),
                    )
                )
            self.orders = dtos
            return count_unread_alerts(session)

    @rx.var
    def orders_count(self) -> int:
        return len(self.orders)

    @rx.event
    async def load_orders(self) -> None:
        """Carga los pedidos actuales y actualiza el contador global de alertas."""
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
    async def set_status_filter(self, status_value: str) -> None:
        """Cambia el filtro de estado y recarga el listado."""
        self.status_filter = status_value
        unread = self._load_from_db()
        auth = await self.get_state(AuthState)
        auth.unread_alerts_count = unread

    @rx.event
    async def start_preparing(self, order_id: int):
        """Pasa un pedido confirmado a 'preparing'."""
        if self.processing_order_id is not None:
            return
        self.processing_order_id = order_id
        yield
        toast_cmd = None
        try:
            with session_scope() as session:
                order_service.start_preparing_order(session, order_id)
            unread = self._load_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
            toast_cmd = rx.toast.success(f"Pedido #{order_id} en preparación.")
        except ValueError as exc:
            toast_cmd = rx.toast.error(str(exc))
        finally:
            self.processing_order_id = None
        if toast_cmd is not None:
            yield toast_cmd

    @rx.event
    async def mark_ready(self, order_id: int):
        """Marca el pedido como 'ready' y avisa al cliente mediante notify_order_ready."""
        if self.processing_order_id is not None:
            return
        self.processing_order_id = order_id
        yield
        toast_cmd = None
        try:
            with session_scope() as session:
                await notify_order_ready(session, order_id)
            unread = self._load_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
            toast_cmd = rx.toast.success(
                f"Pedido #{order_id} marcado como listo y cliente avisado."
            )
        except Exception as exc:
            toast_cmd = rx.toast.error(f"No se pudo completar el aviso: {exc}")
        finally:
            self.processing_order_id = None
        if toast_cmd is not None:
            yield toast_cmd

    @rx.event
    async def mark_delivered(self, order_id: int):
        """Marca un pedido listo como entregado."""
        if self.processing_order_id is not None:
            return
        self.processing_order_id = order_id
        yield
        toast_cmd = None
        try:
            with session_scope() as session:
                order_service.mark_order_delivered(session, order_id)
            unread = self._load_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
            toast_cmd = rx.toast.success(f"Pedido #{order_id} marcado como entregado.")
        except ValueError as exc:
            toast_cmd = rx.toast.error(str(exc))
        finally:
            self.processing_order_id = None
        if toast_cmd is not None:
            yield toast_cmd

    @rx.event
    async def cancel_selected_order(self, order_id: int):
        """Cancela un pedido y sincroniza el contador de alertas."""
        if self.processing_order_id is not None:
            return
        self.processing_order_id = order_id
        yield
        toast_cmd = None
        try:
            with session_scope() as session:
                order_service.cancel_order(
                    session,
                    order_id,
                    reason="Cancelado desde panel de administración",
                )
            unread = self._load_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
            toast_cmd = rx.toast.success(f"Pedido #{order_id} cancelado.")
        except ValueError as exc:
            toast_cmd = rx.toast.error(str(exc))
        finally:
            self.processing_order_id = None
        if toast_cmd is not None:
            yield toast_cmd
