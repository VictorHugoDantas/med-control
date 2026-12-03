#!/usr/bin/env bash
# Sobe a API a partir da imagem, espera o /health responder e confere se o
# /metrics está expondo as métricas da aplicação.
set -euo pipefail

IMAGE="$1"
NOME="smoke-api-$$"

docker run -d --rm --name "$NOME" -p 18000:8000 "$IMAGE" \
  gunicorn --pythonpath /app/src --bind 0.0.0.0:8000 api:app > /dev/null
trap 'docker stop "$NOME" > /dev/null 2>&1 || true' EXIT

for _ in $(seq 1 20); do
  if curl -fs http://localhost:18000/health > /dev/null; then
    break
  fi
  sleep 1
done

curl -fs http://localhost:18000/health
echo
curl -fs -X POST http://localhost:18000/api/medicamentos \
  -H 'Content-Type: application/json' \
  -d '{"nome":"Teste","dosagem":"1mg","horario":"08:00"}' > /dev/null

if curl -fs http://localhost:18000/metrics | grep -q 'medcontrol_http_requests_total{.*status="201"'; then
  echo "Smoke test da API OK"
else
  echo "Smoke test da API falhou: métrica não encontrada"
  docker logs "$NOME"
  exit 1
fi
