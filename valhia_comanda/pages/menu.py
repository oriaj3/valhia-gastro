"""Vista del Visor de Carta Activa (/carta)."""

import reflex as rx

from valhia_comanda.components.layout import protected_page
from valhia_comanda.state.menu_state import MenuItemDTO, MenuState


def _category_chip(category: rx.Var) -> rx.Component:
    is_selected = MenuState.selected_category == category
    return rx.button(
        category,
        size="2",
        variant=rx.cond(is_selected, "solid", "soft"),
        color_scheme=rx.cond(is_selected, "tomato", "gray"),
        cursor="pointer",
        on_click=MenuState.select_category(category),
    )


def _allergen_badge(allergen: rx.Var) -> rx.Component:
    return rx.badge(allergen, color_scheme="amber", variant="soft", size="1")


def _menu_item_card(item: MenuItemDTO) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.text(item.name, weight="bold", size="3", color="var(--slate-12)"),
                    rx.badge(item.category, color_scheme="gray", variant="outline", size="1"),
                    spacing="1",
                    align_items="start",
                ),
                rx.vstack(
                    rx.text(item.price_str, weight="bold", size="4", color="var(--accent-11)"),
                    rx.cond(
                        item.available,
                        rx.badge("Disponible", color_scheme="green", variant="soft", size="1"),
                        rx.badge("Agotado", color_scheme="red", variant="soft", size="1"),
                    ),
                    spacing="1",
                    align_items="end",
                ),
                justify="between",
                align="start",
                width="100%",
            ),
            rx.text(item.description, size="2", color="var(--slate-11)"),
            rx.text(
                f"Ingredientes: {item.ingredients_str}",
                size="1",
                color="var(--slate-10)",
            ),
            rx.hstack(
                rx.cond(
                    item.has_allergens,
                    rx.hstack(
                        rx.foreach(item.allergens, _allergen_badge),
                        wrap="wrap",
                        spacing="1",
                    ),
                    rx.badge("Sin alérgenos", color_scheme="green", variant="soft", size="1"),
                ),
                width="100%",
                padding_top="4px",
            ),
            spacing="2",
            align_items="start",
            width="100%",
        ),
        background="white",
        border="1px solid #E2E8F0",
        padding="16px",
        height="100%",
    )


def menu_page() -> rx.Component:
    """Vista de consulta en vivo de la carta desde MarkdownMenuProvider."""
    content = rx.vstack(
        rx.callout(
            "Carta de solo lectura servida a través de la abstracción MenuProvider (data/carta.md en el MVP), "
            "lista para conectar en producción directamente con el TPV del restaurante.",
            icon="info",
            color_scheme="blue",
            width="100%",
        ),
        rx.card(
            rx.vstack(
                rx.hstack(
                    rx.input(
                        placeholder="Buscar plato, ingrediente o descripción...",
                        value=MenuState.search_query,
                        on_change=MenuState.set_search_query,
                        width="100%",
                        max_width="420px",
                    ),
                    rx.hstack(
                        rx.text(
                            f"Mostrando {MenuState.filtered_count} de {MenuState.total_count}",
                            size="2",
                            color="var(--slate-10)",
                        ),
                        rx.button(
                            rx.icon("refresh-cw", size=15),
                            "Recargar carta",
                            variant="solid",
                            color_scheme="tomato",
                            size="2",
                            loading=MenuState.is_loading,
                            cursor="pointer",
                            on_click=MenuState.reload_menu,
                        ),
                        spacing="3",
                        align="center",
                    ),
                    justify="between",
                    align="center",
                    width="100%",
                    wrap="wrap",
                    gap="12px",
                ),
                rx.hstack(
                    rx.foreach(MenuState.categories, _category_chip),
                    wrap="wrap",
                    spacing="2",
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
            MenuState.filtered_count > 0,
            rx.grid(
                rx.foreach(MenuState.filtered_items, _menu_item_card),
                columns=rx.breakpoints(initial="1", md="2", lg="3"),
                spacing="4",
                width="100%",
            ),
            rx.center(
                rx.text(
                    "No hay productos que coincidan con tu búsqueda.",
                    size="3",
                    color="var(--slate-10)",
                ),
                padding="40px",
                width="100%",
            ),
        ),
        spacing="4",
        width="100%",
    )

    return protected_page(
        title="Carta Activa",
        active_path="/carta",
        content=content,
        on_refresh=MenuState.reload_menu,
    )
