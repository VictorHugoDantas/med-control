"""Logs estruturados (JSON) e métricas Prometheus da API."""
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

from prometheus_client import Counter, Gauge, Histogram, Info

APP_VERSION = os.environ.get("APP_VERSION", "dev")
APP_COMMIT = os.environ.get("APP_COMMIT", "local")


# ---------- Métricas ----------

REQUISICOES = Counter(
    "medcontrol_http_requests_total",
    "Total de requisições HTTP recebidas",
    ["metodo", "rota", "status"],
)

LATENCIA = Histogram(
    "medcontrol_http_request_duration_seconds",
    "Tempo de resposta das requisições HTTP",
    ["metodo", "rota"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)

EM_ANDAMENTO = Gauge(
    "medcontrol_http_requests_in_progress",
    "Requisições sendo processadas no momento",
)

MEDICAMENTOS = Gauge(
    "medcontrol_medicamentos_cadastrados",
    "Quantidade de medicamentos cadastrados",
)

CONSULTAS_CEP = Counter(
    "medcontrol_cep_consultas_total",
    "Consultas feitas na API do ViaCEP",
    ["resultado"],
)

INFO = Info("medcontrol_app", "Versão da aplicação em execução")
INFO.info({"version": APP_VERSION, "commit": APP_COMMIT})

INICIO = Gauge("medcontrol_app_start_time_seconds", "Horário em que a API subiu")
INICIO.set(time.time())


# ---------- Logs ----------

class FormatoJson(logging.Formatter):
    """Uma linha JSON por evento, fácil de filtrar no Loki com `| json`."""

    def format(self, record):
        evento = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "versao": APP_VERSION,
        }
        extras = getattr(record, "extras", None)
        if extras:
            evento.update(extras)
        if record.exc_info:
            evento["erro"] = self.formatException(record.exc_info)
        return json.dumps(evento, ensure_ascii=False)


def configurar_logs():
    nivel = os.environ.get("LOG_LEVEL", "INFO").upper()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(FormatoJson())

    raiz = logging.getLogger()
    raiz.handlers = [handler]
    raiz.setLevel(nivel)

    # o log de acesso do werkzeug duplicaria o nosso
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    return logging.getLogger("medcontrol")
