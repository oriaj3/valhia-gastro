# 06 - Plan de Implementación por Fases (SDD) — `valhia-comanda`

Este documento es la hoja de ruta para construir el proyecto siguiendo **Spec-Driven Development (SDD)**.

## Reglas de Ejecución para el Agente
1. Ejecuta **estrictamente una fase por iteración**. Nunca avances a la siguiente fase sin confirmación del usuario.
2. Antes de escribir código en cada fase, presenta una lista breve de los archivos que vas a crear o modificar.
3. Al terminar una fase, ejecuta los comandos de verificación indicados en su **Definition of Done (DoD)** y marca las casillas completadas (`[x]`).
4. Recuerda la regla crítica de `AGENTS.md`: **nunca importes `reflex` dentro de `core/`**.

---

## Fase 1: Skeleton, Base de Datos (SQLite WAL), Carta y Seed
**Referencias:** `AGENTS.md`, `02-ARCHITECTURE.md` (secciones 2, 3, 4A, 6), `04-AI-AGENT-SPEC.md` (sección 3).

### Tareas
- [x] Inicializar estructura de carpetas (`core/`, `valhia_comanda/`, `data/`, `tests/`) y archivos base (`pyproject.toml`, `rxconfig.py`, `.gitignore`, `.env.example` incluyendo variables de OpenRouter: `LLM_BASE_URL`, `LLM_MODEL`, `LLM_INSIGHTS_MODEL`, `LLM_FALLBACK_MODELS`, `OPENROUTER_SITE_URL`, `OPENROUTER_APP_NAME`).
- [x] Implementar `core/config.py` con `pydantic-settings` cargando todas las variables de `.env`.
- [x] Crear `data/carta.md` completo (18-20 productos repartidos en `Pizzas`, `Entrantes`, `Bebidas` y `Postres`, incluyendo opciones sin gluten, veganas, sin lactosa y al menos 1 producto con `Disponible: No` para pruebas).
- [x] Implementar `core/providers/menu_provider.py` (`MenuItem`, interfaz `MenuProvider` y `MarkdownMenuProvider` con filtrado por categoría, alérgenos, ingredientes y precio máximo).
- [x] Implementar `core/db/database.py` (engine SQLite con *event listener* ejecutando `PRAGMA journal_mode=WAL;`, `PRAGMA busy_timeout=5000;`, `PRAGMA foreign_keys=ON;`).
- [x] Implementar todos los modelos SQLModel en `core/db/models.py` (`Order`, `Reservation`, `Alert`, `ConversationMessage`, `InsightReport`, `AdminUser`).
- [x] Implementar `core/services/auth_service.py` (hashing seguro de contraseñas y validación de login) y `core/db/seed.py` (usuario admin demo, pedidos de ejemplo en varios estados, reservas, alertas y conversaciones realistas para probar Insights).
- [x] Crear `tests/conftest.py` (BD SQLite en memoria) y `tests/test_menu_provider.py`.

### Definition of Done (Fase 1)
- `pytest tests/test_menu_provider.py` pasa al 100%.
- Ejecutar `python -m core.db.seed` crea `data/comanda.db` en modo WAL y carga datos semilla de forma idempotente (puede ejecutarse dos veces sin duplicar el usuario admin).

---

## Fase 2: Servicios de Dominio y Google Calendar
**Referencias:** `02-ARCHITECTURE.md` (secciones 4B, 5), `03-API-AND-WEBHOOKS.md` (secciones 6, 7, 8).

### Tareas
- [x] Implementar `core/providers/calendar_provider.py` (`CalendarProvider` ABC, `GoogleCalendarProvider` con Service Account y `MockCalendarProvider` automático cuando no hay credenciales en `.env`).
- [x] Implementar `core/services/prep_time_service.py` (cálculo dinámico de tiempo de preparación basado en pedidos activos `confirmed`/`preparing` de los últimos 45 minutos).
- [x] Implementar `core/services/alert_service.py` (crear alerta, listar alertas, contar no leídas, marcar como leída y marcar todas como leídas).
- [x] Implementar `core/services/order_service.py`:
  - Creación de pedidos `draft` validando productos y recalculando `total_amount` desde `MenuProvider`.
  - Confirmación (`draft` -> `confirmed`) recalculando tiempo estimado (idempotente).
  - Transiciones de estado (`confirmed` -> `preparing` -> `ready` -> `delivered`, y `cancelled` generando alerta si ya estaba confirmado/preparando).
  - Gancho para disparar aviso automático al cliente cuando pasa a `ready`.
- [x] Implementar `core/services/reservation_service.py`:
  - Comprobación de horario (`13:00-16:00` y `19:30-23:30`) y disponibilidad (`CalendarProvider` + SQLite frente a `RESTAURANT_MAX_TABLES_PER_SLOT`).
  - Crear, modificar y cancelar reservas sincronizando con `CalendarProvider` y generando alertas automáticas en `alerts` al modificar o cancelar.
