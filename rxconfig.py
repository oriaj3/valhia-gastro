import reflex as rx

config = rx.Config(
    app_name="valhia_comanda",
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
