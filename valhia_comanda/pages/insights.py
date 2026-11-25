"""Vista del Módulo de Insights de Negocio con IA (/insights)."""

import reflex as rx

from valhia_comanda.components.layout import protected_page
from valhia_comanda.state.insights_state import InsightReportDTO, InsightsState

_PERIOD_OPTIONS = [
    ("7", "Últimos 7 días"),
    ("30", "Últimos 30 días"),
    ("all", "Todo el historial"),
]


def _period_button(key: str, label: str) -> rx.Component:
    is_selected = InsightsState.period_key == key
    return rx.button(
        label,
        size="2",
        variant=rx.cond(is_selected, "solid", "soft"),
        color_scheme=rx.cond(is_selected, "tomato", "gray"),
        disabled=InsightsState.is_loading,
        cursor="pointer",
        on_click=InsightsState.set_period_key(key),
    )


def _history_item(report: InsightReportDTO) -> rx.Component:
    is_selected = InsightsState.selected_report_id == report.id
    return rx.box(
        rx.vstack(
            rx.hstack(
                rx.text(report.period_label, weight="bold", size="2", color="var(--slate-12)"),
                rx.badge(
                    f"{report.messages_analyzed} msgs",
                    color_scheme="blue",
                    variant="soft",
                    size="1",
                ),
                justify="between",
                width="100%",
            ),
            rx.text(report.created_at_str, size="1", color="var(--slate-10)"),
            spacing="1",
            align_items="start",
            width="100%",
        ),
        padding="12px",
        border_radius="8px",
        background=rx.cond(is_selected, "#FFF1EE", "white"),
        border=rx.cond(is_selected, "1px solid var(--accent-8)", "1px solid #E2E8F0"),
        cursor="pointer",
        width="100%",
        on_click=InsightsState.select_report(report.id),
    )


def insights_page() -> rx.Component:
    """Vista para generar y consultar informes estratégicos en Markdown."""
    content = rx.vstack(
        rx.card(
            rx.hstack(
                rx.hstack(
                    *[_period_button(k, lbl) for k, lbl in _PERIOD_OPTIONS],
                    spacing="2",
                    wrap="wrap",
                ),
                rx.button(
                    rx.icon("sparkles", size=15),
                    "Generar nuevo informe con IA",
                    size="2",
                    color_scheme="tomato",
                    loading=InsightsState.is_loading,
                    disabled=InsightsState.is_loading,
                    cursor="pointer",
                    on_click=InsightsState.generate_report,
                ),
                justify="between",
                align="center",
                width="100%",
                wrap="wrap",
                gap="12px",
            ),
            background="white",
            border="1px solid #E2E8F0",
            padding="16px",
            width="100%",
        ),
        rx.cond(
            InsightsState.error_message != "",
            rx.callout(
                InsightsState.error_message,
                icon="triangle_alert",
                color_scheme="red",
                width="100%",
            ),
            rx.fragment(),
        ),
        rx.grid(
            rx.card(
                rx.vstack(
                    rx.heading("Historial de informes", size="4"),
                    rx.cond(
                        InsightsState.reports_count > 0,
                        rx.vstack(
                            rx.foreach(InsightsState.reports, _history_item),
                            spacing="2",
                            width="100%",
                        ),
                        rx.text(
                            "Aún no hay informes generados. Pulsa 'Generar nuevo informe con IA' para analizar las conversaciones.",
                            size="2",
                            color="var(--slate-10)",
                        ),
                    ),
                    spacing="3",
                    width="100%",
                ),
                background="white",
                border="1px solid #E2E8F0",
                padding="18px",
            ),
            rx.card(
                rx.vstack(
                    rx.cond(
                        InsightsState.selected_report_id > 0,
                        rx.vstack(
                            rx.text(
                                InsightsState.selected_report_title,
                                size="2",
                                weight="bold",
                                color="var(--accent-11)",
                            ),
                            rx.divider(),
                            rx.markdown(InsightsState.selected_report_markdown),
                            spacing="3",
                            width="100%",
                            align_items="start",
                        ),
                        rx.center(
                            rx.vstack(
                                rx.icon("sparkles", size=28, color="var(--slate-8)"),
                                rx.text(
                                    "Selecciona un informe del historial o genera uno nuevo.",
                                    size="3",
                                    color="var(--slate-10)",
                                    text_align="center",
                                ),
                                align="center",
                                spacing="2",
                            ),
                            min_height="280px",
                            width="100%",
                        ),
                    ),
                    width="100%",
                ),
                background="white",
                border="1px solid #E2E8F0",
                padding="22px",
                grid_column=rx.breakpoints(initial="span 1", lg="span 2"),
            ),
            columns=rx.breakpoints(initial="1", lg="3"),
            spacing="4",
            width="100%",
        ),
        spacing="4",
        width="100%",
    )

    return protected_page(
        title="Insights de Negocio (IA)",
        active_path="/insights",
        content=content,
        on_refresh=InsightsState.load_insights,
    )