- [x] Crear tests unitarios: `tests/test_prep_time.py`, `tests/test_order_service.py` y `tests/test_reservation_service.py`.

### Definition of Done (Fase 2)
- `pytest` pasa al 100% en todos los tests de Fase 1 y Fase 2.
- Modificar o cancelar una reserva actualiza el `MockCalendarProvider` y crea automáticamente una alerta no leída en SQLite.

---

## Fase 3: Motor de IA (OpenRouter + Tool Calling) e Insights
**Referencias:** `04-AI-AGENT-SPEC.md` (completo).

### Tareas
- [x] Implementar `core/ai/prompts.py` con el `SYSTEM_PROMPT` dinámico (inyectando fecha/hora en `Europe/Madrid`, nombre del restaurante, horarios, reglas de alérgenos, recomendaciones por presupuesto, *upselling* natural y confirmación por botón).
- [x] Implementar `core/ai/tools.py` con las 10 herramientas y sus esquemas Pydantic estrictos:
  - `get_menu_items`, `get_estimated_prep_time`
  - `create_draft_order`, `get_my_orders`, `cancel_my_order`
  - `check_table_availability`, `create_reservation`, `get_my_reservations`, `modify_reservation`, `cancel_reservation`
  - Inyección segura de `user_id` y `channel` desde el contexto (nunca desde el LLM) y captura de `ValidationError` devolviendo `{"ok": false, "error": "..."}`.
- [x] Implementar `core/ai/agent.py` usando `AsyncOpenAI` apuntando a OpenRouter (`base_url`, `default_headers`, `extra_body={"models": [...]}` para fallback automático, timeout 30s, ventana de 12 mensajes, máximo 5 iteraciones de *tool calling* y adjuntado automático de botones al detectar `requires_button_confirmation`).
- [x] Implementar `core/services/insights_service.py` (lectura de últimos mensajes en `conversation_messages`, llamada a OpenRouter con `LLM_INSIGHTS_MODEL` + fallback y persistencia en `insight_reports`).
- [x] Crear `tests/test_ai_tools.py` cubriendo los 6 escenarios de verificación definidos en `04-AI-AGENT-SPEC.md`.

### Definition of Done (Fase 3)
- `pytest tests/test_ai_tools.py` pasa al 100% (con mocks de OpenRouter, sin consumir red en tests).
- Se verifica que un cliente A no puede modificar ni cancelar reservas/pedidos de un cliente B.

---

## Fase 4: Adaptadores de Canal y Webhooks (WhatsApp, Telegram, Simulador)
**Referencias:** `03-API-AND-WEBHOOKS.md` (completo).

### Tareas
- [x] Implementar `core/providers/channels/base.py` (`ButtonOption`, `IncomingMessage`, `OutgoingMessage`, `ChannelAdapter` ABC).
- [x] Implementar `core/providers/channels/whatsapp.py` (`httpx` asíncrono para `send_text` y `send_buttons`, modo *log/mock* si faltan credenciales).
- [x] Implementar `core/providers/channels/telegram.py` (`httpx` asíncrono para `send_text`, `send_buttons` con `inline_keyboard` y `answer_callback_query`).
- [x] Implementar `core/providers/channels/simulator.py` (persiste mensajes salientes y avisos de *"Pedido Listo"* directamente en `conversation_messages`).
- [x] Implementar manejador determinista `handle_interactive_action` (`confirm_order:{id}`, `cancel_order:{id}`) y enrutador unificado de mensajes entrantes.
- [x] Conectar `order_service.mark_order_ready(order_id)` con el `ChannelAdapter` correspondiente para enviar el aviso automático al cliente.
- [x] Implementar `valhia_comanda/webhooks.py` con los endpoints FastAPI:
  - `GET /api/health`
  - `GET /webhook/whatsapp` y `POST /webhook/whatsapp`
  - `POST /webhook/telegram`
- [x] Montar los webhooks en `app.api` dentro de `valhia_comanda/valhia_comanda.py`.
- [x] Crear `tests/test_webhooks.py` usando `TestClient` de FastAPI (verificación Meta 200/403, payloads de texto y botón de WhatsApp y Telegram, manejo seguro devolviendo 200 ante eventos ignorados).

### Definition of Done (Fase 4)
- `pytest` pasa al 100% en toda la suite (Fases 1 a 4).
- `GET /api/health` responde `200 OK` con `database: "connected"` y el conteo real de productos de `data/carta.md`.

---

## Fase 5: Frontend Reflex — Parte 1 (Layout, Auth, Dashboard, Carta y Simulador)
**Referencias:** `AGENTS.md` (sección 3.3), `05-UI-SPEC.md` (secciones 1, 2, 3A, 3B, 3E, 3G, 4).

