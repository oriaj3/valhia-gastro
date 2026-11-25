"""Vista de Agenda de Reservas sincronizada con CalendarProvider (/reservas)."""

import reflex as rx

from valhia_comanda.components.layout import protected_page
from valhia_comanda.state.reservations_state import ReservationDTO, ReservationsState

_DATE_FILTERS = [
    ("today", "Hoy"),
    ("upcoming", "Próximas"),
    ("all", "Todas"),
]

_STATUS_FILTERS = [
    ("all", "Todos los estados"),
    ("confirmed", "Confirmadas"),
    ("modified", "Modificadas"),
    ("completed", "Completadas"),
    ("cancelled", "Canceladas"),
]


def _date_btn(value: str, label: str) -> rx.Component:
    is_selected = ReservationsState.date_filter == value
    return rx.button(
        label,
        size="2",
        variant=rx.cond(is_selected, "solid", "soft"),
        color_scheme=rx.cond(is_selected, "tomato", "gray"),
        cursor="pointer",
        on_click=ReservationsState.set_date_filter(value),
    )


def _status_btn(value: str, label: str) -> rx.Component:
    is_selected = ReservationsState.status_filter == value
    return rx.button(
        label,
        size="1",
        variant=rx.cond(is_selected, "solid", "outline"),
        color_scheme=rx.cond(is_selected, "blue", "gray"),
        cursor="pointer",
        on_click=ReservationsState.set_status_filter(value),
    )


def _res_status_badge(status: rx.Var) -> rx.Component:
    return rx.match(
        status,
        ("confirmed", rx.badge("Confirmada", color_scheme="blue", variant="soft")),
        ("modified", rx.badge("Modificada", color_scheme="amber", variant="soft")),
        ("completed", rx.badge("Completada", color_scheme="gray", variant="soft")),
        ("cancelled", rx.badge("Cancelada", color_scheme="red", variant="soft")),
        rx.badge(status, color_scheme="gray", variant="soft"),
    )


def _calendar_badge(res: ReservationDTO) -> rx.Component:
    return rx.cond(
        res.has_google_event,
        rx.cond(
            res.is_mock_event,
            rx.badge(
                f"Mock Calendar ({res.google_event_id})",
                color_scheme="gray",
                variant="outline",
                size="1",
            ),
            rx.badge(
                f"Google Calendar ({res.google_event_id})",
                color_scheme="green",
                variant="soft",
                size="1",
            ),
        ),
        rx.badge("Sin evento activo", color_scheme="gray", variant="soft", size="1"),
    )


def _reservation_card(res: ReservationDTO) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.hstack(
                    rx.icon("calendar-days", size=16, color="var(--accent-9)"),
                    rx.text(res.datetime_str, weight="bold", size="3", color="var(--slate-12)"),
                    rx.badge(f"{res.party_size} pers.", color_scheme="gray", variant="soft"),
                    _res_status_badge(res.status),
                    spacing="2",
                    align="center",
                    wrap="wrap",
                ),
                rx.badge(res.channel, color_scheme="gray", variant="outline", size="1"),
                justify="between",
                align="center",
                width="100%",
                wrap="wrap",
                gap="8px",
            ),
            rx.hstack(
                rx.text(res.customer_name, weight="medium", size="2", color="var(--slate-12)"),
                rx.text(f"({res.customer_phone})", size="1", color="var(--slate-10)"),
                rx.spacer(),
                _calendar_badge(res),
                width="100%",
                align="center",
                wrap="wrap",
                gap="8px",
            ),
            rx.cond(
                res.has_notes,
                rx.text(f"Notas: {res.notes}", size="1", color="var(--slate-11)"),
                rx.fragment(),
            ),
            rx.cond(
                res.is_active,
                rx.hstack(
                    rx.button(
                        rx.icon("check", size=14),
                        "Completar",
                        size="2",
                        variant="soft",
                        color_scheme="green",
                        cursor="pointer",
                        on_click=ReservationsState.complete(res.id),
                    ),
                    rx.button(
                        "Cancelar",
                        size="2",
                        variant="outline",
                        color_scheme="red",
                        cursor="pointer",
                        on_click=ReservationsState.cancel(res.id),
                    ),
                    spacing="2",
                    padding_top="4px",
                ),
                rx.fragment(),
            ),
            spacing="2",
            align_items="start",
            width="100%",
        ),
        background="white",
        border="1px solid #E2E8F0",
        padding="18px",
        width="100%",
    )


def reservations_page() -> rx.Component:
    """Vista de agenda de reservas con filtros y sincronización Google Calendar."""
    content = rx.vstack(
        rx.card(
            rx.vstack(
                rx.hstack(
                    rx.hstack(
                        *[_date_btn(val, lbl) for val, lbl in _DATE_FILTERS],
                        spacing="2",
                        wrap="wrap",
                    ),
                    rx.text(
                        f"{ReservationsState.reservations_count} reservas",
                        size="2",
                        color="var(--slate-10)",
                    ),
                    justify="between",
                    align="center",
                    width="100%",
                    wrap="wrap",
                    gap="10px",
                ),
                rx.hstack(
                    *[_status_btn(val, lbl) for val, lbl in _STATUS_FILTERS],
                    spacing="2",
                    wrap="wrap",
                    width="100%",
                ),
                spacing="3",
                width="100%",
            ),
            background="white",
            border="1px solid #E2E8F0",
            padding="16px",
            width="100%",
        ),
        rx.cond(
            ReservationsState.reservations_count > 0,
            rx.grid(
                rx.foreach(ReservationsState.reservations, _reservation_card),
                columns=rx.breakpoints(initial="1", lg="2"),
                spacing="4",
                width="100%",
            ),
            rx.card(
                rx.center(
                    rx.vstack(
                        rx.icon("calendar-days", size=28, color="var(--slate-8)"),
                        rx.text(
                            "No hay reservas que coincidan con los filtros seleccionados.",
                            size="3",
                            color="var(--slate-10)",
                        ),
                        align="center",
                        spacing="2",
                    ),
                    padding="40px",
                ),
                background="white",
                border="1px solid #E2E8F0",
                width="100%",
            ),
        ),
        spacing="4",
        width="100%",
    )

    return protected_page(
        title="Reservas",
        active_path="/reservas",
        content=content,
        on_refresh=ReservationsState.load_reservations,
    )
