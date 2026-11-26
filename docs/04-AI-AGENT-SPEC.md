# 04 - Especificación del Agente de IA y Carta — `valhia-comanda`

Este documento define el comportamiento del asistente conversacional (`core/ai/`), la integración con **OpenRouter**, el contrato de sus herramientas (*Function Calling*), el formato estructurado de `data/carta.md` y el motor de análisis de **Insights**.

## 1. Proveedor LLM (OpenRouter) y Estrategia de Modelos

### Cliente y Conexión (`core/ai/agent.py`)
- Se utiliza el SDK oficial de `openai` (`AsyncOpenAI`) apuntando al endpoint compatible de **OpenRouter**:
  - `base_url = settings.LLM_BASE_URL` (por defecto `https://openrouter.ai/api/v1`).
  - `api_key = settings.LLM_API_KEY`.
  - Cabeceras opcionales recomendadas por OpenRouter (`default_headers`):
    - `"HTTP-Referer": settings.OPENROUTER_SITE_URL` (ej. `https://comanda.valhia.<ext>`)
    - `"X-Title": settings.OPENROUTER_APP_NAME` (ej. `"Valhia Comanda"`)

### Estrategia de Modelos y Fallback Automático
Los modelos `:free` de OpenRouter pueden sufrir saturación puntual (`429 Too Many Requests` o timeouts). Para garantizar alta disponibilidad durante el uso real y la evaluación del TFM, se aplica **Model Routing nativo de OpenRouter** pasando la lista de modelos en `extra_body={"models": [...]}`:

1. **Agente Conversacional (Baja latencia + Tool Calling):**
   - **Principal (`LLM_MODEL`):** Modelo rápido con buen soporte de herramientas (ej. `NVIDIA: Nemotron 3.5 Lightning (free)` o `Particle AI: Particle-1 (free)`).
   - **Respaldo (`LLM_FALLBACK_MODELS`, lista separada por comas en `.env`):**
     1. `NVIDIA: Nemotron 3.5 Super VL (free)`
     2. `Baidu: ERNIE-5.5-Flash-Preview (free)`
     3. `inclusionAI: Ling 3.2 Flash (free)`
   - *Nota:* Los identificadores exactos (*slugs* de OpenRouter) se configuran siempre en `.env` para poder actualizarlos sin tocar código. Se descartan modelos tipo *router/classifier* (como `Perplexity: Decider`) para el chat.

2. **Módulo de Insights (`LLM_INSIGHTS_MODEL`):**
   - Al no requerir respuesta instantánea, puede apuntar a un modelo con mayor capacidad analítica (ej. `NVIDIA: Nemotron 3 Ultra (free)` o `NVIDIA: Nemotron 3.5 Super VL (free)`), usando la misma lista de `LLM_FALLBACK_MODELS` como respaldo.

### Resiliencia y Tolerancia a Fallos en Tool Calling
- **Validación con Pydantic:** Todos los argumentos devueltos por el LLM para invocar una *tool* se validan con modelos Pydantic antes de ejecutarse.
- **Autocorrección:** Si el modelo envía JSON mal formado o un parámetro inválido, se captura la excepción y se devuelve `{"ok": false, "error": "<detalle del error>"}` como resultado de la herramienta para que el LLM corrija la llamada en la siguiente iteración del bucle.
- **Timeout y fallo total:** Cada llamada a OpenRouter tendrá un timeout máximo de **30 segundos**. Si todos los modelos del fallback fallan, el agente registra el error con `logging.exception(...)` y devuelve un mensaje amable al cliente (*"Ahora mismo tengo un pequeño problema técnico, ¿puedes intentarlo de nuevo en un minuto?"*).

## 2. Arquitectura del Agente (`core/ai/agent.py`)

### Flujo de ejecución por mensaje

1. Recibe `IncomingMessage` (`channel`, `user_id`, `user_name`, `text`).
2. Construye `session_id = f"{channel}:{user_id}"`.
3. Persiste el mensaje del usuario en `conversation_messages`.
4. Recupera los últimos **12 mensajes** de ese `session_id` ordenados cronológicamente (ventana de memoria).
5. Inyecta el `SYSTEM_PROMPT` actualizado dinámicamente con:
   * Fecha y hora actual en `APP_TIMEZONE` (`Europe/Madrid`) y día de la semana.
   * Nombre del restaurante (`RESTAURANT_NAME`) y horario de apertura.
   * Nombre conocido del cliente (si viene del canal).
