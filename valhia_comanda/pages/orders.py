"""Vista operativa de Gestión de Pedidos para Recoger (/pedidos)."""

import reflex as rx

from valhia_comanda.components.layout import protected_page
from valhia_comanda.state.orders_state import OrderCardDTO, OrderItemDTO, OrdersState

_STATUS_FILTERS = [
    ("all", "Todos"),
    ("confirmed", "Confirmados"),
    ("preparing", "En preparación"),
    ("ready", "Listos"),
    ("delivered", "Entregados"),
    ("cancelled", "Cancelados"),
    ("draft", "Borradores"),
]


def _filter_button(value: str, label: str) -> rx.Component:
    is_selected = OrdersState.status_filter == value
    return rx.button(
        label,
        size="2",
        variant=rx.cond(is_selected, "solid", "soft"),
        color_scheme=rx.cond(is_selected, "tomato", "gray"),
        cursor="pointer",
        on_click=OrdersState.set_status_filter(value),
    )


def _order_status_badge(status: rx.Var) -> rx.Component:
    return rx.match(
        status,
        ("confirmed", rx.badge("Confirmado", color_scheme="blue", variant="soft")),
        ("preparing", rx.badge("En preparación", color_scheme="amber", variant="soft")),
        ("ready", rx.badge("Listo", color_scheme="green", variant="soft")),
        ("delivered", rx.badge("Entregado", color_scheme="gray", variant="soft")),
        ("cancelled", rx.badge("Cancelado", color_scheme="red", variant="soft")),
        ("draft", rx.badge("Borrador", color_scheme="orange", variant="outline")),
        rx.badge(status, color_scheme="gray", variant="soft"),
    )


def _channel_badge(channel: rx.Var) -> rx.Component:
    return rx.match(
        channel,
        ("whatsapp", rx.badge("WhatsApp", color_scheme="green", variant="outline", size="1")),
        ("telegram", rx.badge("Telegram", color_scheme="blue", variant="outline", size="1")),
        ("simulator", rx.badge("Simulador", color_scheme="tomato", variant="outline", size="1")),
        rx.badge(channel, color_scheme="gray", variant="outline", size="1"),
    )


def _order_item_line(item: OrderItemDTO) -> rx.Component:
    return rx.hstack(
        rx.text(f"{item.qty}x {item.name}", size="2", weight="medium", color="var(--slate-12)"),
        rx.text(item.unit_price_str, size="2", color="var(--slate-10)"),
        justify="between",
        width="100%",
    )


def _order_actions(order: OrderCardDTO) -> rx.Component:
    is_busy = OrdersState.processing_order_id == order.id
    return rx.match(
        order.status,
        (
            "confirmed",
            rx.hstack(
                rx.button(
                    rx.icon("flame", size=14),
                    "Empezar a preparar",
                    size="2",
                    color_scheme="amber",
                    loading=is_busy,
                    disabled=is_busy,
                    cursor="pointer",
                    on_click=OrdersState.start_preparing(order.id),
                ),
                rx.button(
                    "Cancelar",
                    size="2",
                    variant="outline",
                    color_scheme="red",
                    disabled=is_busy,
                    cursor="pointer",
                    on_click=OrdersState.cancel_selected_order(order.id),
                ),
                spacing="2",
                wrap="wrap",
            ),
        ),
        (
            "preparing",
            rx.hstack(
                rx.button(
                    rx.icon("bell", size=14),
                    "Marcar como Listo (Avisar cliente)",
                    size="2",
                    color_scheme="green",
                    loading=is_busy,
                    disabled=is_busy,
                    cursor="pointer",
                    on_click=OrdersState.mark_ready(order.id),
                ),
                rx.button(
                    "Cancelar",
                    size="2",
                    variant="outline",
                    color_scheme="red",
                    disabled=is_busy,
                    cursor="pointer",
                    on_click=OrdersState.cancel_selected_order(order.id),
                ),
                spacing="2",
                wrap="wrap",
            ),
        ),
        (
            "ready",
            rx.button(
                rx.icon("check-check", size=14),
                "Marcar entregado",
                size="2",
                variant="soft",
                color_scheme="gray",
                loading=is_busy,
                disabled=is_busy,
                cursor="pointer",
                on_click=OrdersState.mark_delivered(order.id),
            ),
        ),
        (
            "draft",
            rx.button(
                "Cancelar borrador",
                size="2",
                variant="outline",
                color_scheme="red",
                disabled=is_busy,
                cursor="pointer",
                on_click=OrdersState.cancel_selected_order(order.id),
            ),
        ),
        rx.fragment(),
    )


def _order_card(order: OrderCardDTO) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.hstack(
                    rx.heading(f"Pedido #{order.id}", size="4"),
                    _order_status_badge(order.status),
                    _channel_badge(order.channel),
                    spacing="2",
                    align="center",
                    wrap="wrap",
                ),
                rx.text(order.total_str, weight="bold", size="5", color="var(--accent-11)"),
                justify="between",
                align="center",
                width="100%",
            ),
            rx.hstack(
                rx.text(order.customer_name, weight="medium", size="2", color="var(--slate-12)"),
                rx.text(f"({order.customer_phone})", size="1", color="var(--slate-10)"),
                rx.spacer(),
                rx.hstack(
                    rx.icon("clock", size=14, color="var(--slate-10)"),
                    rx.text(
                        f"Recogida ~{order.pickup_str} ({order.prep_minutes} min)",
                        size="2",
                        color="var(--slate-11)",
                    ),
                    spacing="1",
                    align="center",
                ),
                width="100%",
                wrap="wrap",
                gap="8px",
            ),
            rx.divider(),
            rx.vstack(
                rx.foreach(order.order_items, _order_item_line),
                spacing="1",
                width="100%",
            ),
            rx.cond(
                order.has_notes,
                rx.box(
                    rx.text(f"Notas: {order.notes}", size="1", color="var(--slate-11)"),
                    padding="8px 10px",
                    border_radius="6px",
                    background="#F8FAFC",
                    width="100%",
                ),
                rx.fragment(),
            ),
            rx.hstack(
                rx.text(f"Creado: {order.created_at_str}", size="1", color="var(--slate-9)"),
                _order_actions(order),
                justify="between",
                align="center",
                width="100%",
                padding_top="6px",
                wrap="wrap",
                gap="8px",
            ),
            spacing="3",
            width="100%",
        ),
        background="white",
        border="1px solid #E2E8F0",
        padding="18px",
        width="100%",
    )


def orders_page() -> rx.Component:
    """Vista de gestión operativa de pedidos para recoger."""
    content = rx.vstack(
        rx.card(
            rx.hstack(
                rx.hstack(
                    *[_filter_button(val, lbl) for val, lbl in _STATUS_FILTERS],
                    wrap="wrap",
                    spacing="2",
                ),
                rx.text(
                    f"{OrdersState.orders_count} pedidos",
                    size="2",
                    color="var(--slate-10)",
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
            OrdersState.orders_count > 0,
            rx.grid(
                rx.foreach(OrdersState.orders, _order_card),
                columns=rx.breakpoints(initial="1", lg="2"),
                spacing="4",
                width="100%",
            ),
            rx.card(
                rx.center(
                    rx.vstack(
                        rx.icon("shopping-bag", size=28, color="var(--slate-8)"),
                        rx.text(
                            "No hay pedidos para mostrar con este filtro.",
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
        title="Pedidos para Recoger",
        active_path="/pedidos",
        content=content,
        on_refresh=OrdersState.load_orders,
    )
