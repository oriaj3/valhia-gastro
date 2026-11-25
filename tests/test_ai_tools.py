"""Tests unitarios del motor de IA, validación de tools, agente mockeado e Insights."""

from datetime import datetime, timedelta
import json
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from sqlmodel import Session, select

from core.ai.agent import ConversationalAgent, FALLBACK_ERROR_REPLY, build_models_extra_body
from core.ai.tools import ToolContext, execute_tool_call
from core.config import settings
from core.db.models import ConversationMessage, Order
from core.providers.calendar_provider import MockCalendarProvider
from core.providers.menu_provider import MarkdownMenuProvider
from core.services.alert_service import count_unread_alerts, list_alerts
from core.services.insights_service import generate_insight_report, list_insight_reports
from core.services.reservation_service import create_reservation


def _make_ctx(
    session: Session,
    menu_provider: MarkdownMenuProvider,
    calendar_provider: MockCalendarProvider | None = None,
    user_id: str = "user_A",
    channel: str = "simulator",
) -> ToolContext:
    return ToolContext(
        session=session,
        menu_provider=menu_provider,
        calendar_provider=calendar_provider or MockCalendarProvider(),
        user_id=user_id,
        channel=channel,
    )


def _future_date_str(days_ahead: int = 2) -> str:
    tz = ZoneInfo(settings.APP_TIMEZONE)
    return (datetime.now(tz) + timedelta(days=days_ahead)).strftime("%Y-%m-%d")


