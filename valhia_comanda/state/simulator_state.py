"""Estado reactivo y DTOs del Simulador de Bot (/simulador)."""

from datetime import datetime, timezone
import json
import uuid
from zoneinfo import ZoneInfo

from pydantic import BaseModel
import reflex as rx
from sqlmodel import select

from core.config import settings
from core.db.database import init_db, session_scope
from core.db.models import ConversationMessage
from core.providers.channels.base import IncomingMessage
from core.services.alert_service import count_unread_alerts
from core.services.message_router import route_incoming_message
from core.services.order_service import get_order_by_id
from valhia_comanda.state.auth_state import AuthState


class ChatButtonDTO(BaseModel):
    """Botón interactivo serializable para una burbuja del simulador."""

    id: str
    title: str
    is_confirm: bool


class ChatMessageDTO(BaseModel):
    """Mensaje serializable renderizado en el chat del Simulador Web."""

    id: int
    role: str
    is_user: bool
    content: str
    time_str: str
    buttons: list[ChatButtonDTO] = []
    has_buttons: bool = False
    buttons_disabled: bool = False


def _to_local_hhmm(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE)).strftime("%H:%M")


class SimulatorState(rx.State):
    """Conecta el chat web directamente con route_incoming_message(channel='simulator')."""

    sim_session_id: str = ""
    customer_name: str = "Cliente Demo"
    messages: list[ChatMessageDTO] = []
    input_text: str = ""
    is_loading: bool = False
    used_button_message_ids: list[int] = []

    def _ensure_session_id(self) -> None:
        if not self.sim_session_id:
            self.sim_session_id = f"sim_{uuid.uuid4().hex[:12]}"

    def _load_history_from_db(self) -> int:
        """Lee conversation_messages filtrando por session_id='simulator:<sim_session_id>'."""
        self._ensure_session_id()
        init_db()
        full_session_id = f"simulator:{self.sim_session_id}"

        with session_scope() as session:
            rows = list(
                session.exec(
                    select(ConversationMessage)
                    .where(ConversationMessage.session_id == full_session_id)
                    .order_by(ConversationMessage.created_at.asc(), ConversationMessage.id.asc())
                ).all()
            )

            dtos: list[ChatMessageDTO] = []
            for row in rows:
                msg_id = row.id or 0
                parsed_buttons: list[ChatButtonDTO] = []
                buttons_disabled = msg_id in self.used_button_message_ids

                if row.buttons_json:
                    try:
                        raw_list = json.loads(row.buttons_json)
                        if isinstance(raw_list, list):
                            for btn in raw_list:
                                if isinstance(btn, dict) and btn.get("id"):
                                    btn_id = str(btn["id"])
                                    parsed_buttons.append(
                                        ChatButtonDTO(
                                            id=btn_id,
                                            title=str(btn.get("title", btn_id)),
                                            is_confirm=btn_id.startswith("confirm_order:"),
                                        )
                                    )
                                    # Si el pedido ya salió de draft, deshabilitamos los botones
                                    if btn_id.startswith("confirm_order:"):
                                        raw_oid = btn_id.split(":", 1)[1]
                                        if raw_oid.isdigit():
                                            order = get_order_by_id(session, int(raw_oid))
                                            if order is None or order.status != "draft":
                                                buttons_disabled = True
                    except (TypeError, json.JSONDecodeError):
                        parsed_buttons = []

                dtos.append(
                    ChatMessageDTO(
                        id=msg_id,
                        role=row.role,
                        is_user=row.role == "user",
                        content=row.content,
                        time_str=_to_local_hhmm(row.created_at),
                        buttons=parsed_buttons,
                        has_buttons=len(parsed_buttons) > 0,
                        buttons_disabled=buttons_disabled,
                    )
                )

            self.messages = dtos
            return count_unread_alerts(session)

    @rx.event
    def set_input_text(self, value: str) -> None:
        self.input_text = value

    @rx.event
    async def on_load_simulator(self) -> None:
        """Inicializa sesión del simulador y carga historial si hay sesión autenticada."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return
        unread = self._load_history_from_db()
        auth.unread_alerts_count = unread

    @rx.event
    async def refresh_messages(self):
        """Refresca historial desde SQLite (útil para ver avisos de Pedido listo)."""
        unread = self._load_history_from_db()
        auth = await self.get_state(AuthState)
        auth.unread_alerts_count = unread
        return rx.toast.info("Mensajes actualizados.")

    @rx.event
    async def start_new_conversation(self):
        """Reinicia el simulador generando un nuevo sim_session_id."""
        self.sim_session_id = f"sim_{uuid.uuid4().hex[:12]}"
        self.messages = []
        self.used_button_message_ids = []
        self.input_text = ""
        auth = await self.get_state(AuthState)
        with session_scope() as session:
            auth.unread_alerts_count = count_unread_alerts(session)
        return rx.toast.success(f"Nueva conversación iniciada ({self.sim_session_id}).")

    @rx.event
    async def send_message(self, form_data: dict | None = None):
        """Envía un mensaje de texto al agente usando route_incoming_message."""
        raw_text = (
            str(form_data.get("message", "")).strip()
            if isinstance(form_data, dict) and "message" in form_data
            else self.input_text.strip()
        )
        if not raw_text or self.is_loading:
            return

        self._ensure_session_id()
        self.input_text = ""
        self.is_loading = True
        yield

        try:
            with session_scope() as session:
                await route_incoming_message(
                    session=session,
                    incoming=IncomingMessage(
                        channel="simulator",
                        user_id=self.sim_session_id,
                        user_name=self.customer_name,
                        text=raw_text,
                    ),
                )
            unread = self._load_history_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
        finally:
            self.is_loading = False

    @rx.event
    async def send_quick_chip(self, prompt_text: str):
        """Envía directamente una consulta rápida de ejemplo desde los chips."""
        if not prompt_text.strip() or self.is_loading:
            return
        self._ensure_session_id()
        self.is_loading = True
        yield

        try:
            with session_scope() as session:
                await route_incoming_message(
                    session=session,
                    incoming=IncomingMessage(
                        channel="simulator",
                        user_id=self.sim_session_id,
                        user_name=self.customer_name,
                        text=prompt_text.strip(),
                    ),
                )
            unread = self._load_history_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
        finally:
            self.is_loading = False

    @rx.event
    async def click_button(self, message_id: int, action_id: str):
        """Ejecuta una acción interactiva determinista (sin LLM) al pulsar un botón."""
        if self.is_loading:
            return
        if message_id not in self.used_button_message_ids:
            self.used_button_message_ids = [*self.used_button_message_ids, message_id]

        self._ensure_session_id()
        self.is_loading = True
        yield

        try:
            with session_scope() as session:
                await route_incoming_message(
                    session=session,
                    incoming=IncomingMessage(
                        channel="simulator",
                        user_id=self.sim_session_id,
                        user_name=self.customer_name,
                        action_id=action_id,
                    ),
                )
            unread = self._load_history_from_db()
            auth = await self.get_state(AuthState)
            auth.unread_alerts_count = unread
        finally:
            self.is_loading = False
