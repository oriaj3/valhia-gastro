<!-- reflex managed begin (do not edit inside this block; add custom content outside the markers) -->
# Agents

This project uses the **Reflex agent skills** — up-to-date knowledge for building full-stack Python web apps with [Reflex](https://reflex.dev). Install them first, then use them as described below.

## Installing the Skills

Before working on this project, make sure the Reflex skills are available to you.

### Claude Code

If the skills are not already available, install them yourself by running these shell commands:

```bash
claude plugin marketplace add reflex-dev/agent-skills
claude plugin install reflex@reflex-agent-skills
```

Newly installed plugins load on the next session. After installing, tell the user to restart the session so the skills auto-load; until then, read the skill files directly from `~/.claude/plugins/` when you need them.

### Other agents (Cursor, OpenCode, Codex, Pi)

```
npx skills add reflex-dev/agent-skills
```

Or clone https://github.com/reflex-dev/agent-skills and copy the `skills/` folders into your agent's skill directory (see the repo README for paths).

### Verifying

Before writing or editing any Reflex code, confirm these three skills are available: `reflex-docs`, `setup-python-env`, and `reflex-process-management`. If they are not, STOP and run the install step above — do not proceed without them.

## Using the Skills

### Reflex documentation

For anything about Reflex APIs — components, state management, events, styling, database, routing, authentication — use the **reflex-docs** skill rather than relying on memory. It carries current, version-accurate docs.

### Initializing a new Reflex project

When starting a new Reflex project or setting up a development environment, you **must** follow the **setup-python-env** skill before doing anything else.

Do not skip any steps. Do not assume a virtual environment or Reflex is already available — always verify first by following the skill's instructions in order.

After the environment is ready and Reflex is installed, run:

```bash
reflex init
```

Then proceed with the user's request.

### Managing a Reflex process

When you need to compile, run, reload, or debug a Reflex application, follow the **reflex-process-management** skill for the correct sequence and error investigation steps.
<!-- reflex managed end -->

# AGENTS.md — Reglas del Proyecto (`valhia-comanda`)

## 1. Contexto y Metodología (SDD)
Este proyecto sigue **Spec-Driven Development (SDD)**. Antes de escribir o modificar código:
- Lee siempre los documentos relevantes en `/docs/` antes de planificar o implementar.
- Nunca inventes tablas, campos de base de datos, endpoints ni funcionalidades que no estén definidas en las especificaciones.
- Si un cambio técnico requiere alterar un contrato o modelo de datos, actualiza primero el archivo correspondiente en `/docs/`.
- Trabaja estrictamente **una fase a la vez** siguiendo `docs/06-TASKS.md`. Antes de codificar cada fase, presenta un breve plan con los archivos a crear/modificar.

## 2. Stack Tecnológico Cerrado
- **Lenguaje:** Python 3.11+
- **Frontend y Servidor:** Reflex (última versión estable)
- **Webhooks / API REST:** FastAPI (montado sobre `app.api` de Reflex)
- **Base de Datos:** SQLite en modo WAL (`PRAGMA journal_mode=WAL;`, `busy_timeout=5000`, `foreign_keys=ON`)
- **ORM y Validación:** SQLModel + Pydantic v2 + `pydantic-settings`
- **Cliente HTTP:** `httpx` (asíncrono) para WhatsApp Cloud API y Telegram Bot API
- **Calendario:** Google Calendar API (`google-api-python-client` + Service Account, con fallback a modo *mock* si no hay credenciales)
- **Testing:** `pytest` + `pytest-asyncio`
- **Despliegue:** Docker + Docker Compose

## 3. Reglas Críticas de Arquitectura
1. **Desacoplamiento estricto (`core/`):**
   - Toda la lógica de negocio (`core/services/`), acceso a datos (`core/db/`), proveedores (`core/providers/`) y motor de IA (`core/ai/`) debe ser **100% Python puro**.
   - **PROHIBIDO** importar `reflex` dentro de `core/`. Todo en `core/` debe ser testeable con `pytest` sin levantar el servidor web.
2. **Preparado para TPV (`MenuProvider`):**
   - Nunca leas `data/carta.md` directamente desde los servicios o el agente de IA. Usa siempre la abstracción `MenuProvider` (`MarkdownMenuProvider` en el MVP) para facilitar la futura integración con TPV.
3. **Reglas de Reflex (¡CRÍTICO!):**
   - **NUNCA** uses `if` o `for` nativos de Python sobre variables de estado (`rx.Var`) dentro de componentes de UI. Usa siempre `rx.cond(...)`, `rx.match(...)` y `rx.foreach(...)`.
   - Mantén las clases `rx.State` ligeras y 100% serializables. Nunca guardes sesiones de BD, engines ni clientes HTTP en el estado.
   - Usa manejadores asíncronos (`async def`) para operaciones de BD o llamadas al LLM, empleando `yield` para actualizar indicadores de carga (`is_loading`).
4. **Seguridad y Configuración:**
   - Todas las claves (`LLM_API_KEY`, `WHATSAPP_TOKEN`, `WHATSAPP_VERIFY_TOKEN`, `TELEGRAM_BOT_TOKEN`, `GOOGLE_SERVICE_ACCOUNT_JSON`, etc.) se cargan exclusivamente desde `.env` mediante `core/config.py`.
   - Nunca hardcodees credenciales, contraseñas ni tokens en el código.

## 4. Convenciones de Código y Calidad
- **Idioma:** Código, nombres de variables, funciones, modelos y commits en **inglés**. Interfaz de usuario (UI), textos del bot, datos de la carta y documentación en **español**.
- **Tipado:** Type hints obligatorios en todas las funciones y métodos.
- **Calidad:** Funciones cortas, manejo explícito de errores y logs claros con el módulo estándar `logging`.
- **Verificación obligatoria:** Toda lógica en `core/` debe tener tests unitarios en `tests/`. No des ninguna fase por terminada si `pytest` tiene fallos.
