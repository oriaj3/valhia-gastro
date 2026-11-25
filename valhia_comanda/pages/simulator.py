"""Vista del Simulador de Bot integrado para pruebas end-to-end (/simulador)."""

import reflex as rx

from valhia_comanda.components.layout import protected_page
from valhia_comanda.state.simulator_state import (
    ChatButtonDTO,
    ChatMessageDTO,
    SimulatorState,
)

_QUICK_CHIPS = [
    "¿Qué platos sin gluten tenéis?",
    "Somos 3 y queremos gastar unos 40€, ¿qué nos recomiendas?",
    "Quiero pedir 1 Margarita y 1 Watami para recoger",
    "Reserva mesa mañana a las 21:00 para 4 personas",
    "Hola! me gusta mucho el roquefort que pizza me recomiendas?",
]


def _render_button(msg: ChatMessageDTO, btn: ChatButtonDTO) -> rx.Component:
    return rx.button(
        btn.title,
        size="2",
        variant=rx.cond(btn.is_confirm, "solid", "outline"),
        color_scheme=rx.cond(btn.is_confirm, "green", "red"),
        disabled=msg.buttons_disabled | SimulatorState.is_loading,
        cursor="pointer",
        on_click=SimulatorState.click_button(msg.id, btn.id),
    )


def _chat_bubble(msg: ChatMessageDTO) -> rx.Component:
    return rx.flex(
        rx.box(
            rx.vstack(
                rx.text(
                    msg.content,
                    size="2",
                    white_space="pre-wrap",
                    color="var(--slate-12)",
                ),
                rx.cond(
                    msg.has_buttons,
                    rx.hstack(
                        rx.foreach(
                            msg.buttons,
                            lambda b: _render_button(msg, b),
                        ),
                        spacing="2",
                        padding_top="6px",
                        wrap="wrap",
                    ),
                    rx.fragment(),
                ),
                rx.text(
                    msg.time_str,
                    size="1",
                    color="var(--slate-9)",
                    align_self="end",
                ),
                spacing="1",
                align_items="start",
                width="100%",
            ),
            max_width="78%",
            padding="12px 14px",
            border_radius="12px",
            background=rx.cond(msg.is_user, "#FFE8E3", "white"),
            border=rx.cond(msg.is_user, "1px solid #F7C5BA", "1px solid #E2E8F0"),
            box_shadow="0 1px 2px rgba(15, 23, 42, 0.04)",
        ),
        justify=rx.cond(msg.is_user, "end", "start"),
        width="100%",
    )


def _quick_chip(prompt_text: str) -> rx.Component:
    return rx.button(
        prompt_text,
        size="1",
        variant="soft",
        color_scheme="gray",
        disabled=SimulatorState.is_loading,
        cursor="pointer",
        on_click=SimulatorState.send_quick_chip(prompt_text),
    )


def simulator_page() -> rx.Component:
    """Vista de chat en vivo conectada a route_incoming_message(channel='simulator')."""
    content = rx.card(
        rx.vstack(
            rx.hstack(
                rx.hstack(
                    rx.box(
                        rx.icon("bot", size=20, color="white"),
                        padding="8px",
                        border_radius="999px",
                        background="var(--accent-9)",
                    ),
                    rx.vstack(
                        rx.text("Asistente Botánico", weight="bold", size="3"),
                        rx.text(
                            f"En línea (OpenRouter) · Sesión: {SimulatorState.sim_session_id}",
                            size="1",
                            color="var(--slate-10)",
                        ),
                        spacing="0",
                        align_items="start",
                    ),
                    spacing="3",
                    align="center",
                ),
                rx.hstack(
                    rx.button(
                        rx.icon("refresh-cw", size=14),
                        "Refrescar mensajes",
                        size="2",
                        variant="soft",
                        color_scheme="gray",
                        cursor="pointer",
                        on_click=SimulatorState.refresh_messages,
                    ),
                    rx.button(
                        rx.icon("plus", size=14),
                        "Nueva conversación",
                        size="2",
                        variant="outline",
                        color_scheme="tomato",
                        cursor="pointer",
                        on_click=SimulatorState.start_new_conversation,
                    ),
                    spacing="2",
                    wrap="wrap",
                ),
                justify="between",
                align="center",
                width="100%",
                padding_bottom="12px",
                border_bottom="1px solid #E2E8F0",
                wrap="wrap",
                gap="10px",
            ),
            rx.box(
                rx.cond(
                    SimulatorState.messages.length() > 0,
                    rx.vstack(
                        rx.foreach(SimulatorState.messages, _chat_bubble),
                        spacing="3",
                        width="100%",
                    ),
                    rx.center(
                        rx.vstack(
                            rx.icon("message-circle", size=28, color="var(--slate-8)"),
                            rx.text(
                                "Prueba el asistente de Botánico usando los ejemplos rápidos o escribiendo abajo.",
                                size="2",
                                color="var(--slate-10)",
                                text_align="center",
                            ),
                            align="center",
                            spacing="2",
                        ),
                        height="100%",
                        min_height="320px",
                    ),
                ),
                width="100%",
                min_height="360px",
                max_height="52vh",
                overflow_y="auto",
                padding="16px",
                background="#F8FAFC",
                border_radius="10px",
                border="1px solid #E2E8F0",
            ),
            rx.cond(
                SimulatorState.is_loading,
                rx.hstack(
                    rx.spinner(size="1"),
                    rx.text(
                        "El asistente está escribiendo...",
                        size="1",
                        color="var(--slate-10)",
                    ),
                    spacing="2",
                    align="center",
                ),
                rx.fragment(),
            ),
            rx.hstack(
                *[_quick_chip(prompt) for prompt in _QUICK_CHIPS],
                wrap="wrap",
                spacing="2",
                width="100%",
            ),
            rx.form(
                rx.hstack(
                    rx.input(
                        name="message",
                        placeholder="Escribe un mensaje como cliente (ej. Quiero una Watami para recoger)...",
                        value=SimulatorState.input_text,
                        on_change=SimulatorState.set_input_text,
                        disabled=SimulatorState.is_loading,
                        width="100%",
                        size="3",
                    ),
                    rx.button(
                        rx.icon("send", size=16),
                        "Enviar",
                        type="submit",
                        size="3",
                        loading=SimulatorState.is_loading,
                        cursor="pointer",
                    ),
                    spacing="2",
                    width="100%",
                ),
                on_submit=SimulatorState.send_message,
                width="100%",
            ),
            spacing="3",
            width="100%",
        ),
        background="white",
        border="1px solid #E2E8F0",
        padding="20px",
        width="100%",
    )

    return protected_page(
        title="Simulador de Bot",
        active_path="/simulador",
        content=content,
        on_refresh=SimulatorState.refresh_messages,
    )
