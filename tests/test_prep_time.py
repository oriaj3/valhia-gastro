"""Tests unitarios para el cálculo dinámico de tiempo de preparación."""

from datetime import datetime, timedelta, timezone
import json

from sqlmodel import Session

from core.config import settings
from core.db.models import Order
from core.services.prep_time_service import calculate_prep_time


def _insert_order(
    session: Session,
    status: str,
    created_at: datetime,
    qty_list: list[int],
) -> None:
    items = [
        {"product_id": f"item-{idx}", "name": f"Producto {idx}", "qty": q, "unit_price": 10.0, "notes": ""}
        for idx, q in enumerate(qty_list)
    ]
    order = Order(
        customer_name="Cliente Test",
        customer_phone="34600000001",
        channel="simulator",
        status=status,
        items_json=json.dumps(items),
        total_amount=sum(qty_list) * 10.0,
        estimated_prep_minutes=15,
        estimated_pickup_time=created_at + timedelta(minutes=15),
        created_at=created_at,
        updated_at=created_at,
    )
    session.add(order)
    session.commit()


def test_prep_time_returns_base_minutes_when_no_active_orders(db_session: Session) -> None:
    """Sin pedidos activos recientes, devuelve exactamente BASE_PREP_MINUTES."""
    now = datetime(2026, 11, 25, 20, 0, tzinfo=timezone.utc)
    estimate = calculate_prep_time(db_session, now=now)

    assert estimate.active_orders == 0
    assert estimate.active_items == 0
    assert estimate.estimated_minutes == settings.BASE_PREP_MINUTES
    assert estimate.estimated_pickup_time == now + timedelta(minutes=settings.BASE_PREP_MINUTES)


def test_prep_time_counts_only_recent_confirmed_and_preparing_orders(db_session: Session) -> None:
    """Suma solo pedidos confirmed/preparing de los últimos 45 minutos."""
    now = datetime(2026, 11, 25, 20, 0, tzinfo=timezone.utc)

    # Cuentan: 2 pedidos activos recientes (2 + 3 = 5 artículos)
    _insert_order(db_session, "confirmed", now - timedelta(minutes=10), [2])
    _insert_order(db_session, "preparing", now - timedelta(minutes=30), [1, 2])

    # No cuentan: draft, ready, delivered, cancelled y pedido de hace > 45 min
    _insert_order(db_session, "draft", now - timedelta(minutes=5), [4])
    _insert_order(db_session, "ready", now - timedelta(minutes=15), [3])
    _insert_order(db_session, "delivered", now - timedelta(minutes=20), [2])
    _insert_order(db_session, "cancelled", now - timedelta(minutes=10), [5])
    _insert_order(db_session, "confirmed", now - timedelta(minutes=50), [6])

    estimate = calculate_prep_time(db_session, now=now)

    expected_minutes = (
        settings.BASE_PREP_MINUTES
        + 2 * settings.MINUTES_PER_ACTIVE_ORDER
        + 5 * settings.MINUTES_PER_ITEM
    )
    assert estimate.active_orders == 2
    assert estimate.active_items == 5
    assert estimate.estimated_minutes == expected_minutes


def test_prep_time_respects_max_prep_minutes_cap(db_session: Session) -> None:
    """El cálculo nunca supera MAX_PREP_MINUTES aunque haya mucha carga."""
    now = datetime(2026, 11, 25, 20, 0, tzinfo=timezone.utc)
    for idx in range(10):
        _insert_order(db_session, "preparing", now - timedelta(minutes=idx + 1), [5])

    estimate = calculate_prep_time(db_session, now=now)
    assert estimate.estimated_minutes == settings.MAX_PREP_MINUTES
