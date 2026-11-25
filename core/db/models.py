"""Modelos SQLModel de la base de datos SQLite para valhia-comanda."""

from datetime import datetime, timezone
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    """Devuelve la fecha/hora actual UTC con zona horaria para SQLModel."""
    return datetime.now(timezone.utc)


class Order(SQLModel, table=True):
    """Pedidos para recoger realizados por los clientes."""

    __tablename__ = "orders"

    id: int | None = Field(default=None, primary_key=True)
    customer_name: str
    customer_phone: str = Field(index=True)
    channel: str
    status: str = Field(default="draft", index=True)
    items_json: str
    total_amount: float
    estimated_prep_minutes: int
    estimated_pickup_time: datetime
    notes: str | None = None
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)


class Reservation(SQLModel, table=True):
    """Reservas de mesas sincronizadas con Google Calendar."""

    __tablename__ = "reservations"

    id: int | None = Field(default=None, primary_key=True)
    customer_name: str
    customer_phone: str = Field(index=True)
    channel: str
    party_size: int = Field(ge=1)
    reservation_datetime: datetime = Field(index=True)
    status: str = Field(default="confirmed")
    google_event_id: str | None = None
    notes: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Alert(SQLModel, table=True):
    """Alertas internas para el restaurante ante cambios o cancelaciones autónomas."""

    __tablename__ = "alerts"

    id: int | None = Field(default=None, primary_key=True)
    alert_type: str
    reference_id: int
    title: str
    message: str
    is_read: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=utc_now)


class ConversationMessage(SQLModel, table=True):
    """Historial de mensajes conversacionales por sesión y canal."""

    __tablename__ = "conversation_messages"

    id: int | None = Field(default=None, primary_key=True)
    session_id: str = Field(index=True)
    channel: str
    role: str
    content: str
    buttons_json: str | None = None
    created_at: datetime = Field(default_factory=utc_now, index=True)


class InsightReport(SQLModel, table=True):
    """Informes analíticos de negocio generados por el módulo de Insights."""

    __tablename__ = "insight_reports"

    id: int | None = Field(default=None, primary_key=True)
    period_label: str
    messages_analyzed: int
    summary_markdown: str
    created_at: datetime = Field(default_factory=utc_now)


class AdminUser(SQLModel, table=True):
    """Usuarios administradores del panel web."""

    __tablename__ = "admin_users"

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)
    password_hash: str
    created_at: datetime = Field(default_factory=utc_now)