6. Ejecuta un bucle de *Tool Calling* contra OpenRouter (máximo **5 iteraciones** por turno para evitar bucles infinitos).
7. Si durante el turno se ejecutó `create_draft_order(...)`, el orquestador adjunta automáticamente los botones interactivos (`Confirmar pedido` / `Cancelar`) al `OutgoingMessage` devuelto.
8. Persiste la respuesta final del asistente (y `buttons_json` si aplica) en `conversation_messages` y la devuelve.

### Seguridad de contexto (Inyección de identidad)

* El `user_id` y el `channel` **NUNCA** son parámetros rellenados por el LLM.
* El orquestador los inyecta directamente al ejecutar cada *tool* desde el contexto de la petición. Así se impide que un usuario consulte o cancele pedidos/reservas de otro cliente mediante *prompt injection*.

## 3. Formato Oficial de `data/carta.md`

Para que `MarkdownMenuProvider` (`core/providers/menu_provider.py`) parsee la carta de forma determinista y sin errores (y siga siendo legible por humanos), `data/carta.md` debe respetar esta estructura exacta:

* Categorías con encabezado `## <Categoría>` (ej. `## Pizzas`, `## Entrantes`, `## Bebidas`, `## Postres`).
* Cada producto con encabezado `### <Nombre del producto> | <Precio>€`.
* Metadatos en lista con viñetas justo debajo:
  * `- **ID:**` identificador único tipo slug (ej. `pizza-margarita`)
  * `- **Ingredientes:**` lista separada por comas
  * `- **Alérgenos:**` lista separada por comas (o `Ninguno`)
  * `- **Descripción:**` texto breve comercial
  * `- **Disponible:**` `Sí` o `No` (si falta la línea, se asume `Sí`)

### Ejemplo de referencia (`data/carta.md`)

```markdown
# Carta — Pizzería Valhia

## Pizzas

### Margarita Clásica | 10.50€
- **ID:** pizza-margarita
- **Ingredientes:** tomate San Marzano, mozzarella fior di latte, albahaca fresca, aceite de oliva virgen extra
- **Alérgenos:** gluten, lácteos
- **Descripción:** La receta tradicional napolitana horneada a la piedra.
- **Disponible:** Sí

### Diavola Picante | 12.90€
- **ID:** pizza-diavola
- **Ingredientes:** tomate San Marzano, mozzarella, salami picante italiano, guindilla, orégano
- **Alérgenos:** gluten, lácteos
- **Descripción:** Intensa y crujiente, ideal para amantes del picante.
- **Disponible:** Sí

### Cuatro Quesos Sin Gluten | 13.50€
- **ID:** pizza-4-quesos-sg
- **Ingredientes:** masa sin gluten, mozzarella, gorgonzola, parmesano, provolone
- **Alérgenos:** lácteos
- **Descripción:** Cremosa mezcla de quesos italianos sobre base apta para celíacos.
- **Disponible:** Sí

## Bebidas

### Agua Mineral 500ml | 2.00€
- **ID:** bebida-agua
- **Ingredientes:** agua mineral natural
- **Alérgenos:** Ninguno
- **Descripción:** Botella fría de agua mineral.
- **Disponible:** Sí
```

*(En la Fase 1 se creará un `data/carta.md` completo con ~18-20 productos repartidos entre Pizzas, Entrantes, Bebidas y Postres, incluyendo opciones sin gluten, veganas y sin lactosa).*

## 4. System Prompt (`core/ai/prompts.py`)

El *system prompt* debe seguir estas directrices obligatorias:

1. **Rol y tono:** Eres el asistente virtual de **{RESTAURANT_NAME}**. Hablas en español, con tono cercano, ágil y profesional, usando mensajes concisos aptos para WhatsApp/Telegram (sin párrafos interminables).
2. **Cero alucinaciones en carta y precios:**
   * **NUNCA** inventes platos, ingredientes, alérgenos ni precios. Usa siempre `get_menu_items` para verificar la carta actual.
   * Si un producto no existe o está agotado (`Disponible: No`), indícalo claramente y ofrece una alternativa real de la carta.
3. **Seguridad con alérgenos:**
   * Cuando un cliente indique una alergia o intolerancia (ej. celíaco -> excluir `gluten`; intolerante a la lactosa -> excluir `lácteos`), filtra siempre con `exclude_allergens` y advierte brevemente sobre posibles trazas en cocina.
