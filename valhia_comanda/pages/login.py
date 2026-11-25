"""Página pública de inicio de sesión (/login)."""

import reflex as rx

from valhia_comanda.state.auth_state import AuthState


def login_page() -> rx.Component:
    """Vista de autenticación de administradores sin credenciales hardcodeadas."""
    return rx.center(
        rx.card(
            rx.vstack(
                rx.hstack(
                    rx.box(
                        rx.icon("flame", size=24, color="white"),
                        padding="10px",
                        border_radius="12px",
                        background="var(--accent-9)",
                    ),
                    rx.vstack(
                        rx.heading("Valhia Comanda", size="5"),
                        rx.text(
                            AuthState.restaurant_name,
                            size="2",
                            color="var(--slate-10)",
                        ),
                        spacing="0",
                        align_items="start",
                    ),
                    spacing="3",
                    align="center",
                ),
                rx.text(
                    "Panel de gestión de pedidos, reservas e IA conversacional.",
                    size="2",
                    color="var(--slate-11)",
                ),
                rx.cond(
                    AuthState.error_message != "",
                    rx.callout(
                        AuthState.error_message,
                        icon="triangle_alert",
                        color_scheme="red",
                        width="100%",
                    ),
                    rx.fragment(),
                ),
                rx.form(
                    rx.vstack(
                        rx.vstack(
                            rx.text("Usuario", size="2", weight="medium"),
                            rx.input(
                                name="username",
                                placeholder="Usuario administrador",
                                value=AuthState.login_username,
                                on_change=AuthState.set_login_username,
                                width="100%",
                                required=True,
                            ),
                            spacing="1",
                            width="100%",
                            align_items="start",
                        ),
                        rx.vstack(
                            rx.text("Contraseña", size="2", weight="medium"),
                            rx.input(
                                name="password",
                                type="password",
                                placeholder="••••••••",
                                value=AuthState.login_password,
                                on_change=AuthState.set_login_password,
                                width="100%",
                                required=True,
                            ),
                            spacing="1",
                            width="100%",
                            align_items="start",
                        ),
                        rx.button(
                            "Iniciar sesión",
                            type="submit",
                            width="100%",
                            size="3",
                            loading=AuthState.is_loading,
                            cursor="pointer",
                        ),
                        spacing="4",
                        width="100%",
                    ),
                    on_submit=AuthState.submit_login,
                    width="100%",
                ),
                rx.text(
                    "Consulta las credenciales de prueba en README.md.",
                    size="1",
                    color="var(--slate-9)",
                ),
                spacing="4",
                width="100%",
            ),
            width="100%",
            max_width="410px",
            padding="28px",
            background="white",
            border="1px solid #E2E8F0",
            box_shadow="0 10px 25px -5px rgba(15, 23, 42, 0.08)",
        ),
        min_height="100vh",
        padding="20px",
        background="#F8FAFC",
    )
