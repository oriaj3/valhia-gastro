# 03 - Contratos de API, Webhooks y Mensajería — `valhia-comanda`

Todos los endpoints HTTP y webhooks se montan directamente en el servidor ASGI/FastAPI de Reflex (`api_transformer` en `rx.App` / `app.api`) desde `valhia_comanda/webhooks.py`, evitando levantar servidores adicionales.

---

## 1. Resumen de Endpoints

| Método | Ruta | Uso | Respuesta esperada |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Healthcheck del contenedor y conectividad SQLite. | `200 OK` JSON |
| `GET` | `/webhook/whatsapp` | Verificación inicial del webhook con Meta. | `200 OK` (`hub.challenge` en texto plano) o `403` |
| `POST` | `/webhook/whatsapp` | Recepción de mensajes de texto y clics en botones de WhatsApp. | `200 OK` `{"status": "ok"}` |
| `POST` | `/webhook/telegram` | Recepción de mensajes de texto y `callback_query` de Telegram. | `200 OK` `{"status": "ok"}` |

### Regla crítica de Webhooks
Tanto Meta (WhatsApp) como Telegram reintentan agresivamente si reciben códigos `5xx` o timeouts. Por ello:
- Los handlers `POST /webhook/*` deben capturar excepciones, registrarlas con `logging.exception(...)` y devolver siempre `200 OK` una vez validada la estructura básica.
- Ignorar silenciosamente eventos que no sean mensajes de texto ni respuestas de botón (por ejemplo, recibos de lectura `statuses` en WhatsApp o ediciones de mensajes en Telegram).

---

## 2. Healthcheck (`GET /api/health`)

Verifica que la aplicación está viva, que SQLite responde y que el `MenuProvider` carga correctamente la carta.

**Respuesta `200 OK`:**
```json
{
  "status": "ok",
  "database": "connected",
  "menu_items_loaded": 18,
  "environment": "production"
}
```

---

## 3. Esquema Interno Normalizado (`core/providers/channels/base.py`)

Todos los canales (`whatsapp`, `telegram`, `simulator`) se traducen a estos modelos Pydantic antes de llegar al orquestador de IA (`core/ai/agent.py`):

```python
from typing import Literal
from pydantic import BaseModel

ChannelType = Literal["whatsapp", "telegram", "simulator"]

class ButtonOption(BaseModel):
    id: str       # Ej: "confirm_order:42"
    title: str    # Máx. 20 caracteres (límite oficial de WhatsApp)

class IncomingMessage(BaseModel):
    channel: ChannelType
    user_id: str             # Teléfono E.164 (WhatsApp), chat_id (Telegram) o session_id (Simulator)
    user_name: str | None = None
    text: str | None = None
    action_id: str | None = None  # Presente cuando el usuario pulsa un botón interactivo

class OutgoingMessage(BaseModel):
    text: str
    buttons: list[ButtonOption] = []
```

**Regla de enrutamiento de `IncomingMessage`:**
1. Si `action_id` no es `None`: **NO** se llama al LLM. Se ejecuta directamente el manejador determinista de acciones (`handle_interactive_action`).
2. Si `text` no es `None`: se guarda en `conversation_messages` y se pasa al agente de IA (`agent.process_message(...)`).

---

## 4. Integración WhatsApp Cloud API

### A. Verificación (`GET /webhook/whatsapp`)
Query params enviados por Meta:
- `hub.mode` (debe ser `"subscribe"`)
- `hub.verify_token` (debe coincidir con `settings.WHATSAPP_VERIFY_TOKEN`)
- `hub.challenge` (string a devolver tal cual con `PlainTextResponse`)

Si no coincide el token, responder `403 Forbidden`.

### B. Recepción (`POST /webhook/whatsapp`)
Se extraen los datos desde `entry[0].changes[0].value.messages[0]`:
- **Mensaje de texto (`type == "text"`):**
  - `user_id` = `message["from"]`
  - `user_name` = `value["contacts"][0]["profile"]["name"]` (si existe)
  - `text` = `message["text"]["body"]`
- **Clic en botón (`type == "interactive"` y `interactive["type"] == "button_reply"`):**
  - `user_id` = `message["from"]`
  - `action_id` = `message["interactive"]["button_reply"]["id"]`

### C. Envío saliente (`core/providers/channels/whatsapp.py`)
Endpoint: `POST https://graph.facebook.com/v20.0/{WHATSAPP_PHONE_NUMBER_ID}/messages`  
Header: `Authorization: Bearer {WHATSAPP_TOKEN}`

**Payload de texto simple (`send_text`):**
```json
{
  "messaging_product": "whatsapp",
  "to": "34600111222",
  "type": "text",
  "text": {
    "body": "¡Tu pedido #42 ya está listo! Puedes pasar a recogerlo."
  }
}
```

**Payload con botones interactivos (`send_buttons`):**
```json
{
  "messaging_product": "whatsapp",
  "to": "34600111222",
  "type": "interactive",
  "interactive": {
    "type": "button",
    "body": {
      "text": "Resumen de tu pedido #42:\n- 1x Pizza Margarita (10.50€)\n- 1x Coca-Cola (2.50€)\nTotal: 13.00€\nTiempo estimado: ~20 min.\n\n¿Confirmamos el pedido?"
    },
    "action": {
      "buttons": [
        {
          "type": "reply",
          "reply": { "id": "confirm_order:42", "title": "Confirmar pedido" }
        },
        {
          "type": "reply",
          "reply": { "id": "cancel_order:42", "title": "Cancelar" }
        }
      ]
    }
  }
}
```

