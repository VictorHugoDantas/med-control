import os
import sys

import pytest
import responses

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../src')))
import api
import med_manager

TEST_FILE = "test_api_medicamentos.json"


@pytest.fixture
def cliente():
    med_manager.FILE_PATH = TEST_FILE
    if os.path.exists(TEST_FILE):
        os.remove(TEST_FILE)
    api.app.config["TESTING"] = True
    with api.app.test_client() as c:
        yield c
    if os.path.exists(TEST_FILE):
        os.remove(TEST_FILE)


def test_health(cliente):
    r = cliente.get("/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"


def test_cadastrar_listar_e_remover(cliente):
    r = cliente.post("/api/medicamentos", json={"nome": "Losartana", "dosagem": "50mg", "horario": "08:00"})
    assert r.status_code == 201

    lista = cliente.get("/api/medicamentos").get_json()
    assert len(lista) == 1
    assert lista[0]["nome"] == "Losartana"

    assert cliente.delete("/api/medicamentos/losartana").status_code == 204
    assert cliente.get("/api/medicamentos").get_json() == []


def test_cadastro_invalido_retorna_400(cliente):
    r = cliente.post("/api/medicamentos", json={"nome": "", "dosagem": "50mg", "horario": "08:00"})
    assert r.status_code == 400


def test_remover_inexistente_retorna_404(cliente):
    assert cliente.delete("/api/medicamentos/Dipirona").status_code == 404


def test_cep_invalido_retorna_400(cliente):
    assert cliente.get("/api/cep/123").status_code == 400


@responses.activate
def test_cep_valido(cliente):
    responses.add(
        responses.GET,
        "https://viacep.com.br/ws/70040010/json/",
        json={"cep": "70040-010", "localidade": "Brasília", "uf": "DF"},
        status=200,
    )
    r = cliente.get("/api/cep/70040-010")
    assert r.status_code == 200
    assert r.get_json()["uf"] == "DF"


def test_metrics_registra_requisicoes(cliente):
    cliente.get("/api/medicamentos")
    corpo = cliente.get("/metrics").get_data(as_text=True)
    assert "medcontrol_http_requests_total" in corpo
    assert 'rota="/api/medicamentos"' in corpo
    assert "medcontrol_http_request_duration_seconds_bucket" in corpo
    assert "medcontrol_app_info" in corpo
