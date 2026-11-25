"""Fixtures compartidas de pytest con base de datos SQLite en memoria."""

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlmodel import Session

from core.db.database import create_db_engine, init_db
from core.providers.menu_provider import MarkdownMenuProvider


@pytest.fixture
def in_memory_engine() -> Generator[Engine, None, None]:
    """Proporciona un engine SQLite en memoria con el esquema inicializado."""
    test_engine = create_db_engine("sqlite:///:memory:")
    init_db(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db_session(in_memory_engine: Engine) -> Generator[Session, None, None]:
    """Proporciona una sesión SQLModel aislada contra SQLite en memoria."""
    with Session(in_memory_engine) as session:
        yield session


@pytest.fixture
def real_menu_provider() -> MarkdownMenuProvider:
    """Carga el MarkdownMenuProvider con la carta real data/carta.md."""
    menu_path = Path(__file__).resolve().parent.parent / "data" / "carta.md"
    return MarkdownMenuProvider(menu_path)
