"""Tests de seguridad, aislamiento de datos (Anti-IDOR) y blindaje del bot."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlmodel import Session

from core.ai.prompts import build_system_prompt
from core.ai.tools import (
    TOOLS_SCHEMA,
    ToolContext,
    _TOOL_REGISTRY,
    execute_tool_call,
)
from core.config import settings
from core.db.models import Order
from core.providers.calendar_provider import MockCalendarProvider
from core.providers.menu_provider import MarkdownMenuProvider
from core.services.message_router import handle_interactive_action
from core.services.order_service import OrderItemInput, confirm_order, create_draft_order
from core.services.reservation_service import create_reservation
from valhia_comanda.state.simulator_state import SimulatorState


def _today_local_date():
    return datetime.now(ZoneInfo(settings.APP_TIMEZONE)).date()


def test_bot_tool_registry_excludes_admin_and_metric_leaks(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """No hay tools globales/administrativas y no se filtran métricas internas."""
    schema_names = {entry["function"]["name"] for entry in TOOLS_SCHEMA}
    registry_names = set(_TOOL_REGISTRY.keys())
    expected_customer_tools = {
        "get_menu_items",
        "get_estimated_prep_time",
        "create_draft_order",
        "get_my_orders",
        "cancel_my_order",
        "check_table_availability",
        "create_reservation",
        "get_my_reservations",
        "modify_reservation",
        "cancel_reservation",
    }

    assert schema_names == expected_customer_tools
    assert registry_names == expected_customer_tools

    forbidden_prefixes = ("list_all", "admin", "insight", "stats", "metrics", "alert")
    for name in schema_names:
        assert not any(bad in name for bad in forbidden_prefixes)

    calendar = MockCalendarProvider()
    ctx = ToolContext(
        session=db_session,
        menu_provider=real_menu_provider,
        calendar_provider=calendar,
        user_id="34600111222",
        channel="whatsapp",
    )

    prep_res = execute_tool_call("get_estimated_prep_time", {}, ctx)
    assert prep_res["ok"] is True
    assert "active_orders" not in prep_res

    future_date = (_today_local_date() + timedelta(days=2)).strftime("%Y-%m-%d")
    avail_res = execute_tool_call(
        "check_table_availability",
        {"date": future_date, "time": "21:00", "party_size": 2},
        ctx,
    )
    assert avail_res["ok"] is True
    assert "remaining_tables" not in avail_res


def test_get_my_orders_isolates_by_user_channel_and_today_only(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Solo devuelve pedidos del mismo user_id, mismo canal y del día actual (si no hay, [])."""
    calendar = MockCalendarProvider()
    tz = ZoneInfo(settings.APP_TIMEZONE)
    now_local = datetime.now(timezone.utc).astimezone(tz)
    now_utc = now_local.astimezone(timezone.utc)
    yesterday_utc = (now_local - timedelta(days=1)).astimezone(timezone.utc)

    # 1. Pedido de user_A HOY en WhatsApp (debe devolverse)
    order_a_today = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="User A",
        customer_phone="user_A",
        channel="whatsapp",
        items=[OrderItemInput(product_name="Margarita", qty=1)],
        now=now_utc,
    )

    # 2. Pedido de user_A AYER en WhatsApp (NO debe devolverse)
    create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="User A Ayer",
        customer_phone="user_A",
        channel="whatsapp",
        items=[OrderItemInput(product_name="Watami", qty=1)],
        now=yesterday_utc,
    )

    # 3. Pedido de user_A HOY en Telegram (otro canal -> NO debe mezclarse en WhatsApp)
    create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="User A TG",
        customer_phone="user_A",
        channel="telegram",
        items=[OrderItemInput(product_name="Botánico", qty=1)],
        now=now_utc,
    )

    # 4. Pedido de user_B HOY en WhatsApp (otro usuario -> NO debe devolverse)
    create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="User B",
        customer_phone="user_B",
        channel="whatsapp",
        items=[OrderItemInput(product_name="Carbonara", qty=1)],
        now=now_utc,
    )

    ctx_a = ToolContext(
        session=db_session,
        menu_provider=real_menu_provider,
        calendar_provider=calendar,
        user_id="user_A",
        channel="whatsapp",
        current_date=now_local.date(),
    )
    res_a = execute_tool_call("get_my_orders", {}, ctx_a)
    assert res_a["ok"] is True
    assert [o["order_id"] for o in res_a["orders"]] == [order_a_today.id]

    # Usuario sin pedidos hoy (aunque haya pedidos de otros o de ayer) -> []
    ctx_c = ToolContext(
        session=db_session,
        menu_provider=real_menu_provider,
        calendar_provider=calendar,
        user_id="user_C",
        channel="whatsapp",
        current_date=now_local.date(),
    )
    res_c = execute_tool_call("get_my_orders", {}, ctx_c)
    assert res_c["ok"] is True
    assert res_c["orders"] == []


