# 🍕 Valhia Comanda (`valhia-comanda`)

Aplicación web de gestión para restaurantes y pizzerías conectada a un **asistente conversacional con Inteligencia Artificial** en **WhatsApp, Telegram y Simulador Web**. Configurada inicialmente con la carta real de **Botánico** (`86` productos en `9` categorías), permite resolver dudas sobre ingredientes y alérgenos, recomendar platos por presupuesto, tomar pedidos para recoger con confirmación mediante botones interactivos, gestionar reservas sincronizadas con **Google Calendar** y extraer **Insights de negocio con IA**.

> **Trabajo de Fin de Máster — Desarrollo con IA**  
> Metodología aplicada: **Spec-Driven Development (SDD)** (ver `AGENTS.md` y la carpeta `/docs/`).

---

## 🔗 Enlaces del Proyecto (Entrega TFM)

| Recurso | Enlace |
| :--- | :--- |
| 🌐 **Aplicación Desplegada (Demo en vivo)** | `https://comanda.valhia.<ext>` *(completar antes de la entrega)* |
| 📽️ **Presentación (Slides)** | https://docs.google.com/presentation/d/1cgkah7coAiObJo1O1HXdfLt6q9qABDMVt_cYsSYxjl8/edit?usp=drive_link |
| 🎥 **Vídeo Explicativo y Demostración** | https://drive.google.com/file/d/1Yc3NiU-rHmA9axCqLZxxab-2tK4ZfPJS/view?usp=drive_link |

### 🔑 Credenciales de Prueba (Panel de Administración)

Para acceder al panel de gestión y al **Simulador de Bot** en la URL desplegada (precargado de forma idempotente con datos semilla realistas de **Botánico**):

* **Usuario:** `admin`
* **Contraseña:** `valhia-demo-2026`

> 💡 **Consejo para la evaluación:** Una vez iniciada la sesión, entra en la pestaña **Simulador de Bot** (`/simulador`). Incluye botones de prueba rápida (*chips*) para probar en segundos las recomendaciones por alérgenos/presupuesto, el pedido con confirmación interactiva, el aviso de *"Pedido Listo"* y la gestión de reservas con alertas, sin necesidad de configurar cuentas externas de WhatsApp o Telegram.

---

## 1. Descripción General del Proyecto

En la hostelería diaria, atender llamadas y mensajes para resolver dudas de ingredientes/alérgenos, anotar pedidos para recoger y gestionar reservas consume tiempo crítico del personal de sala y cocina.

**Valhia Comanda** resuelve este problema unificando dos piezas en una sola aplicación **100% Python**:

1. **Un agente conversacional con IA (Tool Calling):** Atiende a los clientes por WhatsApp, Telegram o desde el simulador web en lenguaje natural, ejecutando acciones reales contra SQLite y Google Calendar sin alucinar precios ni disponibilidad.
2. **Un panel de administración moderno (SaaS):** Permite al equipo gestionar pedidos entrantes, disparar avisos automáticos al cliente cuando su pedido sale del horno, revisar reservas, recibir alertas de cancelaciones o cambios autónomos y generar informes analíticos de negocio con IA.

### Arquitectura preparada para comercialización e integración con TPV
El proyecto ha sido diseñado desde el inicio con visión de producto real mediante el patrón adaptador **`MenuProvider`**. En este MVP la carta se alimenta de un archivo Markdown estructurado (`data/carta.md` con 86 productos de **Botánico**), lo que permite conectar en el futuro un proveedor directo al **software de TPV del local** (`PosMenuProvider`) para consultar productos, ingredientes y alérgenos sin modificar el agente de IA ni la interfaz web.

---

## 2. Stack Tecnológico Utilizado