### Tareas
- [x] Configurar tema SaaS (`rx.theme`) y layout reutilizable en `valhia_comanda/components/layout.py` (Sidebar con navegación, Topbar con campana y contador de alertas no leídas).
- [x] Implementar `state/auth_state.py` y `pages/login.py` (validación contra `auth_service`, protección de rutas privadas).
- [x] Implementar `state/dashboard_state.py` y `pages/dashboard.py` (4 KPIs en vivo, Centro de Alertas con botones "Marcar como leída" / "Marcar todas", resumen de últimos pedidos y próximas reservas).
- [x] Implementar `state/menu_state.py` y `pages/menu.py` (banner informativo arquitectura TPV/`MenuProvider`, buscador, filtro por categoría, botón "Recargar carta" en caliente y tarjetas con ingredientes/alérgenos).
- [x] Implementar `state/simulator_state.py` y `pages/simulator.py`:
  - Interfaz de chat con burbujas, indicador de carga (`yield`), chips de prueba rápida, botón "Refrescar mensajes" y botón "Nueva conversación".
  - Renderizado real de botones interactivos (`Confirmar pedido` / `Cancelar`) invocando `handle_interactive_action`.

### Definition of Done (Fase 5)
- `reflex run` compila y arranca sin errores de React/Reflex ni advertencias de tipos reactivos.
- Se puede iniciar sesión en `/login`, ver el Dashboard con datos semilla, consultar `/carta` y completar una conversación de pedido con botón interactivo desde `/simulador`.

---

## Fase 6: Frontend Reflex — Parte 2 (Pedidos, Reservas e Insights)
**Referencias:** `05-UI-SPEC.md` (secciones 3C, 3D, 3F, 4).

### Tareas
- [x] Implementar `state/orders_state.py` y `pages/orders.py`:
  - Filtros por estado, tarjetas con canal, artículos, total y hora estimada de recogida.
  - Botones de transición (`Empezar a preparar` -> `Marcar como Listo (Avisar cliente)` -> `Marcar entregado`) usando `rx.match` y `rx.toast.success`.
- [x] Implementar `state/reservations_state.py` y `pages/reservations.py`:
  - Filtros (`Hoy`, `Próximas`, `Todas`) y por estado.
  - Indicador de sincronización con Google Calendar (`google_event_id` o modo mock) y acciones rápidas (`Completar`, `Cancelar`).
- [x] Implementar `state/insights_state.py` y `pages/insights.py`:
  - Selector de periodo, botón "Generar nuevo informe con IA" con estado de carga (`yield`), historial de informes guardados y renderizado limpio con `rx.markdown`.

### Definition of Done (Fase 6)
- Flujo E2E completo verificado manualmente en navegador:
  1. En `/simulador`, pedir 1 pizza y confirmar con el botón -> aparece en `/pedidos` como `confirmed`.
  2. En `/pedidos`, pasar a `preparing` y luego pulsar **"Marcar como Listo (Avisar cliente)"** -> volver a `/simulador` y comprobar que aparece el aviso automático.
  3. En `/simulador`, crear una reserva y luego modificarla o cancelarla -> comprobar actualización en `/reservas` y nueva alerta en la campana del Dashboard.
  4. En `/insights`, generar un informe nuevo con OpenRouter y verificar que se guarda y renderiza correctamente.

---

## Fase 7: Docker, Despliegue en Servidor y Documentación TFM
**Referencias:** Requisitos de entrega del TFM, `02-ARCHITECTURE.md` (sección 7).

### Tareas
- [x] Crear `Dockerfile` multi-stage optimizado para Reflex en modo producción y `docker-compose.yml` con volumen persistente `./data:/app/data` y archivo `.env`.
- [ ] Verificar arranque limpio con `docker compose up --build` (incluyendo ejecución automática de creación de tablas + seed si la BD está vacía). *(Pendiente de ejecutar en el servidor `ubuntu-dev` con Docker).*
- [x] Modificar `README.md` completo cumpliendo 100% los requisitos del TFM:
  - Descripción general del proyecto y valor comercial (arquitectura preparada para TPV).
  - Stack tecnológico utilizado (Python, Reflex, SQLite WAL, OpenRouter, WhatsApp/Telegram, Google Calendar).
  - Instalación y ejecución (local y con Docker Compose).
  - Estructura del proyecto.
  - Funcionalidades principales.
  - **Credenciales de prueba** (`usuario` y `contraseña` demo).
  - Espacios reservados listos para rellenar con: **URL de despliegue** (`https://comanda.valhia.<ext>`), **URL de Slides** y **URL del Vídeo**.
- [x] Ejecutar suite completa de `pytest` y revisión final de archivos sensibles (confirmar que `.env` y credenciales JSON de Google están en `.gitignore`).

### Definition of Done (Fase 7)
- `docker compose up -d --build` levanta la app accesible y funcional, manteniendo datos tras un `docker compose restart`.
- `pytest` pasa al 100%.
- `README.md` cubre todos los puntos exigidos en el enunciado del TFM.