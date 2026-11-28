# Automação C6 Auto

Consulta de proposta por CPF no portal C6 Auto, utilizando Selenium e Chrome.
Utilize apenas com credenciais autorizadas e para consultas permitidas pela instituição.

## Windows / PowerShell

Requisitos: Python 3.10+, Google Chrome e Git instalados.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Preencha o `.env` com C6_LOGIN, C6_SENHA e CPF_CLIENTE. Para valores contendo caracteres especiais, use aspas simples no arquivo.

```powershell
.\.venv\Scripts\python.exe main.py
```

O resultado é salvo em `resultados/resultado_c6.json` e substituído a cada consulta. O arquivo contém dados pessoais: mantenha-o protegido. O Git ignora o `.env` e os resultados.

O ChromeDriver é gerenciado pelo Selenium Manager. Na primeira execução pode ser necessário acesso à internet. Caso o portal solicite uma autenticação adicional, conclua-a manualmente no navegador dentro do tempo de espera.

## Git

```powershell
git init
git branch -M main
git add .
git status
git commit -m "feat: automacao inicial C6 Auto"
```

Crie um repositório privado vazio chamado `automacao-c6` no GitHub, sem README inicial. Em seguida:

```powershell
git remote add origin https://github.com/SEU_USUARIO/automacao-c6.git
git push -u origin main
```

## Limitações

Os XPaths foram fornecidos pelo usuário; não foram validados no portal autenticado. A extração retorna o texto da seção informada, ainda sem mapeamento individual de campos. O primeiro card exibido é selecionado; não há verificação de data ou status da proposta.
