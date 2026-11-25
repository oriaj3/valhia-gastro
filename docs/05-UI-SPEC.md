# 05 - Especificación de Interfaz de Usuario (UI/UX en Reflex) — `valhia-comanda`

Este documento define la estética, la navegación, los componentes y el comportamiento reactivo del panel de administración y del simulador de bot construidos con **Reflex** (`valhia_comanda/`).

## 1. Sistema de Diseño y Estética (SaaS Moderno)

Dado que la aplicación está pensada tanto para el TFM como para su futura comercialización en hostelería, la interfaz debe proyectar una estética **limpia, moderna y profesional** (estilo SaaS con Radix UI Themes):

* **Tema Reflex (`rx.theme`):**
  * `appearance="light"` (fondo claro principal `#F8FAFC`, tarjetas blancas `#FFFFFF` con borde sutil `#E2E8F0` y sombra suave).
  * `accent_color="tomato"` o `"orange"` (cálido y asociado a gastronomía/pizzería, con buen contraste).
  * `gray_color="slate"`, `radius="medium"`.
* **Layout Principal (`components/layout.py`):**
  * **Sidebar fija a la izquierda** (`240px` en escritorio, colapsable/drawer en móvil) con:
    * Logo/marca: **Valhia Comanda** + subtítulo *"Pizzería Valhia"*.
    * Enlaces de navegación con iconos (`rx.icon(...)`) y estado activo resaltado.
    * Botón destacado para el **Simulador de Bot (Demo)**.
    * Pie de sidebar con usuario actual y botón **"Cerrar sesión"**.
  * **Barra superior (Topbar):**
    * Título de la vista actual.
    * **Campana de Alertas** con badge rojo numérico si `unread_alerts_count > 0` (al pulsar, lleva a la sección de alertas en el Dashboard o abre un panel/modal).
    * Botón de **"Actualizar"** en vistas operativas (Pedidos, Reservas, Dashboard).

## 2. Mapa de Rutas y Control de Acceso

Todas las rutas privadas comprueban `AuthState.is_authenticated` en su evento `on_load` y redirigen a `/login` si no hay sesión activa.

| Ruta | Archivo (`pages/`) | Estado (`state/`) | Acceso |
| :--- | :--- | :--- | :--- |
| `/login` | `login.py` | `auth_state.py` | Público |
| `/` | `dashboard.py` | `dashboard_state.py` | Privado |
| `/pedidos` | `orders.py` | `orders_state.py` | Privado |
| `/reservas` | `reservations.py` | `reservations_state.py` | Privado |
| `/carta` | `menu.py` | `menu_state.py` | Privado |
| `/insights` | `insights.py` | `insights_state.py` | Privado |
| `/simulador` | `simulator.py` | `simulator_state.py` | Privado |

## 3. Especificación Pantalla por Pantalla

### A. Login (`/login` — `pages/login.py`)
* Tarjeta centrada sobre fondo sutil con el logo **Valhia Comanda**.
* Campos: `Usuario` y `Contraseña` (`type="password"`), botón **"Iniciar sesión"** con estado de carga.
* Mensaje de error claro en rojo si las credenciales fallan (`rx.cond`).
* Sin hardcodear contraseñas en la UI (las credenciales demo se documentan en `README.md` y se crean en el seed).

### B. Dashboard y Centro de Alertas (`/` — `pages/dashboard.py`)
* **Fila de 4 KPIs (Cards):**
  1. **Pedidos activos hoy** (`confirmed` + `preparing` + `ready`).
  2. **Facturación estimada hoy** (suma de `total_amount` de pedidos confirmados/preparando/listos/entregados del día).
  3. **Reservas de hoy** (conteo de reservas activas para la fecha actual).
  4. **Tiempo de espera actual** (minutos calculados en vivo por `prep_time_service`).
