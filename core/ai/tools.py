"""Definición de las 10 tools del agente, validación Pydantic y ejecución segura."""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import json
import logging
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlmodel import Session

from core.config import settings
from core.providers.calendar_provider import CalendarProvider
from core.providers.menu_provider import MenuProvider
from core.services import order_service, prep_time_service, reservation_service

logger = logging.getLogger(__name__)


def _today_local() -> date:
    """Devuelve la fecha actual en la zona horaria del restaurante."""
    return datetime.now(ZoneInfo(settings.APP_TIMEZONE)).date()


@dataclass
class ToolContext:
    """Contexto seguro inyectado por el orquestador (nunca controlado por el LLM)."""

    session: Session
    menu_provider: MenuProvider
    calendar_provider: CalendarProvider
    user_id: str
    channel: str
    current_date: date = field(default_factory=_today_local)


class _StrictToolArgs(BaseModel):
    """Esquema base estricto que rechaza parámetros inyectados o no declarados."""

    model_config = ConfigDict(extra="forbid")


class GetMenuItemsArgs(_StrictToolArgs):
    category: str | None = None
    exclude_allergens: list[str] | None = None
    include_ingredients: list[str] | None = None
    max_price: float | None = Field(default=None, gt=0)


class GetEstimatedPrepTimeArgs(_StrictToolArgs):
    pass


class DraftOrderItemArgs(_StrictToolArgs):
    product_name: str = Field(min_length=1)
    qty: int = Field(ge=1)
    notes: str | None = None


class CreateDraftOrderArgs(_StrictToolArgs):
    customer_name: str = Field(min_length=1)
    items: list[DraftOrderItemArgs] = Field(min_length=1)
    notes: str | None = None


class GetMyOrdersArgs(_StrictToolArgs):
    pass


class CancelMyOrderArgs(_StrictToolArgs):
    order_id: int = Field(ge=1)
    reason: str | None = None


def _validate_date_str(value: str) -> str:
    datetime.strptime(value.strip(), "%Y-%m-%d")
    return value.strip()


def _validate_time_str(value: str) -> str:
    datetime.strptime(value.strip(), "%H:%M")
    return value.strip()


class CheckTableAvailabilityArgs(_StrictToolArgs):
    date: str
    time: str
    party_size: int = Field(ge=1)

    @field_validator("date")
    @classmethod
    def check_date(cls, v: str) -> str:
        return _validate_date_str(v)

    @field_validator("time")
    @classmethod
    def check_time(cls, v: str) -> str:
        return _validate_time_str(v)


class CreateReservationArgs(_StrictToolArgs):
    customer_name: str = Field(min_length=1)
    date: str
    time: str
    party_size: int = Field(ge=1)
    notes: str | None = None

    @field_validator("date")
    @classmethod
    def check_date(cls, v: str) -> str:
        return _validate_date_str(v)

    @field_validator("time")
    @classmethod
    def check_time(cls, v: str) -> str:
        return _validate_time_str(v)


class GetMyReservationsArgs(_StrictToolArgs):
    pass


class ModifyReservationArgs(_StrictToolArgs):
    reservation_id: int = Field(ge=1)
    new_date: str | None = None
    new_time: str | None = None
    new_party_size: int | None = Field(default=None, ge=1)
    new_notes: str | None = None

    @field_validator("new_date")
    @classmethod
    def check_new_date(cls, v: str | None) -> str | None:
        return _validate_date_str(v) if v is not None else None

    @field_validator("new_time")
    @classmethod
    def check_new_time(cls, v: str | None) -> str | None:
        return _validate_time_str(v) if v is not None else None


class CancelReservationArgs(_StrictToolArgs):
    reservation_id: int = Field(ge=1)
    reason: str | None = None


TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_menu_items",
            "description": (
                "Consulta los productos disponibles de la carta del restaurante filtrando "
                "por categoría, alérgenos a excluir, ingredientes deseados o precio máximo."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": ["string", "null"],
                        "description": "Categoría de la carta (ej. Pizzas Clásicas, Pizzas Especiales, Entrantes, Ensaladas, Pastas y Horno, Postres, Bebidas, Vinos).",
                    },
                    "exclude_allergens": {
                        "type": ["array", "null"],
                        "items": {"type": "string"},
                        "description": "Lista de alérgenos a excluir (ej. ['gluten', 'lácteos']).",
                    },
                    "include_ingredients": {
                        "type": ["array", "null"],
                        "items": {"type": "string"},
                        "description": "Ingredientes que deben estar presentes en el plato.",
                    },
                    "max_price": {
                        "type": ["number", "null"],
                        "description": "Precio máximo por producto en euros.",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_estimated_prep_time",
            "description": "Devuelve el tiempo estimado actual de preparación y hora aproximada de recogida según la carga de cocina.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_draft_order",
            "description": (
                "Crea un borrador de pedido para recoger validando los platos en la carta, "
                "calculando el total oficial en servidor y devolviendo los datos para confirmación por botón."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string", "description": "Nombre del cliente."},
                    "items": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "properties": {
                                "product_name": {"type": "string"},
                                "qty": {"type": "integer", "minimum": 1},
                                "notes": {"type": ["string", "null"]},
                            },
                            "required": ["product_name", "qty"],
                            "additionalProperties": False,
                        },
                    },
                    "notes": {"type": ["string", "null"]},
                },
                "required": ["customer_name", "items"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_my_orders",
            "description": "Consulta únicamente los pedidos del día actual del cliente actual en su sesión.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_my_order",
            "description": "Cancela un pedido perteneciente al cliente actual si aún no está listo o entregado.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "integer", "minimum": 1},
                    "reason": {"type": ["string", "null"]},
                },
                "required": ["order_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_table_availability",
            "description": "Comprueba horario de apertura y mesas disponibles para una fecha, hora y número de comensales.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "Fecha en formato YYYY-MM-DD."},
                    "time": {"type": "string", "description": "Hora en formato HH:MM."},
                    "party_size": {"type": "integer", "minimum": 1},
                },
                "required": ["date", "time", "party_size"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_reservation",
            "description": "Crea una reserva de mesa confirmada y la sincroniza con Google Calendar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string"},
                    "date": {"type": "string", "description": "Fecha YYYY-MM-DD."},
                    "time": {"type": "string", "description": "Hora HH:MM."},
                    "party_size": {"type": "integer", "minimum": 1},
                    "notes": {"type": ["string", "null"]},
                },
                "required": ["customer_name", "date", "time", "party_size"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_my_reservations",
            "description": "Obtiene las reservas futuras activas del cliente actual.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "modify_reservation",
            "description": "Modifica fecha, hora, comensales o notas de una reserva del cliente actual.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reservation_id": {"type": "integer", "minimum": 1},
                    "new_date": {"type": ["string", "null"], "description": "Nueva fecha YYYY-MM-DD."},
                    "new_time": {"type": ["string", "null"], "description": "Nueva hora HH:MM."},
                    "new_party_size": {"type": ["integer", "null"], "minimum": 1},
                    "new_notes": {"type": ["string", "null"]},
                },
                "required": ["reservation_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_reservation",
            "description": "Cancela una reserva perteneciente al cliente actual y elimina su evento del calendario.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reservation_id": {"type": "integer", "minimum": 1},
                    "reason": {"type": ["string", "null"]},
                },
                "required": ["reservation_id"],
                "additionalProperties": False,
            },
        },
    },
]


def _local_dt(date_str: str, time_str: str) -> datetime:
    """Combina fecha YYYY-MM-DD y hora HH:MM en la zona horaria del restaurante."""
    tz = ZoneInfo(settings.APP_TIMEZONE)
    naive = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    return naive.replace(tzinfo=tz)


def _format_local_hhmm(dt: datetime) -> str:
    """Formatea un datetime (naive UTC o aware) a HH:MM local."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE)).strftime("%H:%M")


def _format_local_date_time(dt: datetime) -> tuple[str, str]:
    """Formatea un datetime a tupla (YYYY-MM-DD, HH:MM) en APP_TIMEZONE."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    local_dt = utc_dt.astimezone(ZoneInfo(settings.APP_TIMEZONE))
    return local_dt.strftime("%Y-%m-%d"), local_dt.strftime("%H:%M")


def _handle_get_menu_items(args: GetMenuItemsArgs, ctx: ToolContext) -> dict[str, Any]:
    items = ctx.menu_provider.filter_items(
        category=args.category,
        exclude_allergens=args.exclude_allergens,
        include_ingredients=args.include_ingredients,
        max_price=args.max_price,
        only_available=True,
    )
    return {
        "ok": True,
        "count": len(items),
        "items": [
            {
                "id": item.id,
                "name": item.name,
                "category": item.category,
                "price": item.price,
                "ingredients": item.ingredients,
                "allergens": item.allergens,
                "description": item.description,
            }
            for item in items
        ],
    }