4. **Recomendaciones por presupuesto y gustos:**
   * Si el cliente indica un presupuesto (ej. *"somos 3 y queremos gastar unos 35€"*), consulta la carta filtrada, calcula una combinación real cuya suma no supere el presupuesto y preséntala desglosada con el total exacto.
5. **Flujo obligatorio de pedidos (Upselling + Confirmación por botón):**
   * **Paso 1:** Recoge qué productos y cantidades quiere el cliente.
   * **Paso 2 (Upselling natural):** Si el pedido no incluye bebidas, entrantes o postres, haz **una única sugerencia breve y natural** antes de cerrar (ej. *"¿Te añado unas bebidas frías o un entrante para acompañar?"*). No insistas si el cliente dice que no.
   * **Paso 3:** Pide el nombre del cliente si aún no lo conoces.
   * **Paso 4:** Llama a `create_draft_order(...)`. En tu respuesta, muestra el resumen exacto devuelto por la herramienta (artículos, total real y tiempo estimado) e indica al cliente que pulse el botón **"Confirmar pedido"** para enviarlo a cocina.
   * **Nunca** des un pedido por confirmado antes de que el cliente pulse el botón.
6. **Flujo de reservas:**
   * Antes de crear o modificar una reserva, llama siempre a `check_table_availability`.
   * Pide los datos mínimos si faltan: fecha, hora, número de comensales y nombre.
   * Al modificar o cancelar una reserva, confirma los nuevos datos claramente.
7. **Horarios del local (MVP):**
   * Comidas: `13:00 - 16:00` | Cenas: `19:30 - 23:30` (todos los días). No aceptes reservas fuera de estas franjas.

## 5. Catálogo de Tools (`core/ai/tools.py`)

Todas las herramientas devuelven un `dict` serializable a JSON con un campo `"ok": bool` y datos estructurados (o `"error": str` legible para que el LLM sepa cómo responder).

### A. Carta y Tiempos

1. **`get_menu_items`**
   * **Parámetros:**
     * `category: str | None` (`"Pizzas"`, `"Entrantes"`, `"Bebidas"`, `"Postres"`)
     * `exclude_allergens: list[str] | None` (ej. `["gluten", "lácteos"]`)
     * `include_ingredients: list[str] | None` (ej. `["champiñones", "jamón"]`)
     * `max_price: float | None`
   * **Retorno:** Lista de productos disponibles con `id`, `name`, `category`, `price`, `ingredients`, `allergens`, `description`.

2. **`get_estimated_prep_time`**
   * **Parámetros:** ninguno.
   * **Retorno:** `{"estimated_minutes": int, "estimated_pickup_time": "HH:MM"}` (no expone conteos internos de pedidos activos).

### B. Pedidos para Recoger

3. **`create_draft_order`**
   * **Parámetros:**
     * `customer_name: str`
     * `items: list[{product_name: str, qty: int, notes: str | None}]`
     * `notes: str | None`
   * **Validación en servidor (crítica):**
     * Busca cada `product_name` en `MenuProvider`. Si alguno no existe o no está disponible, devuelve `{"ok": false, "error": "..."}` sin crear el pedido.
     * Recalcula `total_amount` en Python usando los precios oficiales de `MenuProvider`.
     * Calcula `estimated_prep_minutes` y `estimated_pickup_time` con `prep_time_service`.
     * Crea el pedido en SQLite con `status = "draft"`.
   * **Retorno:** `{"ok": true, "order_id": int, "items": [...], "total_amount": float, "estimated_prep_minutes": int, "estimated_pickup_time": "HH:MM", "requires_button_confirmation": true}`.
   * **Efecto en el orquestador:** Al detectar `requires_button_confirmation: true`, adjunta automáticamente los botones `confirm_order:{order_id}` y `cancel_order:{order_id}` al `OutgoingMessage`.

4. **`get_my_orders`**
   * **Parámetros:** ninguno (usa `user_id`, `channel` y `current_date` inyectados desde contexto).
   * **Retorno:** Pedidos del día actual (`current_date`) pertenecientes únicamente al `(user_id, channel)` actual (`[]` si no hay ninguno).

