"""Servicio de análisis de conversaciones e informes Insights con OpenRouter."""

from collections import defaultdict
from datetime import timedelta
import logging
from typing import Any

from openai import AsyncOpenAI
from sqlmodel import Session, select

from core.ai.agent import (
    OPENROUTER_TIMEOUT_SECONDS,
    build_models_extra_body,
    build_openrouter_client,
)
from core.ai.prompts import build_insights_prompt
from core.config import settings
from core.db.models import ConversationMessage, InsightReport, utc_now

logger = logging.getLogger(__name__)

MAX_INSIGHTS_MESSAGES = 200


def _mask_session_id(session_id: str) -> str:
    """Anonimiza parcialmente el identificador de cliente manteniendo el canal."""
    if ":" not in session_id:
        return session_id
    channel, identifier = session_id.split(":", 1)
    if len(identifier) <= 4:
        return f"{channel}:****"
    return f"{channel}:***{identifier[-4:]}"


def collect_recent_conversations(
    session: Session,
    days: int | None = 7,
    max_messages: int = MAX_INSIGHTS_MESSAGES,
) -> tuple[str, int]:
    """Recopila y formatea los últimos mensajes agrupados por sesión."""
    stmt = select(ConversationMessage)
    if days is not None:
        cutoff = utc_now() - timedelta(days=days)
        stmt = stmt.where(ConversationMessage.created_at >= cutoff)

    rows = list(
        session.exec(
            stmt.order_by(
                ConversationMessage.created_at.desc(),
                ConversationMessage.id.desc(),
            ).limit(max_messages)
        ).all()
    )
    if not rows:
        return "", 0

    rows.reverse()
    grouped: dict[str, list[ConversationMessage]] = defaultdict(list)
    for row in rows:
        grouped[row.session_id].append(row)

    sections: list[str] = []
    for session_id, messages in grouped.items():
        header = f"#### Sesión {_mask_session_id(session_id)}"
        lines = [header]
        for msg in messages:
            role_label = "Cliente" if msg.role == "user" else "Asistente"
            lines.append(f"- **{role_label}:** {msg.content}")
        sections.append("\n".join(lines))

    return "\n\n".join(sections), len(rows)


async def generate_insight_report(
    session: Session,
    days: int | None = 7,
    period_label: str | None = None,
    client: AsyncOpenAI | None = None,
) -> InsightReport:
    """Analiza conversaciones recientes con OpenRouter y guarda el informe en SQLite."""
    label = period_label or (f"Últimos {days} días" if days is not None else "Todo el historial")
    transcript, messages_count = collect_recent_conversations(session, days=days)

    if messages_count == 0:
        summary_md = (
            "### 1. Productos o requisitos demandados fuera de carta\n"
            "Sin datos suficientes en el periodo seleccionado.\n\n"
            "### 2. Dudas más frecuentes de los clientes\n"
            "No se registraron conversaciones en el periodo.\n\n"
            "### 3. Patrones de pedidos y reservas\n"
            "Sin actividad registrada.\n\n"
            "### 4. Recomendaciones accionables para el restaurante\n"
            "1. Fomentar el uso del asistente por WhatsApp, Telegram o Simulador para recopilar datos."
        )
    else:
        ai_client = client or build_openrouter_client()
        prompt_messages = build_insights_prompt(
            period_label=label,
            conversation_transcript=transcript,
        )
        extra_body = build_models_extra_body(settings.LLM_INSIGHTS_MODEL)
        create_kwargs: dict[str, Any] = {
            "model": settings.LLM_INSIGHTS_MODEL,
            "messages": prompt_messages,
            "timeout": OPENROUTER_TIMEOUT_SECONDS,
        }
        if extra_body is not None:
            create_kwargs["extra_body"] = extra_body

        response = await ai_client.chat.completions.create(**create_kwargs)
        summary_md = (response.choices[0].message.content or "").strip()
        if not summary_md:
            summary_md = "No se pudo generar contenido analítico en esta ejecución."

    report = InsightReport(
        period_label=label,
        messages_analyzed=messages_count,
        summary_markdown=summary_md,
    )
    session.add(report)
    session.commit()
    session.refresh(report)
    logger.info(
        "Informe de Insights #%s guardado (%s, %d mensajes).",
        report.id,
        report.period_label,
        report.messages_analyzed,
    )
    return report


def list_insight_reports(session: Session, limit: int = 20) -> list[InsightReport]:
    """Lista los informes de Insights guardados del más reciente al más antiguo."""
    stmt = (
        select(InsightReport)
        .order_by(InsightReport.created_at.desc(), InsightReport.id.desc())
        .limit(limit)
    )
    return list(session.exec(stmt).all())


def get_insight_report(session: Session, report_id: int) -> InsightReport | None:
    """Obtiene un informe de Insights por su ID."""
    return session.get(InsightReport, report_id)