def _handle_get_estimated_prep_time(
    _args: GetEstimatedPrepTimeArgs,
    ctx: ToolContext,
) -> dict[str, Any]:
    est = prep_time_service.calculate_prep_time(ctx.session)
    return {
        "ok": True,
        "estimated_minutes": est.estimated_minutes,
        "estimated_pickup_time": est.pickup_time_local_str,
    }


def _handle_create_draft_order(args: CreateDraftOrderArgs, ctx: ToolContext) -> dict[str, Any]:
    order_inputs = [
        order_service.OrderItemInput(
            product_name=item.product_name,
            qty=item.qty,
            notes=item.notes,
        )
        for item in args.items
    ]
    order = order_service.create_draft_order(
        session=ctx.session,
        menu_provider=ctx.menu_provider,
        customer_name=args.customer_name,
        customer_phone=ctx.user_id,
        channel=ctx.channel,
        items=order_inputs,
        notes=args.notes,
    )
    parsed_items = json.loads(order.items_json)
    return {
        "ok": True,
        "order_id": order.id,
        "items": parsed_items,
        "total_amount": order.total_amount,
        "estimated_prep_minutes": order.estimated_prep_minutes,
        "estimated_pickup_time": _format_local_hhmm(order.estimated_pickup_time),
        "requires_button_confirmation": True,
    }


def _handle_get_my_orders(_args: GetMyOrdersArgs, ctx: ToolContext) -> dict[str, Any]:
    orders = order_service.get_customer_orders(
        ctx.session,
        customer_phone=ctx.user_id,
        channel=ctx.channel,
        target_date=ctx.current_date,
        limit=10,
    )
    return {
        "ok": True,
        "orders": [
            {
                "order_id": o.id,
                "status": o.status,
                "total_amount": o.total_amount,
                "estimated_pickup_time": _format_local_hhmm(o.estimated_pickup_time),
                "items": json.loads(o.items_json),
            }
            for o in orders
        ],
    }


def _handle_cancel_my_order(args: CancelMyOrderArgs, ctx: ToolContext) -> dict[str, Any]:
    order = order_service.cancel_order(
        session=ctx.session,
        order_id=args.order_id,
        customer_phone=ctx.user_id,
        channel=ctx.channel,
        target_date=ctx.current_date,
        reason=args.reason,
    )
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
    }


def _handle_check_table_availability(
    args: CheckTableAvailabilityArgs,
    ctx: ToolContext,
) -> dict[str, Any]:
    target_dt = _local_dt(args.date, args.time)
    result = reservation_service.check_availability(
        session=ctx.session,
        calendar_provider=ctx.calendar_provider,
        reservation_datetime=target_dt,
        party_size=args.party_size,
    )
    return {
        "ok": True,
        "available": result.available,
        "reason": result.reason,
    }


def _handle_create_reservation(args: CreateReservationArgs, ctx: ToolContext) -> dict[str, Any]:
    target_dt = _local_dt(args.date, args.time)
    res = reservation_service.create_reservation(
        session=ctx.session,
        calendar_provider=ctx.calendar_provider,
        customer_name=args.customer_name,
        customer_phone=ctx.user_id,
        channel=ctx.channel,
        party_size=args.party_size,
        reservation_datetime=target_dt,
        notes=args.notes,
    )
    res_date, res_time = _format_local_date_time(res.reservation_datetime)
    return {
        "ok": True,
        "reservation_id": res.id,
        "customer_name": res.customer_name,
        "date": res_date,
        "time": res_time,
        "party_size": res.party_size,
        "status": res.status,
    }


def _handle_get_my_reservations(_args: GetMyReservationsArgs, ctx: ToolContext) -> dict[str, Any]:
    rows = reservation_service.get_customer_reservations(
        ctx.session,
        customer_phone=ctx.user_id,
        channel=ctx.channel,
    )
    reservations_payload: list[dict[str, Any]] = []
    for res in rows:
        res_date, res_time = _format_local_date_time(res.reservation_datetime)
        reservations_payload.append(
            {
                "reservation_id": res.id,
                "date": res_date,
                "time": res_time,
                "party_size": res.party_size,
                "status": res.status,
                "notes": res.notes,
            }
        )
    return {
        "ok": True,
        "reservations": reservations_payload,
    }


