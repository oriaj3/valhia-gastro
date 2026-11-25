"""Esquemas normalizados de mensajería e interfaz abstracta ChannelAdapter."""

from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel, Field

ChannelType = Literal["whatsapp", "telegram", "simulator"]


class ButtonOption(BaseModel):
    """Botón interactivo de respuesta rápida enviado al cliente."""

    id: str
    title: str


class IncomingMessage(BaseModel):
    """Mensaje entrante normalizado desde WhatsApp, Telegram o Simulador."""

    channel: ChannelType
    user_id: str
    user_name: str | None = None
    text: str | None = None
    action_id: str | None = None
    callback_query_id: str | None = None


class OutgoingMessage(BaseModel):
    """Respuesta saliente normalizada con texto y botones opcionales."""

    text: str
    buttons: list[ButtonOption] = Field(default_factory=list)


class ChannelAdapter(ABC):
    """Contrato abstracto para enviar mensajes por cualquier canal soportado."""

    @abstractmethod
    async def send_text(self, user_id: str, text: str) -> None:
        """Envía un mensaje de texto simple al usuario indicado."""

    @abstractmethod
    async def send_buttons(
        self,
        user_id: str,
        text: str,
        buttons: list[ButtonOption],
    ) -> None:
        """Envía un mensaje acompañado de botones interactivos."""

    async def send_interactive_buttons(
        self,
        user_id: str,
        text: str,
        buttons: list[ButtonOption],
    ) -> None:
        """Alias compatible hacia send_buttons."""
        await self.send_buttons(user_id=user_id, text=text, buttons=buttons)
