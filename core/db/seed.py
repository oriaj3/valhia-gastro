"""Script idempotente de carga inicial de datos semilla para Botánico."""

from datetime import timedelta
import json
import logging

from sqlalchemy import Engine
from sqlmodel import Session, select

from core.config import settings
from core.db.database import engine, init_db
from core.db.models import (
    Alert,
    ConversationMessage,
    Order,
    Reservation,
    utc_now,
)
from core.providers.menu_provider import MarkdownMenuProvider
from core.services.auth_service import create_admin_user

logger = logging.getLogger(__name__)


def _build_items_payload(
    menu: MarkdownMenuProvider,
    specs: list[tuple[str, int, str]],
) -> tuple[str, float]:
    """Construye el JSON de artículos y calcula el importe total exacto desde la carta."""
    items: list[dict[str, object]] = []
    total = 0.0
    for product_name, qty, notes in specs:
        product = menu.find_by_name(product_name)
        if product is None:
            raise ValueError(f"Producto semilla no encontrado en carta.md: {product_name}")
        items.append(
            {
                "product_id": product.id,
                "name": product.name,
                "qty": qty,
                "unit_price": product.price,
                "notes": notes,
            }
        )
        total += product.price * qty
    return json.dumps(items, ensure_ascii=False), round(total, 2)


