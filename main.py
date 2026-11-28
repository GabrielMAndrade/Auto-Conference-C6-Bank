
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv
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
    load_dotenv(pasta / '.env')

    LOGIN = os.getenv('C6_LOGIN')
    SENHA = os.getenv('C6_SENHA')
    CPF = re.sub(r'\D', '', os.getenv('CPF_CLIENTE', ''))
    HEADLESS = os.getenv('HEADLESS', 'false').strip().lower() == 'true'

    URL = 'https://c6auto.com.br/originacaolojista/shopkeeper-panel'

    if not LOGIN or not SENHA or len(CPF) != 11:
        print('Verifique as configurações do .env.')
        return 1

    # XPATHS

    INICIAR_LOGIN = '/html/body/app-root/div/app-sign-in-container/div/div[2]/form/div[2]/div/button'

    LOGIN_XPATH = '/html/body/div/div/div/div/div/div[1]/form/div/div/div[1]/input'

    SENHA_XPATH = '/html/body/div/div/div/div/div/div[1]/form/div/div/div[2]/input'

    ACESSAR = '/html/body/div/div/div/div/div/input'

    CPF_XPATH = '/html/body/app-root/div/app-shopkeeper-panel/app-search-proposal/div/div[1]/div[1]/input'

    PRIMEIRO_CARD = '/html/body/app-root/div/app-shopkeeper-panel/app-search-proposal/div/div[2]/div[1]/div[2]/h4'

    BASE = '/html/body/app-root/div/app-monitoring-panel-proposal/section/app-monitoring-panel-header'

    NUMERO_PROPOSTA = BASE + '/div/div[2]/div/div/div[1]/div/small'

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

        campo.clear()
        campo.send_keys(CPF)
        campo.send_keys(Keys.ENTER)

        # 4. ABRIR PRIMEIRA PROPOSTA

        etapa = 'Abrir primeira proposta'
        print(etapa)

        clicar(PRIMEIRO_CARD)

        # 5. CAPTURAR NÚMERO DA PROPOSTA

        etapa = 'Capturar número da proposta'
        print(etapa)

        numero_proposta = espera().until(
            lambda d: capturar_texto(NUMERO_PROPOSTA)
        )

        # 6. ABRIR RESUMO

        etapa = 'Abrir resumo'
        print(etapa)

        clicar(ABRIR_RESUMO)

        localizar(CABECALHO)

        # 7. TENTAR EXPANSÃO AUTOMÁTICA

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

        # 8. IDENTIFICAR CLIQUE MANUAL

        if not texto:

            if HEADLESS:

                print(
                    'Expansão automática falhou. '
                    'Execute com HEADLESS=false.'
                )

                return 1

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

        # 9. CAPTURAR INFORMAÇÕES

        etapa = 'Capturar informações'
        print(etapa)

        resultado = {
            'sucesso': True,
            'cpf_cliente': CPF,
            'numero_proposta': numero_proposta,
            'informacoes': [
                linha.strip()
                for linha in texto.splitlines()
                if linha.strip()
            ],
            'texto_completo': texto
        }

        # 10. SALVAR RESULTADO

        etapa = 'Salvar resultado'

        destino = pasta / 'resultados' / 'resultado_c6.json'

        destino.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        destino.write_text(
            json.dumps(
                resultado,
                ensure_ascii=False,
                indent=4
            ),
            encoding='utf-8'
        )

        print('\n====================================')
        print('CONSULTA FINALIZADA COM SUCESSO!')
        print('====================================')
        print(f'Resultado salvo em: {destino}')

        return 0

    except TimeoutException:

        print(f'\nTempo limite excedido na etapa: {etapa}')
        return 1

    except Exception as erro:

        print(f'\nErro na etapa: {etapa}')
        print(f'Tipo: {type(erro).__name__}')
        return 1

    finally:

        if driver is not None:
            driver.quit()


if __name__ == '__main__':
    raise SystemExit(main())
