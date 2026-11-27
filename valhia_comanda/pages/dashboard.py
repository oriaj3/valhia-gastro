"""Vista principal de Dashboard y Centro de Alertas (/)."""

import reflex as rx

from valhia_comanda.components.layout import protected_page
from valhia_comanda.state.dashboard_state import (
    AlertDTO,
    DashboardState,
    OrderSummaryDTO,
    ReservationSummaryDTO,
)


def _kpi_card(title: str, value: rx.Var | str, icon_name: str, color: str) -> rx.Component:
    return rx.card(
        rx.hstack(
            rx.vstack(
                rx.text(title, size="2", color="var(--slate-10)"),
                rx.heading(value, size="6", color="var(--slate-12)"),
                spacing="1",
                align_items="start",
            ),
            rx.box(
                rx.icon(icon_name, size=20, color=f"var(--{color}-11)"),
                padding="10px",
                border_radius="10px",
                background=f"var(--{color}-3)",
            ),
            justify="between",
            align="center",
            width="100%",
        ),
        background="white",
        border="1px solid #E2E8F0",
        padding="18px",
    )


def _status_badge(status: rx.Var) -> rx.Component:
    return rx.match(
        status,
        ("confirmed", rx.badge("Confirmado", color_scheme="blue", variant="soft")),
        ("preparing", rx.badge("En preparación", color_scheme="amber", variant="soft")),
        ("ready", rx.badge("Listo", color_scheme="green", variant="soft")),
        ("delivered", rx.badge("Entregado", color_scheme="gray", variant="soft")),
        ("cancelled", rx.badge("Cancelado", color_scheme="red", variant="soft")),
        ("modified", rx.badge("Modificada", color_scheme="amber", variant="soft")),
        rx.badge(status, color_scheme="gray", variant="soft"),
    )


def _alert_type_badge(alert: AlertDTO) -> rx.Component:
    return rx.match(
        alert.alert_type,
        ("new_order", rx.badge("Nuevo pedido", color_scheme="orange", variant="soft")),
        ("order_cancelled", rx.badge("Pedido cancelado", color_scheme="red", variant="soft")),
        ("new_reservation", rx.badge("Nueva reserva", color_scheme="blue", variant="soft")),
        ("reservation_modified", rx.badge("Reserva modificada", color_scheme="amber", variant="soft")),
        ("reservation_cancelled", rx.badge("Reserva cancelada", color_scheme="red", variant="soft")),
        rx.badge("Aviso", color_scheme="gray", variant="soft"),
    )


def _alert_card(alert: AlertDTO) -> rx.Component:
    return rx.box(
        rx.hstack(
            rx.vstack(
                rx.hstack(
                    rx.match(
                        alert.category,
                        ("order", rx.icon("shopping-bag", size=16, color="#EA580C")),
                        ("reservation", rx.icon("calendar-check", size=16, color="#2563EB")),
                        rx.icon("bell", size=16, color="var(--slate-10)"),
                    ),
                    rx.cond(
                        ~alert.is_read,
                        rx.badge("Nueva", color_scheme="red", variant="solid"),
                        rx.badge("Leída", color_scheme="gray", variant="soft"),
                    ),
                    _alert_type_badge(alert),
                    rx.text(alert.title, weight="bold", size="2", color="var(--slate-12)"),
                    rx.text(alert.created_at_str, size="1", color="var(--slate-9)"),
                    spacing="2",
                    align="center",
                    wrap="wrap",
                ),
                rx.text(alert.message, size="2", color="var(--slate-11)"),
                spacing="1",
                align_items="start",
                flex="1",
            ),
            rx.cond(
                ~alert.is_read,
                rx.button(
                    rx.icon("check", size=14),
                    "Marcar leída",
                    size="1",
                    variant="soft",
                    color_scheme="tomato",
                    cursor="pointer",
                    on_click=DashboardState.mark_read(alert.id).stop_propagation,
                ),
                rx.icon("chevron-right", size=16, color="var(--slate-8)"),
            ),
            justify="between",
            align="center",
            width="100%",
            gap="12px",
        ),
        padding="14px",
        border_radius="10px",
        background=rx.cond(~alert.is_read, "#FFF7F5", "white"),
        border="1px solid #E2E8F0",
        border_left=rx.cond(~alert.is_read, "4px solid #E5484D", "1px solid #E2E8F0"),
        width="100%",
        cursor="pointer",
        _hover={"border_color": "#CBD5E1", "background": "#F8FAFC"},
        on_click=DashboardState.open_alert(alert.id, alert.target_route),
    )