5. **`cancel_my_order`**
   * **Parámetros:** `order_id: int`, `reason: str | None`.
   * **Lógica:** Verifica pertenencia estricta al `(user_id, channel)` y que el pedido sea del día actual. Si estaba `confirmed` o `preparing`, cancela y **crea una alerta** (`order_cancelled`) en `alerts`. Si ya está `ready` o `delivered`, devuelve error indicando que debe llamar al local.

### C. Reservas y Google Calendar

6. **`check_table_availability`**
   * **Parámetros:** `date: str` (`YYYY-MM-DD`), `time: str` (`HH:MM`), `party_size: int`.
   * **Lógica:** Valida horario de apertura y consulta solapamientos en `CalendarProvider` + SQLite frente a `RESTAURANT_MAX_TABLES_PER_SLOT`.
   * **Retorno:** `{"available": bool, "reason": str | None}` (no expone el conteo exacto de mesas libres u ocupadas).

7. **`create_reservation`**
   * **Parámetros:** `customer_name: str`, `date: str` (`YYYY-MM-DD`), `time: str` (`HH:MM`), `party_size: int`, `notes: str | None`.
   * **Lógica:** Revalida disponibilidad, crea evento en `CalendarProvider` (Google Calendar o Mock) y guarda en SQLite.

8. **`get_my_reservations`**
   * **Parámetros:** ninguno (usa `user_id` inyectado).
   * **Retorno:** Reservas futuras activas (`confirmed` o `modified`) del cliente con `reservation_id`, `date`, `time`, `party_size`, `status`.

9. **`modify_reservation`**
   * **Parámetros:** `reservation_id: int`, `new_date: str | None`, `new_time: str | None`, `new_party_size: int | None`, `new_notes: str | None`.
   * **Lógica:** Verifica pertenencia, valida disponibilidad para el nuevo horario, actualiza Google Calendar + SQLite (`status = "modified"`) y **crea una alerta** (`reservation_modified`) en `alerts`.

10. **`cancel_reservation`**
    * **Parámetros:** `reservation_id: int`, `reason: str | None`.
    * **Lógica:** Verifica pertenencia, elimina el evento en Google Calendar, marca `status = "cancelled"` en SQLite y **crea una alerta** (`reservation_cancelled`) en `alerts`.

## 6. Prompt del Módulo de Insights (`core/services/insights_service.py`)

Cuando el administrador solicita un nuevo informe desde el panel:

1. Se recuperan los mensajes de `conversation_messages` de los últimos `N` días (por defecto 7 días, máximo 200 mensajes recientes para controlar tokens).
2. Se formatea el historial agrupado por `session_id` (anonimizando parcialmente los teléfonos si se desea).
3. Se invoca a OpenRouter (`LLM_INSIGHTS_MODEL` + `LLM_FALLBACK_MODELS`) con un *prompt* analítico que exige devolver Markdown estructurado con estas 4 secciones fijas:
   * **`### 1. Productos o requisitos demandados fuera de carta`** (ej. peticiones veganas, sin gluten, ingredientes no disponibles).
   * **`### 2. Dudas más frecuentes de los clientes`** (alérgenos, horarios, tiempos de espera).
   * **`### 3. Patrones de pedidos y reservas`** (franjas horarias más solicitadas, cancelaciones o cambios recurrentes).
   * **`### 4. Recomendaciones accionables para el restaurante`** (máximo 3 acciones concretas para mejorar ventas o servicio).
4. El resultado se guarda en `insight_reports` con `period_label` y `messages_analyzed`.

## 7. Escenarios de Verificación (`tests/test_ai_tools.py`)

Los tests automatizados deben validar (mockeando la respuesta de OpenRouter cuando proceda, y probando las *tools* directamente contra SQLite en memoria):

1. `get_menu_items(exclude_allergens=["gluten"])` no devuelve ningún plato con gluten ni platos con `Disponible: No`.
2. `create_draft_order` ignora cualquier precio inventado y calcula el total exacto desde `data/carta.md`, creando un pedido en estado `draft`.
3. `create_draft_order` con un plato inexistente devuelve `ok: False` y no inserta nada en BD.
4. `modify_reservation` y `cancel_reservation` actualizan el `MockCalendarProvider` y crean automáticamente un registro `is_read = False` en `alerts`.
5. Un usuario (`user_id = "A"`) no puede cancelar ni modificar una reserva perteneciente a `user_id = "B"`.
6. Si una *tool* recibe argumentos mal formados, el validador Pydantic devuelve `{"ok": false, "error": "..."}` sin lanzar una excepción no controlada.