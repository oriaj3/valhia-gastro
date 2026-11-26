"""Enrutador unificado multicanal, manejo determinista de botones y aviso Pedido Listo."""

from datetime import timezone
import logging
from zoneinfo import ZoneInfo

from sqlalchemy import Engine
from sqlmodel import Session

from core.ai.agent import ConversationalAgent
from core.config import settings
from core.db.models import ConversationMessage, Order
from core.providers.channels import get_channel_adapter
from core.providers.channels.base import (
    ButtonOption,
    ChannelAdapter,
    IncomingMessage,
    OutgoingMessage,
)
from core.providers.channels.telegram import TelegramChannelAdapter
from core.services import order_service

logger = logging.getLogger(__name__)


def _format_local_hhmm(dt) -> str:
    """Formatea un datetime UTC/naive a hora HH:MM en APP_TIMEZONE."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE)).strftime("%H:%M")


def _persist_assistant_message(
    session: Session,
    channel: str,
    user_id: str,
    text: str,
) -> None:
    """Guarda en conversation_messages la respuesta generada por una acción interactiva."""
    record = ConversationMessage(
        session_id=f"{channel}:{user_id}",
        channel=channel,
        role="assistant",
        content=text,
        buttons_json=None,
    )
    session.add(record)
    session.commit()


def handle_interactive_action(
    session: Session,
    channel: str,
    user_id: str,
    action_id: str,
) -> OutgoingMessage:
    """Ejecuta acciones deterministas de botones (confirm_order / cancel_order) sin usar LLM."""
    parts = action_id.strip().split(":", 1)
    if len(parts) != 2 or not parts[1].isdigit():
        reply = "No he podido identificar esa acción. ¿En qué más puedo ayudarte?"
        _persist_assistant_message(session, channel, user_id, reply)
        return OutgoingMessage(text=reply)

    action_name, raw_id = parts[0], int(parts[1])

    if action_name == "confirm_order":
        existing = order_service.get_order_by_id(session, raw_id)
        if existing is None or existing.customer_phone != user_id or existing.channel != channel:
            reply = f"No he encontrado el pedido #{raw_id} asociado a tu cuenta."
            _persist_assistant_message(session, channel, user_id, reply)
            return OutgoingMessage(text=reply)

        if existing.status == "confirmed":
            reply = f"Tu pedido #{raw_id} ya estaba confirmado."
            _persist_assistant_message(session, channel, user_id, reply)
            return OutgoingMessage(text=reply)

        try:
            confirmed = order_service.confirm_order(
                session,
                raw_id,
                customer_phone=user_id,
                channel=channel,
            )
        except (ValueError, PermissionError) as exc:
            reply = str(exc)
            _persist_assistant_message(session, channel, user_id, reply)
            return OutgoingMessage(text=reply)

        pickup_hhmm = _format_local_hhmm(confirmed.estimated_pickup_time)
        reply = (
            f"¡Pedido #{confirmed.id} confirmado! Estará listo aproximadamente a las "
            f"{pickup_hhmm} (unos {confirmed.estimated_prep_minutes} min). "
            "Te avisaremos por aquí en cuanto salga del horno."
        )
        _persist_assistant_message(session, channel, user_id, reply)
        return OutgoingMessage(text=reply)

    if action_name == "cancel_order":
        try:
            cancelled = order_service.cancel_order(
                session,
                raw_id,
                customer_phone=user_id,
                channel=channel,
            )
            reply = (
                f"Pedido #{cancelled.id} cancelado. "
                "Si quieres modificar algo o pedir otra cosa, dímelo."
            )
        except (ValueError, PermissionError) as exc:
            reply = str(exc)

        _persist_assistant_message(session, channel, user_id, reply)
        return OutgoingMessage(text=reply)

    reply = "Acción no reconocida. Dime cómo puedo ayudarte con tu pedido o reserva."
    _persist_assistant_message(session, channel, user_id, reply)
    return OutgoingMessage(text=reply)


async def route_incoming_message(
    session: Session,
    incoming: IncomingMessage,
    agent: ConversationalAgent | None = None,
    adapter: ChannelAdapter | None = None,
) -> OutgoingMessage:
    """Enruta mensajes entrantes (acción determinista o IA) y envía la respuesta por canal."""
    if incoming.channel == "telegram" and incoming.callback_query_id:
        tg_adapter = (
            adapter if isinstance(adapter, TelegramChannelAdapter) else TelegramChannelAdapter()
        )
        await tg_adapter.answer_callback_query(incoming.callback_query_id)

    if incoming.action_id:
        outgoing = handle_interactive_action(
            session=session,
            channel=incoming.channel,
            user_id=incoming.user_id,
            action_id=incoming.action_id,
        )
    elif incoming.text is not None:
        active_agent = agent or ConversationalAgent()
        agent_response = await active_agent.process_message(
            session=session,
            channel=incoming.channel,
            user_id=incoming.user_id,
            text=incoming.text,
            user_name=incoming.user_name,
        )
        outgoing = OutgoingMessage(
            text=agent_response.text,
            buttons=[
                ButtonOption(id=btn.id, title=btn.title)
                for btn in agent_response.buttons
            ],
        )
    else:
        return OutgoingMessage(text="")

    # El canal simulator ya persiste en conversation_messages dentro de Agent/handle_interactive_action;
    # no invocamos SimulatorChannelAdapter aquí para evitar filas duplicadas.
    if incoming.channel != "simulator" and outgoing.text:
        target_adapter = adapter or get_channel_adapter(incoming.channel)
        if outgoing.buttons:
            await target_adapter.send_buttons(incoming.user_id, outgoing.text, outgoing.buttons)
        else:
            await target_adapter.send_text(incoming.user_id, outgoing.text)

    return outgoing


async def notify_order_ready(
    session: Session,
    order_id: int,
    adapter: ChannelAdapter | None = None,
    target_engine: Engine | None = None,
) -> Order:
    """Marca un pedido como listo y avisa automáticamente al cliente por su canal de origen."""

    async def _send_ready_notification(order: Order) -> None:
        resolved_engine = target_engine or session.get_bind()
        active_adapter = adapter or get_channel_adapter(
            order.channel,
            target_engine=resolved_engine if isinstance(resolved_engine, Engine) else None,
        )
        message = (
            f"¡Hola {order.customer_name}! Tu pedido #{order.id} ya está listo y "
            "recién salido del horno. Puedes pasar a recogerlo cuando quieras."
        )
        await active_adapter.send_text(order.customer_phone, message)

    return await order_service.mark_order_ready_async(
        session=session,
        order_id=order_id,
        on_order_ready=_send_ready_notification,
    )
