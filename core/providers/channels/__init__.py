"""Adaptadores de canales de mensajería (WhatsApp, Telegram y Simulador Web)."""

import httpx
from sqlalchemy import Engine

from core.providers.channels.base import (
    ButtonOption,
    ChannelAdapter,
    ChannelType,
    IncomingMessage,
    OutgoingMessage,
)
from core.providers.channels.simulator import SimulatorChannelAdapter
from core.providers.channels.telegram import TelegramChannelAdapter
from core.providers.channels.whatsapp import WhatsAppChannelAdapter


def get_channel_adapter(
    channel: str,
    target_engine: Engine | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> ChannelAdapter:
    """Factoría que devuelve el ChannelAdapter correspondiente al canal indicado."""
    if channel == "whatsapp":
        return WhatsAppChannelAdapter(http_client=http_client)
    if channel == "telegram":
        return TelegramChannelAdapter(http_client=http_client)
    if channel == "simulator":
        return SimulatorChannelAdapter(target_engine=target_engine)
    raise ValueError(f"Canal de mensajería no soportado: '{channel}'")


__all__ = [
    "ButtonOption",
    "ChannelAdapter",
    "ChannelType",
    "IncomingMessage",
    "OutgoingMessage",
    "SimulatorChannelAdapter",
    "TelegramChannelAdapter",
    "WhatsAppChannelAdapter",
    "get_channel_adapter",
]
