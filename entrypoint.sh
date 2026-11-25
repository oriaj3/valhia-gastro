#!/usr/bin/env bash
set -euo pipefail

# 1 único worker obligatorio: sin Redis, el estado de sesión/login de Reflex vive en memoria.
export GRANIAN_WORKERS=1

echo "[valhia-comanda] Inicializando base de datos SQLite WAL y seed idempotente..."
python -m core.db.seed

echo "[valhia-comanda] Arrancando Reflex 0.11.0 en modo producción (puerto único 8000)..."
exec reflex run --env prod --single-port --frontend-port 8000 --backend-port 8000 --backend-host 0.0.0.0
