"""Widget de chat RAG (Retrieval-Augmented Generation) con DeepSeek"""
import logging
import requests
import json
from typing import List, Dict
from pathlib import Path

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTextEdit, QLineEdit,
    QPushButton, QLabel, QSplitter, QListWidget, QListWidgetItem,
    QProgressBar, QMessageBox, QGroupBox, QCheckBox, QSpinBox,
    QDialog, QFormLayout, QLineEdit as QLineEditWidget
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QFont, QTextCursor

logger = logging.getLogger(f'{__name__}')

class RAGWorker(QThread):
    """Worker para consultas RAG (busca en BD + llama a DeepSeek)"""
    
    started = pyqtSignal()
    progress = pyqtSignal(str)
    chunk_response = pyqtSignal(str)
    finished = pyqtSignal(str, list)
    error = pyqtSignal(str)
    
    def __init__(self, indexer, api_key: str, question: str, max_docs: int = 5):
        super().__init__()
        self.indexer = indexer
        self.api_key = api_key
        self.question = question.strip()
        self.max_docs = max_docs
        self._is_running = True
    
    def stop(self):
        self._is_running = False
    
    def _is_greeting(self) -> bool:
        """Detecta si es un saludo o conversación casual"""
        import re
        
        question_clean = self.question.lower().strip()
        question_clean = re.sub(r'[¿?¡!.,;:]', '', question_clean)
        
        # Saludos directos
        greetings = [
            'hola', 'buenas', 'saludos', 'hey', 'hello', 'hi',
            'que tal', 'cómo estás', 'como estas', 'qué tal',
            'buenos días', 'buenas tardes', 'buenas noches',
            'que hay', 'qué hay', 'como va', 'cómo va',
            'ke tal', 'ola', 'halo'
        ]
        
        if question_clean in greetings:
            return True
        
        for g in greetings:
            if g in question_clean:
                return True
        
        # Preguntas sobre el asistente
        self_questions = [
            'quién eres', 'quien eres', 'que eres', 'qué eres',
            'que puedes hacer', 'qué puedes hacer', 'como funcionas',
            'cómo funcionas', 'quien te creo', 'quién te creó',
            'que sabes hacer', 'qué sabes hacer'
        ]
        
        for q in self_questions:
            if q in question_clean:
                return True
        
        return False
    
    def _get_greeting_response(self) -> str:
        """Respuesta para saludos"""
        return """¡Hola! 👋 Soy tu asistente inteligente.

📌 **Puedo ayudarte con tus documentos:**
- Buscar tu currículum o información personal
- Encontrar ideas de negocio en tus archivos
- Recordarte fechas importantes
- Resumir documentos de alta prioridad
- Responder preguntas sobre el contenido de tus documentos

💡 **Prueba preguntando:**
- "¿Dónde está mi currículum?"
- "¿Qué ideas de negocio tengo?"
- "Muéstrame mis documentos importantes"
- "¿Qué documentos tengo sobre [tu_nombre]?"

¿En qué te ayudo hoy?"""
    
    def _detect_intent(self) -> Dict:
        """Detecta intención de la pregunta para búsqueda especializada"""
        question = self.question.lower()
        
        # 📄 Búsqueda de currículum o información personal
        cv_keywords = ['curriculum', 'cv', 'resume', 'hoja de vida', 'perfil profesional', 'currículum']
        if any(kw in question for kw in cv_keywords):
            return {'type': 'curriculum', 'params': {}}
        
        # 👤 Búsqueda por nombre/apellido (palabras con mayúscula o de 3+ letras)
        import re
        name_pattern = r'\b([A-Z][a-záéíóúñ]+(?:\s+[A-Z][a-záéíóúñ]+)?)\b'
        names = re.findall(name_pattern, self.question)
        if names:
            return {'type': 'person_name', 'params': {'names': names}}
        
        # 💰 Ideas de negocio/ingresos
        income_keywords = ['ingresos', 'dinero', 'negocio', 'emprender', 'ganar', 'monetizar', 'startup', 'emprendimiento', 'idea', 'oportunidad']
        if any(kw in question for kw in income_keywords):
            return {'type': 'income_ideas', 'params': {}}
        
        # 📅 Fechas importantes
        date_keywords = ['fecha', 'vencimiento', 'deadline', 'plazo', 'recordatorio', 'próximo', 'proximo', 'calendario']
        if any(kw in question for kw in date_keywords):
            return {'type': 'dates', 'params': {}}
        
        # ⭐ Alta prioridad
        priority_keywords = ['prioridad', 'urgente', 'importante', 'crítico', 'critico', 'importantes']
        if any(kw in question for kw in priority_keywords):
            return {'type': 'high_priority', 'params': {}}
        
        return {'type': 'general', 'params': {}}
    
    def _search_by_intent(self, intent: Dict) -> List[Dict]:
        """Realiza búsqueda especializada según la intención"""
        intent_type = intent.get('type', 'general')
        results = []
        
        try:
            if intent_type == 'curriculum':
                keywords = ['cv', 'curriculum', 'resume', 'hoja de vida', 'perfil profesional']
                for kw in keywords:
                    results = self.indexer.get_documents_by_keyword(kw)
                    if results:
                        break
                
                if not results and hasattr(self.indexer, 'semantic_search'):
                    results = self.indexer.semantic_search("currículum vitae experiencia profesional", limit=5)
            
            elif intent_type == 'person_name':
                names = intent.get('params', {}).get('names', [])
                for name in names:
                    results = self.indexer.get_documents_by_keyword(name)
                    if results:
                        break
                
                if not results and hasattr(self.indexer, 'semantic_search'):
                    results = self.indexer.semantic_search(f"información sobre {' '.join(names)}", limit=5)
            
            elif intent_type == 'income_ideas':
                results = self.indexer.get_pending_income_ideas(limit=10)
                if not results and hasattr(self.indexer, 'semantic_search'):
                    results = self.indexer.semantic_search("ideas de negocio ingresos monetización", limit=10)
            
            elif intent_type == 'dates':
                results = self.indexer.get_upcoming_dates(days_ahead=90)
                if not results and hasattr(self.indexer, 'semantic_search'):
                    results = self.indexer.semantic_search("fechas importantes vencimiento plazo", limit=10)
            
            elif intent_type == 'high_priority':
                results = self.indexer.get_priority_documents(min_score=6, limit=15)
            
            else:
                # Búsqueda general
                if hasattr(self.indexer, 'semantic_search'):
                    results = self.indexer.semantic_search(self.question, limit=self.max_docs)
                else:
                    results = self.indexer.search(self.question, limit=self.max_docs)
        
        except Exception as e:
            logger.error(f"Error en búsqueda por intención: {e}")
        
        return results
    
    def run(self):
        try:
            # ✅ VERIFICAR SALUDOS PRIMERO
            if self._is_greeting():
                self.finished.emit(self._get_greeting_response(), [])
                return
            
            self.progress.emit("🔍 Analizando tu pregunta...")
            
            # Detectar intención para búsqueda especializada
            intent = self._detect_intent()
            self.progress.emit(f"📋 Buscando documentos...")
            
            # Buscar documentos según intención
            relevant_docs = self._search_by_intent(intent)
            
            if not relevant_docs:
                # Mensaje útil cuando no hay resultados
                no_results_msg = f"""❌ No encontré documentos relevantes para: "{self.question}"

💡 **Posibles soluciones:**

1. **Escanea más documentos** (Botón 🔍 Escanear Ahora)
2. **Usa palabras clave más específicas** - Ejemplo: "Christian Ponísio" en lugar de "hola"
3. **Activa la búsqueda semántica** (Herramientas → Reconstruir Índice Semántico)
4. **Verifica que los documentos fueron indexados** (pestaña Documentos)

📝 **Ejemplos de preguntas que sí puedo responder:**
- "¿Qué documentos tengo sobre Christian?"
- "¿Dónde está mi currículum?"
- "¿Qué ideas de negocio hay en mis documentos?"

¿Quieres reformular tu pregunta?"""
                self.finished.emit(no_results_msg, [])
                return
            
            # Extraer contenido completo de los documentos
            contexts = []
            documents_used = []
            
            for doc in relevant_docs[:self.max_docs]:
                doc_id = doc.get('id')
                doc_completo = self.indexer.db.get_documento(doc_id)
                
                if doc_completo and doc_completo.get('texto_extraido'):
                    texto = doc_completo['texto_extraido']
                    
                    # Limitar longitud para no exceder tokens
                    if len(texto) > 3000:
                        texto = texto[:3000] + "...\n[CONTENIDO TRUNCADO]"
                    
                    contexts.append(f"""
📄 DOCUMENTO: {doc_completo.get('nombre', 'Desconocido')}
📂 CATEGORÍA: {doc_completo.get('categoria', 'N/A')}
⭐ PRIORIDAD: {doc_completo.get('prioridad_score', 0)}/10
💰 INGRESOS: {'Sí' if doc_completo.get('potencial_ingresos') else 'No'}
📅 FECHA IMPORTANTE: {doc_completo.get('fecha_importante', 'N/A')}

CONTENIDO:
{texto}
""")
                    
                    documents_used.append({
                        'id': doc_id,
                        'nombre': doc_completo.get('nombre', ''),
                        'categoria': doc_completo.get('categoria', ''),
                        'prioridad': doc_completo.get('prioridad_score', 0),
                        'similarity': doc.get('similarity_percent', 0) if 'similarity_percent' in doc else 0,
                        'ruta': doc_completo.get('ruta', '')
                    })
            
            if not contexts:
                self.finished.emit(
                    "❌ Los documentos encontrados no tienen texto extraído.\n"
                    "Vuelve a escanearlos para extraer su contenido.",
                    []
                )
                return
            
            # Llamar a DeepSeek API
            self.progress.emit("🤖 Consultando a DeepSeek API...")
            
            context_text = "\n---\n".join(contexts)
            
            system_prompt = """Eres un asistente que responde usando EXCLUSIVAMENTE los documentos del usuario.

REGLAS IMPORTANTES:
1. Responde SOLO usando la información de los documentos proporcionados
2. Si la información no está en los documentos, di: "No encontré esta información en tus documentos"
3. Cita qué documento(s) usaste para responder (menciona el nombre del archivo)
4. Sé conciso pero completo
5. Si hay fechas importantes o acciones pendientes, destácalas"""
            
            user_prompt = f"""CONTEXTO (documentos del usuario):
{context_text}

PREGUNTA DEL USUARIO:
{self.question}

RESPUESTA (basada SOLO en los documentos anteriores):"""
            
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }
            
            payload = {
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "temperature": 0.3,
                "max_tokens": 2000
            }
            
            response = requests.post(
                "https://api.deepseek.com/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=60
            )
            
            if response.status_code == 200:
                answer = response.json()['choices'][0]['message']['content']
                self.finished.emit(answer, documents_used)
            else:
                error_msg = f"Error API: {response.status_code}\n{response.text[:200]}"
                self.error.emit(error_msg)
                
        except requests.exceptions.Timeout:
            self.error.emit("⏰ Timeout: La API de DeepSeek tardó demasiado en responder")
        except Exception as e:
            logger.error(f"Error en RAGWorker: {e}", exc_info=True)
            self.error.emit(str(e))

