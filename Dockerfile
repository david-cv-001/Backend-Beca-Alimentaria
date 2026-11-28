# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

ENV MODELS_DIR=/app/models

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    libgomp1 \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# 1) Instala dependencias primero (capa cacheable). Se usa --no-install-project
#    porque el código todavía no está copiado; así no intenta construir `app`.
COPY pyproject.toml uv.lock* README.md ./
RUN uv sync --frozen --no-dev --no-install-project --extra biometrics 2>/dev/null \
    || uv sync --no-dev --no-install-project --extra biometrics

# 2) Copia el código y termina de instalar (ahora sí incluye el paquete `app`).
COPY . .
# Modelos verificados dentro de la imagen: no hay descargas en tiempo de ejecución.
RUN bash scripts/download_models.sh "$MODELS_DIR"
RUN uv sync --frozen --no-dev --extra biometrics 2>/dev/null || uv sync --no-dev --extra biometrics

EXPOSE 8080

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