def seed_database(target_engine: Engine | None = None) -> None:
    """Inicializa tablas y carga datos semilla de forma idempotente."""
    active_engine = target_engine or engine
    init_db(active_engine)
    menu = MarkdownMenuProvider(settings.MENU_FILE_PATH)
    now = utc_now()

    with Session(active_engine) as session:
        admin = create_admin_user(
            session=session,
            username=settings.ADMIN_DEFAULT_USER,
            password=settings.ADMIN_DEFAULT_PASSWORD,
        )
        logger.info("Usuario administrador asegurado: %s", admin.username)

        has_orders = session.exec(select(Order.id)).first() is not None
        if not has_orders:
            items_1, total_1 = _build_items_payload(
                menu,
                [
                    ("Watami", 1, "Sin cebollino"),
                    ("Provolone con Tomate Especiado al Horno", 1, ""),
                    ("Coca-Cola", 2, ""),
                ],
            )
            items_2, total_2 = _build_items_payload(
                menu,
                [
                    ("Botánico", 1, ""),
                    ("Ensalada Burrata", 1, ""),
                    ("Tiramisú", 1, ""),
                ],
            )
            items_3, total_3 = _build_items_payload(
                menu,
                [
                    ("Margarita", 2, ""),
                    ("Lasaña Boloñesa", 1, ""),
                    ("Agua 500ml", 2, ""),
                ],
            )
            items_4, total_4 = _build_items_payload(
                menu,
                [
                    ("Siciliana", 1, ""),
                    ("Copa Ribera del Duero Protos", 2, ""),
                ],
            )

            sample_orders = [
                Order(
                    customer_name="Lucía Fernández",
                    customer_phone="34611223344",
                    channel="whatsapp",
                    status="confirmed",
                    items_json=items_1,
                    total_amount=total_1,
                    estimated_prep_minutes=22,
                    estimated_pickup_time=now + timedelta(minutes=22),
                    notes="Recoge en barra",
                    created_at=now - timedelta(minutes=8),
                    updated_at=now - timedelta(minutes=8),
                ),
                Order(
                    customer_name="Carlos Mendoza",
                    customer_phone="987654321",
                    channel="telegram",
                    status="preparing",
                    items_json=items_2,
                    total_amount=total_2,
                    estimated_prep_minutes=25,
                    estimated_pickup_time=now + timedelta(minutes=15),
                    notes=None,
                    created_at=now - timedelta(minutes=15),
                    updated_at=now - timedelta(minutes=10),
                ),
                Order(
                    customer_name="Elena Navarro",
                    customer_phone="sim_demo_01",
                    channel="simulator",
                    status="ready",
                    items_json=items_3,
                    total_amount=total_3,
                    estimated_prep_minutes=20,
                    estimated_pickup_time=now + timedelta(minutes=2),
                    notes="Servilletas extra",
                    created_at=now - timedelta(minutes=25),
                    updated_at=now - timedelta(minutes=2),
                ),
                Order(
                    customer_name="Javier Ruiz",
                    customer_phone="34699887766",
                    channel="whatsapp",
                    status="delivered",
                    items_json=items_4,
                    total_amount=total_4,
                    estimated_prep_minutes=18,
                    estimated_pickup_time=now - timedelta(hours=2),
                    notes=None,
                    created_at=now - timedelta(hours=3),
                    updated_at=now - timedelta(hours=2),
                ),
            ]
            session.add_all(sample_orders)
            session.commit()

        has_reservations = session.exec(select(Reservation.id)).first() is not None
        created_reservations: list[Reservation] = []
        if not has_reservations:
            today_dinner = now.replace(hour=21, minute=0, second=0, microsecond=0)
            if today_dinner < now:
                today_dinner += timedelta(days=1)

            created_reservations = [
                Reservation(
                    customer_name="Marta Gómez",
                    customer_phone="34622334455",
                    channel="whatsapp",
                    party_size=4,
                    reservation_datetime=today_dinner,
                    status="confirmed",
                    google_event_id="mock_evt_seed_01",
                    notes="Mesa cerca de ventana",
                ),
                Reservation(
                    customer_name="Pablo Ortega",
                    customer_phone="555112233",
                    channel="telegram",
                    party_size=6,
                    reservation_datetime=today_dinner + timedelta(minutes=30),
                    status="modified",
                    google_event_id="mock_evt_seed_02",
                    notes="Una persona con intolerancia a la lactosa",
                ),
                Reservation(
                    customer_name="Sofía Martín",
                    customer_phone="34644556677",
                    channel="whatsapp",
                    party_size=2,
                    reservation_datetime=today_dinner + timedelta(days=1),
                    status="cancelled",
                    google_event_id=None,
                    notes="Cancelada por cambio de planes",
                ),
            ]
            session.add_all(created_reservations)
            session.commit()
            for res in created_reservations:
                session.refresh(res)

        has_alerts = session.exec(select(Alert.id)).first() is not None
        if not has_alerts:
            mod_id = created_reservations[1].id if len(created_reservations) > 1 else 2
            cancel_id = created_reservations[2].id if len(created_reservations) > 2 else 3
            sample_alerts = [
                Alert(
                    alert_type="reservation_modified",
                    reference_id=mod_id or 2,
                    title=f"Reserva #{mod_id or 2} modificada",
                    message="Pablo Ortega amplió su reserva de 4 a 6 comensales para las 21:30.",
                    is_read=False,
                    created_at=now - timedelta(minutes=35),
                ),
                Alert(
                    alert_type="reservation_cancelled",
                    reference_id=cancel_id or 3,
                    title=f"Reserva #{cancel_id or 3} cancelada",
                    message="Sofía Martín (34644556677) canceló su mesa para 2 personas.",
                    is_read=False,
                    created_at=now - timedelta(minutes=12),
                ),
            ]
            session.add_all(sample_alerts)
            session.commit()

        has_messages = session.exec(select(ConversationMessage.id)).first() is not None
        if not has_messages:
            sample_messages = [
                # Sesión 1: consulta de alérgenos y masa sin gluten
                ConversationMessage(
                    session_id="whatsapp:34611223344",
                    channel="whatsapp",
                    role="user",
                    content="Hola, ¿tenéis pizzas con masa sin gluten o opciones veganas?",
                    created_at=now - timedelta(days=2, hours=3),
                ),
                ConversationMessage(
                    session_id="whatsapp:34611223344",
                    channel="whatsapp",
                    role="assistant",
                    content=(
                        "¡Hola! En Botánico todas nuestras pizzas llevan masa tradicional con gluten. "
                        "Sin gluten ni lactosa tenemos bebidas y algunos entrantes/ensaladas sin gluten como "
                        "el Provolone con Tomate Especiado al Horno (10.20€, con lácteos) o la Ensalada Caprese (9.80€, con lácteos)."
                    ),
                    created_at=now - timedelta(days=2, hours=3) + timedelta(seconds=15),
                ),
                ConversationMessage(
                    session_id="whatsapp:34611223344",
                    channel="whatsapp",
                    role="user",
                    content="Vale, entonces para mí una Watami sin cebollino, un Provolone y 2 Coca-Colas.",
                    created_at=now - timedelta(minutes=10),
                ),
                ConversationMessage(
                    session_id="whatsapp:34611223344",
                    channel="whatsapp",
                    role="assistant",
                    content=(
                        "Perfecto, he preparado tu borrador:\n"
                        "- 1x Watami (16.80€)\n"
                        "- 1x Provolone con Tomate Especiado al Horno (10.20€)\n"
                        "- 2x Coca-Cola (5.00€)\n"
                        "Total: 32.00€. Pulsa 'Confirmar pedido' para enviarlo a cocina."
                    ),
                    created_at=now - timedelta(minutes=9),
                ),
                # Sesión 2: consulta de horarios y reserva para grupo
                ConversationMessage(
                    session_id="telegram:555112233",
                    channel="telegram",
                    role="user",
                    content="Buenas, ¿a qué hora abrís para cenar? Queríamos mesa para 6 y saber si tenéis cerveza sin gluten.",
                    created_at=now - timedelta(days=1, hours=2),
                ),
                ConversationMessage(
                    session_id="telegram:555112233",
                    channel="telegram",
                    role="assistant",
                    content=(
                        "Nuestro horario de cenas es de 19:30 a 23:30. Actualmente nuestras cervezas en carta "
                        "(como Estrella Galicia o Alhambra 1925) contienen gluten, aunque contamos con Sidra Maeloc "
                        "de pera, fresa o mora y vinos sin gluten. ¿Para qué día y hora quieres la mesa para 6?"
                    ),
                    created_at=now - timedelta(days=1, hours=2) + timedelta(seconds=20),
                ),
                # Sesión 3: recomendación por presupuesto en simulador
                ConversationMessage(
                    session_id="simulator:sim_demo_01",
                    channel="simulator",
                    role="user",
                    content="Somos 3 y queremos gastar unos 35€ para recoger. ¿Qué nos recomiendas?",
                    created_at=now - timedelta(minutes=30),
                ),
                ConversationMessage(
                    session_id="simulator:sim_demo_01",
                    channel="simulator",
                    role="assistant",
                    content=(
                        "Por 34.00€ en total os propongo:\n"
                        "- 2x Margarita (19.00€)\n"
                        "- 1x Lasaña Boloñesa (11.80€)\n"
                        "- 2x Agua 500ml (3.20€)\n"
                        "¿Queréis que prepare el pedido con esta combinación?"
                    ),
                    created_at=now - timedelta(minutes=29),
                ),
            ]
            session.add_all(sample_messages)
            session.commit()

    logger.info("Seed completado correctamente.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    seed_database()
