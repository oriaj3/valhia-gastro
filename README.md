# 🍕 Valhia Comanda (`valhia-comanda`)

Aplicación web de gestión para restaurantes y pizzerías conectada a un **asistente conversacional con Inteligencia Artificial** en **WhatsApp, Telegram y Simulador Web**. Permite resolver dudas sobre la carta, recomendar platos según alérgenos y presupuesto, tomar pedidos para recoger con confirmación mediante botones interactivos, gestionar reservas sincronizadas con **Google Calendar** y extraer **Insights de negocio con IA**.

> **Trabajo de Fin de Máster — Desarrollo con IA**  
> Metodología aplicada: **Spec-Driven Development (SDD)** (ver `AGENTS.md` y la carpeta `/docs/`).

---

## 🔗 Enlaces del Proyecto (Entrega TFM)

| Recurso | Enlace |
| :--- | :--- |
| 🌐 **Aplicación Desplegada (Demo en vivo)** | `https://comanda.valhia.<ext>` *(completar antes de la entrega)* |
| 📽️ **Presentación (Slides)** | `[Añadir enlace público a las Slides]` |
| 🎥 **Vídeo Explicativo y Demostración** | `[Añadir enlace público al Vídeo]` |

### 🔑 Credenciales de Prueba (Panel de Administración)

Para acceder al panel de gestión y al **Simulador de Bot** en la URL desplegada (precargado con datos semilla realistas de **Pizzería Valhia**):

* **Usuario:** `admin`
* **Contraseña:** `valhia-demo-2026`

> 💡 **Consejo para la evaluación:** Una vez iniciada la sesión, entra en la pestaña **Simulador de Bot** (`/simulador`). Incluye botones de prueba rápida (*chips*) para probar en segundos las recomendaciones por alérgenos/presupuesto, el pedido con confirmación interactiva, el aviso de *"Pedido Listo"* y la gestión de reservas con alertas, sin necesidad de configurar cuentas externas de WhatsApp o Telegram.

---

## 1. Descripción General del Proyecto

En la hostelería diaria, atender llamadas y mensajes para resolver dudas de ingredientes/alérgenos, anotar pedidos para recoger y gestionar reservas consume tiempo crítico del personal de sala y cocina.

**Valhia Comanda** resuelve este problema unificando dos piezas en una sola aplicación **100% Python**:

1. **Un agente conversacional con IA (Tool Calling):** Atiende a los clientes por WhatsApp, Telegram o desde el simulador web en lenguaje natural, ejecutando acciones reales contra la base de datos y Google Calendar sin alucinar precios ni disponibilidad.
2. **Un panel de administración moderno (SaaS):** Permite al equipo gestionar pedidos entrantes, disparar avisos automáticos al cliente cuando su pedido sale del horno, revisar reservas, recibir alertas de cancelaciones o cambios autónomos y generar informes analíticos de negocio con IA.

### Arquitectura preparada para comercialización e integración con TPV
El proyecto ha sido diseñado desde el inicio con visión de producto real mediante el patrón adaptador **`MenuProvider`**. En este MVP la carta se alimenta de un archivo Markdown estructurado (`data/carta.md`), lo que permite conectar en el futuro un proveedor directo al **software de TPV del local** (`PosMenuProvider`) para consultar productos, ingredientes y alérgenos sin modificar el agente de IA ni la interfaz web.

---

## 2. Stack Tecnológico Utilizado

| Capa | Tecnología | Motivo de elección |
| :--- | :--- | :--- |
| **Lenguaje** | Python 3.11+ | Ecosistema unificado para backend, IA, automatización y frontend. |
| **Frontend y Servidor** | **Reflex** (React + Radix UI) | Interfaz SaaS moderna escrita 100% en Python con estado reactivo. |
| **API y Webhooks** | **FastAPI** (sobre `app.api` de Reflex) | Exposición directa de `/webhook/whatsapp`, `/webhook/telegram` y `/api/health` en el mismo proceso. |
| **Base de Datos** | **SQLite** (Modo `WAL` + `busy_timeout=5000`) | Ligera, sin mantenimiento y segura ante escrituras concurrentes entre webhooks y panel. |
| **ORM y Validación** | **SQLModel** + Pydantic v2 + `pydantic-settings` | Esquemas tipados compartidos entre BD, servicios y validación estricta de *tools* del LLM. |
| **Motor de IA** | **OpenRouter** (SDK `openai` asíncrono) | Acceso a modelos rápidos con *Function Calling* y **fallback automático** (`models` routing) para alta disponibilidad. |
| **Mensajería** | WhatsApp Cloud API + Telegram Bot API (`httpx`) | Soporte multicanal unificado con texto y botones interactivos nativos. |
| **Calendario** | **Google Calendar API** (Service Account) | Sincronización de reservas en tiempo real (con `MockCalendarProvider` automático en local/tests). |
| **Testing** | `pytest` + `pytest-asyncio` | Pruebas unitarias desacopladas del frontend (núcleo `core/` libre de dependencias UI). |
| **Despliegue** | **Docker** + **Docker Compose** | Contenedor único autoalojado con volumen persistente (`./data`) detrás de proxy inverso HTTPS. |

