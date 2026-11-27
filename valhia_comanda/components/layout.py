"""Layout SaaS reutilizable (Sidebar fija + Topbar con campana de alertas)."""

import reflex as rx

from valhia_comanda.state.auth_state import AuthState


def _nav_item(label: str, href: str, icon_name: str, active_path: str) -> rx.Component:
    is_active = active_path == href
    return rx.link(
        rx.hstack(
            rx.icon(icon_name, size=18),
            rx.text(label, size="2", weight="medium"),
            spacing="3",
            align="center",
            width="100%",
            padding_x="12px",
            padding_y="9px",
            border_radius="8px",
            background=rx.cond(is_active, "var(--accent-3)", "transparent"),
            color=rx.cond(is_active, "var(--accent-11)", "var(--slate-11)"),
            _hover={"background": "var(--slate-3)", "color": "var(--slate-12)"},
        ),
        href=href,
        underline="none",
        width="100%",
    )


def _sidebar_content(active_path: str) -> rx.Component:
    return rx.vstack(
        rx.vstack(
            rx.hstack(
                rx.box(
                    rx.icon("flame", size=20, color="white"),
                    padding="8px",
                    border_radius="10px",
                    background="var(--accent-9)",
                ),
                rx.vstack(
                    rx.text("Valhia Comanda", weight="bold", size="3", color="var(--slate-12)"),
                    rx.text(AuthState.restaurant_name, size="1", color="var(--slate-10)"),
                    spacing="0",
                    align_items="start",
                ),
                spacing="3",
                align="center",
            ),
            width="100%",
            padding_bottom="12px",
            border_bottom="1px solid var(--slate-4)",
        ),
        rx.vstack(
            _nav_item("Dashboard", "/", "layout-dashboard", active_path),
            _nav_item("Pedidos", "/pedidos", "shopping-bag", active_path),
            _nav_item("Reservas", "/reservas", "calendar-days", active_path),
            _nav_item("Carta", "/carta", "utensils", active_path),
            _nav_item("Insights IA", "/insights", "sparkles", active_path),
            spacing="1",
            width="100%",
            padding_top="8px",
        ),
        rx.box(
            rx.link(
                rx.button(
                    rx.icon("message-circle", size=16),
                    "Simulador de Bot (Demo)",
                    width="100%",
                    variant=rx.cond(active_path == "/simulador", "solid", "soft"),
                    color_scheme="tomato",
                    size="2",
                    cursor="pointer",
                ),
                href="/simulador",
                width="100%",
                underline="none",
            ),
            width="100%",
            padding_top="12px",
        ),
        rx.spacer(),
        rx.vstack(
            rx.divider(),
            rx.hstack(
                rx.icon("user", size=16, color="var(--slate-10)"),
                rx.text(AuthState.username, size="2", weight="medium", color="var(--slate-12)"),
                spacing="2",
                align="center",
                width="100%",
            ),
            rx.button(
                rx.icon("log-out", size=15),
                "Cerrar sesión",
                variant="outline",
                color_scheme="gray",
                size="2",
                width="100%",
                cursor="pointer",
                on_click=AuthState.logout,
            ),
            spacing="3",
            width="100%",
        ),
        height="100%",
        width="100%",
        padding="16px",
        spacing="3",
    )


def _mobile_nav(active_path: str) -> rx.Component:
    return rx.drawer.root(
        rx.drawer.trigger(
            rx.icon_button(
                rx.icon("menu", size=18),
                variant="soft",
                color_scheme="gray",
                display=["flex", "flex", "none"],
                cursor="pointer",
            )
        ),
        rx.drawer.overlay(),
        rx.drawer.portal(
            rx.drawer.content(
                _sidebar_content(active_path),
                width="260px",
                height="100%",
                background="white",
            )
        ),
        direction="left",
    )


def protected_page(
    title: str,
    active_path: str,
    content: rx.Component,
    on_refresh=None,
) -> rx.Component:
    """Envuelve una vista privada protegiendo su renderizado hasta validar sesión."""
    refresh_button = (
        rx.button(
            rx.icon("refresh-cw", size=15),
            "Actualizar",
            variant="soft",
            color_scheme="gray",
            size="2",
            cursor="pointer",
            on_click=on_refresh,
        )
        if on_refresh is not None
        else rx.fragment()
    )

    shell = rx.hstack(
        rx.box(
            _sidebar_content(active_path),
            width="240px",
            min_width="240px",
            height="100vh",
            position="sticky",
            top="0",
            background="white",
            border_right="1px solid #E2E8F0",
            display=["none", "none", "flex"],
        ),
        rx.vstack(
            rx.hstack(
                rx.hstack(
                    _mobile_nav(active_path),
                    rx.heading(title, size="5", color="var(--slate-12)"),
                    spacing="3",
                    align="center",
                ),
                rx.hstack(
                    refresh_button,
                    rx.link(
                        rx.hstack(
                            rx.icon("bell", size=18, color="var(--slate-11)"),
                            rx.cond(
                                AuthState.unread_alerts_count > 0,
                                rx.badge(
                                    AuthState.unread_alerts_count,
                                    color_scheme="red",
                                    variant="solid",
                                    radius="full",
                                ),
                                rx.fragment(),
                            ),
                            spacing="2",
                            align="center",
                            padding_x="10px",
                            padding_y="6px",
                            border_radius="8px",
                            border="1px solid #E2E8F0",
                            background="white",
                            _hover={"background": "var(--slate-2)"},
                        ),
                        href="/",
                        underline="none",
                        title="Ir al Centro de Alertas",
                    ),
                    spacing="3",
                    align="center",
                ),
                justify="between",
                align="center",
                width="100%",
                padding_x="24px",
                padding_y="14px",
                background="white",
                border_bottom="1px solid #E2E8F0",
                position="sticky",
                top="0",
                z_index="10",
            ),
            rx.box(
                content,
                width="100%",
                max_width="1320px",
                margin_x="auto",
                padding="24px",
            ),
            rx.moment(
                interval=8000,
                on_change=AuthState.poll_alerts,
                display="none",
            ),
            width="100%",
            min_height="100vh",
            background="#F8FAFC",
            spacing="0",
            flex="1",
        ),
        width="100%",
        spacing="0",
        align="start",
    )

    return rx.cond(
        AuthState.is_authenticated,
        shell,
        rx.center(
            rx.vstack(
                rx.spinner(size="3"),
                rx.text("Verificando sesión...", size="2", color="var(--slate-10)"),
                align="center",
                spacing="3",
            ),
            min_height="100vh",
            background="#F8FAFC",
        ),
    )
