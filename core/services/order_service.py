"""Servicio de dominio para el ciclo de vida de pedidos para recoger."""

from collections.abc import Awaitable, Callable
from datetime import date, datetime, timezone
import inspect
import json
import logging
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from core.config import settings
from core.db.models import Order, utc_now
from core.providers.menu_provider import MenuProvider
from core.services.alert_service import create_alert
from core.services.prep_time_service import calculate_prep_time

logger = logging.getLogger(__name__)

OrderReadyHook = Callable[[Order], Awaitable[Any] | Any]


class OrderItemInput(BaseModel):
    """Artículo solicitado por el cliente antes de validar precio en servidor."""

    product_name: str
    qty: int = Field(ge=1)
    notes: str | None = None


def create_draft_order(
    session: Session,
    menu_provider: MenuProvider,
    customer_name: str,
    customer_phone: str,
    channel: str,
    items: list[OrderItemInput],
    notes: str | None = None,
    now: datetime | None = None,
) -> Order:
    """Crea un pedido en estado draft validando carta y recalculando total en servidor."""
    if not items:
        raise ValueError("El pedido debe incluir al menos un producto.")

    resolved_items: list[dict[str, Any]] = []
    total_amount = 0.0

    for item_in in items:
        product = menu_provider.find_by_name(item_in.product_name)
        if product is None:
            raise ValueError(f"Producto no encontrado en la carta: {item_in.product_name}")
        if not product.available:
            raise ValueError(f"Producto temporalmente agotado: {product.name}")

        line_total = product.price * item_in.qty
        total_amount += line_total
        resolved_items.append(
            {
                "product_id": product.id,
                "name": product.name,
                "qty": item_in.qty,
                "unit_price": product.price,
                "notes": item_in.notes or "",
            }
        )

    estimate = calculate_prep_time(session, now=now)
    timestamp = now or utc_now()

    order = Order(
        customer_name=customer_name.strip(),
        customer_phone=customer_phone.strip(),
        channel=channel,
        status="draft",
        items_json=json.dumps(resolved_items, ensure_ascii=False),
        total_amount=round(total_amount, 2),
        estimated_prep_minutes=estimate.estimated_minutes,
        estimated_pickup_time=estimate.estimated_pickup_time,
        notes=notes,
        created_at=timestamp,
        updated_at=timestamp,
    )
    session.add(order)
    session.commit()
    session.refresh(order)
    logger.info("Borrador de pedido #%s creado (total=%.2f€).", order.id, order.total_amount)
    return order


def _get_order_or_raise(session: Session, order_id: int) -> Order:
    """Recupera un pedido por ID o lanza ValueError si no existe."""
    order = session.get(Order, order_id)
    if order is None:
        raise ValueError(f"Pedido #{order_id} no encontrado.")
    return order


def _verify_order_ownership(
    order: Order,
    customer_phone: str | None,
    channel: str | None = None,
) -> None:
    """Valida pertenencia estricta del pedido al usuario (y canal si se indica)."""
    if customer_phone is not None and order.customer_phone != customer_phone:
        raise PermissionError(
            f"El pedido #{order.id} no pertenece al cliente indicado."
        )
    if channel is not None and order.channel != channel:
        raise PermissionError(
            f"El pedido #{order.id} no pertenece al canal indicado."
        )