class RAGChatWidget(QWidget):
    """Widget de chat RAG integrado con documentos locales"""
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.api_key = self._load_api_key()
        self.current_worker = None
        
        self.setup_ui()
        self.check_api_key_status()
    
    def _load_api_key(self) -> str:
        """Carga API key de configuración"""
        try:
            # Intentar desde config.json
            config_path = Path.home() / ".document_indexer" / "config.json"
            if config_path.exists():
                import json
                with open(config_path, 'r') as f:
                    config = json.load(f)
                    return config.get('deepseek', {}).get('api_key', '')
        except Exception as e:
            logger.error(f"Error cargando API key: {e}")
        
        # Fallback a variable de entorno
        import os
        return os.getenv("DEEPSEEK_API_KEY", "")
    
    def _save_api_key(self, api_key: str):
        """Guarda API key en configuración"""
        try:
            config_path = Path.home() / ".document_indexer" / "config.json"
            config_path.parent.mkdir(parents=True, exist_ok=True)
            
            config = {}
            if config_path.exists():
                import json
                with open(config_path, 'r') as f:
                    config = json.load(f)
            
            if 'deepseek' not in config:
                config['deepseek'] = {}
            
            config['deepseek']['api_key'] = api_key
            
            with open(config_path, 'w') as f:
                json.dump(config, f, indent=2)
            
            self.api_key = api_key
            logger.info("API key guardada correctamente")
        except Exception as e:
            logger.error(f"Error guardando API key: {e}")
    
    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        
        # Header con configuración
        header = QHBoxLayout()
        
        title = QLabel("🤖 Asistente Inteligente")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        header.addWidget(title)
        
        header.addStretch()
        
        self.api_status_label = QLabel("⚠️ API no configurada")
        self.api_status_label.setStyleSheet("color: #e74c3c;")
        header.addWidget(self.api_status_label)
        
        self.config_btn = QPushButton("⚙️ Configurar API Key")
        self.config_btn.clicked.connect(self.show_api_config_dialog)
        header.addWidget(self.config_btn)
        
        layout.addLayout(header)
        
        # Splitter: chat a la izquierda, documentos a la derecha
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # Panel izquierdo: Chat
        chat_panel = QWidget()
        chat_layout = QVBoxLayout(chat_panel)
        chat_layout.setContentsMargins(0, 0, 0, 0)
        
        # Área de chat
        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        self.chat_display.setStyleSheet("""
            QTextEdit {
                background-color: #1e1e1e;
                border: 1px solid #3c3c3c;
                border-radius: 8px;
                padding: 10px;
                font-family: 'Segoe UI';
                font-size: 11pt;
            }
        """)
        chat_layout.addWidget(self.chat_display)
        
        # Área de entrada
        input_layout = QHBoxLayout()
        
        self.question_input = QLineEdit()
        self.question_input.setPlaceholderText("Pregúntame sobre tus documentos...")
        self.question_input.returnPressed.connect(self.ask_question)
        input_layout.addWidget(self.question_input)
        
        self.ask_btn = QPushButton("Enviar")
        self.ask_btn.setShortcut("Ctrl+Enter")
        self.ask_btn.clicked.connect(self.ask_question)
        input_layout.addWidget(self.ask_btn)
        
        chat_layout.addLayout(input_layout)
        
        # Barra de progreso
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMaximum(0)  # Modo indeterminado
        chat_layout.addWidget(self.progress_bar)
        
        # Panel derecho: Documentos usados
        docs_panel = QWidget()
        docs_layout = QVBoxLayout(docs_panel)
        
        docs_title = QLabel("📚 Documentos utilizados en la respuesta")
        docs_title.setStyleSheet("font-weight: bold; padding: 5px;")
        docs_layout.addWidget(docs_title)
        
        self.docs_list = QListWidget()
        self.docs_list.itemDoubleClicked.connect(self.open_document_from_list)
        docs_layout.addWidget(self.docs_list)
        
        splitter.addWidget(chat_panel)
        splitter.addWidget(docs_panel)
        splitter.setSizes([700, 300])
        
        layout.addWidget(splitter)
        
        # Mensaje de bienvenida
        self.show_welcome_message()
    
    def show_welcome_message(self):
        welcome = """<div style="background-color: #2d2d2d; border-radius: 8px; padding: 15px;">
        <h3>🤖 ¡Bienvenido al Asistente Inteligente!</h3>
        <p>Puedo responder preguntas usando <b>TUS documentos</b> como fuente de conocimiento.</p>
        
        <h4>📝 Ejemplos de preguntas:</h4>
        <ul>
            <li>¿Qué ideas de negocio tengo en mis documentos?</li>
            <li>¿Cuáles son las fechas importantes que debo recordar?</li>
            <li>Resume los documentos de alta prioridad</li>
            <li>¿Qué documentos hablan sobre inteligencia artificial?</li>
            <li>¿Qué acciones debo tomar esta semana?</li>
        </ul>
        
        <p><b>⚠️ Importante:</b> Necesitas configurar tu API key de DeepSeek (botón arriba a la derecha).</p>
        <p>💡 <b>Consejo:</b> Activa la búsqueda semántica en <b>Herramientas → Reconstruir Índice Semántico</b> para mejores resultados.</p>
        </div>"""
        
        self.chat_display.setHtml(welcome)

    def setup_contextual_rag(self):
        self.context_checkbox = QCheckBox("📎 Limitar a nota actual + conectadas")
        self.context_checkbox.stateChanged.connect(self.toggle_contextual_mode)
    
    def get_contextual_documents(self, doc_id: int) -> List[Dict]:
        """Obtiene documentos relacionados exclusivamente"""
        docs = [self.indexer.db.get_documento(doc_id)]
        
        # Añadir wikilinks directos
        backlinks = self.indexer.db.get_backlinks(doc_id)
        docs.extend(backlinks)
        
        # Añadir relaciones semánticas cercanas
        semantic = self.indexer.get_related_ideas(doc_id, limit=5)
        for rel in semantic:
            doc = self.indexer.db.get_documento(rel['id_relacionado'])
            if doc:
                docs.append(doc)
        
        return docs
    
    def check_api_key_status(self):
        if self.api_key and len(self.api_key) > 10:
            self.api_status_label.setText("✅ API DeepSeek configurada")
            self.api_status_label.setStyleSheet("color: #27ae60;")
            self.ask_btn.setEnabled(True)
            self.question_input.setEnabled(True)
        else:
            self.api_status_label.setText("⚠️ Configura API Key de DeepSeek")
            self.api_status_label.setStyleSheet("color: #e74c3c;")
            self.ask_btn.setEnabled(False)
            self.question_input.setEnabled(False)
    
    def show_api_config_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Configurar API Key de DeepSeek")
        dialog.setMinimumWidth(500)
        
        layout = QVBoxLayout(dialog)
        
        info = QLabel(
            "🔑 Para usar el asistente, necesitas una API key de DeepSeek.\n\n"
            "1. Ve a https://platform.deepseek.com/\n"
            "2. Regístrate y obtén tu API key\n"
            "3. Cópiala y pégala aquí\n\n"
            "💡 Es muy económica (~$0.14 por millón de tokens)"
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        
        form = QFormLayout()
        api_input = QLineEditWidget()
        api_input.setPlaceholderText("sk-...")
        api_input.setText(self.api_key)
        form.addRow("API Key:", api_input)
        layout.addLayout(form)
        
        # Botones
        buttons = QHBoxLayout()
        save_btn = QPushButton("💾 Guardar")
        cancel_btn = QPushButton("Cancelar")
        buttons.addWidget(save_btn)
        buttons.addWidget(cancel_btn)
        layout.addLayout(buttons)
        
        save_btn.clicked.connect(lambda: self._save_key_and_close(api_input.text(), dialog))
        cancel_btn.clicked.connect(dialog.reject)
        
        dialog.exec()
    
    def _save_key_and_close(self, api_key: str, dialog: QDialog):
        if api_key and len(api_key) > 10:
            self._save_api_key(api_key)
            self.check_api_key_status()
            dialog.accept()
            self.chat_display.append("\n<div style='color: #27ae60;'>✅ API key configurada correctamente. ¡Ya puedes preguntar!</div>\n")
        else:
            QMessageBox.warning(self, "API Key inválida", "Por favor, ingresa una API key válida de DeepSeek.")
    
    def ask_question(self):
        question = self.question_input.text().strip()
        if not question:
            return
        
        if not self.api_key:
            self.show_api_config_dialog()
            return
        
        # Mostrar pregunta en el chat
        self.chat_display.append(f"\n<div style='background-color: #0d6efd; padding: 8px; border-radius: 8px; margin: 5px 0;'>"
                                 f"<b>👤 Tú:</b> {question}</div>")
        self.question_input.clear()
        
        # Deshabilitar inputs durante la consulta
        self.ask_btn.setEnabled(False)
        self.question_input.setEnabled(False)
        self.progress_bar.setVisible(True)
        
        # Iniciar worker
        self.current_worker = RAGWorker(self.indexer, self.api_key, question, max_docs=5)
        self.current_worker.progress.connect(self.on_progress)
        self.current_worker.finished.connect(self.on_answer_received)
        self.current_worker.error.connect(self.on_error)
        self.current_worker.start()
    
    def on_progress(self, message: str):
        """Actualiza mensaje de progreso"""
        # Mostrar en la barra de estado o como tooltip
        if hasattr(self.parent(), 'status_bar'):
            self.parent().status_bar.showMessage(message)
    
    def on_answer_received(self, answer: str, documents_used: List[Dict]):
        """Muestra la respuesta y los documentos utilizados"""
        self.progress_bar.setVisible(False)
        self.ask_btn.setEnabled(True)
        self.question_input.setEnabled(True)
        self.question_input.setFocus()
        
        # Mostrar respuesta
        self.chat_display.append(f"\n<div style='background-color: #2d2d2d; padding: 8px; border-radius: 8px; margin: 5px 0;'>"
                                 f"<b>🤖 Asistente:</b><br>{answer}</div>")
        
        # Actualizar lista de documentos
        self.docs_list.clear()
        for doc in documents_used:
            similarity = doc.get('similarity', 0)
            stars = "🔴" if doc.get('prioridad', 0) >= 7 else "🟡" if doc.get('prioridad', 0) >= 4 else "⚪"
            
            item_text = f"{stars} {doc['nombre'][:60]}\n   📂 {doc['categoria']} | 🎯 {doc.get('prioridad', 0)}/10"
            if similarity > 0:
                item_text += f" | 🔍 {similarity:.0f}% relevante"
            
            item = QListWidgetItem(item_text)
            item.setData(Qt.ItemDataRole.UserRole, doc['id'])
            item.setData(Qt.ItemDataRole.UserRole + 1, doc.get('ruta', ''))
            self.docs_list.addItem(item)
        
        # Scroll al final
        cursor = self.chat_display.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.chat_display.setTextCursor(cursor)
    
    def on_error(self, error_msg: str):
        """Maneja errores"""
        self.progress_bar.setVisible(False)
        self.ask_btn.setEnabled(True)
        self.question_input.setEnabled(True)
        
        self.chat_display.append(f"\n<div style='background-color: #dc3545; padding: 8px; border-radius: 8px; margin: 5px 0; color: white;'>"
                                 f"<b>❌ Error:</b> {error_msg}</div>")
        
        if "API" in error_msg or "401" in error_msg or "403" in error_msg:
            self.chat_display.append("\n<div style='background-color: #856404; padding: 8px; border-radius: 8px;'>"
                                     "💡 <b>¿Problemas con la API?</b><br>"
                                     "1. Verifica que tu API key sea correcta<br>"
                                     "2. Configúrala nuevamente en el botón ⚙️<br>"
                                     "3. Asegúrate de tener crédito en tu cuenta DeepSeek</div>")
    
    def open_document_from_list(self, item: QListWidgetItem):
        """Abre el documento seleccionado"""
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id and hasattr(self.parent(), 'show_document_by_id'):
            self.parent().show_document_by_id(doc_id)