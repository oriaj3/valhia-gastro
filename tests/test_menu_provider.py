"""Tests unitarios para MarkdownMenuProvider sobre la carta real de Botánico."""

from pathlib import Path

from core.providers.menu_provider import MarkdownMenuProvider


def test_loads_all_categories_and_items_from_real_carta(
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Verifica el parseo completo de todas las categorías y productos de data/carta.md."""
    items = real_menu_provider.get_all_items()
    categories = {item.category for item in items}

    expected_categories = {
        "Novedades de la Casa",
        "Entrantes",
        "Ensaladas",
        "Pastas y Horno",
        "Pizzas Clásicas",
        "Pizzas Especiales",
        "Postres",
        "Bebidas",
        "Vinos",
    }

    assert categories == expected_categories
    assert len(items) == 86
    assert "# Carta — Botánico" in real_menu_provider.get_raw_markdown()


def test_parses_specific_real_products_accurately(
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Comprueba campos detallados de productos representativos (coma en paréntesis, Ninguno, etc.)."""
    watami = real_menu_provider.find_by_name("Watami")
    assert watami is not None
    assert watami.id == "pizza-watami"
    assert watami.category == "Novedades de la Casa"
    assert watami.price == 16.80
    assert "atún fresco macerado con soja y salsa de mango" in watami.ingredients
    assert set(watami.allergens) == {"gluten", "lácteos", "pescado", "soja", "huevo", "sésamo"}

    pasta = real_menu_provider.find_by_name("Pasta Rellena de Carne")
    assert pasta is not None
    assert pasta.ingredients == [
        "pasta rellena de carne",
        "salsa a elegir (boloñesa, carbonara, gorgonzola, setas o pesto)",
    ]

    agua = real_menu_provider.find_by_name("Agua 500ml")
    assert agua is not None
    assert agua.price == 1.60
    assert agua.allergens == []


def test_find_by_name_normalizes_case_and_accents(
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """La búsqueda por nombre ignora mayúsculas, tildes y también acepta IDs."""
    lasana = real_menu_provider.find_by_name("lasana bolonesa")
    assert lasana is not None
    assert lasana.name == "Lasaña Boloñesa"

    by_id = real_menu_provider.find_by_name("pizza-botanico")
    assert by_id is not None
    assert by_id.name == "Botánico"

    margarita = real_menu_provider.find_by_name("margarita")
    assert margarita is not None
    assert margarita.name == "Margarita"

    assert real_menu_provider.find_by_name("Pizza Inventada") is None


def test_filter_items_by_category_allergens_ingredients_and_price(
    real_menu_provider: MarkdownMenuProvider,
) -> None:
    """Valida los filtros combinados del MenuProvider sobre data/carta.md."""
    gluten_free = real_menu_provider.filter_items(exclude_allergens=["gluten"])
    assert len(gluten_free) > 0
    assert all("gluten" not in [a.lower() for a in item.allergens] for item in gluten_free)
    assert any(item.id == "entrante-provolone" for item in gluten_free)
    assert any(item.id == "ensalada-caprese" for item in gluten_free)

    # Normalización de tildes en alérgenos ("lacteos" excluye "lácteos")
    dairy_free_wines = real_menu_provider.filter_items(
        category="Vinos",
        exclude_allergens=["lacteos"],
        max_price=4.0,
    )
    assert len(dairy_free_wines) == 4
    assert all(item.price <= 4.0 for item in dairy_free_wines)

    # Filtro por ingrediente
    burrata_items = real_menu_provider.filter_items(include_ingredients=["burrata"])
    burrata_ids = {item.id for item in burrata_items}
    assert {"ensalada-burrata", "pizza-siciliana", "pizza-burrata"} <= burrata_ids

    # Categoría parcial "Pizzas" agrupa Clásicas y Especiales
    pizzas = real_menu_provider.filter_items(category="Pizzas")
    assert {item.category for item in pizzas} == {"Pizzas Clásicas", "Pizzas Especiales"}


def test_filter_items_excludes_unavailable_using_temp_file(tmp_path: Path) -> None:
    """Prueba productos con Disponible: No usando un archivo temporal sin tocar data/carta.md."""
    temp_carta = tmp_path / "carta_test.md"
    temp_carta.write_text(
        """# Carta — Prueba

## Entrantes

### Provolone Test | 10.00€
- **ID:** entrante-provolone-test
- **Ingredientes:** queso provolone, tomate
- **Alérgenos:** lácteos
- **Descripción:** Queso fundido de prueba.
- **Disponible:** Sí

### Tartar Agotado | 14.00€
- **ID:** entrante-tartar-agotado
- **Ingredientes:** salmón, aguacate
- **Alérgenos:** pescado
- **Descripción:** Producto temporalmente agotado.
- **Disponible:** No
""",
        encoding="utf-8",
    )

    provider = MarkdownMenuProvider(temp_carta)
    all_items = provider.get_all_items()
    assert len(all_items) == 2
    assert provider.find_by_name("Tartar Agotado") is not None
    assert provider.find_by_name("Tartar Agotado").available is False

    available_only = provider.filter_items()
    assert [item.id for item in available_only] == ["entrante-provolone-test"]

    including_unavailable = provider.filter_items(only_available=False)
    assert len(including_unavailable) == 2
