"""Punto de entrada de la aplicación Reflex (se completará en fases posteriores)."""

import reflex as rx


def index() -> rx.Component:
    """Vista inicial mínima de esqueleto."""
    return rx.center(
        rx.heading("Valhia Comanda — Botánico", size="6"),
        min_height="100vh",
    )


app = rx.App()
app.add_page(index, route="/")
