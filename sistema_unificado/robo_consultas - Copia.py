"""
ROBO DE CONSULTAS - BANCO PRATA
Versão SIMPLIFICADA e FUNCIONAL para extrair valores corretamente
"""

import time
import re
import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select
from selenium.webdriver.common.keys import Keys

class RoboConsultas:
    def __init__(self):
        self.driver = None
        self.wait = None
        
    def setup_driver(self):
        """Configura driver"""
        options = webdriver.ChromeOptions()
        options.add_argument('--headless')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--window-size=1920,1080')
        
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option('useAutomationExtension', False)
        
        self.driver = webdriver.Chrome(options=options)
        self.wait = WebDriverWait(self.driver, 10)
        return self.driver
    
    def formatar_cpf(self, cpf):
        """Formata CPF"""
        cpf_limpo = ''.join(filter(str.isdigit, cpf))
        if len(cpf_limpo) == 11:
            return f"{cpf_limpo[:3]}.{cpf_limpo[3:6]}.{cpf_limpo[6:9]}-{cpf_limpo[9:]}"
        return cpf_limpo
    
    def login_admin(self):
        """Faz login no admin"""
        try:
            print("🔑 Fazendo login no admin...")
            
            self.driver.get("https://admin.bancoprata.com.br/")
            time.sleep(3)
            
            # Email
            email_field = self.wait.until(
                EC.presence_of_element_located((By.XPATH, '//*[@id="content"]/span/form/span[1]/div/span/input'))
            )
            email_field.clear()
            email_field.send_keys("julia.nunes.21@gmail.com")  # ⚠️ SEU EMAIL
            time.sleep(0.5)
            
            # Senha
            senha_field = self.driver.find_element(By.XPATH, '//*[@id="content"]/span/form/span[2]/div/span/input')
            senha_field.clear()
            senha_field.send_keys("Inove@40!")  # ⚠️ SUA SENHA
            time.sleep(0.5)
            
            # Login
            login_btn = self.driver.find_element(By.XPATH, '//*[@id="content"]/span/form/div/div/button')
            login_btn.click()
            time.sleep(3)
            
            print("✅ Login realizado!")
            return True
            
        except Exception as e:
            print(f"❌ Erro no login: {e}")
            return False
    
    def acessar_simulacao(self):
        """Acessa área de simulação"""
        try:
            print("📊 Acessando simulação...")
            
            simulacao_menu = WebDriverWait(self.driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, '//*[@id="app"]/section/div/nav/ul/li[4]/ul/li[1]/a'))
            )
            simulacao_menu.click()
            time.sleep(3)
            
            print("✅ Área de simulação acessada")
            return True
            
        except Exception as e:
            print(f"❌ Erro ao acessar simulação: {e}")
            return False
    
    def consultar_cliente(self, cpf, fase=1):
        """Consulta um cliente - MÉTODO SIMPLES"""
        try:
            print(f"[FASE {fase}] 🔍 Consultando CPF: {cpf}")
            
            # Limpar campo CPF
            try:
                cpf_field = self.driver.find_element(By.CSS_SELECTOR, 'input[placeholder="000.000.000-00"]')
                cpf_field.click()
                time.sleep(0.5)
                cpf_field.send_keys(Keys.CONTROL + "a")
                cpf_field.send_keys(Keys.DELETE)
                time.sleep(0.1)
                
                # Preencher CPF formatado
                cpf_formatado = self.formatar_cpf(cpf)
                cpf_field.send_keys(cpf_formatado)
                time.sleep(0.5)
            except:
                return {'status': 'erro', 'erro': 'Falha ao preencher CPF'}
            
            # Clicar consultar
            try:
                consultar_btn = self.driver.find_element(By.XPATH, '//button[contains(text(), "Consultar")]')
                consultar_btn.click()
            except:
                return {'status': 'erro', 'erro': 'Falha ao clicar consultar'}
            
            # Aguardar resultado
            time.sleep(5)
            
            # Verificar se tem valor
            try:
                # XPATH do valor da parcela
                xpath_valor = '//*[@id="app"]/section/main/div[2]/div/div[1]/span/form/section/p[2]'
                valor_element = self.driver.find_element(By.XPATH, xpath_valor)
                
                if valor_element.is_displayed():
                    valor_texto = valor_element.text.strip()
                    if valor_texto:
                        print(f"[FASE {fase}] ✅ Valor encontrado: {valor_texto}")
                        
                        # Selecionar parcelas
                        num_parcelas = self.selecionar_parcelas()
                        
                        if num_parcelas > 0:
                            # Clicar simular
                            if self.clicar_simular():
                                time.sleep(3)
                                
                                # Extrair valor liberado
                                valor_liberado = self.extrair_valor_liberado_simples()
                                
                                return {
                                    'status': 'sucesso',
                                    'valor_parcela': valor_texto,
                                    'parcelas': num_parcelas,
                                    'valor_liberado': valor_liberado
                                }
            except:
                pass
            
            # Verificar se tem erro
            try:
                xpath_erro = "/html/body/div[2]/div"
                erro_element = self.driver.find_element(By.XPATH, xpath_erro)
                if erro_element.is_displayed():
                    texto_erro = erro_element.text.strip()
                    if texto_erro:
                        print(f"[FASE {fase}] ❌ Erro: {texto_erro}")
                        return {'status': 'inelegivel', 'erro': texto_erro}
            except:
                pass
            
            print(f"[FASE {fase}] ⚠️  Nenhum resultado claro")
            return {'status': 'indeterminado', 'erro': 'Não foi possível determinar'}
            
        except Exception as e:
            print(f"[FASE {fase}] ❌ Erro: {e}")
            return {'status': 'erro', 'erro': str(e)}
    
    def selecionar_parcelas(self):
        """Seleciona o maior número de parcelas"""
        try:
            time.sleep(1.5)
            
            # Encontrar dropdown
            try:
                xpath_dropdown = '//*[@id="app"]/section/main/div[2]/div/div[1]/span/form/div/span[2]/div/div/select'
                dropdown = self.driver.find_element(By.XPATH, xpath_dropdown)
            except:
                return 0
            
            # Usar Select
            select = Select(dropdown)
            options = select.options
            
            if len(options) <= 1:
                return 0
            
            max_parcelas = 0
            max_value = None
            
            for opcao in options:
                valor = opcao.get_attribute('value')
                texto = opcao.text.strip()
                
                if valor and texto and texto.lower() not in ['selecione uma opção', 'selecione']:
                    numeros = re.findall(r'\d+', texto)
                    if numeros:
                        num = int(numeros[0])
                        if num > max_parcelas:
                            max_parcelas = num
                            max_value = valor
            
            if max_value:
                select.select_by_value(max_value)
                print(f"✅ Selecionado {max_parcelas} parcelas")
                return max_parcelas
            
            return 0
            
        except Exception as e:
            print(f"❌ Erro ao selecionar parcelas: {e}")
            return 0
    
    def clicar_simular(self):
        """Clica no botão Simular"""
        try:
            xpath_simular = '//*[@id="app"]/section/main/div[2]/div/div[1]/span/form/div/button'
            simular_btn = self.driver.find_element(By.XPATH, xpath_simular)
            
            texto = simular_btn.text.strip()
            if "simular" in texto.lower():
                simular_btn.click()
                print("✅ Botão Simular clicado")
                return True
            return False
            
        except:
            return False
    
    def extrair_valor_liberado_simples(self):
        """Extrai valor liberado - MÉTODO DIRETO E SIMPLES"""
        try:
            time.sleep(3)
            
            # Método 1: Procurar por R$ na página inteira
            page_source = self.driver.page_source
            
            # Padrões para buscar valores
            padroes = [
                r'R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})',  # R$ 1.234,56
                r'R\$\s*(\d+,\d{2})',                  # R$ 1234,56
                r'valor[:\s]*R\$\s*([\d.,]+)',         # valor: R$ 1.234,56
                r'liberado[:\s]*R\$\s*([\d.,]+)',      # liberado: R$ 1.234,56
                r'total[:\s]*R\$\s*([\d.,]+)',         # total: R$ 1.234,56
                r'crédito[:\s]*R\$\s*([\d.,]+)',       # crédito: R$ 1.234,56
                r'aprovado[:\s]*R\$\s*([\d.,]+)',      # aprovado: R$ 1.234,56
            ]
            
            for padrao in padroes:
                correspondencias = re.findall(padrao, page_source, re.IGNORECASE)
                if correspondencias:
                    for valor in correspondencias:
                        # Verificar se é um valor razoável (entre 100 e 100.000)
                        valor_limpo = valor.replace('.', '').replace(',', '.')
                        try:
                            valor_num = float(valor_limpo)
                            if 100 <= valor_num <= 100000:
                                print(f"✅ Valor encontrado: R$ {valor}")
                                return f"R$ {valor}"
                        except:
                            pass
            
            # Método 2: Tentar XPATH específico
            try:
                xpath_valor = '//*[@id="app"]/section/main/div[2]/div/div[2]/section[1]'
                elemento = self.driver.find_element(By.XPATH, xpath_valor)
                
                if elemento.is_displayed():
                    texto = elemento.text.strip()
                    print(f"📄 Texto no XPATH: {texto}")
                    
                    if 'R$' in texto:
                        # Extrair tudo depois do R$
                        partes = texto.split('R$')
                        if len(partes) > 1:
                            valor_bruto = partes[1].strip()
                            valor_limpo = valor_bruto.split()[0] if ' ' in valor_bruto else valor_bruto
                            print(f"✅ Valor extraído: R$ {valor_limpo}")
                            return f"R$ {valor_limpo}"
            except:
                pass
            
            # Método 3: Procurar todos os elementos com R$
            try:
                elementos = self.driver.find_elements(By.XPATH, "//*[contains(text(), 'R$')]")
                
                for elemento in elementos:
                    if elemento.is_displayed():
                        texto = elemento.text.strip()
                        if texto and len(texto) < 50:  # Textos curtos são mais prováveis
                            match = re.search(r'R\$\s*([\d.,]+)', texto)
                            if match:
                                valor = match.group(1)
                                print(f"✅ Valor em elemento: R$ {valor}")
                                return f"R$ {valor}"
            except:
                pass
            
            print("⚠️  Não encontrou valor liberado na tela")
            return "Valor não encontrado"
            
        except Exception as e:
            print(f"❌ Erro ao extrair valor: {e}")
            return "Erro na extração"
    
    def processar_lista(self, lista_clientes, fazer_reconsulta=True):
        """Processa lista de clientes"""
        print(f"💰 Consultando {len(lista_clientes)} clientes")
        
        # Setup driver
        self.setup_driver()
        
        # Login
        if not self.login_admin():
            print("❌ Login falhou")
            self.driver.quit()
            return []
        
        # Acessar simulação
        if not self.acessar_simulacao():
            print("❌ Não acessou simulação")
            self.driver.quit()
            return []
        
        resultados_fase1 = []
        
        # FASE 1
        print("\n" + "="*50)
        print("FASE 1 - CONSULTA INICIAL")
        print("="*50)
        
        for i, cliente in enumerate(lista_clientes, 1):
            print(f"\n[{i}/{len(lista_clientes)}] {cliente['nome'][:15]}...")
            
            resultado = self.consultar_cliente(cliente['cpf'], fase=1)
            resultado.update(cliente)
            resultados_fase1.append(resultado)
            
            time.sleep(1)
        
        resultados_fase2 = []
        
        # FASE 2 (reconsulta)
        if fazer_reconsulta:
            print("\n" + "="*50)
            print("FASE 2 - RECONSULTA")
            print("="*50)
            
            # Recarregar página
            self.driver.refresh()
            time.sleep(3)
            self.acessar_simulacao()
            
            for i, cliente in enumerate(lista_clientes, 1):
                print(f"\n[FASE2 - {i}/{len(lista_clientes)}] {cliente['nome'][:15]}...")
                
                resultado = self.consultar_cliente(cliente['cpf'], fase=2)
                resultado.update(cliente)
                resultados_fase2.append(resultado)
                
                time.sleep(1)
        
        # Combinar resultados
        resultados_finais = []
        for i in range(len(resultados_fase1)):
            resultado = {
                'cpf': resultados_fase1[i]['cpf'],
                'nome': resultados_fase1[i]['nome'],
                'telefone': resultados_fase1[i]['telefone'],
                'status_fase1': resultados_fase1[i]['status'],
                'valor_parcela_fase1': resultados_fase1[i].get('valor_parcela'),
                'parcelas_fase1': resultados_fase1[i].get('parcelas'),
                'valor_liberado_fase1': resultados_fase1[i].get('valor_liberado'),
                'erro_fase1': resultados_fase1[i].get('erro')
            }
            
            if fazer_reconsulta and resultados_fase2:
                resultado.update({
                    'status_fase2': resultados_fase2[i].get('status'),
                    'valor_parcela_fase2': resultados_fase2[i].get('valor_parcela'),
                    'parcelas_fase2': resultados_fase2[i].get('parcelas'),
                    'valor_liberado_fase2': resultados_fase2[i].get('valor_liberado'),
                    'erro_fase2': resultados_fase2[i].get('erro')
                })
            
            resultados_finais.append(resultado)
        
        # Fechar driver
        self.driver.quit()
        
        print(f"\n✅ Processamento concluído!")
        print(f"📊 Total: {len(lista_clientes)} clientes")
        
        return resultados_finais
    
    def combinar_resultados(self, fase1, fase2):
        """Combina resultados das duas fases"""
        return self.processar_lista([], fazer_reconsulta=False)
    
    def salvar_resultados_excel(self, resultados, filename):
        """Salva resultados em Excel"""
        try:
            df = pd.DataFrame(resultados)
            df.to_excel(filename, index=False)
            print(f"💾 Excel salvo: {filename}")
            return filename
        except Exception as e:
            print(f"❌ Erro ao salvar Excel: {e}")
            return None
    
    def fechar_driver(self):
        """Fecha o driver"""
        if self.driver:
            try:
                self.driver.quit()
            except:
                pass