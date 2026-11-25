"""Adaptador del Simulador Web para persistir avisos salientes en conversation_messages."""

import json

from sqlalchemy import Engine
from sqlmodel import Session

from core.db.database import engine as default_engine
from core.db.models import ConversationMessage
from core.providers.channels.base import ButtonOption, ChannelAdapter


class SimulatorChannelAdapter(ChannelAdapter):
    """Persiste notificaciones salientes (ej. Pedido Listo) directamente en SQLite."""

    def __init__(self, target_engine: Engine | None = None) -> None:
        self._engine = target_engine or default_engine

    async def send_text(self, user_id: str, text: str) -> None:
        """Guarda un mensaje saliente del asistente en conversation_messages."""
        with Session(self._engine) as session:
            msg = ConversationMessage(
                session_id=f"simulator:{user_id}",
                channel="simulator",
                role="assistant",
                content=text,
                buttons_json=None,
            )
            session.add(msg)
            session.commit()

    async def send_buttons(
        self,
        user_id: str,
        text: str,
        buttons: list[ButtonOption],
    ) -> None:
        """Guarda un mensaje saliente con botones serializados para el Simulador Web."""
        buttons_json = json.dumps(
            [button.model_dump() for button in buttons],
            ensure_ascii=False,
        )
        with Session(self._engine) as session:
            msg = ConversationMessage(
                session_id=f"simulator:{user_id}",
                channel="simulator",
                role="assistant",
                content=text,
                buttons_json=buttons_json,
            )
            session.add(msg)
            session.commit()
