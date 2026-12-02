# Auto-Verif C6

API para consultar propostas no portal C6 Auto com Selenium, a partir do CPF informado pelo sistema da Soma, e entregar o resultado em um webhook.

## Contrato da API

- Endpoint local: `POST http://127.0.0.1:6780/api/v1/consultas/c6`.
- URL pública proposta após configuração do proxy HTTPS: `https://somasoluciona.vps-kinghost.net/api/v1/consultas/c6` (não publicada nem testada na VPS).
- Cabeçalhos: `Content-Type: application/json` e `Authorization: Bearer <API_TOKEN>`.
- Corpo: `{"cpf":"00000000000"}` (exemplo fictício; CPF deve ser string, com ou sem máscara).
- HTTP 202: `{"aceito":true,"request_id":"<uuid>","status":"na_fila"}`.
- HTTP 401: token incorreto; 422: formato inválido; 429: fila cheia; 503: configuração incompleta.
- A requisição é feita pelo backend do sistema, nunca diretamente pelo JavaScript público com o token embutido.
- Consulta de status: `GET /api/v1/consultas/c6/<request_id>` com o mesmo token. Retorna status, sucesso (quando apurado), tentativas e erro de entrega, sem devolver dados pessoais.
- `GET /health` local confirma a disponibilidade HTTP, não a disponibilidade do C6.

## Webhook de resultado

O serviço envia um POST JSON para `WEBHOOK_RESULTADO_URL`, tanto em sucesso como em falha de consulta. A URL é configurada no servidor e não é recebida do sistema solicitante. Se houver `WEBHOOK_TOKEN`, será enviado como Bearer. O receptor deve retornar HTTP 2xx somente após aceitar o resultado.

Exemplo ilustrativo de sucesso:

```json
{
  "request_id": "00000000-0000-4000-8000-000000000000",
  "sucesso": true,
  "cpf_validado": false,
  "cpf_consultado": "00000000000",
  "numero_proposta": "123456789",
  "etapa_proposta": "Análise de crédito",
  "valor_financiado": "R$ 35.000,00",
  "valor_liberado_ao_cliente": "R$ 30.000,00",
  "qtd_parcelas": 48,
  "seguro_protecao_financeira": "R$ 1.000,00",
  "informacoes": ["Valor financiado", "R$ 35.000,00"],
  "texto_completo": "Valor financiado\nR$ 35.000,00"
}
```

Exemplo de falha:

```json
{
  "request_id": "00000000-0000-4000-8000-000000000000",
  "sucesso": false,
  "cpf_validado": false,
  "cpf_consultado": "00000000000",
  "etapa": "Expandir informações",
  "erro": "Expansão automática falhou."
}
```

O cabeçalho `Idempotency-Key` e o campo `request_id` são iguais e permanecem iguais em todas as retentativas. Deduplicar no receptor pelo request_id: se a entrega for aceita, mas a conexão falhar antes da confirmação, o webhook poderá receber duplicatas. Não repetir a consulta bancária quando somente o webhook falhar.

Estados: `na_fila`, `consultando`, `webhook_pendente`, `enviando_webhook`, `entregue`, `falha_webhook`. `entregue` significa que o webhook aceitou o resultado, não que a consulta bancária foi bem-sucedida. O campo `sucesso` diferencia os casos. A fila SQLite conserva os trabalhos em reinícios. Consultas interrompidas podem ser executadas novamente; envios interrompidos podem ser repetidos.

## Configuração

O `.env.example` documenta todas as variáveis. O `.env` real deve conter credenciais e tokens próprios, nunca ser commitado. O CPF não fica mais no `.env`; é recebido no POST. O webhook precisa ser definido antes de aceitar consultas. O serviço usa HTTPS para o webhook por padrão (HTTP loopback é permitido para teste; HTTP interno requer configuração explícita).

`HEADLESS=true` é o padrão para VPS. A rotina Selenium foi adaptada do main.py que já funcionava, incluindo os cinco segundos de espera, a estabilidade do card, a expansão e a captura do número somente no final. Não foram acrescentadas verificações do CPF na proposta nem do número da proposta. `cpf_validado=false` explicita que a identificação não foi conferida. Campos não encontrados continuam retornando null. A expansão manual fica indisponível em modo headless; nesse caso é enviada uma falha ao webhook. `XPATH_EXPANSAO` é opcional para um XPath de expansão já identificado.

Dados temporários são mantidos na fila local protegida por permissões de arquivo. Após entrega confirmada, CPF e payload são removidos do registro; falhas terminais e metadados são eliminados após a retenção configurada (24 horas por padrão, quando o serviço está em execução). A fila não é armazenamento definitivo nem backup. Restrinja o acesso ao servidor, ao webhook e ao sistema solicitante; use HTTPS e conta autorizada. A proteção de arquivo não substitui criptografia em repouso, controle de backups e política de retenção da empresa.

## Estrutura e implantação

`main.py` inicia a API e um único worker; `consulta_c6.py` contém a consulta Selenium. `deploy/` contém os modelos systemd e Nginx. O nome de serviço sugerido é `auto-verif-c6.service`, com porta local 6780 e diretório `/home/node/Auto-Verif-C6`. Estes valores dependem da conferência da VPS. Não use múltiplos processos da API para esta fila/worker. Python 3.10+ e Chrome/Chromium compatível com Selenium são necessários.

Os procedimentos de criação e instalação na VPS serão definidos separadamente, quando solicitados. O projeto não altera serviços já existentes.

## Testes

`tests/test_api.py` usa consulta simulada e receptor HTTP local, sem credenciais reais. A integração autenticada com o C6, o headless na VPS, a disponibilidade da porta e o webhook definitivo ainda precisam ser testados no ambiente de produção.
