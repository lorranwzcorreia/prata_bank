"""
SISTEMA BANCO PRATA - VERSÃO MULTI-USUÁRIO + COLE/COLA
"""

import os
import sys
import threading
import queue
import time
import json
import uuid
from flask import Flask, render_template, request, jsonify, send_file, session
from datetime import datetime
import traceback

# Importar robôs
from robo_autorizacoes import RoboAutorizacoes
from robo_consultas import RoboConsultas

app = Flask(__name__)
app.secret_key = 'banco_prata_pro_secret_key_2024'
app.config['PERMANENT_SESSION_LIFETIME'] = 3600  # 1 hora

# ========== SISTEMA MULTI-USUÁRIO ==========

class MultiUserSystem:
    def __init__(self):
        # Cada usuário tem seu próprio ambiente
        self.user_sessions = {}  # session_id -> {queues, tasks, etc}
        self.worker_pool = {}    # Pool de workers compartilhados
    
    def get_user_session(self, session_id):
        """Obtém ou cria sessão do usuário"""
        if session_id not in self.user_sessions:
            self.user_sessions[session_id] = {
                'auth_queue': queue.Queue(),
                'consulta_queue': queue.Queue(),
                'auth_tasks': {},
                'consulta_tasks': {},
                'task_counter': 0,
                'last_activity': time.time(),
                'user_id': session_id
            }
        return self.user_sessions[session_id]
    
    def cleanup_inactive_sessions(self):
        """Limpa sessões inativas (mais de 2 horas)"""
        current_time = time.time()
        inactive_sessions = []
        
        for session_id, session_data in self.user_sessions.items():
            if current_time - session_data['last_activity'] > 7200:  # 2 horas
                inactive_sessions.append(session_id)
        
        for session_id in inactive_sessions:
            del self.user_sessions[session_id]
            print(f"🧹 Sessão {session_id} removida por inatividade")

# Instância global do sistema
multi_user_system = MultiUserSystem()

# ========== FUNÇÕES AUXILIARES ==========

def processar_texto_clientes(texto):
    """Processa texto colado em vários formatos"""
    clientes = []
    
    # Separar linhas
    linhas = texto.strip().split('\n')
    
    for i, linha in enumerate(linhas, 1):
        linha = linha.strip()
        if not linha:
            continue
        
        # Tentar diferentes formatos
        formatos_tentados = []
        
        # Formato 1: CPF TAB Nome TAB Telefone
        if '\t' in linha:
            partes = linha.split('\t')
            formatos_tentados.append(('TAB', partes))
        
        # Formato 2: CPF NOME TELEFONE (espaços)
        partes_espaco = linha.split()
        if len(partes_espaco) >= 3:
            formatos_tentados.append(('ESPACO', partes_espaco))
        
        # Formato 3: CPF,NOME,TELEFONE (vírgulas)
        if ',' in linha:
            partes_virgula = [p.strip() for p in linha.split(',')]
            if len(partes_virgula) >= 3:
                formatos_tentados.append(('VIRGULA', partes_virgula))
        
        # Processar cada formato tentado
        for formato_nome, partes in formatos_tentados:
            try:
                cpf = partes[0].strip()
                cpf_limpo = ''.join(filter(str.isdigit, cpf))
                
                if len(cpf_limpo) == 11:
                    # Nome pode ser múltiplas palavras
                    if formato_nome == 'TAB':
                        nome = ' '.join(partes[1:-1])
                        telefone = partes[-1]
                    elif formato_nome == 'ESPACO':
                        nome = ' '.join(partes[1:-1])
                        telefone = partes[-1]
                    elif formato_nome == 'VIRGULA':
                        nome = ' '.join(partes[1:-1])
                        telefone = partes[-1]
                    
                    clientes.append({
                        'cpf': cpf_limpo,
                        'nome': nome.strip(),
                        'telefone': telefone.strip(),
                        'linha': i,
                        'formato': formato_nome
                    })
                    break  # Usar primeiro formato que funcionar
            except:
                continue
    
    return clientes

# ========== ROTAS PRINCIPAIS ==========

@app.route('/')
def index():
    """Página inicial"""
    # Garantir que cada visitante tenha um ID único
    if 'user_id' not in session:
        session['user_id'] = str(uuid.uuid4())
        session.permanent = True
    
    return render_template('index.html', user_id=session['user_id'])

# ========== API AUTORIZAÇÕES (TEXTO + ARQUIVO) ==========

