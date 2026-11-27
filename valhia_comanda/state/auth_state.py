"""Estado global de autenticación y contador compartido de alertas."""

from typing import Any

import reflex as rx

from core.config import settings
from core.db.database import init_db, session_scope
from core.services.alert_service import count_unread_alerts
from core.services.auth_service import authenticate_user


class AuthState(rx.State):
    """Gestiona la sesión del administrador y el contador global de alertas no leídas."""

    is_authenticated: bool = False
    username: str = ""
    login_username: str = ""
    login_password: str = ""
    error_message: str = ""
    is_loading: bool = False
    unread_alerts_count: int = 0
    restaurant_name: str = settings.RESTAURANT_NAME

    @rx.event
    def set_login_username(self, value: str) -> None:
        self.login_username = value

    @rx.event
    def set_login_password(self, value: str) -> None:
        self.login_password = value

    @rx.event
    def refresh_unread_alerts(self) -> None:
        """Actualiza el contador de alertas no leídas desde SQLite."""
        init_db()
        with session_scope() as session:
            self.unread_alerts_count = count_unread_alerts(session)

    @rx.event
    def poll_alerts(self, _ts: str = "") -> None:
        """Refresca el contador de alertas en segundo plano para la topbar."""
        if not self.is_authenticated:
            return
        self.refresh_unread_alerts()

    @rx.event
    def require_auth(self):
        """Protege rutas privadas redirigiendo a /login si no hay sesión activa."""
        if not self.is_authenticated:
            return rx.redirect("/login")
        self.refresh_unread_alerts()
        return None

    @rx.event
    async def submit_login(self, form_data: dict[str, Any] | None = None):
        """Valida credenciales contra auth_service con indicador de carga."""
        username_val = (
            str(form_data.get("username", "")).strip()
            if isinstance(form_data, dict) and "username" in form_data
            else self.login_username.strip()
        )
        password_val = (
            str(form_data.get("password", ""))
            if isinstance(form_data, dict) and "password" in form_data
            else self.login_password
        )

        if not username_val or not password_val:
            self.error_message = "Introduce usuario y contraseña."
            return

        self.is_loading = True
        self.error_message = ""
        yield

        login_ok = False
        try:
            init_db()
            with session_scope() as session:
                user = authenticate_user(session, username_val, password_val)
                if user is None:
                    self.error_message = "Usuario o contraseña incorrectos."
                else:
                    self.is_authenticated = True
                    self.username = user.username
                    self.login_password = ""
                    self.unread_alerts_count = count_unread_alerts(session)
                    login_ok = True
        finally:
            self.is_loading = False

        if login_ok:
            yield rx.redirect("/")

    @rx.event
    def logout(self):
        """Cierra la sesión activa y redirige al login."""
        self.is_authenticated = False
        self.username = ""
        self.login_username = ""
        self.login_password = ""
        self.error_message = ""
        self.unread_alerts_count = 0
        return rx.redirect("/login")
