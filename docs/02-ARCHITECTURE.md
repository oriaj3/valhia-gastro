# 02 - Arquitectura Técnica y Modelo de Datos — `valhia-comanda`

## 1. Principios de Arquitectura
1. **Núcleo desacoplado (`core/`):** Toda la lógica de negocio, acceso a datos, motor de IA e integraciones externas se implementa en Python puro sin importar `reflex`. Esto permite ejecutar la suite de `pytest` de forma rápida y aislada.
2. **Preparado para TPV (`MenuProvider`):** El acceso a los productos, ingredientes, precios y alérgenos se realiza siempre a través de la interfaz abstracta `MenuProvider`. En el MVP se implementa `MarkdownMenuProvider` leyendo `data/carta.md`; en el futuro se podrá sustituir por un `PosMenuProvider` conectado al TPV sin modificar los servicios, la IA ni la UI.
3. **Multicanal unificado (`ChannelAdapter`):** WhatsApp Cloud API, Telegram Bot API y el Simulador Web normalizan sus mensajes al mismo esquema interno y comparten la lógica de envío de texto y botones interactivos.
4. **Resiliencia en integraciones externas:** Si las credenciales de Google Calendar, WhatsApp o Telegram no están presentes en `.env`, el sistema arranca correctamente usando adaptadores en modo *mock/log* para no bloquear el desarrollo local ni los tests.

---

## 2. Estructura del Proyecto

```text
valhia-comanda/
├── AGENTS.md
├── README.md
├── rxconfig.py
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── data/
│   ├── carta.md                      # Carta en Markdown (fuente de datos MVP)
│   └── comanda.db                    # Base de datos SQLite (volumen persistente)
├── docs/
│   ├── 01-PRD.md
│   ├── 02-ARCHITECTURE.md
│   ├── 03-API-AND-WEBHOOKS.md
│   ├── 04-AI-AGENT-SPEC.md
│   ├── 05-UI-SPEC.md
│   └── 06-TASKS.md
├── core/                             # 100% Python puro (PROHIBIDO importar reflex)
│   ├── __init__.py
│   ├── config.py                     # Settings con pydantic-settings (.env)
│   ├── db/
│   │   ├── __init__.py
│   │   ├── database.py               # Engine SQLite (WAL + busy_timeout) y sesiones
│   │   ├── models.py                 # Modelos SQLModel (tablas y esquemas)
│   │   └── seed.py                   # Carga de datos semilla para demo TFM
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── menu_provider.py          # MenuProvider (ABC) + MarkdownMenuProvider
│   │   ├── calendar_provider.py      # CalendarProvider (ABC) + GoogleCalendarProvider + Mock
│   │   └── channels/
│   │       ├── __init__.py
│   │       ├── base.py               # ChannelAdapter (ABC), IncomingMessage, OutgoingMessage
│   │       ├── whatsapp.py           # WhatsApp Cloud API (httpx)
│   │       ├── telegram.py           # Telegram Bot API (httpx)
│   │       └── simulator.py          # Persistencia directa para el Simulador Web
│   ├── services/
│   │   ├── __init__.py
│   │   ├── prep_time_service.py      # Cálculo dinámico de tiempo de preparación
│   │   ├── order_service.py          # Ciclo de vida de pedidos, confirmación y aviso "Listo"
│   │   ├── reservation_service.py    # Reservas + Google Calendar + generación de alertas
│   │   ├── alert_service.py          # Gestión de alertas no leídas
│   │   ├── auth_service.py           # Validación de login y hash de contraseñas
│   │   └── insights_service.py       # Análisis de conversaciones con LLM
│   └── ai/
│       ├── __init__.py
│       ├── agent.py                  # Orquestador del LLM + bucle de Tool Calling
│       ├── prompts.py                # System prompt (upselling, alérgenos, tono)
│       └── tools.py                  # Definición y ejecución de tools del agente
├── valhia_comanda/                   # Aplicación Reflex (Frontend + Webhooks)
│   ├── __init__.py
│   ├── valhia_comanda.py             # App Reflex + registro de rutas FastAPI (app.api)
│   ├── webhooks.py                   # Endpoints FastAPI (/api/health, /webhook/*)
│   ├── components/                   # Componentes reutilizables (sidebar, cards, badges)
│   ├── state/                        # Estados reactivos (rx.State)
│   │   ├── auth_state.py
│   │   ├── dashboard_state.py
│   │   ├── orders_state.py
│   │   ├── reservations_state.py
│   │   ├── menu_state.py
│   │   ├── insights_state.py
│   │   └── simulator_state.py
│   └── pages/                        # Vistas del panel
│       ├── login.py
│       ├── dashboard.py
│       ├── orders.py
│       ├── reservations.py
│       ├── menu.py
│       ├── insights.py
│       └── simulator.py
└── tests/
    ├── conftest.py                   # Fixtures de BD en memoria y datos de prueba
    ├── test_menu_provider.py
    ├── test_prep_time.py
    ├── test_order_service.py
    ├── test_reservation_service.py
    ├── test_ai_tools.py
    └── test_webhooks.py
```

