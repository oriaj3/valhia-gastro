"""Tests unitarios para el ciclo de vida de pedidos en order_service."""

import json
from pathlib import Path

import pytest
from sqlmodel import Session

from core.db.models import Order
from core.providers.menu_provider import MarkdownMenuProvider
from core.services.alert_service import count_unread_alerts, list_alerts
from core.services.order_service import (
    OrderItemInput,
    cancel_order,
    confirm_order,
    create_draft_order,
    get_customer_orders,
    mark_order_delivered,
    mark_order_ready,
    mark_order_ready_async,
    start_preparing_order,
)


def test_create_draft_order_calculates_real_prices_from_menu(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Crea pedido en draft calculando el importe exacto desde data/carta.md."""
    order = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="Ana López",
        customer_phone="34600111222",
        channel="whatsapp",
        items=[
            OrderItemInput(product_name="Watami", qty=1, notes="Sin cebollino"),
            OrderItemInput(product_name="Coca-Cola", qty=2),
        ],
        notes="Llamar al llegar",
    )

    assert order.id is not None
    assert order.status == "draft"
    assert order.total_amount == 21.80  # 16.80 + 2 * 2.50
    parsed = json.loads(order.items_json)
    assert parsed[0]["product_id"] == "pizza-watami"
    assert parsed[1]["qty"] == 2


def test_create_draft_order_rejects_unknown_or_unavailable_items(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
    tmp_path: Path,
) -> None:
    """Rechaza productos inexistentes o marcados como Disponible: No."""
    with pytest.raises(ValueError, match="no encontrado"):
        create_draft_order(
            session=db_session,
            menu_provider=real_menu_provider,
            customer_name="Ana",
            customer_phone="34600111222",
            channel="simulator",
            items=[OrderItemInput(product_name="Pizza Fantasma", qty=1)],
        )

    temp_carta = tmp_path / "carta_agotada.md"
    temp_carta.write_text(
        """# Carta

## Pizzas

### Margarita Agotada | 10.00€
- **ID:** pizza-agotada
- **Ingredientes:** tomate, mozzarella
- **Alérgenos:** gluten, lácteos
- **Descripción:** Agotada.
- **Disponible:** No
""",
        encoding="utf-8",
    )
    provider = MarkdownMenuProvider(temp_carta)

    with pytest.raises(ValueError, match="agotado"):
        create_draft_order(
            session=db_session,
            menu_provider=provider,
            customer_name="Ana",
            customer_phone="34600111222",
            channel="simulator",
            items=[OrderItemInput(product_name="Margarita Agotada", qty=1)],
        )


def test_order_lifecycle_confirm_idempotent_and_ready_hooks(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Valida confirmación idempotente, transiciones y hooks sync/async al marcar ready."""
    draft = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="Luis",
        customer_phone="123456",
        channel="telegram",
        items=[OrderItemInput(product_name="Margarita", qty=2)],
    )

    confirmed = confirm_order(db_session, draft.id or 0, customer_phone="123456")
    assert confirmed.status == "confirmed"

    # Segunda confirmación debe ser idempotente
    confirmed_again = confirm_order(db_session, draft.id or 0, customer_phone="123456")
    assert confirmed_again.status == "confirmed"

    preparing = start_preparing_order(db_session, confirmed.id or 0)
    assert preparing.status == "preparing"

    notified_sync: list[int] = []
    ready = mark_order_ready(
        db_session,
        preparing.id or 0,
        on_order_ready=lambda o: notified_sync.append(o.id or 0),
    )
    assert ready.status == "ready"
    assert notified_sync == [ready.id]

    delivered = mark_order_delivered(db_session, ready.id or 0)
    assert delivered.status == "delivered"


async def test_mark_order_ready_async_supports_async_hook(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """El hook asíncrono se espera correctamente al pasar un pedido a ready."""
    draft = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="María",
        customer_phone="sim_1",
        channel="simulator",
        items=[OrderItemInput(product_name="Botánico", qty=1)],
    )
    confirm_order(db_session, draft.id or 0)

    sent_messages: list[str] = []

    async def fake_async_notifier(order: Order) -> None:
        sent_messages.append(f"{order.channel}:{order.customer_phone}:{order.status}")

    ready = await mark_order_ready_async(
        db_session,
        draft.id or 0,
        on_order_ready=fake_async_notifier,
    )
    assert ready.status == "ready"
    assert sent_messages == ["simulator:sim_1:ready"]


def test_cancel_confirmed_order_creates_unread_alert_and_checks_ownership(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Cancelar un pedido confirmado genera alerta no leída e impide acceso ajeno."""
    draft = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="Pedro",
        customer_phone="user_A",
        channel="whatsapp",
        items=[OrderItemInput(product_name="Tiramisú", qty=1)],
    )
    confirm_order(db_session, draft.id or 0, customer_phone="user_A")

    with pytest.raises(PermissionError):
        cancel_order(db_session, draft.id or 0, customer_phone="user_B")

    cancelled = cancel_order(
        db_session,
        draft.id or 0,
        customer_phone="user_A",
        reason="Cambio de planes",
    )
    assert cancelled.status == "cancelled"
    assert count_unread_alerts(db_session) == 2

    alerts = list_alerts(db_session)
    assert alerts[0].alert_type == "order_cancelled"
    assert alerts[0].reference_id == cancelled.id
    assert any(a.alert_type == "new_order" and a.reference_id == cancelled.id for a in alerts)
    assert len(get_customer_orders(db_session, "user_A")) == 1