@app.route('/api/autorizar/enviar', methods=['POST'])
def api_autorizar_enviar():
    """API única para enviar por texto OU arquivo"""
    try:
        # Verificar sessão
        if 'user_id' not in session:
            session['user_id'] = str(uuid.uuid4())
        
        user_session = multi_user_system.get_user_session(session['user_id'])
        user_session['last_activity'] = time.time()
        
        # Verificar se tem arquivo OU texto
        clientes = []
        metodo = ''
        
        if 'file' in request.files and request.files['file'].filename != '':
            # Método 1: Arquivo
            metodo = 'arquivo'
            file = request.files['file']
            
            if not file.filename.lower().endswith('.txt'):
                return jsonify({'success': False, 'error': 'Apenas arquivos .txt são permitidos'})
            
            # Ler arquivo
            conteudo = file.read().decode('utf-8')
            clientes = processar_texto_clientes(conteudo)
            
        elif request.is_json:
            # Método 2: Texto colado
            metodo = 'texto'
            data = request.get_json()
            
            if not data or 'texto' not in data:
                return jsonify({'success': False, 'error': 'Nenhum texto enviado'})
            
            texto = data['texto'].strip()
            if not texto:
                return jsonify({'success': False, 'error': 'Texto vazio'})
            
            clientes = processar_texto_clientes(texto)
        else:
            return jsonify({'success': False, 'error': 'Nenhum dado enviado'})
        
        if not clientes:
            return jsonify({'success': False, 'error': 'Nenhum cliente válido encontrado'})
        
        # Criar tarefa para ESTE usuário
        user_session['task_counter'] += 1
        timestamp = int(time.time())
        task_id = f"auth_{timestamp}_{user_session['task_counter']}"
        
        user_session['auth_tasks'][task_id] = {
            'id': task_id,
            'tipo': 'autorizacao',
            'status': 'pending',
            'total': len(clientes),
            'processados': 0,
            'autorizados': 0,
            'metodo': metodo,
            'start_time': time.time(),
            'clientes': clientes,
            'resultados': [],
            'mensagem': 'Aguardando processamento...',
            'user_id': session['user_id']
        }
        
        # Adicionar à fila DESTE usuário
        user_session['auth_queue'].put(task_id)
        
        # Iniciar worker se não houver para este usuário
        if 'auth_worker' not in user_session or not user_session['auth_worker'].is_alive():
            user_session['auth_worker'] = threading.Thread(
                target=auth_worker_process, 
                args=(session['user_id'],),
                daemon=True
            )
            user_session['auth_worker'].start()
            print(f"👷 Worker de autorizações iniciado para usuário {session['user_id'][:8]}...")
        
        return jsonify({
            'success': True,
            'task_id': task_id,
            'message': f'{len(clientes)} clientes recebidos ({metodo})',
            'total': len(clientes),
            'user_id': session['user_id'][:8]  # Mostrar apenas parte do ID
        })
        
    except Exception as e:
        print(f"❌ Erro: {e}")
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Erro no servidor: {str(e)}'})

# ========== API CONSULTAS (TEXTO + ARQUIVO) ==========

