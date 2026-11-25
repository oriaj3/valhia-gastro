FROM python:3.12-slim

ARG API_URL=http://localhost:8000

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GRANIAN_WORKERS=1 \
    API_URL=${API_URL}

WORKDIR /app

# Dependencias mínimas del sistema para Reflex (bun/unzip/curl y healthcheck)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    unzip \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Instalar dependencias Python
COPY pyproject.toml README.md ./
COPY core/ ./core/
COPY valhia_comanda/ ./valhia_comanda/
COPY rxconfig.py ./
COPY data/carta.md ./data/carta.md

RUN pip install --no-cache-dir .

# Pre-inicializar Reflex y compilar el frontend en producción con API_URL
RUN reflex init \
    && reflex export --no-zip --frontend-only --env prod --zip-dest-dir /tmp/rx_export \
    && rm -rf /tmp/rx_export

COPY entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]