def _order_local_date(dt: datetime) -> date:
    """Convierte un datetime UTC/naive de pedido a fecha local en APP_TIMEZONE."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()


_CHANNEL_LABELS: dict[str, str] = {
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "simulator": "Simulador",
    "web": "Simulador",
}


def _format_channel_label(channel: str) -> str:
    """Devuelve el nombre legible del canal de origen."""
    return _CHANNEL_LABELS.get(channel, channel.capitalize())


def _format_order_items_summary(items_json: str) -> str:
    """Formatea un resumen compacto de artículos desde items_json."""
    try:
        items_list = json.loads(items_json)
        summary = ", ".join(
            f"{it.get('qty', 1)}x {it.get('name', '')}" for it in items_list
        )
        return summary or "artículos del pedido"
    except (TypeError, json.JSONDecodeError):
        return "artículos del pedido"


def confirm_order(
    session: Session,
    order_id: int,
    customer_phone: str | None = None,
    channel: str | None = None,
    now: datetime | None = None,
) -> Order:
    """Confirma un pedido en draft de forma idempotente recalculando el tiempo estimado."""
    order = _get_order_or_raise(session, order_id)
    _verify_order_ownership(order, customer_phone, channel=channel)

    if order.status == "confirmed":
        return order
    if order.status != "draft":
        raise ValueError(
            f"No se puede confirmar el pedido #{order.id} en estado '{order.status}'."
        )

    estimate = calculate_prep_time(session, now=now)
    order.status = "confirmed"
    order.estimated_prep_minutes = estimate.estimated_minutes
    order.estimated_pickup_time = estimate.estimated_pickup_time
    order.updated_at = now or utc_now()

    session.add(order)
    pickup_str = ""
    if order.estimated_pickup_time is not None:
        pickup_utc = (
            order.estimated_pickup_time.replace(tzinfo=timezone.utc)
            if order.estimated_pickup_time.tzinfo is None
            else order.estimated_pickup_time
        )
        pickup_local = pickup_utc.astimezone(ZoneInfo(settings.APP_TIMEZONE))
        pickup_str = f" · Recogida ~{pickup_local.strftime('%H:%M')}"

    summary = _format_order_items_summary(order.items_json)
    channel_label = _format_channel_label(order.channel)
    create_alert(
        session=session,
        alert_type="new_order",
        reference_id=order.id or order_id,
        title=f"Nuevo pedido #{order.id}",
        message=(
            f"{order.customer_name} ({channel_label}) · "
            f"{order.total_amount:.2f} €{pickup_str} · [{summary}]"
        ),
        commit=False,
        deduplicate=True,
    )
    session.commit()
    session.refresh(order)
    logger.info("Pedido #%s confirmado (~%d min).", order.id, order.estimated_prep_minutes)
    return order


def start_preparing_order(
    session: Session,
    order_id: int,
    now: datetime | None = None,
) -> Order:
    """Pasa un pedido confirmado al estado preparing."""
    order = _get_order_or_raise(session, order_id)
    if order.status != "confirmed":
        raise ValueError(
            f"Solo se puede empezar a preparar un pedido confirmado (actual: '{order.status}')."
        )
    order.status = "preparing"
    order.updated_at = now or utc_now()
    session.add(order)
    session.commit()
    session.refresh(order)
    return order


def mark_order_ready(
    session: Session,
    order_id: int,
    on_order_ready: Callable[[Order], Any] | None = None,
    now: datetime | None = None,
) -> Order:
    """Marca el pedido como listo y ejecuta opcionalmente un callback síncrono."""
    order = _get_order_or_raise(session, order_id)
    if order.status not in {"confirmed", "preparing"}:
        raise ValueError(
            f"No se puede marcar como listo un pedido en estado '{order.status}'."
        )

    order.status = "ready"
    order.updated_at = now or utc_now()
    session.add(order)
    session.commit()
    session.refresh(order)

    if on_order_ready is not None:
        result = on_order_ready(order)
        if inspect.isawaitable(result):
            raise TypeError(
                "on_order_ready devolvió un objeto awaitable; usa mark_order_ready_async()."
            )
    return order


async def mark_order_ready_async(
    session: Session,
    order_id: int,
    on_order_ready: OrderReadyHook | None = None,
    now: datetime | None = None,
) -> Order:
    """Versión asíncrona de mark_order_ready compatible con adaptadores httpx."""
    order = mark_order_ready(session, order_id, on_order_ready=None, now=now)
    if on_order_ready is not None:
        result = on_order_ready(order)
        if inspect.isawaitable(result):
            await result
    return order


def mark_order_delivered(
    session: Session,
    order_id: int,
    now: datetime | None = None,
) -> Order:
    """Marca un pedido listo como entregado."""
    order = _get_order_or_raise(session, order_id)
    if order.status != "ready":
        raise ValueError(
            f"Solo se puede entregar un pedido en estado 'ready' (actual: '{order.status}')."
        )
    order.status = "delivered"
    order.updated_at = now or utc_now()
    session.add(order)
    session.commit()
    session.refresh(order)
    return order


def cancel_order(
    session: Session,
    order_id: int,
    customer_phone: str | None = None,
    channel: str | None = None,
    target_date: date | None = None,
    reason: str | None = None,
    now: datetime | None = None,
) -> Order:
    """Cancela un pedido y crea alerta automática si ya estaba confirmado o en preparación."""
    order = _get_order_or_raise(session, order_id)
    _verify_order_ownership(order, customer_phone, channel=channel)
    if target_date is not None and _order_local_date(order.created_at) != target_date:
        raise PermissionError(
            f"El pedido #{order.id} no corresponde al día actual."
        )

    if order.status == "cancelled":
        return order
    if order.status in {"ready", "delivered"}:
        raise ValueError(
            "El pedido ya está listo o entregado y no puede cancelarse por chat; "
            "por favor llama directamente al restaurante."
        )

    previous_status = order.status
    order.status = "cancelled"
    order.updated_at = now or utc_now()
    if reason:
        order.notes = f"{order.notes} | Cancelación: {reason}".strip(" |")

    session.add(order)

    if previous_status in {"confirmed", "preparing"}:
        summary = _format_order_items_summary(order.items_json)

        reason_suffix = f" Motivo: {reason}." if reason else ""
        create_alert(
            session=session,
            alert_type="order_cancelled",
            reference_id=order.id or order_id,
            title=f"Pedido #{order.id} cancelado",
            message=(
                f"{order.customer_name} ({order.customer_phone}) canceló el pedido "
                f"[{summary}] que estaba en estado '{previous_status}'.{reason_suffix}"
            ),
            commit=False,
        )

    session.commit()
    session.refresh(order)
    logger.info("Pedido #%s cancelado (previo: %s).", order.id, previous_status)
    return order


def get_order_by_id(session: Session, order_id: int) -> Order | None:
    """Obtiene un pedido por su ID."""
    return session.get(Order, order_id)


def get_customer_orders(
    session: Session,
    customer_phone: str,
    channel: str | None = None,
    target_date: date | None = None,
    limit: int = 10,
) -> list[Order]:
    """Devuelve los pedidos del cliente filtrando por canal y fecha local si se indican."""
    stmt = select(Order).where(Order.customer_phone == customer_phone)
    if channel is not None:
        stmt = stmt.where(Order.channel == channel)
    stmt = stmt.order_by(Order.created_at.desc(), Order.id.desc())
    rows = list(session.exec(stmt).all())
    if target_date is not None:
        rows = [order for order in rows if _order_local_date(order.created_at) == target_date]
    return rows[:limit]


def list_orders(
    session: Session,
    status: str | None = None,
    include_drafts: bool = False,
    limit: int = 100,
) -> list[Order]:
    """Lista pedidos para el panel administrativo filtrando opcionalmente por estado."""
    stmt = select(Order)
    if status:
        stmt = stmt.where(Order.status == status)
    elif not include_drafts:
        stmt = stmt.where(Order.status != "draft")
    stmt = stmt.order_by(Order.created_at.desc(), Order.id.desc()).limit(limit)
    return list(session.exec(stmt).all())