* **Centro de Alertas (Sección destacada):**
  * Lista de alertas generadas por modificaciones o cancelaciones autónomas de clientes (`alerts`).
  * Diferenciación visual entre no leídas (borde izquierdo rojo/naranja + badge `"Nueva"`) y leídas.
  * Botón **"Marcar como leída"** individual y botón **"Marcar todas como leídas"**.
* **Resumen rápido:** Últimos 5 pedidos y próximas 5 reservas del día con enlaces directos a sus pantallas.

### C. Gestión de Pedidos para Recoger (`/pedidos` — `pages/orders.py`)
* **Cabecera:** Título, filtro por estado (`Todos`, `Confirmados`, `En preparación`, `Listos`, `Entregados`, `Cancelados`) y botón **"Actualizar"**. *(Los pedidos en `draft` no saturan la vista operativa principal o se muestran en una pestaña separada "Borradores" para depuración).*
* **Tarjetas de Pedido (Grid responsive o lista estructurada):**
  Cada tarjeta muestra:
  * `#ID` + Badge de estado con código de color:
    * `confirmed`: azul | `preparing`: ámbar | `ready`: verde | `delivered`: gris | `cancelled`: rojo.
  * Badge de canal (`WhatsApp`, `Telegram`, `Simulador`) con icono.
  * Nombre del cliente, teléfono/ID y **hora estimada de recogida** (`HH:MM` + `~XX min`).
  * Desglose de artículos (`2x Margarita Clásica`, `1x Coca-Cola`) y notas si existen.
  * Importe total destacado (`24.50€`).
  * **Botones de transición de estado (según estado actual usando `rx.match`):**
    * Si `confirmed` -> botón **"Empezar a preparar"** (`-> preparing`).
    * Si `preparing` -> botón destacado verde **"Marcar como Listo (Avisar cliente)"** (`-> ready`). Al pulsar, ejecuta `order_service.mark_order_ready(order_id)`, envía la notificación automática por el canal correspondiente y muestra un `rx.toast.success("Pedido #X marcado como listo y cliente avisado")`.
    * Si `ready` -> botón **"Marcar entregado"** (`-> delivered`).

### D. Gestión de Reservas (`/reservas` — `pages/reservations.py`)
* **Filtros:** Selector rápido (`Hoy`, `Próximas`, `Todas`) y filtro por estado (`confirmed`, `modified`, `cancelled`, `completed`).
* **Tabla / Tarjetas de Reservas:**
  * Fecha y hora (`DD/MM/YYYY HH:MM`), nombre del cliente, teléfono, número de comensales (`4 pers.`) y canal.
  * Badge de estado (`Confirmada`, `Modificada` en ámbar, `Cancelada` en rojo, `Completada` en gris).
  * Indicador de sincronización con Google Calendar (icono de calendario + tooltip con `google_event_id` o `"Modo local/mock"`).
  * Notas de la reserva.
  * Acciones rápidas para el administrador: **"Completar"** o **"Cancelar"**.

### E. Carta Activa (`/carta` — `pages/menu.py`)
* **Banner informativo superior:** Indica claramente que la carta es de solo lectura en el panel porque se alimenta del `MenuProvider` activo (`data/carta.md`), dejando visible la arquitectura preparada para conectar directamente con el **TPV del local** en el futuro.
* **Controles:** Buscador por nombre/ingrediente, filtro por categoría (`Todas`, `Pizzas`, `Entrantes`, `Bebidas`, `Postres`) y botón **"Recargar carta"** (vuelve a leer `data/carta.md` en caliente sin reiniciar el contenedor).
* **Grid de Productos:**
  * Nombre, precio (`12.90€`), descripción, lista de ingredientes.
  * Badges de **alérgenos** (ej. `gluten`, `lácteos` en color suave; `Sin alérgenos` en verde).
  * Badge de disponibilidad (`Disponible` en verde / `Agotado` en rojo).