@app.route('/api/consultar/enviar', methods=['POST'])
def api_consultar_enviar():
    """API para consultas por texto OU arquivo"""
    try:
        # Verificar sessão
        if 'user_id' not in session:
            session['user_id'] = str(uuid.uuid4())
        
        user_session = multi_user_system.get_user_session(session['user_id'])
        user_session['last_activity'] = time.time()
        
        # Configurações
        fazer_reconsulta = request.form.get('reconsulta', 'true').lower() == 'true'
        
        # Verificar se tem arquivo OU texto
        clientes = []
        metodo = ''
        
        if 'file' in request.files and request.files['file'].filename != '':
            # Método 1: Arquivo
            metodo = 'arquivo'
            file = request.files['file']
            
            if not file.filename.lower().endswith('.txt'):
                return jsonify({'success': False, 'error': 'Apenas arquivos .txt são permitidos'})
            
            # Ler arquivo
            conteudo = file.read().decode('utf-8')
            clientes = processar_texto_clientes(conteudo)
            
        elif request.is_json:
            # Método 2: Texto colado
            metodo = 'texto'
            data = request.get_json()
            
            if not data or 'texto' not in data:
                return jsonify({'success': False, 'error': 'Nenhum texto enviado'})
            
            texto = data['texto'].strip()
            if not texto:
                return jsonify({'success': False, 'error': 'Texto vazio'})
            
            clientes = processar_texto_clientes(texto)
        else:
            return jsonify({'success': False, 'error': 'Nenhum dado enviado'})
        
        if not clientes:
            return jsonify({'success': False, 'error': 'Nenhum cliente válido encontrado'})
        
        # Criar tarefa para ESTE usuário
        user_session['task_counter'] += 1
        timestamp = int(time.time())
        task_id = f"cons_{timestamp}_{user_session['task_counter']}"
        
        user_session['consulta_tasks'][task_id] = {
            'id': task_id,
            'tipo': 'consulta',
            'status': 'pending',
            'total': len(clientes),
            'processados': 0,
            'metodo': metodo,
            'start_time': time.time(),
            'clientes': clientes,
            'fazer_reconsulta': fazer_reconsulta,
            'estatisticas': {
                'total': len(clientes),
                'sucesso_fase1': 0,
                'sucesso_fase2': 0,
                'inelegiveis': 0,
                'erros': 0
            },
            'resultados': [],
            'mensagem': 'Aguardando processamento...',
            'fase_atual': 'aguardando',
            'user_id': session['user_id']
        }
        
        # Adicionar à fila DESTE usuário
        user_session['consulta_queue'].put(task_id)
        
        # Iniciar worker se não houver para este usuário
        if 'consulta_worker' not in user_session or not user_session['consulta_worker'].is_alive():
            user_session['consulta_worker'] = threading.Thread(
                target=consulta_worker_process, 
                args=(session['user_id'],),
                daemon=True
            )
            user_session['consulta_worker'].start()
            print(f"👷 Worker de consultas iniciado para usuário {session['user_id'][:8]}...")
        
        return jsonify({
            'success': True,
            'task_id': task_id,
            'message': f'{len(clientes)} clientes recebidos ({metodo})',
            'total': len(clientes),
            'fazer_reconsulta': fazer_reconsulta,
            'user_id': session['user_id'][:8]
        })
        
    except Exception as e:
        print(f"❌ Erro: {e}")
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Erro no servidor: {str(e)}'})

# ========== WORKERS POR USUÁRIO ==========

def auth_worker_process(user_id):
    """Worker de autorizações para um usuário específico"""
    print(f"👷 Worker de autorizações iniciado para {user_id[:8]}...")
    
    user_session = multi_user_system.get_user_session(user_id)
    
    while True:
        try:
            # Pegar tarefa da fila DESTE usuário
            task_id = user_session['auth_queue'].get(timeout=30)
            
            if task_id not in user_session['auth_tasks']:
                continue
            
            task = user_session['auth_tasks'][task_id]
            task['status'] = 'processing'
            task['mensagem'] = 'Iniciando autorizações...'
            
            print(f"🚀 Usuário {user_id[:8]}: Processando {task_id} ({task['total']} clientes)")
            
            try:
                # Criar robô
                robo = RoboAutorizacoes()
                
                # Processar clientes
                resultados = robo.processar_lista(task['clientes'])
                
                # Salvar clientes autorizados
                autorizados = [r for r in resultados if r.get('autorizado', False)]
                
                if autorizados:
                    # Criar pasta do usuário se não existir
                    user_folder = os.path.join('autorizados', user_id)
                    os.makedirs(user_folder, exist_ok=True)
                    
                    filename = f"autorizados_{task_id}.txt"
                    filepath = os.path.join(user_folder, filename)
                    
                    with open(filepath, 'w', encoding='utf-8') as f:
                        for cliente in autorizados:
                            f.write(f"{cliente['cpf']}\t{cliente['nome']}\t{cliente['telefone']}\n")
                    
                    task['arquivo_saida'] = filepath
                    print(f"💾 {len(autorizados)} clientes autorizados salvos para usuário {user_id[:8]}")
                
                # Atualizar tarefa
                task['status'] = 'completed'
                task['resultados'] = resultados
                task['processados'] = len(resultados)
                task['autorizados'] = len(autorizados)
                task['mensagem'] = f'Autorizações concluídas: {len(autorizados)}/{task["total"]} autorizados'
                
                print(f"✅ Usuário {user_id[:8]}: Autorizações concluídas: {task['autorizados']}/{task['total']}")
                
            except Exception as e:
                print(f"❌ Erro no processamento do usuário {user_id[:8]}: {e}")
                traceback.print_exc()
                task['status'] = 'error'
                task['mensagem'] = f'Erro: {str(e)}'
                
        except queue.Empty:
            # Fila vazia por 30 segundos, verificar se usuário ainda ativo
            if time.time() - user_session['last_activity'] > 3600:  # 1 hora inativo
                print(f"💤 Usuário {user_id[:8]} inativo, encerrando worker...")
                break
            time.sleep(5)
        except Exception as e:
            print(f"❌ Erro no worker do usuário {user_id[:8]}: {e}")
            time.sleep(10)

