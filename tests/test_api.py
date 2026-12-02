import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import criar_app, Fila

TOKEN = 't' * 40
HEADERS = {'Authorization': 'Bearer ' + TOKEN}
CPF = '00000000000'


def esperar_status(client, jid, desejado):
    deadline = time.monotonic() + 7
    while time.monotonic() < deadline:
        r = client.get('/api/v1/consultas/c6/' + jid, headers=HEADERS)
        assert r.status_code == 200
        if r.json()['status'] == desejado:
            return r.json()
        time.sleep(.05)
    raise AssertionError('Estado não alcançado: ' + desejado)


@pytest.fixture
def receptor():
    recebidos = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            recebidos.append((body, self.headers.get('Idempotency-Key'), self.headers.get('Authorization')))
            self.send_response(204)
            self.end_headers()
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/resultado', recebidos
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def config(tmp_path, url):
    return {'DB_PATH': str(tmp_path / 'fila.sqlite3'), 'C6_LOGIN': 'teste', 'C6_SENHA': 'teste',
            'API_TOKEN': TOKEN, 'WEBHOOK_RESULTADO_URL': url, 'WEBHOOK_TOKEN': 'teste-webhook'}


def test_integracao(tmp_path, receptor):
    url, recebidos = receptor
    chamadas = []
    def consulta(cpf, conf):
        chamadas.append(cpf)
        return {'sucesso': True, 'cpf_validado': False, 'numero_proposta': '123', 'etapa_proposta': 'Teste',
                'valor_financiado': 'R$ 100,00', 'valor_liberado_ao_cliente': 'R$ 90,00',
                'qtd_parcelas': 12, 'seguro_protecao_financeira': 'R$ 10,00', 'informacoes': [], 'texto_completo': 'Teste'}
    cfg = config(tmp_path, url)
    with TestClient(criar_app(cfg, consulta=consulta)) as client:
        assert client.post('/api/v1/consultas/c6', json={'cpf': CPF}).status_code == 401
        assert client.post('/api/v1/consultas/c6', json={'cpf': 'abc'}, headers=HEADERS).status_code == 422
        ids = []
        for cpf in ('000.000.000-00', '11111111111'):
            r = client.post('/api/v1/consultas/c6', json={'cpf': cpf}, headers=HEADERS)
            assert r.status_code == 202
            ids.append(r.json()['request_id'])
        for jid in ids:
            assert esperar_status(client, jid, 'entregue')['sucesso'] is True
        assert chamadas == [CPF, '11111111111']
        assert [x[0]['cpf_consultado'] for x in recebidos] == chamadas
        assert [x[1] for x in recebidos] == ids
        assert all(x[2] == 'Bearer teste-webhook' for x in recebidos)
        assert recebidos[0][0]['qtd_parcelas'] == 12
        for jid in ids:
            job = Fila(cfg['DB_PATH']).obter(jid)
            assert job['cpf'] is None and job['resultado'] is None


def test_falha_consulta(tmp_path, receptor):
    url, recebidos = receptor
    def consulta(cpf, conf):
        raise RuntimeError('erro simulado')
    with TestClient(criar_app(config(tmp_path, url), consulta=consulta)) as client:
        r = client.post('/api/v1/consultas/c6', json={'cpf': CPF}, headers=HEADERS)
        jid = r.json()['request_id']
        assert esperar_status(client, jid, 'entregue')['sucesso'] is False
        assert recebidos[0][0]['erro'] == 'RuntimeError'


def test_webhook_nao_configurado(tmp_path):
    with TestClient(criar_app(config(tmp_path, ''))) as client:
        assert client.post('/api/v1/consultas/c6', json={'cpf': CPF}, headers=HEADERS).status_code == 503


def test_retry_e_recuperacao(tmp_path):
    fila = Fila(tmp_path / 'fila.sqlite3')
    jid = fila.inserir(CPF)
    job = fila.retirar('na_fila', 'consultando')
    assert job['id'] == jid
    fila.recuperar()
    assert fila.retirar('na_fila', 'consultando')['id'] == jid
    fila.concluir_consulta(jid, {'sucesso': True, 'request_id': jid})
    job = fila.retirar('webhook_pendente', 'enviando_webhook')
    fila.concluir_envio(job, 'HTTP_500')
    assert fila.obter(jid)['estado'] == 'webhook_pendente'
    assert fila.obter(jid)['tentativas'] == 1
    assert fila.retirar('na_fila', 'consultando') is None
    with fila.db() as db:
        db.execute('UPDATE jobs SET proxima=0 WHERE id=?', (jid,))
    retry = fila.retirar('webhook_pendente', 'enviando_webhook')
    assert json.loads(retry['resultado'])['request_id'] == jid
    fila.concluir_envio(retry)
    assert fila.obter(jid)['estado'] == 'entregue'
