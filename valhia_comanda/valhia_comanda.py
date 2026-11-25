"""Punto de entrada de la aplicación Reflex con montaje ASGI de FastAPI."""

import reflex as rx

from valhia_comanda.webhooks import api_app


def index() -> rx.Component:
    """Vista inicial mínima de esqueleto (las páginas del panel se crean en Fase 5/6)."""
    return rx.center(
        rx.heading("Valhia Comanda — Botánico", size="6"),
        min_height="100vh",
    )


app = rx.App(api_transformer=api_app)
app.add_page(index, route="/")
