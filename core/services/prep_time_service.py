"""Cálculo dinámico del tiempo de preparación en función de la carga de cocina."""

from datetime import datetime, timedelta, timezone
import json
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlmodel import Session, select

from core.config import settings
from core.db.models import Order, utc_now

ACTIVE_PREP_WINDOW_MINUTES = 45


class PrepTimeEstimate(BaseModel):
    """Resultado del cálculo dinámico de tiempo de espera y recogida."""

    estimated_minutes: int
    estimated_pickup_time: datetime
    pickup_time_local_str: str
    active_orders: int
    active_items: int


def _ensure_utc(dt: datetime) -> datetime:
    """Normaliza un datetime naive o aware a UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def calculate_prep_time(
    session: Session,
    now: datetime | None = None,
) -> PrepTimeEstimate:
    """Calcula el tiempo de preparación según pedidos confirmed/preparing de los últimos 45 min."""
    reference_now = _ensure_utc(now) if now is not None else utc_now()
    window_start = reference_now - timedelta(minutes=ACTIVE_PREP_WINDOW_MINUTES)

    candidates = list(
        session.exec(
            select(Order).where(
                Order.status.in_(["confirmed", "preparing"]),
            )
        ).all()
    )

    active_orders = [
        order for order in candidates if _ensure_utc(order.created_at) >= window_start
    ]

    active_orders_count = len(active_orders)
    active_items_count = 0
    for order in active_orders:
        try:
            parsed_items = json.loads(order.items_json)
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(parsed_items, list):
            for item in parsed_items:
                if isinstance(item, dict):
                    active_items_count += max(0, int(item.get("qty", 1)))

    raw_minutes = (
        settings.BASE_PREP_MINUTES
        + (active_orders_count * settings.MINUTES_PER_ACTIVE_ORDER)
        + (active_items_count * settings.MINUTES_PER_ITEM)
    )
    estimated_minutes = min(raw_minutes, settings.MAX_PREP_MINUTES)
    pickup_utc = reference_now + timedelta(minutes=estimated_minutes)
    local_pickup = pickup_utc.astimezone(ZoneInfo(settings.APP_TIMEZONE))

    return PrepTimeEstimate(
        estimated_minutes=estimated_minutes,
        estimated_pickup_time=pickup_utc,
        pickup_time_local_str=local_pickup.strftime("%H:%M"),
        active_orders=active_orders_count,
        active_items=active_items_count,
    )
