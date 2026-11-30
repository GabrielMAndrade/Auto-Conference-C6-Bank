import json
import re
import time
from pathlib import Path

from dotenv import dotenv_values
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    StaleElementReferenceException,
    NoSuchWindowException,
    ElementClickInterceptedException,
    ElementNotInteractableException
)


def main():

    # CONFIGURAÇÕES

    pasta = Path(__file__).resolve().parent
    # Lê diretamente o arquivo .env, sem usar variáveis antigas do terminal.
    config = dotenv_values(pasta / '.env', interpolate=False)
    LOGIN = config.get('C6_LOGIN')
    SENHA = config.get('C6_SENHA')
    CPF = re.sub(r'\D', '', config.get('CPF_CLIENTE') or '')
    HEADLESS = (config.get('HEADLESS') or 'false').strip().lower() == 'true'
    ESPERA_APOS_PESQUISA = 5  # segundos após pressionar Enter
    ESTABILIDADE_CARD = 1  # segundos sem mudança no texto do card

    destino = pasta / 'resultados' / 'resultado_c6.json'
    destino.parent.mkdir(parents=True, exist_ok=True)

    def salvar_resultado(dados):
        # Substituição atômica para evitar leitura de JSON parcialmente gravado.
        temporario = destino.with_suffix('.json.tmp')
        temporario.write_text(
            json.dumps(dados, ensure_ascii=False, indent=4),
            encoding='utf-8'
        )
        temporario.replace(destino)

    def falha(motivo, etapa_atual):
        salvar_resultado({
            'sucesso': False,
            'cpf_consultado': CPF,
            'etapa': etapa_atual,
            'erro': motivo
        })
        print(f'Falha: {motivo} | Etapa: {etapa_atual}')
        return 1

    # Invalida o resultado anterior antes de iniciar uma nova consulta.
    salvar_resultado({
        'sucesso': False,
        'status': 'em_andamento',
        'cpf_consultado': CPF
    })

    URL = 'https://c6auto.com.br/originacaolojista/shopkeeper-panel'

    if not LOGIN or not SENHA or len(CPF) != 11:
        return falha('Verifique C6_LOGIN, C6_SENHA e CPF_CLIENTE no .env.', 'Configuração')

    # XPATHS

    INICIAR_LOGIN = '/html/body/app-root/div/app-sign-in-container/div/div[2]/form/div[2]/div/button'

    LOGIN_XPATH = '/html/body/div/div/div/div/div/div[1]/form/div/div/div[1]/input'

    SENHA_XPATH = '/html/body/div/div/div/div/div/div[1]/form/div/div/div[2]/input'

    ACESSAR = '/html/body/div/div/div/div/div/input'

    CPF_XPATH = '/html/body/app-root/div/app-shopkeeper-panel/app-search-proposal/div/div[1]/div[1]/input'

    LISTA = '/html/body/app-root/div/app-shopkeeper-panel/app-search-proposal/div/div[2]'
    PRIMEIRO_CARD_CONTAINER = LISTA + '/div[1]'
    PRIMEIRO_CARD = PRIMEIRO_CARD_CONTAINER + '/div[2]/h4'

    BASE = '/html/body/app-root/div/app-monitoring-panel-proposal/section/app-monitoring-panel-header'

    NUMERO_PROPOSTA = BASE + '/div/div[2]/div/div/div[1]/div/small'

    ETAPA_PROPOSTA = '/html/body/app-root/div/app-monitoring-panel-proposal/section/app-monitoring-panel-header-two/section/div/div/div[2]/div[1]/div[1]/span'

    ABRIR_RESUMO = BASE + '/div/div[2]/div/div/div[1]/a'

    PAINEL = BASE + '/app-proposal-summary/mat-sidenav-container/mat-sidenav/div/div[2]/div/div[4]'

    CABECALHO = PAINEL + '/div[1]'

    INFORMACOES = PAINEL + '/div[2]'

    # Preencher posteriormente com o XPath
    # identificado pelo clique manual.

    XPATH_APRENDIDO = ''

    # CONFIGURAÇÃO DO NAVEGADOR

    options = webdriver.ChromeOptions()
    options.add_argument('--disable-notifications')

    if HEADLESS:
        options.add_argument('--headless=new')
        options.add_argument('--window-size=1920,1080')
    else:
        options.add_argument('--start-maximized')

    driver = None
    etapa = 'Iniciar navegador'

    try:

        driver = webdriver.Chrome(options=options)

        def espera(segundos=60):

            return WebDriverWait(
                driver,
                segundos,
                poll_frequency=0.2,
                ignored_exceptions=(
                    StaleElementReferenceException,
                    ElementClickInterceptedException,
                    ElementNotInteractableException
                )
            )

        def localizar(xpath):

            return espera().until(
                EC.visibility_of_element_located(
                    (By.XPATH, xpath)
                )
            )

        def clicar(xpath, segundos=60):

            def tentar(d):

                elemento = EC.element_to_be_clickable(
                    (By.XPATH, xpath)
                )(d)

                if not elemento:
                    return False

                elemento.click()
                return True

            espera(segundos).until(tentar)

        def preencher(xpath, valor):

            elemento = localizar(xpath)
            elemento.clear()
            elemento.send_keys(valor)

            return elemento

        def localizar_abas(xpath):

            for aba in driver.window_handles:

                try:

                    driver.switch_to.window(aba)

                    for elemento in driver.find_elements(
                        By.XPATH, xpath
                    ):

                        if elemento.is_displayed() and elemento.is_enabled():
                            return elemento

                except (
                    NoSuchWindowException,
                    StaleElementReferenceException
                ):
                    continue

            return False

        def capturar_texto(xpath):

            for elemento in driver.find_elements(
                By.XPATH, xpath
            ):

                if elemento.is_displayed():

                    conteudo = elemento.text.strip()

                    if conteudo:
                        return conteudo

            return False

        def extrair_campos(texto):
            """Extrai os campos pelo rótulo, sem depender da ordem das linhas."""
            linhas = [linha.strip() for linha in texto.splitlines() if linha.strip()]
            rotulos = {
                'valor_financiado': r'valor\s+(?:total\s+)?financiado',
                'valor_liberado_ao_cliente': r'valor\s+liberado\s+(?:ao|para\s+o)\s+cliente',
                'qtd_parcelas': r'(?:qtd\.?\s*(?:de\s+)?parcelas|quantidade\s+de\s+parcelas|n[úu]mero\s+de\s+parcelas|n[º°o]\.?\s*(?:de\s+)?parcelas|parcelas)',
                'seguro_protecao_financeira': r'seguro\s*[-–—]?\s*(?:de\s+)?prote[çc][ãa]o\s+financeira',
            }
            moeda = r'(?:R\$\s*)?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{2})?'
            padroes = {
                'valor_financiado': moeda,
                'valor_liberado_ao_cliente': moeda,
                'qtd_parcelas': r'\d+(?:\s*(?:x|parcelas?|meses?))?',
                'seguro_protecao_financeira': (
                    moeda + r'|sim|n[ãa]o(?:\s+contratad[oa])?|contratad[oa]|'
                    r'com\s+seguro|sem\s+seguro|inclus[oa]|n[ãa]o\s+se\s+aplica|'
                    r'n[ãa]o\s+informado|n[ãa]o\s+inclus[oa]|[-–—]|N/A'
                ),
            }
            campos = dict.fromkeys(rotulos)

            for chave, rotulo in rotulos.items():
                for i, linha in enumerate(linhas):
                    m = re.match(r'^\s*(?:' + rotulo + r')(?=\s|:|[-–—]|$)\s*[:\-–—]?\s*(.*)$', linha, re.I)
                    if not m:
                        continue
                    valor = m.group(1).strip()
                    if not valor and i + 1 < len(linhas):
                        valor = linhas[i + 1]
                        # Alguns componentes mostram R$ e o número em linhas separadas.
                        if valor == 'R$' and i + 2 < len(linhas):
                            valor += ' ' + linhas[i + 2]
                    elif valor == 'R$' and i + 1 < len(linhas):
                        valor += ' ' + linhas[i + 1]
                    # Não confunde o título ou o valor de outro campo com este campo.
                    if not re.fullmatch(padroes[chave], valor, re.I):
                        continue
                    campos[chave] = int(re.match(r'\d+', valor).group()) if chave == 'qtd_parcelas' else valor
                    break
            return campos

        def estado_primeiro_card():
            """Lê o texto do primeiro card, sem depender do ID do DOM."""
            for card in driver.find_elements(By.XPATH, PRIMEIRO_CARD_CONTAINER):
                if card.is_displayed():
                    conteudo = ' '.join(card.text.split())
                    if conteudo:
                        return conteudo
            return None

        def cpf_digitado():
            campo_atual = driver.find_element(By.XPATH, CPF_XPATH)
            return re.sub(r'\D', '', campo_atual.get_property('value') or '')

        ultimo_estado = None
        estavel_desde = None

        def clicar_resultado_atual(d):
            nonlocal ultimo_estado, estavel_desde

            estado = estado_primeiro_card()

            # Não abre o card anterior nem um card vazio.
            if not estado or estado == card_anterior:
                ultimo_estado = None
                estavel_desde = None
                return False

            # Aguarda o card parar de mudar antes de clicar.
            agora = time.monotonic()
            if estado != ultimo_estado:
                ultimo_estado = estado
                estavel_desde = agora
                return False

            if agora - estavel_desde < ESTABILIDADE_CARD:
                return False

            elemento = EC.element_to_be_clickable((By.XPATH, PRIMEIRO_CARD))(d)
            if not elemento or estado_primeiro_card() != estado:
                return False

            elemento.click()
            return True

        # 1. ACESSAR PORTAL

        etapa = 'Acessar portal'
        print(etapa)

        driver.get(URL)
        clicar(INICIAR_LOGIN)

        # 2. REALIZAR LOGIN

        etapa = 'Realizar login'
        print(etapa)

        campo = espera().until(
            lambda d: localizar_abas(LOGIN_XPATH)
        )

        campo.clear()
        campo.send_keys(LOGIN)

        preencher(SENHA_XPATH, SENHA)
        clicar(ACESSAR)

        # 3. PESQUISAR CPF

        etapa = 'Pesquisar CPF'
        print(etapa)

        campo = espera(120).until(
            lambda d: localizar_abas(CPF_XPATH)
        )

        # Guarda o card que já estava na tela antes da pesquisa.
        card_anterior = estado_primeiro_card()

        print(f'CPF consultado: ***.***.***-{CPF[-2:]}')
        campo.click()
        campo.send_keys(Keys.CONTROL, 'a')
        campo.send_keys(Keys.BACKSPACE)
        campo.send_keys(CPF)

        # Confirma o valor real da caixa, inclusive se houver máscara.
        espera(10).until(lambda d: cpf_digitado() == CPF)
        print('CPF digitado confirmado.')
        campo.send_keys(Keys.ENTER)

        print(f'Aguardando {ESPERA_APOS_PESQUISA} segundos para atualizar os cards...')
        time.sleep(ESPERA_APOS_PESQUISA)

        # 4. ABRIR PRIMEIRA PROPOSTA DA PESQUISA ATUAL

        etapa = 'Aguardar atualização dos cards e abrir primeira proposta'
        print(etapa)

        try:
            espera().until(clicar_resultado_atual)
        except TimeoutException:
            return falha(
                'Nenhum primeiro card novo e estável foi encontrado após a pesquisa. '
                'Confira se há propostas para o CPF informado.',
                etapa
            )
        print('Card atualizado. Proposta aberta.')

        # 5. ABRIR RESUMO

        etapa = 'Abrir resumo'
        print(etapa)

        clicar(ABRIR_RESUMO)

        localizar(CABECALHO)

        # 6. TENTAR EXPANSÃO AUTOMÁTICA

        etapa = 'Expandir informações'
        print(etapa)

        texto = capturar_texto(INFORMACOES)

        if not texto:

            try:

                if XPATH_APRENDIDO:

                    clicar(XPATH_APRENDIDO, segundos=5)

                else:

                    cabecalho = localizar(CABECALHO)

                    # Procura o elemento que contém o título.

                    elementos = cabecalho.find_elements(
                        By.XPATH,
                        ".//*[text()[normalize-space(.) != '']]"
                    )

                    titulo = cabecalho

                    for elemento in elementos:

                        if (
                            elemento.is_displayed()
                            and re.search(
                                r'[A-Za-zÀ-ÿ]{3,}',
                                elemento.text
                            )
                        ):

                            titulo = elemento
                            break

                    driver.execute_script(
                        """
                        arguments[0].scrollIntoView({
                            block: 'center',
                            inline: 'nearest'
                        });
                        """,
                        titulo
                    )

                    titulo.click()

                texto = espera(5).until(
                    lambda d: capturar_texto(INFORMACOES)
                )

                print('Expansão automática realizada.')

            except (
                TimeoutException,
                ElementClickInterceptedException,
                ElementNotInteractableException,
                StaleElementReferenceException
            ):

                texto = False

        # 7. IDENTIFICAR CLIQUE MANUAL

        if not texto:

            if HEADLESS:

                print(
                    'Expansão automática falhou. '
                    'Execute com HEADLESS=false.'
                )

                return falha('Expansão automática falhou.', etapa)

            etapa = 'Identificar clique manual'

            painel = localizar(PAINEL)

            driver.execute_script(
                """
                const painel = arguments[0];

                window.__cliqueC6 = null;

                function gerarXPath(elemento) {

                    const partes = [];

                    while (
                        elemento &&
                        elemento.nodeType === 1
                    ) {

                        const nome = elemento.localName;

                        let indice = 1;

                        let anterior =
                            elemento.previousElementSibling;

                        while (anterior) {

                            if (anterior.localName === nome) {
                                indice++;
                            }

                            anterior =
                                anterior.previousElementSibling;
                        }

                        partes.unshift(
                            "*[local-name()='" +
                            nome +
                            "'][" +
                            indice +
                            "]"
                        );

                        elemento = elemento.parentElement;
                    }

                    return '/' + partes.join('/');
                }

                document.addEventListener(
                    'click',
                    function(evento) {

                        if (
                            evento.isTrusted &&
                            painel.contains(evento.target)
                        ) {

                            const alvo = evento.target;
                            const posicao =
                                alvo.getBoundingClientRect();

                            window.__cliqueC6 = {

                                xpath: gerarXPath(alvo),

                                tag: alvo.localName,

                                classe: alvo.getAttribute('class'),

                                offsetX: evento.clientX - posicao.left,

                                offsetY: evento.clientY - posicao.top

                            };
                        }
                    },
                    true
                );
                """,
                painel
            )

            print('\n====================================')
            print('CLIQUE MANUAL NECESSÁRIO')
            print('====================================')
            print('Expanda o campo manualmente no navegador.')
            print('Aguardando identificação do clique...\n')

            texto = espera(120).until(
                lambda d: capturar_texto(INFORMACOES)
            )

            clique = driver.execute_script(
                "return window.__cliqueC6;"
            )

            if clique:

                print('\n====================================')
                print('ELEMENTO IDENTIFICADO')
                print('====================================')

                print(f"XPath: {clique['xpath']}")
                print(f"Tag: {clique['tag']}")
                print(f"Classe: {clique['classe']}")
                print(f"Offset X: {clique['offsetX']}")
                print(f"Offset Y: {clique['offsetY']}")

                print('====================================\n')

            else:

                print(
                    'Dados capturados, mas o clique '
                    'não foi identificado.'
                )

        # 8. CAPTURAR INFORMAÇÕES

        etapa = 'Capturar informações'
        print(etapa)

        texto = capturar_texto(INFORMACOES) or texto

        # 9. CAPTURAR NÚMERO DA PROPOSTA APENAS NO FINAL

        etapa = 'Capturar número da proposta'
        print(etapa)

        # Lê o texto do XPath original, mesmo com o resumo aberto.
        # Não compara com nenhum número anterior.
        numero_proposta = espera().until(
            lambda d: (
                d.find_element(By.XPATH, NUMERO_PROPOSTA)
                .get_property('textContent') or ''
            ).strip()
        )

        # Captura a etapa exibida no XPath informado, sem comparações.
        etapa = 'Capturar etapa da proposta'
        print(etapa)
        try:
            etapa_proposta = espera(10).until(
                lambda d: (
                    d.find_element(By.XPATH, ETAPA_PROPOSTA)
                    .get_property('textContent') or ''
                ).strip()
            )
        except TimeoutException:
            etapa_proposta = None
            print('Etapa da proposta não localizada no XPath informado.')

        campos = extrair_campos(texto)
        for chave, valor in campos.items():
            if valor is None:
                print(f'Campo não localizado no texto: {chave}')

        # A identificação do cliente será conferida manualmente.
        resultado = {
            'sucesso': True,
            'cpf_validado': False,
            'cpf_consultado': CPF,
            'numero_proposta': numero_proposta,
            'etapa_proposta': etapa_proposta,
            **campos,
            'informacoes': [
                linha.strip()
                for linha in texto.splitlines()
                if linha.strip()
            ],
            'texto_completo': texto
        }

        # 10. SALVAR RESULTADO

        etapa = 'Salvar resultado'

        salvar_resultado(resultado)

        print('\n====================================')
        print('CONSULTA FINALIZADA COM SUCESSO!')
        print('====================================')
        print(f'Resultado salvo em: {destino}')

        return 0

    except TimeoutException:
        return falha('Tempo limite excedido; resultado não confirmado.', etapa)

    except Exception as erro:
        return falha(type(erro).__name__, etapa)

    finally:

        if driver is not None:
            driver.quit()


if __name__ == '__main__':
    raise SystemExit(main())
