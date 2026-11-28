import json
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (TimeoutException, NoSuchWindowException,
    StaleElementReferenceException, NoSuchElementException)


def main():
    pasta = Path(__file__).resolve().parent
    load_dotenv(pasta / '.env')
    LOGIN = os.getenv('C6_LOGIN')
    SENHA = os.getenv('C6_SENHA')
    # Altere o CPF no .env (evita versionar dados de clientes).
    CPF_CLIENTE = re.sub(r'\D', '', os.getenv('CPF_CLIENTE', ''))
    URL = 'https://c6auto.com.br/originacaolojista/shopkeeper-panel'
    if not LOGIN or not SENHA or len(CPF_CLIENTE) != 11:
        print('Configure C6_LOGIN, C6_SENHA e CPF_CLIENTE (11 dígitos) no .env.')
        return 1

    XPATH_INICIAR_LOGIN = '/html/body/app-root/div/app-sign-in-container/div/div[2]/form/div[2]/div/button'
    XPATH_LOGIN = '/html/body/div/div/div/div/div/div[1]/form/div/div/div[1]/input'
    XPATH_SENHA = '/html/body/div/div/div/div/div/div[1]/form/div/div/div[2]/input'
    XPATH_ACESSAR = '/html/body/div/div/div/div/div/input'
    XPATH_CPF = '/html/body/app-root/div/app-shopkeeper-panel/app-search-proposal/div/div[1]/div[1]/input'
    XPATH_PRIMEIRO_CARD = '/html/body/app-root/div/app-shopkeeper-panel/app-search-proposal/div/div[2]/div[1]/div[2]/h4'
    XPATH_NUMERO_PROPOSTA = '/html/body/app-root/div/app-monitoring-panel-proposal/section/app-monitoring-panel-header/div/div[2]/div/div/div[1]/div/small'
    XPATH_ABRIR_RESUMO = '/html/body/app-root/div/app-monitoring-panel-proposal/section/app-monitoring-panel-header/div/div[2]/div/div/div[1]/a'
    XPATH_EXPANDIR = '/html/body/app-root/div/app-monitoring-panel-proposal/section/app-monitoring-panel-header/app-proposal-summary/mat-sidenav-container/mat-sidenav/div/div[2]/div/div[4]/div'
    XPATH_INFORMACOES = XPATH_EXPANDIR + '[2]'

    driver = None
    etapa = 'Abrir Chrome'
    try:
        options = webdriver.ChromeOptions()
        options.add_argument('--start-maximized')
        options.add_argument('--disable-notifications')
        driver = webdriver.Chrome(options=options)
        wait = WebDriverWait(driver, 60)

        def localizar_em_abas(xpath):
            for aba in driver.window_handles:
                try:
                    driver.switch_to.window(aba)
                    for el in driver.find_elements(By.XPATH, xpath):
                        if el.is_displayed() and el.is_enabled():
                            return el
                except (NoSuchWindowException, StaleElementReferenceException):
                    continue
            return False

        def clicar(xpath):
            wait.until(EC.element_to_be_clickable((By.XPATH, xpath))).click()

        def texto(xpath):
            try:
                el = driver.find_element(By.XPATH, xpath)
                return el.text.strip() if el.is_displayed() else False
            except (NoSuchElementException, StaleElementReferenceException):
                return False

        etapa = 'Acessar portal e iniciar login'
        print(etapa)
        driver.get(URL)
        clicar(XPATH_INICIAR_LOGIN)

        etapa = 'Preencher login e senha'
        print(etapa)
        campo = wait.until(lambda d: localizar_em_abas(XPATH_LOGIN))
        campo.clear()
        campo.send_keys(LOGIN)
        campo = wait.until(EC.element_to_be_clickable((By.XPATH, XPATH_SENHA)))
        campo.clear()
        campo.send_keys(SENHA)
        clicar(XPATH_ACESSAR)

        etapa = 'Aguardar autenticação e pesquisar CPF'
        print(etapa)
        campo = WebDriverWait(driver, 120).until(lambda d: localizar_em_abas(XPATH_CPF))
        campo.clear()
        campo.send_keys(CPF_CLIENTE)
        campo.send_keys(Keys.ENTER)

        etapa = 'Aguardar e abrir primeiro card'
        print(etapa)
        wait.until(EC.visibility_of_element_located((By.XPATH, XPATH_PRIMEIRO_CARD)))
        time.sleep(1.5)
        clicar(XPATH_PRIMEIRO_CARD)

        etapa = 'Capturar número da proposta'
        print(etapa)
        numero_proposta = wait.until(lambda d: texto(XPATH_NUMERO_PROPOSTA))

        etapa = 'Abrir resumo e expandir informações'
        print(etapa)
        clicar(XPATH_ABRIR_RESUMO)
        # Se a seção já estiver expandida, não a fecha.
        if not any(el.is_displayed() for el in driver.find_elements(By.XPATH, XPATH_INFORMACOES)):
            clicar(XPATH_EXPANDIR)

        etapa = 'Extrair informações'
        print(etapa)
        wait.until(EC.visibility_of_element_located((By.XPATH, XPATH_INFORMACOES)))
        time.sleep(1.5)
        texto_completo = wait.until(lambda d: texto(XPATH_INFORMACOES))
        resultado = {
            'sucesso': True,
            'cpf_cliente': CPF_CLIENTE,
            'numero_proposta': numero_proposta,
            'informacoes': [linha.strip() for linha in texto_completo.splitlines() if linha.strip()],
            'texto_completo': texto_completo,
        }
        destino = pasta / 'resultados' / 'resultado_c6.json'
        destino.parent.mkdir(exist_ok=True)
        destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=4), encoding='utf-8')
        print(f'Consulta concluída. Resultado salvo em {destino}')
        return 0
    except TimeoutException:
        print(f'Tempo limite excedido na etapa: {etapa}. Verifique o portal e os XPaths.')
        return 1
    except Exception as erro:
        print(f'Erro na etapa {etapa}: {type(erro).__name__}')
        return 1
    finally:
        if driver is not None:
            driver.quit()


if __name__ == '__main__':
    raise SystemExit(main())
