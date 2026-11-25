"""Adaptador asíncrono para Telegram Bot API con fallback a modo log."""

import logging
from typing import Any

import httpx

from core.config import settings
from core.providers.channels.base import ButtonOption, ChannelAdapter, IncomingMessage

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"


class TelegramChannelAdapter(ChannelAdapter):
    """Cliente HTTP asíncrono para enviar mensajes, inline_keyboard y answerCallbackQuery."""

    def __init__(
        self,
        bot_token: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.bot_token = (
            bot_token if bot_token is not None else settings.TELEGRAM_BOT_TOKEN
        ).strip()
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        """Indica si existe un token real de Telegram Bot API."""
        return bool(self.bot_token)

    async def _post_method(self, method: str, payload: dict[str, Any]) -> None:
        """Invoca un método de Telegram Bot API o registra en log en modo local/mock."""
        if not self.is_configured:
            logger.info("[MockTelegram] %s -> %s", method, payload)
            return

        url = f"{TELEGRAM_API_BASE}/bot{self.bot_token}/{method}"
        if self._http_client is not None:
            response = await self._http_client.post(url, json=payload)
            response.raise_for_status()
            return

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()

    async def send_text(self, user_id: str, text: str) -> None:
        """Envía un mensaje de texto simple al chat_id indicado."""
        await self._post_method(
            "sendMessage",
            {
                "chat_id": user_id,
                "text": text,
            },
        )

    async def send_buttons(
        self,
        user_id: str,
        text: str,
        buttons: list[ButtonOption],
    ) -> None:
        """Envía un mensaje con teclado inline_keyboard."""
        inline_row = [
            {"text": button.title, "callback_data": button.id}
            for button in buttons
        ]
        await self._post_method(
            "sendMessage",
            {
                "chat_id": user_id,
                "text": text,
                "reply_markup": {"inline_keyboard": [inline_row]},
            },
        )

    async def answer_callback_query(
        self,
        callback_query_id: str,
        text: str | None = None,
    ) -> None:
        """Confirma a Telegram la recepción de un callback_query para quitar el spinner."""
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        await self._post_method("answerCallbackQuery", payload)


def parse_telegram_webhook(payload: dict[str, Any]) -> IncomingMessage | None:
    """Extrae un IncomingMessage desde un update de Telegram o devuelve None si se ignora."""
    callback_query = payload.get("callback_query")
    if isinstance(callback_query, dict):
        action_id = callback_query.get("data")
        message = callback_query.get("message") or {}
        chat = message.get("chat") or {}
        from_user = callback_query.get("from") or {}
        chat_id = chat.get("id") or from_user.get("id")
        if chat_id is not None and isinstance(action_id, str) and action_id.strip():
            return IncomingMessage(
                channel="telegram",
                user_id=str(chat_id),
                user_name=from_user.get("first_name"),
                action_id=action_id.strip(),
                callback_query_id=str(callback_query.get("id", "")) or None,
            )
        return None

    message = payload.get("message")
    if isinstance(message, dict):
        text = message.get("text")
        chat = message.get("chat") or {}
        from_user = message.get("from") or {}
        chat_id = chat.get("id")
        if chat_id is not None and isinstance(text, str) and text.strip():
            return IncomingMessage(
                channel="telegram",
                user_id=str(chat_id),
                user_name=from_user.get("first_name"),
                text=text.strip(),
            )

    return None