def _handle_modify_reservation(args: ModifyReservationArgs, ctx: ToolContext) -> dict[str, Any]:
    new_dt: datetime | None = None
    if args.new_date is not None or args.new_time is not None:
        existing = reservation_service._get_reservation_or_raise(ctx.session, args.reservation_id)
        reservation_service._verify_reservation_ownership(
            existing,
            ctx.user_id,
            channel=ctx.channel,
        )
        cur_date, cur_time = _format_local_date_time(existing.reservation_datetime)
        new_dt = _local_dt(args.new_date or cur_date, args.new_time or cur_time)

    res = reservation_service.modify_reservation(
        session=ctx.session,
        calendar_provider=ctx.calendar_provider,
        reservation_id=args.reservation_id,
        customer_phone=ctx.user_id,
        channel=ctx.channel,
        new_datetime=new_dt,
        new_party_size=args.new_party_size,
        new_notes=args.new_notes,
    )
    res_date, res_time = _format_local_date_time(res.reservation_datetime)
    return {
        "ok": True,
        "reservation_id": res.id,
        "date": res_date,
        "time": res_time,
        "party_size": res.party_size,
        "status": res.status,
    }


def _handle_cancel_reservation(args: CancelReservationArgs, ctx: ToolContext) -> dict[str, Any]:
    res = reservation_service.cancel_reservation(
        session=ctx.session,
        calendar_provider=ctx.calendar_provider,
        reservation_id=args.reservation_id,
        customer_phone=ctx.user_id,
        channel=ctx.channel,
        reason=args.reason,
    )
    return {
        "ok": True,
        "reservation_id": res.id,
        "status": res.status,
    }


_TOOL_REGISTRY: dict[str, tuple[type[BaseModel], Any]] = {
    "get_menu_items": (GetMenuItemsArgs, _handle_get_menu_items),
    "get_estimated_prep_time": (GetEstimatedPrepTimeArgs, _handle_get_estimated_prep_time),
    "create_draft_order": (CreateDraftOrderArgs, _handle_create_draft_order),
    "get_my_orders": (GetMyOrdersArgs, _handle_get_my_orders),
    "cancel_my_order": (CancelMyOrderArgs, _handle_cancel_my_order),
    "check_table_availability": (CheckTableAvailabilityArgs, _handle_check_table_availability),
    "create_reservation": (CreateReservationArgs, _handle_create_reservation),
    "get_my_reservations": (GetMyReservationsArgs, _handle_get_my_reservations),
    "modify_reservation": (ModifyReservationArgs, _handle_modify_reservation),
    "cancel_reservation": (CancelReservationArgs, _handle_cancel_reservation),
}


def execute_tool_call(
    tool_name: str,
    raw_arguments: str | dict[str, Any] | None,
    ctx: ToolContext,
) -> dict[str, Any]:
    """Valida argumentos con Pydantic y ejecuta la tool inyectando user_id/channel desde contexto."""
    entry = _TOOL_REGISTRY.get(tool_name)
    if entry is None:
        return {"ok": False, "error": f"Herramienta desconocida: '{tool_name}'."}

    schema_cls, handler = entry

    if raw_arguments is None:
        parsed_dict: Any = {}
    elif isinstance(raw_arguments, str):
        stripped = raw_arguments.strip()
        try:
            parsed_dict = json.loads(stripped) if stripped else {}
        except json.JSONDecodeError as exc:
            logger.warning("JSON mal formado en tool '%s': %s", tool_name, exc)
            return {
                "ok": False,
                "error": f"JSON de argumentos mal formado: {exc}. Envía un objeto JSON válido.",
            }
    else:
        parsed_dict = raw_arguments

    if not isinstance(parsed_dict, dict):
        return {
            "ok": False,
            "error": "Los argumentos de la herramienta deben ser un objeto JSON clave-valor.",
        }

    try:
        validated_args = schema_cls(**parsed_dict)
    except ValidationError as exc:
        return {
            "ok": False,
            "error": f"Argumentos inválidos para '{tool_name}': {exc}",
        }

    try:
        return handler(validated_args, ctx)
    except PermissionError:
        return {
            "ok": False,
            "error": "No se encontró ese registro asociado a tu sesión actual.",
        }
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception("Error inesperado ejecutando tool '%s'", tool_name)
        return {
            "ok": False,
            "error": "Se produjo un error interno al ejecutar la operación.",
        }
