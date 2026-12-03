"""Gera tráfego na API para popular o dashboard do Grafana.

Uso:
    python scripts/gerar_trafego.py                 # 60 segundos, ~5 req/s
    python scripts/gerar_trafego.py --segundos 300 --rps 10
    python scripts/gerar_trafego.py --url http://127.0.0.1:8000

Mistura requisições normais com algumas inválidas (400/404) para o painel
de erros não ficar vazio.
"""
import argparse
import random
import time

import requests

REMEDIOS = ["Losartana", "Metformina", "Dipirona", "Omeprazol", "Sinvastatina", "AAS"]
CEPS_VALIDOS = ["70040010", "01001000", "20040002"]


def uma_requisicao(base):
    sorteio = random.random()
    nome = random.choice(REMEDIOS)

    if sorteio < 0.40:
        return requests.get(f"{base}/api/medicamentos", timeout=5)
    if sorteio < 0.60:
        corpo = {"nome": nome, "dosagem": f"{random.choice([25, 50, 100])}mg", "horario": "08:00"}
        return requests.post(f"{base}/api/medicamentos", json=corpo, timeout=5)
    if sorteio < 0.72:
        return requests.delete(f"{base}/api/medicamentos/{nome}", timeout=5)
    if sorteio < 0.82:
        return requests.get(f"{base}/api/cep/{random.choice(CEPS_VALIDOS)}", timeout=10)
    if sorteio < 0.90:
        # cadastro sem nome -> 400
        return requests.post(f"{base}/api/medicamentos", json={"dosagem": "10mg"}, timeout=5)
    if sorteio < 0.95:
        return requests.get(f"{base}/api/cep/123", timeout=5)
    return requests.get(f"{base}/api/nao-existe", timeout=5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--segundos", type=int, default=60)
    parser.add_argument("--rps", type=float, default=5)
    args = parser.parse_args()

    fim = time.time() + args.segundos
    contagem = {}
    while time.time() < fim:
        try:
            r = uma_requisicao(args.url)
            contagem[r.status_code] = contagem.get(r.status_code, 0) + 1
        except requests.RequestException as e:
            contagem["falha_conexao"] = contagem.get("falha_conexao", 0) + 1
            print("erro:", e)
        time.sleep(1 / args.rps)

    print("Respostas por status:", contagem)


if __name__ == "__main__":
    main()