| Capa | Tecnología | Motivo de elección |
| :--- | :--- | :--- |
| **Lenguaje** | Python 3.11+ (imagen Docker `python:3.12-slim`) | Ecosistema unificado para backend, IA, automatización y frontend. |
| **Frontend y Servidor** | **Reflex 0.11.0** (React + Radix UI + Granian ASGI) | Interfaz SaaS moderna 100% Python con modo producción en puerto único (`--single-port`). |
| **API y Webhooks** | **FastAPI** (montado vía `api_transformer`) | Exposición directa de `/api/health`, `/webhook/whatsapp` y `/webhook/telegram` en el mismo proceso y puerto. |
| **Base de Datos** | **SQLite** (Modo `WAL` + `busy_timeout=5000` + `foreign_keys=ON`) | Ligera, sin mantenimiento y segura ante escrituras concurrentes entre webhooks y panel. |
| **ORM y Validación** | **SQLModel** + Pydantic v2 + `pydantic-settings` | Esquemas tipados compartidos entre BD, servicios y validación estricta de *tools* del LLM. |
| **Motor de IA** | **OpenRouter** (`AsyncOpenAI` + *model routing* `extra_body.models`) | Acceso a modelos rápidos con *Function Calling* y fallback automático para alta disponibilidad. |
| **Mensajería** | WhatsApp Cloud API + Telegram Bot API (`httpx` asíncrono) | Soporte multicanal unificado con texto y botones interactivos nativos. |
| **Calendario** | **Google Calendar API** (Service Account) | Sincronización de reservas en tiempo real (con `MockCalendarProvider` automático en local/tests). |
| **Testing** | `pytest` + `pytest-asyncio` | Suite unitaria aislada del frontend (`core/` 100% Python puro sin importar `reflex`). |
| **Despliegue** | **Docker** + **Docker Compose** + **Cloudflare Tunnel** | Contenedor único autoalojado en servidor propio/TrueNAS con volumen persistente (`./data`). |

---

## 3. Funcionalidades Principales

### 🤖 Asistente Conversacional con IA (WhatsApp, Telegram y Simulador)
* **Consultas precisas sobre la carta:** Responde dudas sobre ingredientes, precios y alérgenos consultando `MenuProvider`, sin inventar platos ni ofrecer productos marcados como agotados.
* **Recomendaciones inteligentes:** Filtra por ingredientes deseados, excluye alérgenos indicados por el cliente (celíacos, intolerancia a la lactosa, etc.) y propone menús ajustados a un presupuesto cerrado.
* **Pedidos en lenguaje natural + *Upselling*:** Recoge el pedido hablando de forma natural, sugiere brevemente bebidas, entrantes o postres antes de cerrar y calcula el total exacto en servidor.
* **Cálculo dinámico del tiempo de espera:** Estima automáticamente los minutos de preparación y hora de recogida analizando la carga de pedidos activos (`confirmed`/`preparing`) de los últimos 45 minutos.
* **Confirmación determinista con botones interactivos:** Genera un borrador (`draft`) y envía botones nativos (`Confirmar pedido` / `Cancelar`) en WhatsApp, Telegram y Simulador antes de confirmar el pedido en cocina.
* **Reservas en Google Calendar:** Comprueba horarios de apertura (`13:00–16:00` y `19:30–23:30`) y disponibilidad de mesas (deduplicando eventos sincronizados), creando el evento directamente en el calendario del local.
* **Modificación y cancelación autónoma con alertas:** El cliente puede modificar o cancelar sus reservas o pedidos desde el chat; el sistema actualiza SQLite y Google Calendar y dispara automáticamente una **alerta no leída** en el panel del restaurante.

### 🖥️ Panel de Administración Web (Reflex)
* **Dashboard y Centro de Alertas (`/`):** 4 KPIs en tiempo real (pedidos activos hoy, facturación hoy, reservas hoy, espera estimada) y centro de notificaciones con marcado individual/global.
* **Gestión de Pedidos y Aviso Automático (`/pedidos`):** Flujo operativo (`Confirmado` → `En preparación` → `Listo` → `Entregado`) con bloqueo anti-doble clic. Al marcar un pedido como **Listo**, `notify_order_ready` envía automáticamente el aviso al cliente por su canal de origen.
* **Agenda de Reservas (`/reservas`):** Filtros por fecha (`Hoy`, `Próximas`, `Todas`) y estado, con indicador de sincronización (`Google Calendar` vs `Mock Calendar`).
* **Visor de Carta Activa (`/carta`):** Muestra los 86 productos de **Botánico** cargados desde `MarkdownMenuProvider` con buscador, filtro por categoría y recarga en caliente sin reiniciar el contenedor.
* **Insights de Negocio con IA (`/insights`):** Analiza conversaciones recientes con `LLM_INSIGHTS_MODEL` y genera informes estructurados en Markdown guardados en `insight_reports`.
* **Simulador de Bot integrado (`/simulador`):** Chat en vivo con chips de prueba rápida, botones interactivos reales y recepción en directo del aviso de *"Pedido Listo"*.

---

## 4. Estructura del Proyecto

