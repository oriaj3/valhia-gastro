"""Punto de entrada principal de la aplicación Reflex y montaje ASGI de FastAPI."""

import reflex as rx

from core.db.database import init_db
from valhia_comanda.pages.dashboard import dashboard_page
from valhia_comanda.pages.insights import insights_page
from valhia_comanda.pages.login import login_page
from valhia_comanda.pages.menu import menu_page
from valhia_comanda.pages.orders import orders_page
from valhia_comanda.pages.reservations import reservations_page
from valhia_comanda.pages.simulator import simulator_page
from valhia_comanda.state.auth_state import AuthState
from valhia_comanda.state.dashboard_state import DashboardState
from valhia_comanda.state.insights_state import InsightsState
from valhia_comanda.state.menu_state import MenuState
from valhia_comanda.state.orders_state import OrdersState
from valhia_comanda.state.reservations_state import ReservationsState
from valhia_comanda.state.simulator_state import SimulatorState
from valhia_comanda.webhooks import api_app

init_db()

app = rx.App(
    api_transformer=api_app,
)

app.add_page(login_page, route="/login", title="Login | Valhia Comanda")
app.add_page(
    dashboard_page,
    route="/",
    title="Dashboard | Valhia Comanda",
    on_load=[AuthState.require_auth, DashboardState.load_dashboard],
)
app.add_page(
    orders_page,
    route="/pedidos",
    title="Pedidos | Valhia Comanda",
    on_load=[AuthState.require_auth, OrdersState.load_orders],
)
app.add_page(
    reservations_page,
    route="/reservas",
    title="Reservas | Valhia Comanda",
    on_load=[AuthState.require_auth, ReservationsState.load_reservations],
)
app.add_page(
    menu_page,
    route="/carta",
    title="Carta | Valhia Comanda",
    on_load=[AuthState.require_auth, MenuState.load_menu],
)
app.add_page(
    insights_page,
    route="/insights",
    title="Insights IA | Valhia Comanda",
    on_load=[AuthState.require_auth, InsightsState.load_insights],
)
app.add_page(
    simulator_page,
    route="/simulador",
    title="Simulador | Valhia Comanda",
    on_load=[AuthState.require_auth, SimulatorState.on_load_simulator],
)
