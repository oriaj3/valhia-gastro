"""Adaptador asíncrono para WhatsApp Cloud API (Meta) con fallback a modo log."""

import logging
from typing import Any

import httpx

from core.config import settings
from core.providers.channels.base import ButtonOption, ChannelAdapter, IncomingMessage

logger = logging.getLogger(__name__)

WHATSAPP_GRAPH_BASE = "https://graph.facebook.com/v20.0"


class WhatsAppChannelAdapter(ChannelAdapter):
    """Cliente HTTP asíncrono para enviar mensajes y botones por WhatsApp Cloud API."""

    def __init__(
        self,
        token: str | None = None,
        phone_number_id: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.token = (token if token is not None else settings.WHATSAPP_TOKEN).strip()
        self.phone_number_id = (
            phone_number_id
            if phone_number_id is not None
            else settings.WHATSAPP_PHONE_NUMBER_ID
        ).strip()
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        """Indica si hay credenciales reales configuradas para Meta Cloud API."""
        return bool(self.token and self.phone_number_id)

    async def _post_payload(self, payload: dict[str, Any]) -> None:
        """Envía un payload JSON a Graph API o lo registra en log en modo local/mock."""
        if not self.is_configured:
            logger.info("[MockWhatsApp] -> %s: %s", payload.get("to"), payload)
            return

        url = f"{WHATSAPP_GRAPH_BASE}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

        if self._http_client is not None:
            response = await self._http_client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            return

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()

    async def send_text(self, user_id: str, text: str) -> None:
        """Envía un mensaje de texto simple por WhatsApp Cloud API."""
        payload = {
            "messaging_product": "whatsapp",
            "to": user_id,
            "type": "text",
            "text": {"body": text},
        }
        await self._post_payload(payload)

    async def send_buttons(
        self,
        user_id: str,
        text: str,
        buttons: list[ButtonOption],
    ) -> None:
        """Envía botones de respuesta rápida interactivos (máx. 3 botones, título <= 20 chars)."""
        reply_buttons = [
            {
                "type": "reply",
                "reply": {
                    "id": button.id,
                    "title": button.title[:20],
                },
            }
            for button in buttons[:3]
        ]
        payload = {
            "messaging_product": "whatsapp",
            "to": user_id,
            "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": text},
                "action": {"buttons": reply_buttons},
            },
        }
        await self._post_payload(payload)


def parse_whatsapp_webhook(payload: dict[str, Any]) -> IncomingMessage | None:
    """Extrae un IncomingMessage desde el webhook de Meta o devuelve None si se ignora."""
    entries = payload.get("entry")
    if not isinstance(entries, list) or not entries:
        return None

    changes = entries[0].get("changes")
    if not isinstance(changes, list) or not changes:
        return None

    value = changes[0].get("value")
    if not isinstance(value, dict):
        return None

    messages = value.get("messages")
    if not isinstance(messages, list) or not messages:
        # Ignora silenciosamente recibos de entrega/lectura ("statuses") u otros eventos.
        return None

    message = messages[0]
    if not isinstance(message, dict):
        return None

    user_id = str(message.get("from", "")).strip()
    if not user_id:
        return None

    user_name: str | None = None
    contacts = value.get("contacts")
    if isinstance(contacts, list) and contacts:
        profile = contacts[0].get("profile")
        if isinstance(profile, dict) and profile.get("name"):
            user_name = str(profile["name"])

    msg_type = message.get("type")
    if msg_type == "text":
        body = message.get("text", {}).get("body")
        if isinstance(body, str) and body.strip():
            return IncomingMessage(
                channel="whatsapp",
                user_id=user_id,
                user_name=user_name,
                text=body.strip(),
            )
        return None

    if msg_type == "interactive":
        interactive = message.get("interactive")
        if isinstance(interactive, dict) and interactive.get("type") == "button_reply":
            button_reply = interactive.get("button_reply", {})
            action_id = button_reply.get("id")
            if isinstance(action_id, str) and action_id.strip():
                return IncomingMessage(
                    channel="whatsapp",
                    user_id=user_id,
                    user_name=user_name,
                    action_id=action_id.strip(),
                )

    return None
