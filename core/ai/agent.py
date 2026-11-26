"""Orquestador conversacional con OpenRouter (AsyncOpenAI) y bucle de Tool Calling."""

from datetime import datetime, timezone
import json
import logging
from typing import Any
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from core.ai.prompts import build_system_prompt
from core.ai.tools import TOOLS_SCHEMA, ToolContext, execute_tool_call
from core.config import settings
from core.db.models import ConversationMessage
from core.providers.calendar_provider import CalendarProvider, get_calendar_provider
from core.providers.menu_provider import MarkdownMenuProvider, MenuProvider

logger = logging.getLogger(__name__)

FALLBACK_ERROR_REPLY = (
    "Ahora mismo tengo un pequeño problema técnico, ¿puedes intentarlo de nuevo en un minuto?"
)
MAX_TOOL_ITERATIONS = 5
MEMORY_WINDOW_MESSAGES = 12
OPENROUTER_TIMEOUT_SECONDS = 30.0


class AgentButton(BaseModel):
    """Botón interactivo devuelto por el agente tras acciones deterministas (ej. draft)."""

    id: str
    title: str


class AgentResponse(BaseModel):
    """Respuesta estructurada del agente lista para enviar por cualquier canal."""

    text: str
    buttons: list[AgentButton] = Field(default_factory=list)
    draft_order_id: int | None = None


def build_openrouter_client() -> AsyncOpenAI:
    """Construye un cliente AsyncOpenAI configurado para el endpoint de OpenRouter."""
    headers: dict[str, str] = {}
    if settings.OPENROUTER_SITE_URL.strip():
        headers["HTTP-Referer"] = settings.OPENROUTER_SITE_URL.strip()
    if settings.OPENROUTER_APP_NAME.strip():
        headers["X-Title"] = settings.OPENROUTER_APP_NAME.strip()

    return AsyncOpenAI(
        base_url=settings.LLM_BASE_URL,
        api_key=settings.LLM_API_KEY or "missing-openrouter-api-key",
        default_headers=headers or None,
        timeout=OPENROUTER_TIMEOUT_SECONDS,
    )


def build_models_extra_body(
    primary_model: str,
    fallback_models: list[str] | None = None,
) -> dict[str, Any] | None:
    """Construye extra_body={'models': [...]} para model routing con fallback en OpenRouter."""
    candidates = [primary_model, *(fallback_models if fallback_models is not None else settings.fallback_models_list)]
    unique_models: list[str] = []
    for model in candidates:
        cleaned = model.strip()
        if cleaned and cleaned not in unique_models:
            unique_models.append(cleaned)

    if len(unique_models) <= 1:
        return None
    return {"models": unique_models}


class ConversationalAgent:
    """Orquestador multicanal de IA con memoria en SQLite y Tool Calling."""

    def __init__(
        self,
        client: AsyncOpenAI | None = None,
        menu_provider: MenuProvider | None = None,
        calendar_provider: CalendarProvider | None = None,
        max_iterations: int = MAX_TOOL_ITERATIONS,
        history_limit: int = MEMORY_WINDOW_MESSAGES,
    ) -> None:
        self.client = client or build_openrouter_client()
        self.menu_provider = menu_provider or MarkdownMenuProvider(settings.MENU_FILE_PATH)
        self.calendar_provider = calendar_provider or get_calendar_provider()
        self.max_iterations = max_iterations
        self.history_limit = history_limit

    def _load_recent_history(self, session: Session, session_id: str) -> list[dict[str, str]]:
        """Recupera los últimos N mensajes de la sesión ordenados cronológicamente."""
        rows = list(
            session.exec(
                select(ConversationMessage)
                .where(ConversationMessage.session_id == session_id)
                .order_by(ConversationMessage.created_at.desc(), ConversationMessage.id.desc())
                .limit(self.history_limit)
            ).all()
        )
        rows.reverse()
        return [{"role": row.role, "content": row.content} for row in rows]

    async def process_message(
        self,
        session: Session,
        channel: str,
        user_id: str,
        text: str,
        user_name: str | None = None,
    ) -> AgentResponse:
        """Procesa un mensaje entrante de texto, ejecuta tools y persiste la conversación."""
        session_id = f"{channel}:{user_id}"

        user_msg = ConversationMessage(
            session_id=session_id,
            channel=channel,
            role="user",
            content=text,
        )
        session.add(user_msg)
        session.commit()

        now_local = datetime.now(timezone.utc).astimezone(ZoneInfo(settings.APP_TIMEZONE))
        history = self._load_recent_history(session, session_id)
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": build_system_prompt(customer_name=user_name, now=now_local),
            },
            *history,
        ]

        ctx = ToolContext(
            session=session,
            menu_provider=self.menu_provider,
            calendar_provider=self.calendar_provider,
            user_id=user_id,
            channel=channel,
            current_date=now_local.date(),
        )

        extra_body = build_models_extra_body(settings.LLM_MODEL)
        draft_order_id: int | None = None
        reply_text: str = ""

        try:
            for iteration in range(1, self.max_iterations + 1):
                create_kwargs: dict[str, Any] = {
                    "model": settings.LLM_MODEL,
                    "messages": messages,
                    "tools": TOOLS_SCHEMA,
                    "tool_choice": "auto",
                    "timeout": OPENROUTER_TIMEOUT_SECONDS,
                }
                if extra_body is not None:
                    create_kwargs["extra_body"] = extra_body

                response = await self.client.chat.completions.create(**create_kwargs)
                assistant_msg = response.choices[0].message
                tool_calls = getattr(assistant_msg, "tool_calls", None) or []

                if tool_calls:
                    serialized_calls = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments or "{}",
                            },
                        }
                        for tc in tool_calls
                    ]
                    messages.append(
                        {
                            "role": "assistant",
                            "content": assistant_msg.content or "",
                            "tool_calls": serialized_calls,
                        }
                    )

                    for tc in tool_calls:
                        result = execute_tool_call(
                            tc.function.name,
                            tc.function.arguments,
                            ctx,
                        )
                        if (
                            result.get("ok")
                            and result.get("requires_button_confirmation")
                            and result.get("order_id") is not None
                        ):
                            draft_order_id = int(result["order_id"])

                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": json.dumps(result, ensure_ascii=False),
                            }
                        )
                    continue

                reply_text = (assistant_msg.content or "").strip()
                break

            if not reply_text:
                logger.warning(
                    "El agente alcanzó el límite de %d iteraciones sin respuesta textual.",
                    self.max_iterations,
                )
                reply_text = FALLBACK_ERROR_REPLY
        except Exception:
            logger.exception("Fallo llamando a OpenRouter para session_id=%s", session_id)
            reply_text = FALLBACK_ERROR_REPLY

        buttons: list[AgentButton] = []
        buttons_json: str | None = None
        if draft_order_id is not None:
            buttons = [
                AgentButton(id=f"confirm_order:{draft_order_id}", title="Confirmar pedido"),
                AgentButton(id=f"cancel_order:{draft_order_id}", title="Cancelar"),
            ]
            buttons_json = json.dumps(
                [btn.model_dump() for btn in buttons],
                ensure_ascii=False,
            )

        assistant_record = ConversationMessage(
            session_id=session_id,
            channel=channel,
            role="assistant",
            content=reply_text,
            buttons_json=buttons_json,
        )
        session.add(assistant_record)
        session.commit()

        return AgentResponse(
            text=reply_text,
            buttons=buttons,
            draft_order_id=draft_order_id,
        )