---

## 3. Funcionalidades Principales

### 🤖 Asistente Conversacional con IA (WhatsApp, Telegram y Simulador)
* **Consultas precisas sobre la carta:** Responde dudas sobre ingredientes, precios y alérgenos consultando el `MenuProvider` activo, sin inventar platos ni ofrecer productos marcados como agotados.
* **Recomendaciones inteligentes:** Filtra por ingredientes deseados, excluye alérgenos indicados por el cliente (celíacos, intolerancia a la lactosa, etc.) y propone menús ajustados a un presupuesto cerrado.
* **Pedidos en lenguaje natural + *Upselling*:** Recoge el pedido hablando de forma natural, sugiere brevemente bebidas, entrantes o postres antes de cerrar y calcula el total exacto en servidor.
* **Cálculo dinámico del tiempo de espera:** Estima automáticamente los minutos de preparación y hora de recogida analizando la carga de pedidos activos de los últimos 45 minutos.
* **Confirmación determinista con botones interactivos:** Genera un borrador (`draft`) y envía botones nativos (`Confirmar pedido` / `Cancelar`) en WhatsApp, Telegram y Simulador antes de confirmar el pedido en cocina.
* **Reservas en Google Calendar:** Comprueba horarios de apertura y disponibilidad de mesas, creando el evento directamente en el calendario del local.
* **Modificación y cancelación autónoma con alertas:** El cliente puede modificar o cancelar sus reservas o pedidos desde el chat; el sistema actualiza SQLite y Google Calendar y dispara automáticamente una **alerta no leída** en el panel del restaurante.

### 🖥️ Panel de Administración Web (Reflex)
* **Dashboard y Centro de Alertas (`/`):** KPIs en tiempo real (pedidos activos, facturación estimada, reservas de hoy, tiempo de espera actual) y centro de notificaciones para cambios o cancelaciones autónomas.
* **Gestión de Pedidos y Aviso Automático (`/pedidos`):** Flujo operativo (`Confirmado` → `En preparación` → `Listo` → `Entregado`). Al marcar un pedido como **Listo**, el sistema envía automáticamente un mensaje al cliente por su canal avisándole de que ya puede pasar a recogerlo.
* **Agenda de Reservas (`/reservas`):** Filtros por fecha y estado con indicador de sincronización con Google Calendar.
* **Visor de Carta Activa (`/carta`):** Muestra ingredientes, precios, alérgenos y disponibilidad cargados desde `MenuProvider` con recarga en caliente sin reiniciar la app.
* **Insights de Negocio con IA (`/insights`):** Analiza las conversaciones almacenadas y genera informes estructurados en Markdown (productos demandados fuera de carta, dudas frecuentes, patrones horarios y recomendaciones accionables).
* **Simulador de Bot integrado (`/simulador`):** Chat en vivo con botones interactivos reales y recepción en directo del aviso de *"Pedido Listo"*.

---

## 4. Estructura del Proyecto

```text
valhia-comanda/
├── AGENTS.md                         # Reglas de arquitectura y SDD para agentes de código
├── README.md                         # Documentación general del proyecto
├── rxconfig.py                       # Configuración de Reflex
├── pyproject.toml                    # Dependencias y configuración de pytest
├── Dockerfile                        # Imagen de producción multi-stage
├── docker-compose.yml                # Orquestación con volumen persistente
├── .env.example                      # Plantilla de variables de entorno
├── data/
│   ├── carta.md                      # Carta estructurada en Markdown (MVP)
│   └── comanda.db                    # Base de datos SQLite en modo WAL
├── docs/                             # Especificaciones completas (SDD)
│   ├── 01-PRD.md                     # Requisitos de producto y alcance MVP
│   ├── 02-ARCHITECTURE.md            # Arquitectura técnica y modelo de datos
│   ├── 03-API-AND-WEBHOOKS.md        # Contratos de webhooks y botones interactivos
│   ├── 04-AI-AGENT-SPEC.md           # OpenRouter, System Prompt, Tools e Insights
│   ├── 05-UI-SPEC.md                 # Especificación de vistas y UX en Reflex
│   └── 06-TASKS.md                   # Plan de implementación por fases
├── core/                             # Lógica de negocio 100% Python puro (sin Reflex)
│   ├── config.py                     # Configuración tipada (.env)
│   ├── db/                           # Conexión SQLite WAL, modelos SQLModel y seed
│   ├── providers/                    # MenuProvider, CalendarProvider y ChannelAdapters
│   ├── services/                     # Pedidos, tiempos, reservas, alertas, auth e insights
│   └── ai/                           # Agente OpenRouter, prompts y definición de tools
├── valhia_comanda/                   # Aplicación Reflex (UI + Webhooks FastAPI)
│   ├── valhia_comanda.py             # Punto de entrada Reflex + montaje de app.api
│   ├── webhooks.py                   # /api/health, /webhook/whatsapp, /webhook/telegram
│   ├── components/                   # Layout, sidebar, topbar y badges
│   ├── state/                        # Estados reactivos (rx.State)
│   └── pages/                        # Vistas: login, dashboard, orders, reservations, menu, insights, simulator
└── tests/                            # Suite automatizada con pytest
    ├── conftest.py
    ├── test_menu_provider.py
    ├── test_prep_time.py
    ├── test_order_service.py
    ├── test_reservation_service.py
    ├── test_ai_tools.py
    └── test_webhooks.py
```