```text
valhia-comanda/
├── AGENTS.md                         # Reglas de arquitectura y metodología SDD
├── README.md                         # Documentación general del proyecto
├── rxconfig.py                       # Configuración de Reflex (API_URL, CORS, RadixThemesPlugin)
├── pyproject.toml                    # Dependencias y configuración de pytest
├── Dockerfile                        # Imagen de producción (python:3.12-slim + bundle Reflex)
├── .dockerignore                     # Exclusión de secretos, tests y artefactos locales
├── .woodpecker.yml                   # Pipeline CI/CD (test + deploy en ubuntu-dev)
├── entrypoint.sh                     # Seed idempotente + Reflex prod --single-port (1 worker)
├── docker-compose.yml                # Orquestación con volumen persistente ./data
├── .env.example                      # Plantilla completa de variables de entorno
├── data/
│   ├── carta.md                      # Carta estructurada en Markdown de Botánico (86 productos)
│   └── comanda.db                    # Base de datos SQLite en modo WAL (generada en runtime)
├── docs/                             # Especificaciones completas (SDD)
│   ├── 01-PRD.md                     # Requisitos de producto y alcance MVP
│   ├── 02-ARCHITECTURE.md            # Arquitectura técnica y modelo de datos
│   ├── 03-API-AND-WEBHOOKS.md        # Contratos de webhooks y botones interactivos
│   ├── 04-AI-AGENT-SPEC.md           # OpenRouter, System Prompt, Tools e Insights
│   ├── 05-UI-SPEC.md                 # Especificación de vistas y UX en Reflex
│   ├── 06-TASKS.md                   # Plan de implementación dividido en 7 fases
│   └── 07-SECURITY-AND-PRIVACY.md    # Arquitectura Zero-Trust, Anti-IDOR y privacidad
├── core/                             # Lógica de negocio 100% Python puro (sin Reflex)
│   ├── config.py                     # Configuración tipada con pydantic-settings
│   ├── db/                           # Conexión SQLite WAL, modelos SQLModel y seed
│   ├── providers/                    # MenuProvider, CalendarProvider y ChannelAdapters
│   ├── services/                     # Pedidos, tiempos, reservas, alertas, auth, insights y router
│   └── ai/                           # Agente OpenRouter, prompts y definición de 10 tools
├── valhia_comanda/                   # Aplicación Reflex (UI + Webhooks FastAPI)
│   ├── valhia_comanda.py             # Punto de entrada Reflex + api_transformer FastAPI
│   ├── webhooks.py                   # /api/health, /webhook/whatsapp, /webhook/telegram
│   ├── components/                   # Layout SaaS, sidebar, topbar y campana de alertas
│   ├── state/                        # Estados reactivos (Auth, Dashboard, Orders, Reservations, Menu, Insights, Simulator)
│   └── pages/                        # Vistas: login, dashboard, orders, reservations, menu, insights, simulator
└── tests/                            # Suite automatizada con pytest
    ├── conftest.py
    ├── test_menu_provider.py
    ├── test_prep_time.py
    ├── test_orders.py
    ├── test_reservations.py
    ├── test_ai_tools.py
    ├── test_bot_security.py
    └── test_webhooks.py
```

---

## 5. Variables de Entorno (`.env`)

Copia la plantilla antes de arrancar:

