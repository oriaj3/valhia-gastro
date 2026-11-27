"""Tests unitarios para la generación idempotente y consulta del Centro de Alertas."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session

from core.providers.calendar_provider import MockCalendarProvider
from core.providers.menu_provider import MarkdownMenuProvider
from core.services.alert_service import (
    count_unread_alerts,
    create_alert,
    list_alerts,
    mark_alert_read,
    mark_all_alerts_read,
)
from core.services.message_router import handle_interactive_action
from core.services.order_service import (
    OrderItemInput,
    cancel_order,
    confirm_order,
    create_draft_order,
)
from core.services.reservation_service import (
    create_reservation,
    modify_reservation,
)


@pytest.mark.parametrize(
    ("channel", "expected_label"),
    [
        ("whatsapp", "WhatsApp"),
        ("telegram", "Telegram"),
        ("simulator", "Simulador"),
    ],
)
def test_confirm_order_from_all_channels_creates_new_order_alert(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
    channel: str,
    expected_label: str,
) -> None:
    """Confirmar un pedido desde WhatsApp, Telegram o Simulador crea una alerta new_order."""
    draft = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="Ana García",
        customer_phone="user_123",
        channel=channel,
        items=[OrderItemInput(product_name="Zucca", qty=1)],
    )
    assert count_unread_alerts(db_session) == 0

    reply = handle_interactive_action(
        session=db_session,
        channel=channel,
        user_id="user_123",
        action_id=f"confirm_order:{draft.id}",
    )
    assert "confirmado" in reply.text.lower()

    alerts = list_alerts(db_session)
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert.alert_type == "new_order"
    assert alert.reference_id == draft.id
    assert alert.is_read is False
    assert f"#{draft.id}" in alert.title
    assert expected_label in alert.message
    assert "Ana García" in alert.message
    assert f"{draft.total_amount:.2f}" in alert.message


def test_double_confirm_order_and_deduplicate_do_not_duplicate_alert(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Reintentos de confirmación o doble clic no generan alertas new_order duplicadas."""
    draft = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="Carlos Ruiz",
        customer_phone="34600111222",
        channel="whatsapp",
        items=[OrderItemInput(product_name="Tiramisú", qty=2)],
    )

    confirm_order(db_session, draft.id or 0, customer_phone="34600111222", channel="whatsapp")
    confirm_order(db_session, draft.id or 0, customer_phone="34600111222", channel="whatsapp")
    handle_interactive_action(
        session=db_session,
        channel="whatsapp",
        user_id="34600111222",
        action_id=f"confirm_order:{draft.id}",
    )
    create_alert(
        session=db_session,
        alert_type="new_order",
        reference_id=draft.id or 0,
        title="Duplicado",
        message="No debería insertarse",
        deduplicate=True,
    )

    alerts = list_alerts(db_session)
    assert len(alerts) == 1
    assert alerts[0].alert_type == "new_order"
    assert count_unread_alerts(db_session) == 1


def test_order_and_reservation_alerts_coexist_order_and_mark_read(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Coexisten alertas de pedidos y reservas ordenadas de más reciente a más antigua."""
    calendar = MockCalendarProvider()
    target_day = (datetime.now(timezone.utc) + timedelta(days=2)).date()
    slot_1 = datetime(target_day.year, target_day.month, target_day.day, 20, 30, tzinfo=timezone.utc)
    slot_2 = datetime(target_day.year, target_day.month, target_day.day, 21, 0, tzinfo=timezone.utc)

    res = create_reservation(
        session=db_session,
        calendar_provider=calendar,
        customer_name="Lucía",
        customer_phone="tg_777",
        channel="telegram",
        party_size=4,
        reservation_datetime=slot_1,
    )
    draft = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="Mario",
        customer_phone="sim_1",
        channel="simulator",
        items=[OrderItemInput(product_name="Provolone con Tomate Especiado al Horno", qty=1)],
    )
    confirm_order(db_session, draft.id or 0, customer_phone="sim_1", channel="simulator")
    modify_reservation(
        session=db_session,
        calendar_provider=calendar,
        reservation_id=res.id or 0,
        customer_phone="tg_777",
        new_datetime=slot_2,
        new_party_size=5,
    )
    cancel_order(db_session, draft.id or 0, customer_phone="sim_1", reason="Cambio")

    alerts = list_alerts(db_session)
    assert [a.alert_type for a in alerts] == [
        "order_cancelled",
        "reservation_modified",
        "new_order",
        "new_reservation",
    ]
    assert count_unread_alerts(db_session) == 4

    marked = mark_alert_read(db_session, alerts[2].id or 0)
    assert marked.is_read is True
    assert count_unread_alerts(db_session) == 3

    remaining = mark_all_alerts_read(db_session)
    assert remaining == 3
    assert count_unread_alerts(db_session) == 0
