"""Estado reactivo y DTO serializable para Insights de Negocio con IA (/insights)."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel
import reflex as rx

from core.config import settings
from core.db.database import init_db, session_scope
from core.services.alert_service import count_unread_alerts
from core.services.insights_service import (
    collect_recent_conversations,
    generate_insight_report,
    list_insight_reports,
)
from valhia_comanda.state.auth_state import AuthState


class InsightReportDTO(BaseModel):
    """DTO plano de informe analítico almacenado en SQLite."""

    id: int
    period_label: str
    messages_analyzed: int
    summary_markdown: str
    created_at_str: str


def _to_local(dt: datetime) -> datetime:
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE))


class InsightsState(rx.State):
    """Gestiona la generación e historial de informes de negocio con OpenRouter."""

    reports: list[InsightReportDTO] = []
    selected_report_id: int = 0
    selected_report_title: str = ""
    selected_report_markdown: str = ""
    period_key: str = "7"
    error_message: str = ""
    is_loading: bool = False

    def _select_report_dto(self, dto: InsightReportDTO) -> None:
        self.selected_report_id = dto.id
        self.selected_report_title = (
            f"{dto.period_label} · {dto.messages_analyzed} mensajes · {dto.created_at_str}"
        )
        self.selected_report_markdown = dto.summary_markdown

    def _load_from_db(self, select_id: int | None = None) -> int:
        init_db()
        with session_scope() as session:
            rows = list_insight_reports(session, limit=25)
            dtos = [
                InsightReportDTO(
                    id=r.id or 0,
                    period_label=r.period_label,
                    messages_analyzed=r.messages_analyzed,
                    summary_markdown=r.summary_markdown,
                    created_at_str=_to_local(r.created_at).strftime("%d/%m/%Y %H:%M"),
                )
                for r in rows
            ]
            self.reports = dtos

            if dtos:
                chosen = dtos[0]
                if select_id is not None:
                    for item in dtos:
                        if item.id == select_id:
                            chosen = item
                            break
                self._select_report_dto(chosen)
            else:
                self.selected_report_id = 0
                self.selected_report_title = ""
                self.selected_report_markdown = ""

            return count_unread_alerts(session)

    @rx.var
    def reports_count(self) -> int:
        return len(self.reports)

    @rx.event
    def set_period_key(self, value: str) -> None:
        self.period_key = value

    @rx.event
    def select_report(self, report_id: int) -> None:
        for item in self.reports:
            if item.id == report_id:
                self._select_report_dto(item)
                break

    @rx.event
    async def load_insights(self) -> None:
        """Carga el historial de informes y selecciona automáticamente el más reciente."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return
        unread = self._load_from_db()
        auth.unread_alerts_count = unread

    @rx.event
    async def generate_report(self):
        """Genera un nuevo informe analítico con OpenRouter y lo selecciona al finalizar."""
        if self.is_loading:
            return

        days_map: dict[str, tuple[int | None, str]] = {
            "7": (7, "Últimos 7 días"),
            "30": (30, "Últimos 30 días"),
            "all": (None, "Todo el historial"),
        }
        days, period_label = days_map.get(self.period_key, (7, "Últimos 7 días"))

        self.error_message = ""
        self.is_loading = True
        yield

        toast_cmd = None
        try:
            with session_scope() as session:
                _, msg_count = collect_recent_conversations(session, days=days)
                if msg_count > 0 and not settings.LLM_API_KEY.strip():
                    self.error_message = (
                        "Falta configurar LLM_API_KEY en .env para ejecutar el análisis con OpenRouter."
                    )
                    toast_cmd = rx.toast.error(self.error_message)
                else:
                    report = await generate_insight_report(
                        session=session,
                        days=days,
                        period_label=period_label,
                    )
                    unread = self._load_from_db(select_id=report.id)
                    auth = await self.get_state(AuthState)
                    auth.unread_alerts_count = unread
                    toast_cmd = rx.toast.success(
                        f"Informe generado ({report.messages_analyzed} mensajes analizados)."
                    )
        except Exception as exc:
            self.error_message = f"No se pudo generar el informe con OpenRouter: {exc}"
            toast_cmd = rx.toast.error("Error al consultar OpenRouter.")
        finally:
            self.is_loading = False

        if toast_cmd is not None:
            yield toast_cmd