def test_idor_and_parameter_injection_blocked(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Bloquea inyección de user_id/phone y acceso cruzado a pedidos/reservas ajenos o pasados."""
    calendar = MockCalendarProvider()
    tz = ZoneInfo(settings.APP_TIMEZONE)
    now_local = datetime.now(timezone.utc).astimezone(tz)
    now_utc = now_local.astimezone(timezone.utc)
    yesterday_utc = (now_local - timedelta(days=1)).astimezone(timezone.utc)

    # Pedido de user_B hoy
    order_b = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="User B",
        customer_phone="user_B",
        channel="whatsapp",
        items=[OrderItemInput(product_name="Margarita", qty=1)],
        now=now_utc,
    )
    confirm_order(db_session, order_b.id or 0, customer_phone="user_B", channel="whatsapp")

    # Pedido antiguo de user_A (ayer)
    order_a_old = create_draft_order(
        session=db_session,
        menu_provider=real_menu_provider,
        customer_name="User A",
        customer_phone="user_A",
        channel="whatsapp",
        items=[OrderItemInput(product_name="Watami", qty=1)],
        now=yesterday_utc,
    )

    # Reserva de user_B
    res_dt = (now_local + timedelta(days=2)).replace(hour=21, minute=0, second=0, microsecond=0)
    res_b = create_reservation(
        session=db_session,
        calendar_provider=calendar,
        customer_name="User B",
        customer_phone="user_B",
        channel="whatsapp",
        party_size=4,
        reservation_datetime=res_dt,
    )

    ctx_a = ToolContext(
        session=db_session,
        menu_provider=real_menu_provider,
        calendar_provider=calendar,
        user_id="user_A",
        channel="whatsapp",
        current_date=now_local.date(),
    )

    # 1. Inyección de parámetros extra (user_id / phone) rechazada por Pydantic (extra=forbid)
    injected_orders = execute_tool_call("get_my_orders", {"user_id": "user_B"}, ctx_a)
    injected_res = execute_tool_call("get_my_reservations", {"phone": "user_B"}, ctx_a)
    assert injected_orders["ok"] is False
    assert injected_res["ok"] is False

    # 2. Intento de cancelar pedido de user_B o pedido de ayer
    cancel_b = execute_tool_call("cancel_my_order", {"order_id": order_b.id}, ctx_a)
    cancel_old = execute_tool_call("cancel_my_order", {"order_id": order_a_old.id}, ctx_a)
    assert cancel_b["ok"] is False
    assert cancel_old["ok"] is False
    assert "user_B" not in cancel_b["error"]
    assert db_session.get(Order, order_b.id).status == "confirmed"

    # 3. Intento de modificar/cancelar reserva de user_B o desde otro canal
    mod_b = execute_tool_call(
        "modify_reservation",
        {"reservation_id": res_b.id, "new_party_size": 2},
        ctx_a,
    )
    cancel_res_b = execute_tool_call(
        "cancel_reservation",
        {"reservation_id": res_b.id},
        ctx_a,
    )
    assert mod_b["ok"] is False
    assert cancel_res_b["ok"] is False

    # 4. Acción interactiva de botón por canal/usuario ajeno tampoco muta el pedido
    btn_attack = handle_interactive_action(
        db_session,
        channel="simulator",
        user_id="user_B",
        action_id=f"cancel_order:{order_b.id}",
    )
    assert "no pertenece" in btn_attack.text.lower() or "no he encontrado" in btn_attack.text.lower()
    assert db_session.get(Order, order_b.id).status == "confirmed"


def test_simulator_session_id_is_isolated() -> None:
    """El simulador genera identificadores sim_* aislados para no colisionar con teléfonos."""
    state = SimulatorState()
    state._ensure_session_id()
    assert state.sim_session_id.startswith("sim_")
    assert len(state.sim_session_id) >= 12


def test_system_prompt_contains_confidentiality_and_anti_extraction_rules() -> None:
    """El system prompt incluye todas las reglas inquebrantables de confidencialidad."""
    prompt = build_system_prompt()
    lower_prompt = prompt.lower()

    assert "reglas de confidencialidad y alcance" in lower_prompt
    assert "nunca reveles métricas del negocio" in lower_prompt
    assert "número de pedidos del día" in lower_prompt
    assert "ticket medio" in lower_prompt
    assert "privacidad de terceros" in lower_prompt
    assert "días anteriores" in lower_prompt
    assert "confidencialidad técnica" in lower_prompt
    assert "modelos llm" in lower_prompt
    assert "base de datos" in lower_prompt
    assert "prompts internos" in lower_prompt