```bash
cp .env.example .env
```

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Entorno (`development` o `production`). |
| `APP_TIMEZONE` | `Europe/Madrid` | Zona horaria para horarios, reservas y recogidas. |
| `API_URL` | `http://localhost:8085` | URL pública base (en producción HTTPS ej. `https://comanda.valhia.<ext>`, sin barra final) usada por Reflex para WebSockets `wss://.../_event`. |
| `HOST_PORT` | `8085` | Puerto del host publicado en `docker-compose.yml` hacia el puerto `8000` del contenedor (evita conflicto con Woodpecker CI en `8000`). |
| `DATABASE_URL` | `sqlite:///data/comanda.db` | Cadena de conexión SQLite en modo WAL. |
| `MENU_FILE_PATH` | `data/carta.md` | Ruta al archivo Markdown de la carta. |
| `ADMIN_DEFAULT_USER` | `admin` | Usuario administrador creado por el seed. |
| `ADMIN_DEFAULT_PASSWORD` | `valhia-demo-2026` | Contraseña inicial del administrador creado por el seed. |
| `RESTAURANT_NAME` | `"Botánico"` | Nombre comercial inyectado en UI y prompts del agente. |
| `RESTAURANT_MAX_TABLES_PER_SLOT` | `10` | Capacidad máxima de mesas solapadas por franja. |
| `BASE_PREP_MINUTES` / `MINUTES_PER_ACTIVE_ORDER` / `MINUTES_PER_ITEM` / `MAX_PREP_MINUTES` | `15` / `4` / `2` / `60` | Parámetros de cálculo dinámico de espera. |
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1` | Endpoint compatible con OpenAI de OpenRouter. |
| `LLM_API_KEY` | *(obligatorio para IA)* | Clave API de OpenRouter (`sk-or-v1-...`). |
| `LLM_MODEL` | `nvidia/nemotron-3.5-lightning:free` | Modelo principal de baja latencia con *Tool Calling*. |
| `LLM_INSIGHTS_MODEL` | `nvidia/nemotron-3-ultra-550b-a55b:free` | Modelo analítico para generar informes en `/insights`. |
| `LLM_FALLBACK_MODELS` | *(lista separada por comas)* | Slugs de respaldo para *model routing* automático en OpenRouter. |
| `OPENROUTER_SITE_URL` / `OPENROUTER_APP_NAME` | `https://comanda.valhia.es` / `"Valhia Comanda"` | Cabeceras recomendadas por OpenRouter. |
| `WHATSAPP_TOKEN` / `WHATSAPP_PHONE_NUMBER_ID` / `WHATSAPP_VERIFY_TOKEN` | `""` / `""` / `valhia_verify_token` | Credenciales de WhatsApp Cloud API (si están vacías usa modo *log/mock*). |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_WEBHOOK_SECRET` | `""` / `""` | Token de BotFather y secreto opcional para validar `X-Telegram-Bot-Api-Secret-Token`. |
| `GOOGLE_CALENDAR_ID` / `GOOGLE_SERVICE_ACCOUNT_JSON` | `""` / `""` | ID de calendario y ruta/JSON de Service Account (si están vacíos usa `MockCalendarProvider`). |

---

## 6. Instalación y Ejecución

### Opción A: Ejecución con Docker Compose (Producción — Puerto único `8000`)

El contenedor ejecuta `python -m core.db.seed` de forma idempotente al arrancar y levanta **Reflex 0.11.0 en modo producción (`--single-port`, `GRANIAN_WORKERS=1`)** sirviendo frontend, WebSockets y endpoints FastAPI desde el mismo puerto `8000`:

```bash
cp .env.example .env
# Edita .env con tu LLM_API_KEY y tu API_URL pública
docker compose up -d --build
```

Comprueba salud y logs:

```bash
curl http://localhost:8085/api/health
docker compose logs -f
```

### Despliegue en Ubuntu Server (`ubuntu-dev`) detrás de Cloudflare Tunnel

Para publicar **Valhia Comanda** de forma segura en HTTPS (por ejemplo, `https://comanda.valhia.<ext>`) en un servidor **Ubuntu Server** (donde el puerto `8000` puede estar ocupado por Woodpecker CI) usando **Cloudflare Tunnel**:

1. **Prepara `/apps/valhia-comanda` y `.env` antes del build:**
   - Define `APP_ENV=production`, `HOST_PORT=8085` y `API_URL=https://comanda.valhia.<ext>` (sin barra `/` final).
   - **Importante (WebSockets):** Reflex inserta `API_URL` dentro del bundle estático de JavaScript durante `docker build`. Si cambias `API_URL` en `.env`, debes reconstruir la imagen con:
     ```bash
     docker compose up -d --build
     ```
2. **Permisos y contenido inicial de `data/`:**
   - SQLite en modo **WAL** crea `comanda.db`, `comanda.db-wal` y `comanda.db-shm` dentro de `data/` (o `/apps/valhia-comanda/data` en despliegues con Woodpecker). Asegúrate de que la carpeta montada en `/app/data` tiene permisos de escritura y contiene `carta.md`.
3. **Un único Public Hostname en Cloudflare Tunnel:**
   - No necesitas configurar rutas separadas para frontend, WebSockets o webhooks: crea **un único Public Hostname** (`comanda.valhia.<ext>`) apuntando a:
     `http://<IP_SERVIDOR>:<HOST_PORT>` (ej. `http://192.168.18.245:8085`)
   - Cloudflare Tunnel enruta automáticamente por ese mismo origen las páginas SPA (`/`), los WebSockets de Reflex (`wss://comanda.valhia.<ext>/_event`) y los webhooks de FastAPI (`/api/health`, `/webhook/whatsapp`, `/webhook/telegram`).
4. **Sesión en memoria (1 worker) y CI/CD con Woodpecker:**
   - El contenedor fija `GRANIAN_WORKERS=1` porque no se utiliza Redis; esto garantiza que la sesión de administrador y el estado reactivo de Reflex sean siempre consistentes sin infraestructura adicional.
   - El repositorio incluye `.woodpecker.yml` para ejecutar `pytest -v` y redesplegar automáticamente el contenedor en `main` usando `/apps/valhia-comanda/.env` y `/apps/valhia-comanda/data:/app/data`.