---

## 3. Modelo de Datos (SQLite + SQLModel)

### Configuración obligatoria de SQLite (`core/db/database.py`)
Al abrir cada conexión con SQLAlchemy/SQLModel se deben ejecutar estos `PRAGMA` mediante un *event listener* en `connect`:
```sql
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;
PRAGMA foreign_keys=ON;
```

### Tablas (`core/db/models.py`)

#### 1. `orders` (Pedidos para recoger)
| Campo | Tipo Python / SQL | Restricciones / Notas |
| :--- | :--- | :--- |
| `id` | `int \| None` | Primary Key, autoincremental |
| `customer_name` | `str` | Obligatorio |
| `customer_phone` | `str` | Teléfono, `chat_id` de Telegram o ID de sesión del simulador (indexado) |
| `channel` | `str` | `"whatsapp" \| "telegram" \| "simulator"` |
| `status` | `str` | `"draft" \| "confirmed" \| "preparing" \| "ready" \| "delivered" \| "cancelled"` (indexado) |
| `items_json` | `str` | JSON serializado: `[{"product_id": str, "name": str, "qty": int, "unit_price": float, "notes": str}]` |
| `total_amount` | `float` | Importe total calculado en servidor (nunca confiado al LLM) |
| `estimated_prep_minutes` | `int` | Minutos calculados al crear/confirmar |
| `estimated_pickup_time` | `datetime` | Hora estimada de recogida |
| `notes` | `str \| None` | Notas generales del pedido |
| `created_at` | `datetime` | Default `UTC now` (indexado) |
| `updated_at` | `datetime` | Actualizado en cada cambio de estado |

#### 2. `reservations` (Reservas de mesas)
| Campo | Tipo Python / SQL | Restricciones / Notas |
| :--- | :--- | :--- |
| `id` | `int \| None` | Primary Key, autoincremental |
| `customer_name` | `str` | Obligatorio |
| `customer_phone` | `str` | Indexado (clave para localizar reservas del cliente) |
| `channel` | `str` | `"whatsapp" \| "telegram" \| "simulator"` |
| `party_size` | `int` | Número de comensales (`>= 1`) |
| `reservation_datetime` | `datetime` | Fecha y hora de la reserva (indexado) |
| `status` | `str` | `"confirmed" \| "modified" \| "cancelled" \| "completed"` |
| `google_event_id` | `str \| None` | ID del evento sincronizado en Google Calendar |
| `notes` | `str \| None` | Comentarios (trona, terraza, alergias, etc.) |
| `created_at` | `datetime` | Default `UTC now` |
| `updated_at` | `datetime` | Actualizado en cada cambio |

