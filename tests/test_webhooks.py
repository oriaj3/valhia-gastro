"""Tests unitarios de adaptadores de canal, message_router y webhooks FastAPI."""

import json
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import Engine
from sqlmodel import Session, select

from core.ai.agent import ConversationalAgent
from core.config import settings
from core.db.models import ConversationMessage, Order
from core.providers.calendar_provider import MockCalendarProvider
from core.providers.channels.base import IncomingMessage
from core.providers.channels.telegram import TelegramChannelAdapter
from core.providers.channels.whatsapp import WhatsAppChannelAdapter
from core.providers.menu_provider import MarkdownMenuProvider
from core.services.alert_service import count_unread_alerts
from core.services.message_router import notify_order_ready, route_incoming_message
from core.services.order_service import OrderItemInput, confirm_order, create_draft_order
from valhia_comanda.valhia_comanda import app as reflex_app
from valhia_comanda.webhooks import create_api_app


def _make_llm_response(
    content: str | None = None,
    tool_calls: list[tuple[str, str, str]] | None = None,
) -> Any:
    formatted_calls = [
        SimpleNamespace(
            id=cid,
            function=SimpleNamespace(name=name, arguments=args),
        )
        for cid, name, args in (tool_calls or [])
    ]
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=formatted_calls))]
    )


class _StubClient:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

        async def _create(**kwargs: Any) -> Any:
            self.calls.append(kwargs)
            nxt = self._responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt

        self.chat = SimpleNamespace(completions=SimpleNamespace(create=_create))


def _make_mock_httpx(recorded: list[dict[str, Any]]) -> httpx.AsyncClient:
    def _handler(request: httpx.Request) -> httpx.Response:
        recorded.append(
            {
                "method": request.method,
                "url": str(request.url),
                "headers": dict(request.headers),
                "json": json.loads(request.content.decode("utf-8")) if request.content else {},
            }
        )
        return httpx.Response(200, json={"ok": True})

    return httpx.AsyncClient(transport=httpx.MockTransport(_handler))


def test_healthcheck_and_reflex_api_transformer_mounted(
    in_memory_engine: Engine,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """GET /api/health responde 200 con conteo real de carta y Reflex monta api_app."""
    api = create_api_app(target_engine=in_memory_engine, menu_provider=real_menu_provider)
    client = TestClient(api)

    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["menu_items_loaded"] == 86
    assert reflex_app.api_transformer is not None


def test_whatsapp_webhook_verification_200_and_403(
    in_memory_engine: Engine,
    real_menu_provider: MarkdownMenuProvider,
    monkeypatch: Any,
) -> None:
    """GET /webhook/whatsapp valida hub.verify_token devolviendo challenge o 403."""
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "secret_meta_token")
    api = create_api_app(target_engine=in_memory_engine, menu_provider=real_menu_provider)
    client = TestClient(api)

    ok_resp = client.get(
        "/webhook/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "secret_meta_token",
            "hub.challenge": "123456789",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.text == "123456789"

    bad_resp = client.get(
        "/webhook/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong_token",
            "hub.challenge": "123456789",
        },
    )
    assert bad_resp.status_code == 403


