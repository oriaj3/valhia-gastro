import os
import reflex as rx

_raw_api_url = os.getenv("API_URL", "http://localhost:8000").strip().rstrip("/")
api_url = _raw_api_url or "http://localhost:8000"

cors_allowed_origins: list[str] = [
    "http://localhost:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]
if api_url not in cors_allowed_origins:
    cors_allowed_origins.append(api_url)

config = rx.Config(
    app_name="valhia_comanda",
    api_url=api_url,
    cors_allowed_origins=cors_allowed_origins,
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.RadixThemesPlugin(
            theme=rx.theme(
                appearance="light",
                accent_color="tomato",
                gray_color="slate",
                radius="medium",
            )
        ),
    ],
)