#### 3. `alerts` (Alertas para el restaurante)
| Campo | Tipo Python / SQL | Restricciones / Notas |
| :--- | :--- | :--- |
| `id` | `int \| None` | Primary Key, autoincremental |
| `alert_type` | `str` | `"new_order" \| "new_reservation" \| "reservation_modified" \| "reservation_cancelled" \| "order_cancelled"` |
| `reference_id` | `int` | ID de la reserva o pedido afectado |
| `title` | `str` | Título corto (ej. `"Reserva #12 cancelada"`) |
| `message` | `str` | Detalle legible del cambio realizado por el cliente |
| `is_read` | `bool` | Default `False` (indexado) |
| `created_at` | `datetime` | Default `UTC now` |

#### 4. `conversation_messages` (Memoria del bot y base para Insights)
| Campo | Tipo Python / SQL | Restricciones / Notas |
| :--- | :--- | :--- |
| `id` | `int \| None` | Primary Key, autoincremental |
| `session_id` | `str` | Indexado. Formato: `"{channel}:{customer_phone}"` |
| `channel` | `str` | `"whatsapp" \| "telegram" \| "simulator"` |
| `role` | `str` | `"user" \| "assistant"` |
| `content` | `str` | Texto del mensaje |
| `buttons_json` | `str \| None` | JSON opcional con botones interactivos (útil para renderizarlos en el Simulador) |
| `created_at` | `datetime` | Default `UTC now` (indexado) |

#### 5. `insight_reports` (Informes de inteligencia de negocio)
| Campo | Tipo Python / SQL | Restricciones / Notas |
| :--- | :--- | :--- |
| `id` | `int \| None` | Primary Key, autoincremental |
| `period_label` | `str` | Ej. `"Últimos 7 días"` |
| `messages_analyzed` | `int` | Número de mensajes procesados |
| `summary_markdown` | `str` | Informe estructurado en Markdown generado por el LLM |
| `created_at` | `datetime` | Default `UTC now` |

#### 6. `admin_users` (Usuarios del panel)
| Campo | Tipo Python / SQL | Restricciones / Notas |
| :--- | :--- | :--- |
| `id` | `int \| None` | Primary Key, autoincremental |
| `username` | `str` | `unique=True`, indexado |
| `password_hash` | `str` | Hash seguro (ej. `pbkdf2_sha256` o `bcrypt`) |
| `created_at` | `datetime` | Default `UTC now` |

---

## 4. Interfaces Desacopladas (`core/providers/`)

### A. `MenuProvider` (`core/providers/menu_provider.py`)
Modelo de dominio `MenuItem(BaseModel)`:
- `id: str`, `name: str`, `category: str`, `price: float`, `ingredients: list[str]`, `allergens: list[str]`, `description: str`, `available: bool = True`.

Métodos de la interfaz:
- `get_all_items() -> list[MenuItem]`
- `get_raw_markdown() -> str` (para inyección rápida en el prompt si se necesita)
- `find_by_name(name: str) -> MenuItem | None` (búsqueda normalizada/case-insensitive)
- `filter_items(category: str | None, exclude_allergens: list[str] | None, include_ingredients: list[str] | None, max_price: float | None) -> list[MenuItem]`

*Implementación MVP:* `MarkdownMenuProvider(file_path="data/carta.md")` que parsea el archivo Markdown estructurado (formato definido en `04-AI-AGENT-SPEC.md`).

### B. `CalendarProvider` (`core/providers/calendar_provider.py`)
Métodos de la interfaz:
- `check_availability(start_dt: datetime, duration_minutes: int = 90) -> int` (devuelve mesas/eventos solapados en esa franja)
- `create_event(reservation: Reservation) -> str` (devuelve `google_event_id`)
- `update_event(event_id: str, reservation: Reservation) -> None`
- `delete_event(event_id: str) -> None`