def test_whatsapp_text_draft_buttons_confirm_and_ignored_statuses(
    in_memory_engine: Engine,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Flujo WhatsApp: texto -> draft con botones -> clic confirmar sin LLM -> statuses ignorado."""
    recorded_http: list[dict[str, Any]] = []
    wa_adapter = WhatsAppChannelAdapter(
        token="wa_test_token",
        phone_number_id="100200300",
        http_client=_make_mock_httpx(recorded_http),
    )

    stub_llm = _StubClient(
        [
            _make_llm_response(
                tool_calls=[
                    (
                        "call_draft",
                        "create_draft_order",
                        json.dumps(
                            {
                                "customer_name": "Lucía",
                                "items": [{"product_name": "Margarita", "qty": 1}],
                            }
                        ),
                    )
                ]
            ),
            _make_llm_response(content="Resumen: 1x Margarita (9.50€). Pulsa Confirmar pedido."),
        ]
    )
    agent = ConversationalAgent(
        client=stub_llm,
        menu_provider=real_menu_provider,
        calendar_provider=MockCalendarProvider(),
    )
    api = create_api_app(
        target_engine=in_memory_engine,
        menu_provider=real_menu_provider,
        agent=agent,
        whatsapp_adapter=wa_adapter,
    )
    client = TestClient(api)

    # 1. Mensaje de texto entrante crea borrador y envía botones interactivos por WhatsApp
    text_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "contacts": [{"profile": {"name": "Lucía"}}],
                            "messages": [
                                {
                                    "from": "34600111222",
                                    "type": "text",
                                    "text": {"body": "Quiero una Margarita"},
                                }
                            ],
                        }
                    }
                ]
            }
        ]
    }
    resp = client.post("/webhook/whatsapp", json=text_payload)
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert len(recorded_http) == 1
    assert recorded_http[0]["json"]["type"] == "interactive"
    buttons = recorded_http[0]["json"]["interactive"]["action"]["buttons"]
    confirm_id = buttons[0]["reply"]["id"]
    assert confirm_id.startswith("confirm_order:")
    order_id = int(confirm_id.split(":")[1])

    # 2. Clic en botón Confirmar pedido: NO llama al LLM y confirma el pedido
    calls_before = len(stub_llm.calls)
    button_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "34600111222",
                                    "type": "interactive",
                                    "interactive": {
                                        "type": "button_reply",
                                        "button_reply": {
                                            "id": confirm_id,
                                            "title": "Confirmar pedido",
                                        },
                                    },
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    resp_btn = client.post("/webhook/whatsapp", json=button_payload)
    assert resp_btn.status_code == 200
    assert len(stub_llm.calls) == calls_before
    assert len(recorded_http) == 2
    assert f"Pedido #{order_id} confirmado" in recorded_http[1]["json"]["text"]["body"]

    with Session(in_memory_engine) as session:
        order = session.get(Order, order_id)
        assert order is not None
        assert order.status == "confirmed"

    # 3. Evento de estado (statuses) ignorado silenciosamente devolviendo 200
    status_payload = {
        "entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.1", "status": "read"}]}}]}]
    }
    resp_status = client.post("/webhook/whatsapp", json=status_payload)
    assert resp_status.status_code == 200
    assert len(recorded_http) == 2


def test_telegram_webhook_secret_text_and_callback_query(
    in_memory_engine: Engine,
    real_menu_provider: MarkdownMenuProvider,
    monkeypatch: Any,
) -> None:
    """Telegram: valida secret opcional, inline_keyboard, answerCallbackQuery y cancelación."""
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", "tg_secret_123")
    recorded_http: list[dict[str, Any]] = []
    tg_adapter = TelegramChannelAdapter(
        bot_token="12345:TEST_TOKEN",
        http_client=_make_mock_httpx(recorded_http),
    )

    with Session(in_memory_engine) as session:
        draft = create_draft_order(
            session=session,
            menu_provider=real_menu_provider,
            customer_name="Carlos",
            customer_phone="987654321",
            channel="telegram",
            items=[OrderItemInput(product_name="Botánico", qty=1)],
        )
        confirm_order(session, draft.id or 0, customer_phone="987654321")
        order_id = draft.id or 0

    stub_llm = _StubClient([_make_llm_response(content="¡Hola Carlos! ¿En qué te ayudo?")])
    agent = ConversationalAgent(
        client=stub_llm,
        menu_provider=real_menu_provider,
        calendar_provider=MockCalendarProvider(),
    )
    api = create_api_app(
        target_engine=in_memory_engine,
        menu_provider=real_menu_provider,
        agent=agent,
        telegram_adapter=tg_adapter,
    )
    client = TestClient(api)

    # Secret incorrecto -> 403
    forbidden = client.post(
        "/webhook/telegram",
        json={"message": {"chat": {"id": 987654321}, "text": "Hola"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
    )
    assert forbidden.status_code == 403

    # Texto válido -> 200 + sendMessage
    ok_text = client.post(
        "/webhook/telegram",
        json={
            "message": {
                "chat": {"id": 987654321},
                "from": {"first_name": "Carlos"},
                "text": "Hola",
            }
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg_secret_123"},
    )
    assert ok_text.status_code == 200
    assert recorded_http[-1]["url"].endswith("/sendMessage")
    assert recorded_http[-1]["json"]["chat_id"] == "987654321"

    # callback_query cancel_order -> answerCallbackQuery + sendMessage + alerta no leída
    cb_resp = client.post(
        "/webhook/telegram",
        json={
            "callback_query": {
                "id": "cbq_99",
                "from": {"id": 987654321, "first_name": "Carlos"},
                "message": {"chat": {"id": 987654321}},
                "data": f"cancel_order:{order_id}",
            }
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg_secret_123"},
    )
    assert cb_resp.status_code == 200
    urls = [call["url"] for call in recorded_http]
    assert any(u.endswith("/answerCallbackQuery") for u in urls)
    assert f"Pedido #{order_id} cancelado" in recorded_http[-1]["json"]["text"]

    with Session(in_memory_engine) as session:
        order = session.get(Order, order_id)
        assert order is not None and order.status == "cancelled"
        assert count_unread_alerts(session) == 1


def test_webhooks_return_200_even_when_router_raises_unexpected_error(
    in_memory_engine: Engine,
    real_menu_provider: MarkdownMenuProvider,
    monkeypatch: Any,
) -> None:
    """Errores inesperados al procesar payloads se registran pero devuelven 200 OK."""
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")

    async def _boom(**_kwargs: Any) -> Any:
        raise RuntimeError("Error inesperado simulado")

    monkeypatch.setattr("valhia_comanda.webhooks.route_incoming_message", _boom)

    api = create_api_app(target_engine=in_memory_engine, menu_provider=real_menu_provider)
    client = TestClient(api)

    wa_resp = client.post(
        "/webhook/whatsapp",
        json={
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {"from": "34600111222", "type": "text", "text": {"body": "Hola"}}
                                ]
                            }
                        }
                    ]
                }
            ]
        },
    )
    tg_resp = client.post(
        "/webhook/telegram",
        json={"message": {"chat": {"id": 123}, "text": "Hola"}},
    )
    assert wa_resp.status_code == 200
    assert tg_resp.status_code == 200


async def test_simulator_routing_has_no_duplicates_and_notify_order_ready_persists(
    in_memory_engine: Engine,
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Simulator no duplica mensajes en conversation_messages y sí guarda aviso de Pedido listo."""
    stub_llm = _StubClient(
        [
            _make_llm_response(
                tool_calls=[
                    (
                        "call_sim",
                        "create_draft_order",
                        json.dumps(
                            {
                                "customer_name": "Elena",
                                "items": [{"product_name": "Watami", "qty": 1}],
                            }
                        ),
                    )
                ]
            ),
            _make_llm_response(content="Borrador listo. Pulsa Confirmar pedido."),
        ]
    )
    agent = ConversationalAgent(
        client=stub_llm,
        menu_provider=real_menu_provider,
        calendar_provider=MockCalendarProvider(),
    )

    with Session(in_memory_engine) as session:
        # 1. Mensaje de texto en simulator -> exactamente 2 filas (1 user + 1 assistant)
        out = await route_incoming_message(
            session=session,
            incoming=IncomingMessage(
                channel="simulator",
                user_id="sim_user_1",
                user_name="Elena",
                text="Quiero una Watami",
            ),
            agent=agent,
        )
        assert len(out.buttons) == 2

        rows_after_text = list(
            session.exec(
                select(ConversationMessage).where(
                    ConversationMessage.session_id == "simulator:sim_user_1"
                )
            ).all()
        )
        assert len(rows_after_text) == 2

        # 2. Clic en botón Confirmar pedido en simulator -> exactamente 1 fila nueva (total 3)
        confirm_id = out.buttons[0].id
        order_id = int(confirm_id.split(":")[1])
        await route_incoming_message(
            session=session,
            incoming=IncomingMessage(
                channel="simulator",
                user_id="sim_user_1",
                action_id=confirm_id,
            ),
        )
        rows_after_confirm = list(
            session.exec(
                select(ConversationMessage).where(
                    ConversationMessage.session_id == "simulator:sim_user_1"
                )
            ).all()
        )
        assert len(rows_after_confirm) == 3

        # 3. notify_order_ready marca ready y usa SimulatorChannelAdapter para guardar el aviso
        ready_order = await notify_order_ready(
            session=session,
            order_id=order_id,
            target_engine=in_memory_engine,
        )
        assert ready_order.status == "ready"

        rows_after_ready = list(
            session.exec(
                select(ConversationMessage)
                .where(ConversationMessage.session_id == "simulator:sim_user_1")
                .order_by(ConversationMessage.id.asc())
            ).all()
        )
        assert len(rows_after_ready) == 4
        assert f"Tu pedido #{order_id} ya está listo" in rows_after_ready[-1].content
