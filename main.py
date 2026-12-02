"""API de consultas C6; execute com python main.py (um processo)."""
import hmac
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import requests
from dotenv import dotenv_values
from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, StrictStr

PASTA = Path(__file__).resolve().parent
LOG = logging.getLogger('auto-verif-c6')


def carregar_config():
    return {**dotenv_values(PASTA / '.env', interpolate=False), **os.environ}


class Pedido(BaseModel):
    cpf: StrictStr


class Fila:
    def __init__(self, caminho, limite=100, tentativas=6, retencao=86400):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.limite, self.tentativas, self.retencao = limite, tentativas, retencao
        with self.db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, cpf TEXT, estado TEXT NOT NULL,
                criado REAL NOT NULL, atualizado REAL NOT NULL,
                proxima REAL NOT NULL DEFAULT 0, tentativas INTEGER NOT NULL DEFAULT 0,
                resultado TEXT, sucesso INTEGER, erro_entrega TEXT
            )''')
        os.chmod(self.caminho, 0o600)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.caminho, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def recuperar(self):
        with self.db() as db:
            db.execute("UPDATE jobs SET estado='na_fila' WHERE estado='consultando'")
            db.execute("UPDATE jobs SET estado='webhook_pendente' WHERE estado='enviando_webhook'")

    def inserir(self, cpf):
        agora = time.time()
        jid = str(uuid.uuid4())
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            ativos = db.execute("SELECT COUNT(*) FROM jobs WHERE estado NOT IN ('entregue','falha_webhook')").fetchone()[0]
            if ativos >= self.limite:
                return None
            db.execute('INSERT INTO jobs(id,cpf,estado,criado,atualizado) VALUES (?,?,?,?,?)',
                       (jid, cpf, 'na_fila', agora, agora))
        return jid

    def obter(self, jid):
        with self.db() as db:
            row = db.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
            return dict(row) if row else None

    def retirar(self, estado, novo):
        agora = time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM jobs WHERE estado=? AND proxima<=? ORDER BY criado LIMIT 1',
                             (estado, agora)).fetchone()
            if not row:
                return None
            db.execute('UPDATE jobs SET estado=?, atualizado=? WHERE id=?', (novo, agora, row['id']))
            return dict(row)

    def concluir_consulta(self, jid, resultado):
        with self.db() as db:
            db.execute("UPDATE jobs SET estado='webhook_pendente', resultado=?, sucesso=?, atualizado=?, proxima=0 WHERE id=?",
                       (json.dumps(resultado, ensure_ascii=False), int(bool(resultado.get('sucesso'))), time.time(), jid))

    def concluir_envio(self, job, erro=None):
        agora = time.time()
        n = job['tentativas'] + 1
        if erro is None:
            # Remove CPF e payload localmente após confirmação do receptor.
            with self.db() as db:
                db.execute("UPDATE jobs SET estado='entregue', cpf=NULL, resultado=NULL, tentativas=?, atualizado=?, erro_entrega=NULL WHERE id=?",
                           (n, agora, job['id']))
            return
        terminal = n >= self.tentativas
        intervalo = min(300, 5 * 2 ** (n - 1))
        with self.db() as db:
            db.execute('UPDATE jobs SET estado=?, tentativas=?, atualizado=?, proxima=?, erro_entrega=? WHERE id=?',
                       ('falha_webhook' if terminal else 'webhook_pendente', n, agora, agora + intervalo, erro, job['id']))

    def limpar(self):
        with self.db() as db:
            db.execute("DELETE FROM jobs WHERE estado IN ('entregue','falha_webhook') AND atualizado<?", (time.time()-self.retencao,))


def consultar(cpf, config):
    # Importa Selenium somente no worker, não na inicialização do servidor HTTP.
    from consulta_c6 import consultar_c6
    return consultar_c6(cpf, config)


def url_webhook_valida(config):
    try:
        url = str(config.get('WEBHOOK_RESULTADO_URL') or '').strip()
        partes = urlsplit(url)
        return bool(partes.hostname and not partes.username and not partes.password and not partes.fragment and (
            partes.scheme == 'https' or (partes.scheme == 'http' and (
                partes.hostname in ('localhost', '127.0.0.1', '::1') or
                str(config.get('ALLOW_HTTP_WEBHOOK') or 'false').lower() == 'true'))))
    except ValueError:
        return False


def enviar_webhook(payload, config):
    headers = {'Idempotency-Key': payload['request_id'], 'X-Request-ID': payload['request_id']}
    if config.get('WEBHOOK_TOKEN'):
        headers['Authorization'] = 'Bearer ' + config['WEBHOOK_TOKEN']
    try:
        with requests.post(config['WEBHOOK_RESULTADO_URL'].strip(), json=payload, headers=headers,
                           timeout=(5, 20), allow_redirects=False) as r:
            if not 200 <= r.status_code < 300:
                return f'HTTP_{r.status_code}'
    except requests.RequestException as erro:
        return type(erro).__name__
    return None


def worker(fila, config, parar, consulta, envio):
    while not parar.is_set():
        try:
            fila.limpar()
            # Prioriza resultados prontos, mas uma falha de webhook não impede novas consultas.
            job = fila.retirar('webhook_pendente', 'enviando_webhook')
            if job:
                try:
                    erro = envio(json.loads(job['resultado']), config)
                except Exception as e:
                    erro = type(e).__name__
                fila.concluir_envio(job, erro)
                LOG.info('Webhook %s: %s', job['id'], erro or 'entregue')
                continue
            job = fila.retirar('na_fila', 'consultando')
            if not job:
                parar.wait(0.5)
                continue
            LOG.info('Consulta iniciada: %s', job['id'])
            try:
                resultado = consulta(job['cpf'], config)
                if not isinstance(resultado, dict):
                    raise TypeError('Resultado inválido')
            except Exception as e:
                resultado = {'sucesso': False, 'cpf_validado': False, 'etapa': 'Execução', 'erro': type(e).__name__}
            # CPF é o identificador solicitado; não afirma que a proposta foi validada.
            resultado.update(request_id=job['id'], cpf_consultado=job['cpf'])
            fila.concluir_consulta(job['id'], resultado)
        except Exception:
            LOG.error('Falha interna no worker; reiniciando estados interrompidos.')
            try:
                fila.recuperar()
            except Exception:
                pass
            parar.wait(2)


def criar_app(config=None, consulta=consultar, envio=enviar_webhook):
    config = carregar_config() if config is None else config
    fila = Fila(config.get('DB_PATH') or PASTA / 'dados' / 'fila.sqlite3',
                limite=int(config.get('LIMITE_FILA') or 100),
                tentativas=int(config.get('WEBHOOK_TENTATIVAS') or 6),
                retencao=int(config.get('RETENCAO_SEGUNDOS') or 86400))
    parar = threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        fila.recuperar()
        parar.clear()
        t = threading.Thread(target=worker, args=(fila, config, parar, consulta, envio), daemon=True)
        t.start()
        try:
            yield
        finally:
            parar.set()
            t.join(timeout=5)

    app = FastAPI(title='Auto-Verif C6', version='1.0.0', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def autenticar(token):
        esperado = str(config.get('API_TOKEN') or '')
        if not esperado or len(esperado) < 32:
            raise HTTPException(503, 'API_TOKEN não configurado corretamente.')
        if not token or not hmac.compare_digest(token.encode(), ('Bearer '+esperado).encode()):
            raise HTTPException(401, 'Não autorizado.', headers={'WWW-Authenticate': 'Bearer'})

    @app.get('/health')
    def health():
        return {'status': 'ok'}

    @app.post('/api/v1/consultas/c6', status_code=202)
    def criar(pedido: Pedido, response: Response, authorization: str | None = Header(default=None)):
        autenticar(authorization)
        if not config.get('C6_LOGIN') or not config.get('C6_SENHA'):
            raise HTTPException(503, 'Credenciais C6 não configuradas.')
        if not url_webhook_valida(config):
            raise HTTPException(503, 'WEBHOOK_RESULTADO_URL não configurado ou inválido.')
        raw = pedido.cpf.strip()
        if not re.fullmatch(r'(?:[0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2})', raw):
            raise HTTPException(422, 'Informe o CPF como texto, com 11 dígitos (com ou sem máscara).')
        cpf = re.sub(r'\D', '', raw)
        jid = fila.inserir(cpf)
        if not jid:
            raise HTTPException(429, 'Fila cheia. Tente novamente mais tarde.')
        response.headers['Location'] = f'/api/v1/consultas/c6/{jid}'
        return {'aceito': True, 'request_id': jid, 'status': 'na_fila'}

    @app.get('/api/v1/consultas/c6/{request_id}')
    def status(request_id: str, authorization: str | None = Header(default=None)):
        autenticar(authorization)
        job = fila.obter(request_id)
        if not job:
            raise HTTPException(404, 'Consulta não encontrada.')
        return {'request_id': job['id'], 'status': job['estado'], 'sucesso': None if job['sucesso'] is None else bool(job['sucesso']),
                'tentativas_webhook': job['tentativas'], 'erro_webhook': job['erro_entrega']}

    return app


def main():
    import uvicorn
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    os.umask(0o077)
    config = carregar_config()
    # Apenas um processo: o worker Selenium pertence ao lifespan da API.
    uvicorn.run(criar_app(config), host=config.get('API_HOST') or '127.0.0.1',
                port=int(config.get('API_PORT') or 6780), workers=1, access_log=False)


if __name__ == '__main__':
    main()
