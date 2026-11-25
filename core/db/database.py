"""Gestión de conexión SQLite en modo WAL y sesiones SQLModel."""

from collections.abc import Generator
from contextlib import contextmanager
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, event
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from core.config import settings

logger = logging.getLogger(__name__)


def _ensure_sqlite_directory(database_url: str) -> None:
    """Crea el directorio padre si la URL apunta a un archivo SQLite en disco."""
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        return
    raw_path = database_url[len(prefix) :]
    if not raw_path or raw_path == ":memory:" or raw_path.startswith("file::memory:"):
        return
    db_path = Path(raw_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    """Aplica los PRAGMA obligatorios en cada nueva conexión SQLite."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
    finally:
        cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Crea un engine SQLAlchemy/SQLModel configurado para SQLite en modo WAL."""
    url = database_url or settings.DATABASE_URL
    is_sqlite = url.startswith("sqlite")
    engine_kwargs: dict[str, Any] = {}
    if is_sqlite:
        _ensure_sqlite_directory(url)
        engine_kwargs["connect_args"] = {"check_same_thread": False}
        if url in {"sqlite:///:memory:", "sqlite://"}:
            engine_kwargs["poolclass"] = StaticPool

    db_engine = create_engine(url, echo=False, **engine_kwargs)
    if is_sqlite:
        event.listen(db_engine, "connect", _configure_sqlite_pragmas)
    return db_engine


engine: Engine = create_db_engine()


def init_db(target_engine: Engine | None = None) -> None:
    """Crea todas las tablas definidas en core.db.models si no existen."""
    import core.db.models  # noqa: F401

    active_engine = target_engine or engine
    SQLModel.metadata.create_all(active_engine)
    logger.info("Esquema de base de datos inicializado.")


def get_session(target_engine: Engine | None = None) -> Generator[Session, None, None]:
    """Generador de sesiones SQLModel para inyección o uso iterativo."""
    active_engine = target_engine or engine
    with Session(active_engine) as session:
        yield session


@contextmanager
def session_scope(target_engine: Engine | None = None) -> Generator[Session, None, None]:
    """Context manager explícito para ejecutar operaciones dentro de una sesión."""
    active_engine = target_engine or engine
    with Session(active_engine) as session:
        yield session