---

## 5. Instalación y Ejecución

### Requisitos Previos
* **Python 3.11+** (para ejecución local) o **Docker + Docker Compose** (recomendado para despliegue).
* Una clave API de **OpenRouter** (`LLM_API_KEY`).
* *(Opcionales)* Credenciales de WhatsApp Cloud API, Telegram Bot API y/o Google Calendar Service Account. Si se dejan vacías, la aplicación funciona completamente con el **Simulador Web** y el **Mock de Google Calendar**.

### Paso 1: Clonar el repositorio y configurar variables de entorno

```bash
git clone https://github.com/<tu-usuario>/valhia-comanda.git
cd valhia-comanda
cp .env.example .env
```

Edita `.env` y configura al menos tu clave de OpenRouter:

```env
# OpenRouter (obligatorio para el agente de IA e Insights)
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=sk-or-v1-...
LLM_MODEL=<slug-modelo-principal-openrouter>
LLM_INSIGHTS_MODEL=<slug-modelo-insights-openrouter>
LLM_FALLBACK_MODELS=<slug-respaldo-1>,<slug-respaldo-2>
OPENROUTER_SITE_URL=https://comanda.valhia.<ext>
OPENROUTER_APP_NAME="Valhia Comanda"
```

---

### Opción A: Ejecución con Docker Compose (Recomendado)

Levanta la aplicación completa en modo producción persistiendo la base de datos y la carta en `./data/`:

```bash
docker compose up -d --build
```

Para comprobar el estado del servicio y la conexión a SQLite:

```bash
curl http://localhost:8000/api/health
```

Para ver los logs en tiempo real:

```bash
docker compose logs -f
```

---

### Opción B: Ejecución en Local (Desarrollo)

1. **Crear entorno virtual e instalar dependencias:**
   ```bash
   python -m venv .venv
   source .venv/bin/activate   # En Windows: .venv\Scripts\activate
   pip install -e ".[dev]"
   ```

2. **Inicializar la base de datos y cargar datos semilla:**
   ```bash
   python -m core.db.seed
   ```

3. **Ejecutar la aplicación Reflex:**
   ```bash
   reflex run
   ```
   * Panel web disponible en: `http://localhost:3000`
   * Backend / Webhooks FastAPI disponibles en: `http://localhost:8000`

---

### Ejecución de Tests

Toda la lógica de negocio, cálculo de tiempos, herramientas de IA y endpoints de webhooks está cubierta con `pytest`:

```bash
pytest -v
```

---

## 6. Configuración de Webhooks (Opcional — Producción)

Para conectar WhatsApp y/o Telegram reales tras desplegar la aplicación bajo HTTPS (por ejemplo, `https://comanda.valhia.<ext>`):

* **WhatsApp Cloud API (Meta for Developers):**
  * Callback URL: `https://comanda.valhia.<ext>/webhook/whatsapp`
  * Verify Token: el valor configurado en `WHATSAPP_VERIFY_TOKEN` en tu `.env`.
  * Suscribir al campo `messages`.
* **Telegram Bot API:**
  ```bash
  curl -X POST "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook" \
       -d "url=https://comanda.valhia.<ext>/webhook/telegram"
  ```

---

## 7. Documentación Adicional (SDD)

Toda la especificación de ingeniería previa al desarrollo se encuentra versionada en el repositorio:

* `AGENTS.md` — Reglas estrictas de arquitectura y convenciones.
* `docs/01-PRD.md` — Visión de producto, roles y alcance del MVP.
* `docs/02-ARCHITECTURE.md` — Esquema SQLite WAL, proveedores desacoplados y despliegue.
* `docs/03-API-AND-WEBHOOKS.md` — Contratos HTTP, payloads de Meta/Telegram y botones interactivos.
* `docs/04-AI-AGENT-SPEC.md` — OpenRouter, *fallback routing*, formato de `carta.md` y catálogo de 10 *tools*.
* `docs/05-UI-SPEC.md` — Diseño visual SaaS y mapa de pantallas en Reflex.
* `docs/06-TASKS.md` — Plan de implementación dividido en 7 fases verificables.