def _order_row(order: OrderSummaryDTO) -> rx.Component:
    return rx.hstack(
        rx.vstack(
            rx.hstack(
                rx.text(f"#{order.id}", weight="bold", size="2"),
                rx.text(order.customer_name, size="2", weight="medium"),
                rx.badge(order.channel, variant="outline", color_scheme="gray", size="1"),
                spacing="2",
                align="center",
            ),
            rx.text(f"Recogida: {order.pickup_str}", size="1", color="var(--slate-10)"),
            spacing="1",
            align_items="start",
        ),
        rx.hstack(
            rx.text(order.total_str, weight="bold", size="2"),
            _status_badge(order.status),
            spacing="3",
            align="center",
        ),
        justify="between",
        align="center",
        width="100%",
        padding_y="10px",
        border_bottom="1px solid var(--slate-3)",
    )


def _reservation_row(res: ReservationSummaryDTO) -> rx.Component:
    return rx.hstack(
        rx.vstack(
            rx.hstack(
                rx.text(res.customer_name, weight="medium", size="2"),
                rx.badge(f"{res.party_size} pers.", variant="soft", color_scheme="gray", size="1"),
                spacing="2",
                align="center",
            ),
            rx.text(res.datetime_str, size="1", color="var(--slate-10)"),
            spacing="1",
            align_items="start",
        ),
        _status_badge(res.status),
        justify="between",
        align="center",
        width="100%",
        padding_y="10px",
        border_bottom="1px solid var(--slate-3)",
    )


def dashboard_page() -> rx.Component:
    """Vista del Dashboard operativo con KPIs, Centro de Alertas y resúmenes."""
    content = rx.vstack(
        rx.grid(
            _kpi_card("Pedidos activos hoy", DashboardState.active_orders_today, "shopping-bag", "tomato"),
            _kpi_card("Facturación hoy", DashboardState.estimated_revenue_today_str, "euro", "green"),
            _kpi_card("Reservas hoy", DashboardState.reservations_today, "calendar-days", "blue"),
            _kpi_card(
                "Espera estimada",
                f"{DashboardState.current_prep_minutes} min",
                "clock",
                "amber",
            ),
            columns=rx.breakpoints(initial="1", sm="2", lg="4"),
            spacing="4",
            width="100%",
        ),
        rx.card(
            rx.vstack(
                rx.hstack(
                    rx.hstack(
                        rx.icon("bell", size=18, color="var(--accent-9)"),
                        rx.heading("Centro de Alertas", size="4"),
                        spacing="2",
                        align="center",
                    ),
                    rx.button(
                        rx.icon("check-check", size=15),
                        "Marcar todas como leídas",
                        size="2",
                        variant="soft",
                        color_scheme="gray",
                        cursor="pointer",
                        on_click=DashboardState.mark_all_read,
                    ),
                    justify="between",
                    align="center",
                    width="100%",
                ),
                rx.cond(
                    DashboardState.alerts.length() > 0,
                    rx.vstack(
                        rx.foreach(DashboardState.alerts, _alert_card),
                        spacing="2",
                        width="100%",
                    ),
                    rx.text(
                        "No hay alertas registradas en este momento.",
                        size="2",
                        color="var(--slate-10)",
                    ),
                ),
                spacing="4",
                width="100%",
            ),
            background="white",
            border="1px solid #E2E8F0",
            padding="20px",
            width="100%",
        ),
        rx.grid(
            rx.card(
                rx.vstack(
                    rx.hstack(
                        rx.heading("Últimos pedidos", size="4"),
                        rx.link("Ver todos →", href="/pedidos", size="2"),
                        justify="between",
                        width="100%",
                    ),
                    rx.cond(
                        DashboardState.recent_orders.length() > 0,
                        rx.vstack(
                            rx.foreach(DashboardState.recent_orders, _order_row),
                            spacing="1",
                            width="100%",
                        ),
                        rx.text("Sin pedidos recientes.", size="2", color="var(--slate-10)"),
                    ),
                    spacing="3",
                    width="100%",
                ),
                background="white",
                border="1px solid #E2E8F0",
                padding="20px",
            ),
            rx.card(
                rx.vstack(
                    rx.hstack(
                        rx.heading("Próximas reservas", size="4"),
                        rx.link("Ver agenda →", href="/reservas", size="2"),
                        justify="between",
                        width="100%",
                    ),
                    rx.cond(
                        DashboardState.upcoming_reservations.length() > 0,
                        rx.vstack(
                            rx.foreach(DashboardState.upcoming_reservations, _reservation_row),
                            spacing="1",
                            width="100%",
                        ),
                        rx.text("Sin reservas próximas.", size="2", color="var(--slate-10)"),
                    ),
                    spacing="3",
                    width="100%",
                ),
                background="white",
                border="1px solid #E2E8F0",
                padding="20px",
            ),
            columns=rx.breakpoints(initial="1", lg="2"),
            spacing="4",
            width="100%",
        ),
        rx.moment(
            interval=8000,
            on_change=DashboardState.poll_dashboard,
            display="none",
        ),
        spacing="5",
        width="100%",
    )

    return protected_page(
        title="Dashboard",
        active_path="/",
        content=content,
        on_refresh=DashboardState.load_dashboard,
    )