def consulta_worker_process(user_id):
    """Worker de consultas para um usuário específico"""
    print(f"👷 Worker de consultas iniciado para {user_id[:8]}...")
    
    user_session = multi_user_system.get_user_session(user_id)
    
    while True:
        try:
            # Pegar tarefa da fila DESTE usuário
            task_id = user_session['consulta_queue'].get(timeout=30)
            
            if task_id not in user_session['consulta_tasks']:
                continue
            
            task = user_session['consulta_tasks'][task_id]
            task['status'] = 'processing'
            task['mensagem'] = 'Iniciando consultas...'
            
            print(f"🚀 Usuário {user_id[:8]}: Processando {task_id} ({task['total']} clientes)")
            print(f"📋 Reconsulta: {task['fazer_reconsulta']}")
            
            try:
                # Criar robô
                robo = RoboConsultas()
                
                # Processar lista de clientes
                resultados = robo.processar_lista(
                    lista_clientes=task['clientes'],
                    fazer_reconsulta=task['fazer_reconsulta']
                )
                
                # Salvar resultados em Excel
                if resultados:
                    # Criar pasta do usuário se não existir
                    user_folder = os.path.join('resultados', user_id)
                    os.makedirs(user_folder, exist_ok=True)
                    
                    filename = f"resultados_{task_id}.xlsx"
                    filepath = os.path.join(user_folder, filename)
                    
                    # Usar o método do robô para salvar
                    robo.salvar_resultados_excel(resultados, filepath)
                    
                    task['arquivo_saida'] = filepath
                    
                    # Calcular estatísticas
                    for resultado in resultados:
                        if resultado.get('status_fase1') == 'sucesso':
                            task['estatisticas']['sucesso_fase1'] += 1
                        elif resultado.get('status_fase1') == 'inelegivel':
                            task['estatisticas']['inelegiveis'] += 1
                        elif resultado.get('status_fase1') not in ['pendente', 'sucesso', 'inelegivel']:
                            task['estatisticas']['erros'] += 1
                        
                        if task['fazer_reconsulta'] and resultado.get('status_fase2') == 'sucesso':
                            task['estatisticas']['sucesso_fase2'] += 1
                
                # Atualizar tarefa
                task['status'] = 'completed'
                task['resultados'] = resultados
                task['processados'] = task['total']
                task['fase_atual'] = 'concluido'
                task['mensagem'] = f'Consultas concluídas: {task["estatisticas"]["sucesso_fase1"]}/{task["total"]} sucessos'
                
                print(f"✅ Usuário {user_id[:8]}: Consultas concluídas: {task_id}")
                print(f"📊 Estatísticas: {task['estatisticas']}")
                
            except Exception as e:
                print(f"❌ Erro no processamento do usuário {user_id[:8]}: {e}")
                traceback.print_exc()
                task['status'] = 'error'
                task['mensagem'] = f'Erro: {str(e)}'
                
        except queue.Empty:
            # Fila vazia por 30 segundos, verificar se usuário ainda ativo
            if time.time() - user_session['last_activity'] > 3600:  # 1 hora inativo
                print(f"💤 Usuário {user_id[:8]} inativo, encerrando worker...")
                break
            time.sleep(5)
        except Exception as e:
            print(f"❌ Erro no worker do usuário {user_id[:8]}: {e}")
            time.sleep(10)

# ========== API STATUS (POR USUÁRIO) ==========

