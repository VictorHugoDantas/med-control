# syntax=docker/dockerfile:1

FROM python:3.11-slim AS builder

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


FROM python:3.11-slim

ARG VERSION=dev
ARG COMMIT=local
LABEL org.opencontainers.image.title="med-control" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}" \
      org.opencontainers.image.source="https://github.com/VictorHugoDantas/med-control"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    APP_VERSION=${VERSION} \
    APP_COMMIT=${COMMIT}

# atualiza os pacotes do sistema para pegar as correções de segurança da imagem base
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

# setuptools e wheel vêm na imagem base mas não são usados pela aplicação.
# O Trivy apontou CVEs HIGH neles (wheel e jaraco.context), então saem da imagem.
RUN pip uninstall -y setuptools wheel

COPY --from=builder /install /usr/local

RUN useradd --create-home --uid 1000 medcontrol \
    && mkdir -p /data \
    && chown medcontrol:medcontrol /data

WORKDIR /app
COPY src/ ./src/
COPY VERSION .

USER medcontrol
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000

# Por padrão sobe o menu do terminal. A API é iniciada pelo docker-compose
# (serviço "api") com o gunicorn.
CMD ["python", "/app/src/main.py"]