### F. Insights de Negocio con IA (`/insights` — `pages/insights.py`)
* **Cabecera y Generador:**
  * Selector de periodo (`Últimos 7 días`, `Últimos 30 días`, `Todo el historial`).
  * Botón **"Generar nuevo informe con IA"** (muestra spinner y deshabilita el botón mientras OpenRouter analiza las conversaciones).
* **Vista principal (2 columnas en escritorio):**
  * **Columna izquierda (Historial):** Lista de informes guardados en `insight_reports` con fecha, periodo y número de mensajes analizados. Al hacer clic en uno, se carga a la derecha.
  * **Columna derecha (Informe):** Renderizado limpio con `rx.markdown(InsightsState.selected_report_markdown)` dentro de una tarjeta con buen espaciado tipográfico.

### G. Simulador de Bot — Demo TFM (`/simulador` — `pages/simulator.py`)
Diseñado para que el evaluador del TFM (o un cliente potencial en una demo comercial) pruebe el 100% del flujo sin configurar WhatsApp ni Telegram:

* **Estructura de Chat (estilo WhatsApp/Telegram):**
  * Cabecera del chat: Avatar de **Asistente Valhia**, estado *"En línea (OpenRouter)"*, botón **"Refrescar mensajes"** (para ver al instante el aviso de *"Pedido Listo"* tras cambiar el estado en `/pedidos`) y botón **"Nueva conversación"** (genera un nuevo `sim_session_id`).
  * **Chips de prueba rápida (para el evaluador):** Botones pequeños encima del input que rellenan/envían consultas de ejemplo con 1 clic:
    * *"¿Qué pizzas sin gluten tenéis?"*
    * *"Somos 3, uno celíaco, presupuesto 40€"*
    * *"Quiero pedir 1 Margarita y 1 Diavola para recoger"*
    * *"Reserva mesa mañana a las 21:00 para 4 personas"*
  * **Burbujas de mensaje:**
    * Mensajes del usuario alineados a la derecha (color acento suave).
    * Mensajes del asistente alineados a la izquierda (blanco con borde), renderizando texto limpio/Markdown básico.
    * **Botones interactivos reales:** Si el mensaje tiene `buttons` (`confirm_order:{id}`, `cancel_order:{id}`), se renderizan debajo de la burbuja como botones clicables (`Confirmar pedido` en verde, `Cancelar` en rojo outline). Al pulsarlos, invocan `SimulatorState.click_button(action_id)` y se deshabilitan tras ser usados.
  * **Indicador de escritura:** Mientras el agente consulta OpenRouter y ejecuta *tools*, se muestra `"El asistente está escribiendo..."`.
  * **Input inferior:** Campo de texto con envío al pulsar `Enter` o botón **"Enviar"**.

## 4. Reglas Técnicas de Implementación en Reflex

Para evitar errores de compilación en React/Reflex, Antigravity debe respetar estrictamente:

1. **DTOs serializables en `rx.State`:** No guardar instancias de `SQLModel` directamente en listas del estado si contienen tipos complejos o relaciones. Usar modelos `BaseModel` planos (ej. `OrderCardDTO`, `ReservationDTO`, `ChatMessageDTO`) con fechas formateadas como `str` (`"20:45"`, `"26/10/2026 21:00"`).
2. **Prohibido `if`/`for` de Python sobre `rx.Var`:** Usar exclusivamente `rx.cond`, `rx.match` y `rx.foreach`.
3. **Eventos asíncronos con `yield`:** En operaciones lentas (llamadas a OpenRouter en `SimulatorState` e `InsightsState`), activar `self.is_loading = True`, hacer `yield`, ejecutar la llamada `await` en `core/` y finalmente `self.is_loading = False` en un bloque `try/finally`.
4. **Feedback visual inmediato:** Usar `rx.toast.success(...)` y `rx.toast.error(...)` para confirmar acciones del administrador (cambio de estado de pedido, aviso enviado, recarga de carta, informe generado).