@app.route('/api/autorizar/status/<task_id>')
def api_auth_status(task_id):
    """Status da autorização (só do usuário atual)"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Sessão expirada'})
    
    user_session = multi_user_system.get_user_session(session['user_id'])
    
    if task_id not in user_session['auth_tasks']:
        return jsonify({'success': False, 'error': 'Tarefa não encontrada'})
    
    task = user_session['auth_tasks'][task_id]
    user_session['last_activity'] = time.time()
    
    # Calcular progresso
    progresso = 0
    if task['total'] > 0:
        progresso = (task['processados'] / task['total']) * 100
    
    tempo_decorrido = time.time() - task['start_time']
    
    return jsonify({
        'success': True,
        'task': {
            'id': task['id'],
            'status': task['status'],
            'total': task['total'],
            'processados': task['processados'],
            'autorizados': task['autorizados'],
            'progresso': round(progresso, 1),
            'tempo_decorrido': round(tempo_decorrido, 1),
            'mensagem': task.get('mensagem', ''),
            'arquivo_saida': task.get('arquivo_saida'),
            'user_id': session['user_id'][:8]
        }
    })

@app.route('/api/consultar/status/<task_id>')
def api_consultar_status(task_id):
    """Status da consulta (só do usuário atual)"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Sessão expirada'})
    
    user_session = multi_user_system.get_user_session(session['user_id'])
    
    if task_id not in user_session['consulta_tasks']:
        return jsonify({'success': False, 'error': 'Tarefa não encontrada'})
    
    task = user_session['consulta_tasks'][task_id]
    user_session['last_activity'] = time.time()
    
    # Calcular progresso
    progresso = 0
    if task['total'] > 0:
        progresso = (task['processados'] / task['total']) * 100
    
    tempo_decorrido = time.time() - task['start_time']
    
    return jsonify({
        'success': True,
        'task': {
            'id': task['id'],
            'status': task['status'],
            'total': task['total'],
            'processados': task['processados'],
            'progresso': round(progresso, 1),
            'tempo_decorrido': round(tempo_decorrido, 1),
            'fazer_reconsulta': task['fazer_reconsulta'],
            'mensagem': task.get('mensagem', ''),
            'estatisticas': task['estatisticas'],
            'arquivo_saida': task.get('arquivo_saida'),
            'user_id': session['user_id'][:8]
        }
    })

# ========== DOWNLOADS (POR USUÁRIO) ==========

@app.route('/api/autorizar/download/<task_id>')
def api_download_autorizados(task_id):
    """Download dos autorizados (só do usuário atual)"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Sessão expirada'})
    
    user_session = multi_user_system.get_user_session(session['user_id'])
    
    if task_id not in user_session['auth_tasks']:
        return jsonify({'success': False, 'error': 'Tarefa não encontrada'})
    
    task = user_session['auth_tasks'][task_id]
    user_session['last_activity'] = time.time()
    
    if not task.get('arquivo_saida'):
        return jsonify({'success': False, 'error': 'Arquivo não gerado ainda'})
    
    if not os.path.exists(task['arquivo_saida']):
        return jsonify({'success': False, 'error': 'Arquivo não encontrado'})
    
    return send_file(
        task['arquivo_saida'],
        as_attachment=True,
        download_name=f"clientes_autorizados_{task_id}.txt",
        mimetype='text/plain'
    )

@app.route('/api/consultar/download/<task_id>')
def api_download_consultas(task_id):
    """Download dos resultados (só do usuário atual)"""
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Sessão expirada'})
    
    user_session = multi_user_system.get_user_session(session['user_id'])
    
    if task_id not in user_session['consulta_tasks']:
        return jsonify({'success': False, 'error': 'Tarefa não encontrada'})
    
    task = user_session['consulta_tasks'][task_id]
    user_session['last_activity'] = time.time()
    
    if not task.get('arquivo_saida'):
        return jsonify({'success': False, 'error': 'Arquivo não gerado ainda'})
    
    if not os.path.exists(task['arquivo_saida']):
        return jsonify({'success': False, 'error': 'Arquivo não encontrado'})
    
    return send_file(
        task['arquivo_saida'],
        as_attachment=True,
        download_name=f"resultados_consultas_{task_id}.xlsx",
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

# ========== INICIAR SERVIDOR ==========

if __name__ == '__main__':
    print("\n" + "="*70)
    print("🚀 SISTEMA BANCO PRATA - MULTI-USUÁRIO + COLE/COLA")
    print("="*70)
    print("✨ Funcionalidades:")
    print("   👥 Cada usuário tem suas PRÓPRIAS filas")
    print("   📋 Pode COPIAR E COLAR lista diretamente")
    print("   📁 Ou fazer UPLOAD de arquivo")
    print("   ⚡ Processamento INDEPENDENTE por usuário")
    print("   🔄 Workers por usuário (não compartilham)")
    print("="*70)
    
    # Criar pastas principais
    for folder in ['autorizados', 'resultados', 'uploads']:
        os.makedirs(folder, exist_ok=True)
    
    app.run(
        host='0.0.0.0',
        port=5000,
        debug=False,
        use_reloader=False,
        threaded=True
    )