---

### Opción B: Ejecución en Local (Desarrollo)

1. **Crear entorno virtual e instalar dependencias:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate   # En Windows: .venv\Scripts\activate
   pip install -e ".[dev]"
   ```

2. **Inicializar la base de datos SQLite WAL y cargar datos semilla:**
   ```bash
   python -m core.db.seed
   ```

3. **Ejecutar la aplicación Reflex en desarrollo:**
   ```bash
   reflex run
   ```
   * Panel web disponible en: `http://localhost:3000`
   * Backend y Webhooks FastAPI disponibles en: `http://localhost:8000`

### Ejecución de Tests (`pytest`)

Toda la lógica de dominio, cálculo dinámico de tiempos, herramientas de IA, adaptadores de canal y webhooks está cubierta sin necesidad de red ni navegador:

```bash
.venv/bin/pytest -v
```

---

## 7. Configuración de Webhooks (Opcional — Producción)

Una vez desplegada la aplicación bajo HTTPS en `https://comanda.valhia.<ext>`:

* **WhatsApp Cloud API (Meta for Developers):**
  * **Callback URL:** `https://comanda.valhia.<ext>/webhook/whatsapp`
  * **Verify Token:** el mismo valor configurado en `WHATSAPP_VERIFY_TOKEN` en `.env`.
  * Suscribir el campo `messages`.
* **Telegram Bot API:**
  ```bash
  curl -X POST "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook" \
       -d "url=https://comanda.valhia.<ext>/webhook/telegram" \
       -d "secret_token=<TELEGRAM_WEBHOOK_SECRET>"
  ```
  *(El parámetro `secret_token` es opcional; si configuras `TELEGRAM_WEBHOOK_SECRET` en `.env`, el endpoint validará automáticamente la cabecera `X-Telegram-Bot-Api-Secret-Token`).*

---

## 8. Seguridad y Privacidad (Zero-Trust & Anti-IDOR)

El asistente conversacional está protegido mediante una arquitectura **Zero-Trust y Anti-IDOR** en múltiples capas:

* **Aislamiento estricto en backend (`core/`):** Las herramientas de pedidos y reservas inyectan `user_id`, `channel` y `current_date` directamente desde el contexto autenticado en Python (`ToolContext`), filtrando siempre por usuario, canal y fecha actual (devolviendo `[]` si no hay pedidos hoy, sin *fallbacks* globales).
* **Validación estricta de esquemas:** Todos los parámetros de entrada de herramientas validan con Pydantic `ConfigDict(extra="forbid")`, rechazando inyecciones de `user_id`, `phone` o `channel` desde el LLM, y sin exponer métricas operativas (`active_orders`, `remaining_tables`).
* **Blindaje contra *prompt injection*:** El *system prompt* prohíbe explícitamente revelar métricas del negocio, datos de terceros/días anteriores o detalles técnicos internos (incluso ante suplantación de rol).
* **Verificación continua:** La suite `tests/test_bot_security.py` valida el aislamiento y las reglas de confidencialidad en cada ejecución.

Consulta todos los detalles técnicos en [docs/07-SECURITY-AND-PRIVACY.md](docs/07-SECURITY-AND-PRIVACY.md).

---

## 9. Documentación Adicional (SDD)

Toda la especificación de ingeniería previa al desarrollo se encuentra versionada en el repositorio:

* [AGENTS.md](AGENTS.md) — Reglas estrictas de arquitectura y convenciones.
* [docs/01-PRD.md](docs/01-PRD.md) — Visión de producto, roles y alcance del MVP.
* [docs/02-ARCHITECTURE.md](docs/02-ARCHITECTURE.md) — Esquema SQLite WAL, proveedores desacoplados y despliegue.
* [docs/03-API-AND-WEBHOOKS.md](docs/03-API-AND-WEBHOOKS.md) — Contratos HTTP, payloads de Meta/Telegram y botones interactivos.
* [docs/04-AI-AGENT-SPEC.md](docs/04-AI-AGENT-SPEC.md) — OpenRouter, *model routing*, formato de `carta.md` y catálogo de 10 *tools*.
* [docs/05-UI-SPEC.md](docs/05-UI-SPEC.md) — Diseño visual SaaS y mapa de pantallas en Reflex.
* [docs/06-TASKS.md](docs/06-TASKS.md) — Plan de implementación dividido en 7 fases verificables.
* [docs/07-SECURITY-AND-PRIVACY.md](docs/07-SECURITY-AND-PRIVACY.md) — Arquitectura de seguridad Zero-Trust, Anti-IDOR y privacidad.