---

## 5. Integración Telegram Bot API

### A. Recepción (`POST /webhook/telegram`)
- Si `TELEGRAM_WEBHOOK_SECRET` está configurado en `.env`, se valida la cabecera `X-Telegram-Bot-Api-Secret-Token` (respondiendo `403 Forbidden` si no coincide).
- **Mensaje de texto (`"message"` en payload y `"text"` en `message`):**
  - `user_id` = `str(payload["message"]["chat"]["id"])`
  - `user_name` = `payload["message"]["from"].get("first_name")`
  - `text` = `payload["message"]["text"]`
- **Clic en botón (`"callback_query"` en payload):**
  - `user_id` = `str(payload["callback_query"]["message"]["chat"]["id"])`
  - `user_name` = `payload["callback_query"]["from"].get("first_name")`
  - `action_id` = `payload["callback_query"]["data"]`
  - **Obligatorio:** Responder a Telegram llamando a `POST /bot{TOKEN}/answerCallbackQuery` con `callback_query_id` para quitar el estado de carga del botón en la app del cliente.

### B. Envío saliente (`core/providers/channels/telegram.py`)
Endpoint: `POST https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage`

**Payload con botones inline (`send_buttons`):**
```json
{
  "chat_id": "123456789",
  "text": "Resumen de tu pedido #42:\n...",
  "reply_markup": {
    "inline_keyboard": [
      [
        { "text": "Confirmar pedido", "callback_data": "confirm_order:42" },
        { "text": "Cancelar", "callback_data": "cancel_order:42" }
      ]
    ]
  }
}
```

---

## 6. Protocolo de Botones Interactivos (Confirmación de Pedido)

Cuando el agente ejecuta la tool `create_draft_order(...)`, crea un pedido en SQLite con `status = "draft"` y devuelve un `OutgoingMessage` con exactamente dos botones:
1. `ButtonOption(id=f"confirm_order:{order.id}", title="Confirmar pedido")`
2. `ButtonOption(id=f"cancel_order:{order.id}", title="Cancelar")`

### Manejador determinista (`handle_interactive_action`)
1. **`confirm_order:{order_id}`:**
   - Busca el pedido en SQLite y verifica que pertenece a `user_id`.
   - Si el pedido ya está `confirmed` (el usuario pulsó dos veces), responde de forma idempotente: *"Tu pedido #{order_id} ya estaba confirmado."*
   - Si está en `draft`:
     - Recalcula el tiempo con `prep_time_service.calculate_prep_time()`.
     - Actualiza `status = "confirmed"`, `estimated_prep_minutes`, `estimated_pickup_time` y `updated_at`.
     - Guarda la respuesta en `conversation_messages` y responde al cliente:
       > *"¡Pedido #{order_id} confirmado! Estará listo aproximadamente a las {HH:MM} (unos {minutes} min). Te avisaremos por aquí en cuanto salga del horno."*
2. **`cancel_order:{order_id}`:**
   - Si está en `draft`, cambia `status = "cancelled"` y responde: *"Pedido #{order_id} cancelado. Si quieres modificar algo o pedir otra cosa, dímelo."*
   - Si ya estaba `confirmed` o `preparing`, cambia `status = "cancelled"`, **genera una alerta** (`alert_type = "order_cancelled"`) en la tabla `alerts` y confirma la cancelación al cliente.

---

## 7. Notificaciones Salientes (Panel Web -> Cliente)

### Aviso automático de "Pedido Listo"
1. En el panel de Reflex (`pages/orders.py`), el administrador pulsa el botón **"Marcar como Listo"** sobre un pedido.
2. `order_service.mark_order_ready(order_id)` actualiza `status = "ready"` en SQLite.
3. Selecciona el `ChannelAdapter` según `order.channel`:
   - `whatsapp` -> envía mensaje por WhatsApp Cloud API.
   - `telegram` -> envía mensaje por Telegram Bot API.
   - `simulator` -> inserta el mensaje como `role = "assistant"` en `conversation_messages` (el Simulador Web lo muestra inmediatamente).
4. Texto enviado:
   > *"¡Hola {customer_name}! Tu pedido #{order_id} ya está listo y recién salido del horno. Puedes pasar a recogerlo cuando quieras."*

---

## 8. Alertas Internas (Bot -> Panel Web)

Se inserta automáticamente un registro en `alerts` (`is_read = False`) de forma idempotente cada vez que un cliente ejecuta de forma autónoma por chat:
- **Nuevo pedido confirmado (`new_order`):** incluye `#order_id`, canal (`whatsapp` / `telegram` / `simulator`), nombre del cliente, importe total, hora estimada de recogida y resumen de artículos.
- **Nueva reserva (`new_reservation`):** incluye `#reservation_id`, canal, nombre del cliente, número de comensales y fecha/hora.
- **Modificación de reserva (`reservation_modified`):** incluye fecha/hora anterior vs. nueva y cambio de comensales.
- **Cancelación de reserva (`reservation_cancelled`):** incluye nombre, fecha/hora y teléfono.
- **Cancelación de pedido ya confirmado (`order_cancelled`):** incluye `#order_id`, nombre del cliente y artículos afectados.