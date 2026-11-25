"""Estado reactivo y DTO serializable para el visor de Carta Activa (/carta)."""

import unicodedata

from pydantic import BaseModel
import reflex as rx

from core.config import settings
from core.db.database import init_db, session_scope
from core.providers.menu_provider import MarkdownMenuProvider
from core.services.alert_service import count_unread_alerts
from valhia_comanda.state.auth_state import AuthState


def _norm(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


class MenuItemDTO(BaseModel):
    """DTO plano de producto de la carta para renderizado en Reflex."""

    id: str
    name: str
    category: str
    price_str: str
    ingredients_str: str
    allergens: list[str]
    has_allergens: bool
    description: str
    available: bool


class MenuState(rx.State):
    """Gestiona la visualización y recarga en caliente de la carta desde MenuProvider."""

    items: list[MenuItemDTO] = []
    categories: list[str] = ["Todas"]
    selected_category: str = "Todas"
    search_query: str = ""
    total_count: int = 0
    is_loading: bool = False

    def _load_from_provider(self) -> int:
        provider = MarkdownMenuProvider(settings.MENU_FILE_PATH)
        raw_items = provider.get_all_items()
        ordered_categories: list[str] = ["Todas"]
        dtos: list[MenuItemDTO] = []

        for item in raw_items:
            if item.category and item.category not in ordered_categories:
                ordered_categories.append(item.category)
            dtos.append(
                MenuItemDTO(
                    id=item.id,
                    name=item.name,
                    category=item.category,
                    price_str=f"{item.price:.2f}€",
                    ingredients_str=", ".join(item.ingredients),
                    allergens=list(item.allergens),
                    has_allergens=len(item.allergens) > 0,
                    description=item.description,
                    available=item.available,
                )
            )

        self.items = dtos
        self.categories = ordered_categories
        self.total_count = len(dtos)
        return len(dtos)

    @rx.var
    def filtered_items(self) -> list[MenuItemDTO]:
        """Filtra los productos cargados por categoría y texto buscado."""
        query = _norm(self.search_query)
        result: list[MenuItemDTO] = []
        for item in self.items:
            if self.selected_category != "Todas" and item.category != self.selected_category:
                continue
            if query:
                haystack = _norm(
                    f"{item.name} {item.category} {item.ingredients_str} {item.description}"
                )
                if query not in haystack:
                    continue
            result.append(item)
        return result

    @rx.var
    def filtered_count(self) -> int:
        return len(self.filtered_items)

    @rx.event
    def set_search_query(self, value: str) -> None:
        self.search_query = value

    @rx.event
    def select_category(self, category: str) -> None:
        self.selected_category = category

    @rx.event
    async def load_menu(self) -> None:
        """Carga la carta desde MarkdownMenuProvider si la sesión está autenticada."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return
        self._load_from_provider()
        init_db()
        with session_scope() as session:
            auth.unread_alerts_count = count_unread_alerts(session)

    @rx.event
    async def reload_menu(self):
        """Recarga data/carta.md desde disco en caliente sin reiniciar la app."""
        self.is_loading = True
        yield
        count = 0
        try:
            count = self._load_from_provider()
        finally:
            self.is_loading = False
        yield rx.toast.success(f"Carta recargada desde MenuProvider ({count} productos).")
