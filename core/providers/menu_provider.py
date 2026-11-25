"""Interfaz desacoplada MenuProvider y parser Markdown para data/carta.md."""

from abc import ABC, abstractmethod
import logging
from pathlib import Path
import re
import unicodedata

from pydantic import BaseModel, Field

from core.config import settings

logger = logging.getLogger(__name__)

_CATEGORY_RE = re.compile(r"^##\s+(.+?)\s*$")
_ITEM_RE = re.compile(r"^###\s+(.+?)\s*\|\s*([0-9]+(?:[.,][0-9]+)?)\s*€?\s*$")
_FIELD_RE = re.compile(r"^-\s+\*\*([^*:]+):\*\*\s*(.*)$")


def _normalize_text(value: str) -> str:
    """Normaliza texto a minúsculas sin tildes ni espacios redundantes."""
    collapsed = " ".join(value.strip().lower().split())
    decomposed = unicodedata.normalize("NFKD", collapsed)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _split_comma_list(raw: str) -> list[str]:
    """Divide por comas respetando comas internas dentro de paréntesis."""
    items: list[str] = []
    current: list[str] = []
    depth = 0
    for ch in raw:
        if ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            current.append(ch)
        elif ch == "," and depth == 0:
            token = "".join(current).strip()
            if token:
                items.append(token)
            current = []
        else:
            current.append(ch)
    tail = "".join(current).strip()
    if tail:
        items.append(tail)
    return items


class MenuItem(BaseModel):
    """Representación normalizada de un producto de la carta."""

    id: str
    name: str
    category: str
    price: float
    ingredients: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    description: str = ""
    available: bool = True


class MenuProvider(ABC):
    """Contrato abstracto para consultar productos de la carta (Markdown o TPV)."""

    @abstractmethod
    def get_all_items(self) -> list[MenuItem]:
        """Devuelve todos los productos de la carta (incluidos los no disponibles)."""

    @abstractmethod
    def get_raw_markdown(self) -> str:
        """Devuelve la representación textual en Markdown de la carta."""

    @abstractmethod
    def find_by_name(self, name: str) -> MenuItem | None:
        """Busca un producto por nombre o ID de forma normalizada y sin distinguir tildes."""

    @abstractmethod
    def filter_items(
        self,
        category: str | None = None,
        exclude_allergens: list[str] | None = None,
        include_ingredients: list[str] | None = None,
        max_price: float | None = None,
        only_available: bool = True,
    ) -> list[MenuItem]:
        """Filtra productos según categoría, alérgenos excluidos, ingredientes y precio máximo."""


class MarkdownMenuProvider(MenuProvider):
    """Implementación MVP de MenuProvider basada en el archivo Markdown data/carta.md."""

    def __init__(self, file_path: str | Path | None = None) -> None:
        self.file_path = Path(file_path or settings.MENU_FILE_PATH)
        self._raw_markdown: str = ""
        self._items: list[MenuItem] = []
        self.reload()

    def reload(self) -> None:
        """Recarga y vuelve a parsear el archivo Markdown desde disco."""
        if not self.file_path.exists():
            raise FileNotFoundError(f"No se encontró el archivo de carta: {self.file_path}")
        self._raw_markdown = self.file_path.read_text(encoding="utf-8")
        self._items = self._parse_markdown(self._raw_markdown)
        logger.info("Carta cargada desde %s (%d productos).", self.file_path, len(self._items))

    def _parse_markdown(self, content: str) -> list[MenuItem]:
        """Parsea de forma determinista el formato oficial de carta.md."""
        items: list[MenuItem] = []
        current_category: str = ""
        current_item: dict[str, object] | None = None

        def flush_current() -> None:
            nonlocal current_item
            if current_item is None:
                return
            if not current_item.get("id"):
                slug = re.sub(r"[^a-z0-9]+", "-", _normalize_text(str(current_item["name"]))).strip("-")
                current_item["id"] = slug
            items.append(MenuItem(**current_item))
            current_item = None

        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            category_match = _CATEGORY_RE.match(line)
            if category_match:
                flush_current()
                current_category = category_match.group(1).strip()
                continue

            item_match = _ITEM_RE.match(line)
            if item_match:
                flush_current()
                name = item_match.group(1).strip()
                price = float(item_match.group(2).replace(",", "."))
                current_item = {
                    "id": "",
                    "name": name,
                    "category": current_category,
                    "price": price,
                    "ingredients": [],
                    "allergens": [],
                    "description": "",
                    "available": True,
                }
                continue

            if current_item is not None:
                field_match = _FIELD_RE.match(line)
                if not field_match:
                    continue
                key = _normalize_text(field_match.group(1))
                value = field_match.group(2).strip()

                if key == "id":
                    current_item["id"] = value
                elif key == "ingredientes":
                    current_item["ingredients"] = _split_comma_list(value)
                elif key == "alergenos":
                    norm_val = _normalize_text(value)
                    if norm_val in {"", "ninguno", "ninguna", "none", "sin alergenos", "-"}:
                        current_item["allergens"] = []
                    else:
                        current_item["allergens"] = _split_comma_list(value)
                elif key == "descripcion":
                    current_item["description"] = value
                elif key == "disponible":
                    norm_avail = _normalize_text(value)
                    current_item["available"] = norm_avail in {"si", "yes", "true", "1", "disponible"}

        flush_current()
        return items

    def get_all_items(self) -> list[MenuItem]:
        """Devuelve una copia de todos los productos parseados."""
        return list(self._items)

    def get_raw_markdown(self) -> str:
        """Devuelve el contenido Markdown sin procesar de la carta."""
        return self._raw_markdown

    def find_by_name(self, name: str) -> MenuItem | None:
        """Busca un producto por nombre exacto normalizado, ID o coincidencia parcial única."""
        query = _normalize_text(name)
        if not query:
            return None

        for item in self._items:
            if _normalize_text(item.name) == query or _normalize_text(item.id) == query:
                return item

        partial_matches = [
            item for item in self._items if query in _normalize_text(item.name)
        ]
        if len(partial_matches) == 1:
            return partial_matches[0]
        return None

    def filter_items(
        self,
        category: str | None = None,
        exclude_allergens: list[str] | None = None,
        include_ingredients: list[str] | None = None,
        max_price: float | None = None,
        only_available: bool = True,
    ) -> list[MenuItem]:
        """Filtra la carta aplicando todos los criterios especificados."""
        results = self._items

        if only_available:
            results = [item for item in results if item.available]

        if category:
            norm_category = _normalize_text(category)
            exact_matches = [
                item for item in results if _normalize_text(item.category) == norm_category
            ]
            if exact_matches:
                results = exact_matches
            else:
                results = [
                    item for item in results if norm_category in _normalize_text(item.category)
                ]

        if exclude_allergens:
            norm_excluded = {
                _normalize_text(allergen) for allergen in exclude_allergens if allergen.strip()
            }
            if norm_excluded:
                results = [
                    item
                    for item in results
                    if not any(
                        excl == _normalize_text(item_allergen)
                        or excl in _normalize_text(item_allergen)
                        for item_allergen in item.allergens
                        for excl in norm_excluded
                    )
                ]

        if include_ingredients:
            norm_ingredients = [
                _normalize_text(ing) for ing in include_ingredients if ing.strip()
            ]
            if norm_ingredients:
                results = [
                    item
                    for item in results
                    if all(
                        any(
                            req in _normalize_text(item_ing)
                            for item_ing in item.ingredients
                        )
                        for req in norm_ingredients
                    )
                ]

        if max_price is not None:
            results = [item for item in results if item.price <= max_price]

        return list(results)