*Implementaciones:*
- `GoogleCalendarProvider`: usa `google-api-python-client` con Service Account (`GOOGLE_SERVICE_ACCOUNT_JSON` y `GOOGLE_CALENDAR_ID`).
- `MockCalendarProvider`: activo automáticamente si faltan credenciales; genera IDs `mock_evt_{uuid}` y registra la acción en logs.

### C. `ChannelAdapter` (`core/providers/channels/base.py`)
Métodos de la interfaz:
- `async def send_text(user_id: str, text: str) -> None`
- `async def send_buttons(user_id: str, text: str, buttons: list[ButtonOption]) -> None`

---

## 5. Lógica de Cálculo Dinámico de Tiempo (`core/services/prep_time_service.py`)

El tiempo de preparación se calcula dinámicamente en función de la carga actual de cocina:
1. Se consultan todos los pedidos con `status` en `("confirmed", "preparing")` creados en los últimos **45 minutos**.
2. Se cuentan:
   - `active_orders_count`: número de pedidos activos en esa ventana.
   - `active_items_count`: suma total de unidades (`qty`) de platos principales/pizzas en esos pedidos.
3. Fórmula configurable desde `core/config.py`:
   ```python
   minutes = BASE_PREP_MINUTES + (active_orders_count * MINUTES_PER_ACTIVE_ORDER) + (active_items_count * MINUTES_PER_ITEM)
   estimated_minutes = min(minutes, MAX_PREP_MINUTES)
   ```
   Valores por defecto recomendados:
   - `BASE_PREP_MINUTES = 15`
   - `MINUTES_PER_ACTIVE_ORDER = 4`
   - `MINUTES_PER_ITEM = 2`
   - `MAX_PREP_MINUTES = 60`

---

## 6. Variables de Entorno (`.env.example`)

```dotenv
# Aplicación y Seguridad
APP_ENV=development
APP_TIMEZONE=Europe/Madrid
DATABASE_URL=sqlite:///data/comanda.db
MENU_FILE_PATH=data/carta.md
ADMIN_DEFAULT_USER=admin
ADMIN_DEFAULT_PASSWORD=valhia-demo-2026

# Restaurante (Reglas de negocio)
RESTAURANT_NAME="Pizzería Valhia"
RESTAURANT_MAX_TABLES_PER_SLOT=10
BASE_PREP_MINUTES=15
MINUTES_PER_ACTIVE_ORDER=4
MINUTES_PER_ITEM=2
MAX_PREP_MINUTES=60

# Proveedor LLM (OpenAI-compatible openrouter free model)
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
LLM_API_KEY=sk-...
LLM_BASE_URL=[https://openrouter.ai/api/v1](https://openrouter.ai/api/v1)
LLM_FALLBACK_MODELS

OPENROUTER_SITE_URL
OPENROUTER_APP_NAME

# WhatsApp Cloud API (Opcional en local)
WHATSAPP_TOKEN=
WHATSAPP_PHONE_NUMBER_ID=
WHATSAPP_VERIFY_TOKEN=valhia_verify_token

# Telegram Bot API (Opcional en local)
TELEGRAM_BOT_TOKEN=
TELEGRAM_WEBHOOK_SECRET=

# Google Calendar (Opcional en local -> usa MockCalendarProvider si está vacío)
GOOGLE_CALENDAR_ID=
GOOGLE_SERVICE_ACCOUNT_JSON=
```

---

## 7. Estrategia de Despliegue (Servidor Propio)

- **Contenedor único (`Dockerfile` + `docker-compose.yml`):**
  - Construye la aplicación Reflex en modo producción (`reflex export` / `reflex run --env prod`).
  - Monta el volumen `./data:/app/data` para persistir `comanda.db` y permitir editar `carta.md` en caliente sin reconstruir la imagen.
  - Expone los puertos internos de Reflex (frontend y backend/API) detrás del proxy inverso del servidor (Traefik, Nginx Proxy Manager o Cloudflare Tunnel) con certificado HTTPS en el subdominio de `valhia` (ej. `https://comanda.valhia.<ext>`).