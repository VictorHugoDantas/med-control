"""API HTTP do MedControl.

Expõe as mesmas funções do menu do terminal (cadastrar, listar, remover e
buscar CEP) e a rota /metrics para o Prometheus.

Rodar local:  python src/api.py
No container: gunicorn (ver docker-compose.yml)
"""
import logging
import os
import secrets
import threading
import time

from flask import Flask, Response, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from werkzeug.exceptions import HTTPException

import api_client
import med_manager
from observabilidade import (
    APP_COMMIT,
    APP_VERSION,
    CONSULTAS_CEP,
    EM_ANDAMENTO,
    LATENCIA,
    MEDICAMENTOS,
    REQUISICOES,
    configurar_logs,
)

log = configurar_logs()
app = Flask(__name__)

# o arquivo JSON não aguenta duas escritas ao mesmo tempo
_trava = threading.Lock()

# Usado só para demonstração / teste de alertas.
# FALHA_SIMULADA_PCT=20 faz 20% das requisições da API responderem 500.
# LATENCIA_EXTRA_MS=300 adiciona 300ms em cada requisição da API.
FALHA_SIMULADA_PCT = int(os.environ.get("FALHA_SIMULADA_PCT", "0"))
LATENCIA_EXTRA_MS = int(os.environ.get("LATENCIA_EXTRA_MS", "0"))

ROTAS_INTERNAS = {"/metrics", "/health"}


def _contar_medicamentos():
    try:
        return len(med_manager.listar_medicamentos())
    except Exception:
        return 0


MEDICAMENTOS.set_function(_contar_medicamentos)


# ---------- Instrumentação ----------

@app.before_request
def antes():
    g.inicio = time.perf_counter()
    EM_ANDAMENTO.inc()

    if request.path in ROTAS_INTERNAS:
        return None
    if LATENCIA_EXTRA_MS > 0:
        time.sleep(LATENCIA_EXTRA_MS / 1000)
    if FALHA_SIMULADA_PCT > 0 and secrets.randbelow(100) < FALHA_SIMULADA_PCT:
        raise RuntimeError("falha simulada (FALHA_SIMULADA_PCT)")
    return None


@app.after_request
def depois(resposta):
    duracao = time.perf_counter() - g.get("inicio", time.perf_counter())
    # usa o padrão da rota (/api/cep/<cep>) e não a URL real, senão
    # cada CEP diferente viraria uma série nova no Prometheus
    rota = request.url_rule.rule if request.url_rule else "desconhecida"

    if request.path != "/metrics":
        REQUISICOES.labels(request.method, rota, str(resposta.status_code)).inc()
        LATENCIA.labels(request.method, rota).observe(duracao)

    if request.path not in ROTAS_INTERNAS:
        nivel = logging.ERROR if resposta.status_code >= 500 else (
            logging.WARNING if resposta.status_code >= 400 else logging.INFO
        )
        log.log(nivel, "requisicao", extra={"extras": {
            "metodo": request.method,
            "rota": rota,
            "caminho": request.path,
            "status": resposta.status_code,
            "duracao_ms": round(duracao * 1000, 2),
        }})
    return resposta


@app.teardown_request
def finalizar(_erro):
    EM_ANDAMENTO.dec()


@app.errorhandler(Exception)
def erro_inesperado(erro):
    if isinstance(erro, HTTPException):
        return jsonify(erro=erro.description), erro.code
    log.exception("erro nao tratado", extra={"extras": {"caminho": request.path}})
    return jsonify(erro="erro interno"), 500


# ---------- Rotas ----------

@app.get("/health")
def health():
    return jsonify(status="ok", versao=APP_VERSION, commit=APP_COMMIT)


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)


@app.get("/api/medicamentos")
def listar():
    with _trava:
        return jsonify(med_manager.listar_medicamentos())


@app.post("/api/medicamentos")
def adicionar():
    dados = request.get_json(silent=True) or {}
    try:
        with _trava:
            novo = med_manager.adicionar_medicamento(
                dados.get("nome", ""), dados.get("dosagem", ""), dados.get("horario", "")
            )
    except ValueError as e:
        return jsonify(erro=str(e)), 400
    return jsonify(novo), 201


@app.delete("/api/medicamentos/<nome>")
def remover(nome):
    with _trava:
        removido = med_manager.remover_medicamento(nome)
    if not removido:
        return jsonify(erro=f"medicamento '{nome}' não encontrado"), 404
    return "", 204


@app.get("/api/cep/<cep>")
def buscar_cep(cep):
    limpo = cep.replace("-", "").strip()
    if len(limpo) != 8 or not limpo.isdigit():
        CONSULTAS_CEP.labels("invalido").inc()
        return jsonify(erro="CEP deve ter 8 números"), 400

    endereco = api_client.buscar_endereco_por_cep(limpo)
    if endereco is None:
        CONSULTAS_CEP.labels("nao_encontrado").inc()
        return jsonify(erro="CEP não encontrado ou ViaCEP indisponível"), 404

    CONSULTAS_CEP.labels("ok").inc()
    return jsonify(endereco)


if __name__ == "__main__":
    porta = int(os.environ.get("PORT", "8000"))
    log.info("api iniciada", extra={"extras": {"porta": porta}})
    app.run(host="127.0.0.1", port=porta)