def _make_llm_response(
    content: str | None = None,
    tool_calls: list[tuple[str, str, str]] | None = None,
) -> Any:
    """Construye una respuesta compatible con openai.types.chat.ChatCompletion."""
    formatted_calls = []
    for call_id, fn_name, raw_args in tool_calls or []:
        formatted_calls.append(
            SimpleNamespace(
                id=call_id,
                function=SimpleNamespace(name=fn_name, arguments=raw_args),
            )
        )
    message = SimpleNamespace(content=content, tool_calls=formatted_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class _StubChatCompletions:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        next_item = self._responses.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item


class _StubOpenAIClient:
    def __init__(self, responses: list[Any]) -> None:
        completions = _StubChatCompletions(responses)
        self.chat = SimpleNamespace(completions=completions)
        self.calls = completions.calls


def test_tool_get_menu_items_excludes_allergens_and_unavailable(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Escenario 1: get_menu_items(exclude_allergens=['gluten']) no devuelve gluten."""
    ctx = _make_ctx(db_session, real_menu_provider)
    result = execute_tool_call(
        "get_menu_items",
        json.dumps({"exclude_allergens": ["gluten"]}),
        ctx,
    )
    assert result["ok"] is True
    assert result["count"] > 0
    for item in result["items"]:
        assert "gluten" not in [a.lower() for a in item["allergens"]]


def test_tool_create_draft_order_uses_real_menu_prices(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Escenario 2: create_draft_order calcula el total real desde data/carta.md."""
    ctx = _make_ctx(db_session, real_menu_provider, user_id="34600111222", channel="whatsapp")
    result = execute_tool_call(
        "create_draft_order",
        {
            "customer_name": "Lucía",
            "items": [
                {"product_name": "Margarita", "qty": 1},
                {"product_name": "Coca-Cola", "qty": 2},
            ],
        },
        ctx,
    )
    assert result["ok"] is True
    assert result["total_amount"] == 14.50  # 9.50 + 2 * 2.50
    assert result["requires_button_confirmation"] is True

    order = db_session.get(Order, result["order_id"])
    assert order is not None
    assert order.status == "draft"
    assert order.customer_phone == "34600111222"


def test_tool_create_draft_order_unknown_dish_inserts_nothing(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Escenario 3: create_draft_order con plato inexistente devuelve ok=False y no inserta nada."""
    ctx = _make_ctx(db_session, real_menu_provider)
    result = execute_tool_call(
        "create_draft_order",
        {
            "customer_name": "Lucía",
            "items": [{"product_name": "Pizza Inexistente 99", "qty": 1}],
        },
        ctx,
    )
    assert result["ok"] is False
    assert "no encontrado" in result["error"]
    assert db_session.exec(select(Order)).all() == []


def test_tools_modify_and_cancel_reservation_sync_and_create_alerts(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Escenario 4 y 5: modificar/cancelar actualiza MockCalendar, crea alertas y aísla usuarios."""
    calendar = MockCalendarProvider()
    date_str = _future_date_str(2)
    tz = ZoneInfo(settings.APP_TIMEZONE)
    res_dt = datetime.strptime(f"{date_str} 21:00", "%Y-%m-%d %H:%M").replace(tzinfo=tz)

    reservation = create_reservation(
        session=db_session,
        calendar_provider=calendar,
        customer_name="Cliente A",
        customer_phone="user_A",
        channel="telegram",
        party_size=4,
        reservation_datetime=res_dt,
    )
    res_id = reservation.id or 0

    # Usuario B intenta modificar y cancelar reserva de A -> bloqueado
    ctx_b = _make_ctx(db_session, real_menu_provider, calendar, user_id="user_B", channel="telegram")
    mod_b = execute_tool_call(
        "modify_reservation",
        {"reservation_id": res_id, "new_party_size": 2},
        ctx_b,
    )
    cancel_b = execute_tool_call(
        "cancel_reservation",
        {"reservation_id": res_id},
        ctx_b,
    )
    assert mod_b["ok"] is False
    assert cancel_b["ok"] is False
    assert count_unread_alerts(db_session) == 0

    # Usuario A modifica y luego cancela su reserva
    ctx_a = _make_ctx(db_session, real_menu_provider, calendar, user_id="user_A", channel="telegram")
    mod_a = execute_tool_call(
        "modify_reservation",
        {"reservation_id": res_id, "new_time": "21:30", "new_party_size": 6},
        ctx_a,
    )
    assert mod_a["ok"] is True
    assert mod_a["status"] == "modified"
    assert count_unread_alerts(db_session) == 1

    cancel_a = execute_tool_call(
        "cancel_reservation",
        {"reservation_id": res_id, "reason": "Cambio de turno"},
        ctx_a,
    )
    assert cancel_a["ok"] is True
    assert cancel_a["status"] == "cancelled"
    assert count_unread_alerts(db_session) == 2
    alerts = list_alerts(db_session, unread_only=True)
    assert all(a.is_read is False for a in alerts)


def test_tool_validation_and_malformed_json_return_error_without_crashing(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Escenario 6: JSON mal formado o argumentos inválidos devuelven ok=False sin excepción."""
    ctx = _make_ctx(db_session, real_menu_provider)

    bad_json = execute_tool_call("create_draft_order", "{invalid json", ctx)
    assert bad_json["ok"] is False
    assert "JSON" in bad_json["error"]

    bad_pydantic = execute_tool_call(
        "check_table_availability",
        json.dumps({"date": "25-11-2026", "time": "21:00", "party_size": 0}),
        ctx,
    )
    assert bad_pydantic["ok"] is False
    assert "Argumentos inválidos" in bad_pydantic["error"]


async def test_agent_tool_calling_loop_generates_buttons_and_persists_history(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
    monkeypatch: Any,
) -> None:
    """Prueba flujo completo del agente con OpenRouter mockeado, routing y botones de draft."""
    monkeypatch.setattr(settings, "LLM_MODEL", "model-primary:free")
    monkeypatch.setattr(settings, "LLM_FALLBACK_MODELS", "model-backup-1:free, model-backup-2:free")

    stub_client = _StubOpenAIClient(
        [
            _make_llm_response(
                tool_calls=[
                    (
                        "call_1",
                        "create_draft_order",
                        json.dumps(
                            {
                                "customer_name": "Jairo",
                                "items": [{"product_name": "Watami", "qty": 1}],
                            }
                        ),
                    )
                ]
            ),
            _make_llm_response(
                content="He preparado tu pedido de 1x Watami (16.80€). Pulsa Confirmar pedido."
            ),
        ]
    )

    agent = ConversationalAgent(
        client=stub_client,
        menu_provider=real_menu_provider,
        calendar_provider=MockCalendarProvider(),
    )
    reply = await agent.process_message(
        session=db_session,
        channel="simulator",
        user_id="sim_99",
        text="Ponme una Watami a nombre de Jairo",
        user_name="Jairo",
    )

    assert reply.draft_order_id is not None
    assert "16.80€" in reply.text
    assert [b.id for b in reply.buttons] == [
        f"confirm_order:{reply.draft_order_id}",
        f"cancel_order:{reply.draft_order_id}",
    ]
    assert [b.title for b in reply.buttons] == ["Confirmar pedido", "Cancelar"]

    # Verifica extra_body de OpenRouter con fallback models
    assert stub_client.calls[0]["extra_body"] == {
        "models": ["model-primary:free", "model-backup-1:free", "model-backup-2:free"]
    }
    assert build_models_extra_body("only-one", []) is None

    # Verifica persistencia en conversation_messages con buttons_json
    saved = list(
        db_session.exec(
            select(ConversationMessage)
            .where(ConversationMessage.session_id == "simulator:sim_99")
            .order_by(ConversationMessage.id.asc())
        ).all()
    )
    assert len(saved) == 2
    assert saved[0].role == "user"
    assert saved[1].role == "assistant"
    assert saved[1].buttons_json is not None


async def test_agent_handles_total_llm_failure_gracefully(
    db_session: Session,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Si OpenRouter falla tras el timeout/fallback, responde amablemente y persiste."""
    stub_client = _StubOpenAIClient([RuntimeError("429 Too Many Requests")])
    agent = ConversationalAgent(
        client=stub_client,
        menu_provider=real_menu_provider,
        calendar_provider=MockCalendarProvider(),
    )

    reply = await agent.process_message(
        session=db_session,
        channel="whatsapp",
        user_id="34699000111",
        text="Hola",
    )
    assert reply.text == FALLBACK_ERROR_REPLY
    assert reply.buttons == []


async def test_insights_service_generates_and_stores_markdown_report(
    db_session: Session,
) -> None:
    """Insights analiza mensajes guardados usando LLM_INSIGHTS_MODEL y persiste el informe."""
    db_session.add(
        ConversationMessage(
            session_id="whatsapp:34612345678",
            channel="whatsapp",
            role="user",
            content="¿Tenéis pizzas sin gluten o queso vegano?",
        )
    )
    db_session.add(
        ConversationMessage(
            session_id="whatsapp:34612345678",
            channel="whatsapp",
            role="assistant",
            content="Por ahora todas nuestras pizzas llevan masa tradicional con gluten.",
        )
    )
    db_session.commit()

    expected_md = (
        "### 1. Productos o requisitos demandados fuera de carta\n- Masa sin gluten y queso vegano.\n"
        "### 2. Dudas más frecuentes de los clientes\n- Alérgenos.\n"
        "### 3. Patrones de pedidos y reservas\n- Consultas por WhatsApp.\n"
        "### 4. Recomendaciones accionables para el restaurante\n1. Evaluar base sin gluten."
    )
    stub_client = _StubOpenAIClient([_make_llm_response(content=expected_md)])

    report = await generate_insight_report(
        session=db_session,
        days=7,
        client=stub_client,
    )
    assert report.id is not None
    assert report.messages_analyzed == 2
    assert report.period_label == "Últimos 7 días"
    assert "### 1. Productos o requisitos demandados fuera de carta" in report.summary_markdown
    assert stub_client.calls[0]["model"] == settings.LLM_INSIGHTS_MODEL
    assert len(list_insight_reports(db_session)) == 1
