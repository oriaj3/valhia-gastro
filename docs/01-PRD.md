# 01 - Product Requirements Document (PRD) — `valhia-comanda`

## 1. Visión General
**Valhia Comanda** es una aplicación web para la gestión integral de un restaurante/pizzería (pedidos para recoger, reservas de mesas e inteligencia de negocio) conectada a un **asistente conversacional con IA en WhatsApp y Telegram**.

El asistente atiende a los clientes en lenguaje natural para resolver dudas sobre la carta, hacer recomendaciones personalizadas, tomar pedidos para recoger con confirmación mediante botones interactivos y gestionar reservas sincronizadas con **Google Calendar**.

Además, el sistema está diseñado pensando en su futura comercialización e integración directa con el **TPV del local** (abstrayendo la lectura de productos, ingredientes y alérgenos), e incluye un **simulador de chat integrado en la web** para que cualquier usuario o evaluador del TFM pueda probar el flujo completo sin configurar cuentas externas.

## 2. Usuarios y Roles
1. **Cliente (WhatsApp, Telegram o Simulador Web):**
   - Consulta la carta (platos, ingredientes, precios y alérgenos).
   - Pide recomendaciones según gustos, restricciones alimentarias/alérgenos y presupuesto.
   - Realiza pedidos para recoger hablando en lenguaje natural y los confirma con un botón interactivo.
   - Recibe aviso automático cuando su pedido está listo para recoger.
   - Reserva mesas, consulta sus reservas y las modifica o cancela de forma autónoma.
2. **Administrador del Restaurante (Panel Web con Login):**
   - Visualiza el resumen operativo del día y recibe **alertas** cuando un cliente modifica o cancela una reserva/pedido.
   - Gestiona el ciclo de vida de los pedidos entrantes (disparando el aviso de *"Pedido listo"* al cliente con un clic).
   - Consulta y gestiona las reservas sincronizadas con Google Calendar.
   - Consulta la carta activa (leída desde `data/carta.md` en el MVP).
   - Genera resúmenes de **Insights con IA** a partir de las conversaciones de los clientes.

## 3. Funcionalidades del MVP (In Scope)

### A. Asistente Conversacional con IA (WhatsApp + Telegram + Simulador)
- **Resolución de dudas sobre la carta:** Responde con precisión sobre ingredientes, precios y alérgenos consultando el `MenuProvider` (`data/carta.md` en el MVP, preparado para conectarse al TPV en el futuro).
- **Recomendaciones inteligentes:** Propone combinaciones de platos filtrando por ingredientes deseados, exclusión de alérgenos y presupuesto máximo indicado por el cliente.
- **Toma de pedidos en lenguaje natural + Upselling:** Interpreta el pedido del cliente, sugiere de forma natural bebidas, entrantes o postres antes de cerrar, calcula el importe exacto y estima la hora de recogida.
- **Cálculo dinámico del tiempo de preparación:** Estima los minutos de espera en función de la carga actual de pedidos activos recientes en el local.
- **Confirmación mediante botón interactivo:** Antes de enviar el pedido a cocina, el bot crea un borrador (`draft`) y envía el resumen con botones nativos (`Confirmar pedido` / `Cancelar`) en WhatsApp, Telegram y Simulador.
- **Aviso automático de "Pedido listo":** Cuando el restaurante marca el pedido como listo en el panel, el sistema envía automáticamente un mensaje al cliente por el canal desde el que pidió.
- **Reservas en Google Calendar:** Comprueba disponibilidad y crea eventos directamente en el calendario de Google del local (con modo *mock* automático si no hay credenciales configuradas en entornos de prueba).
- **Cancelación y modificación autónoma con alertas:** El cliente puede modificar o cancelar sus reservas o pedidos desde el chat. El sistema actualiza SQLite y Google Calendar, y genera automáticamente una **alerta no leída** en el panel del restaurante.

### B. Panel de Administración (Reflex)
- **Autenticación:** Pantalla de login con usuario y contraseña (con credenciales de prueba precargadas para la evaluación del TFM).
- **Dashboard y Centro de Alertas:** Métricas del día (pedidos activos, reservas de hoy, facturación estimada) y listado de alertas recientes por cancelaciones o modificaciones autónomas.
- **Gestión de Pedidos (Para Recoger):** Vista organizada por estado (`confirmado` -> `en preparación` -> `listo` -> `entregado`) mostrando artículos, importe, canal y hora estimada de recogida. Al pasar a `listo`, se dispara el aviso automático al cliente.
- **Gestión de Reservas:** Agenda de reservas sincronizadas con Google Calendar, permitiendo filtrar por fecha y actualizar estados.
- **Visor de Carta:** Vista de consulta de los productos cargados actualmente desde el `MenuProvider` (`data/carta.md`).
- **Módulo de Insights con IA:** Botón para analizar las conversaciones almacenadas y generar un informe en Markdown con patrones detectados (platos/opciones demandadas que no están en carta, dudas frecuentes, franjas horarias con mayor demanda, etc.).
- **Simulador de Bot (Demo TFM):** Interfaz de chat integrada en la web que utiliza el mismo motor de IA, soporta los botones interactivos de confirmación y muestra en vivo el aviso de *"Pedido listo"* cuando se actualiza desde el panel.

## 4. Fuera de Alcance del MVP (Out of Scope)
Para mantener el alcance controlado y asegurar la calidad del TFM, NO se incluirá en esta versión:
- Handoff humano / botón de "Pausar bot" para intervención manual en el chat.
- Integración directa con un software de TPV real (se deja preparada la arquitectura mediante `MenuProvider`).
- Pasarela de pagos online (el pago se realiza al recoger en el local).
- Gestión de reparto a domicilio (delivery).
- Soporte multi-restaurante (multi-tenant).
- Procesamiento de notas de voz o imágenes en WhatsApp/Telegram.
- Impresión física de tickets en cocina.

## 5. Criterios de Éxito (TFM)
1. La aplicación está desplegada en HTTPS (subdominio de `valhia`) con datos semilla realistas y credenciales de prueba documentadas en el `README.md`.
2. Desde el **Simulador Web** (y/o WhatsApp/Telegram), un usuario puede preguntar por alérgenos, pedir una recomendación con presupuesto cerrado y realizar un pedido confirmándolo mediante botón interactivo.
3. El pedido aparece en el panel con el tiempo estimado calculado dinámicamente; al marcarlo como **Listo**, el cliente recibe el aviso automático en su chat.
4. Una reserva creada por el bot se registra en SQLite y Google Calendar; si el cliente la modifica o cancela por chat, se actualiza el calendario y aparece una alerta en el panel.
5. El módulo de **Insights** genera un resumen útil y coherente basado en las conversaciones registradas.