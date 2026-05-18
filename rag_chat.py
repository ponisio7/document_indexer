"""Widget de chat RAG (Retrieval-Augmented Generation) con DeepSeek"""
import logging
import requests
import json
import re
from typing import List, Dict, Optional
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
        self.question = question.strip().lower()
        self.max_docs = max_docs
        self._is_running = True
    
    def stop(self):
        self._is_running = False
    
    def _is_greeting(self) -> bool:
        """Detecta si es un saludo o conversación casual"""
        greetings = [
            'hola', 'buenas', 'saludos', 'hey', 'hello', 'hi', 'que tal',
            'cómo estás', 'como estas', 'qué tal', 'buenos días', 'buenas tardes',
            'buenas noches', 'gracias', 'thanks', 'ok', 'vale', 'perfecto'
        ]
        question_lower = self.question.lower()
        
        # Si es muy corto (< 10 chars) y es saludo
        if len(question_lower) < 15:
            for g in greetings:
                if g in question_lower:
                    return True
        
        # Preguntas sobre el asistente mismo
        self_questions = [
            'quién eres', 'quien eres', 'que eres', 'qué eres',
            'que puedes hacer', 'qué puedes hacer', 'como funcionas',
            'cómo funcionas', 'quien te creo', 'quién te creó'
        ]
        for q in self_questions:
            if q in question_lower:
                return True
        
        return False
    
    def _detect_intent(self) -> Dict:
        """
        Detecta intención de la pregunta para búsqueda especializada
        Retorna: {'type': str, 'params': dict}
        """
        question = self.question.lower()
        
        # 📄 Búsqueda de currículum o información personal
        if any(word in question for word in ['curriculum', 'cv', 'resume', 'hoja de vida', 'perfil profesional']):
            return {'type': 'curriculum', 'params': {}}
        
        # 👤 Búsqueda por nombre/apellido
        # Extraer posibles nombres (palabras con mayúscula o de 3+ letras)
        name_pattern = r'\b([A-Z][a-záéíóúñ]+(?:\s+[A-Z][a-záéíóúñ]+)?)\b'
        names = re.findall(name_pattern, self.question)
        if names:
            return {'type': 'person_name', 'params': {'names': names}}
        
        # 💰 Ideas de negocio/ingresos
        income_keywords = ['ingresos', 'dinero', 'negocio', 'emprender', 'ganar', 'monetizar', 'startup', 'emprendimiento']
        if any(kw in question for kw in income_keywords):
            return {'type': 'income_ideas', 'params': {}}
        
        # 📅 Fechas importantes
        date_keywords = ['fecha', 'vencimiento', 'deadline', 'plazo', 'recordatorio', 'próximo', 'proximo']
        if any(kw in question for kw in date_keywords):
            return {'type': 'dates', 'params': {}}
        
        # ⭐ Alta prioridad
        priority_keywords = ['prioridad', 'urgente', 'importante', 'crítico', 'critico']
        if any(kw in question for kw in priority_keywords):
            return {'type': 'high_priority', 'params': {}}
        
        # 🔧 Búsqueda técnica
        tech_keywords = ['código', 'codigo', 'programación', 'python', 'javascript', 'sql', 'api', 'algoritmo']
        if any(kw in question for kw in tech_keywords):
            return {'type': 'technical', 'params': {}}
        
        return {'type': 'general', 'params': {}}
    
    def _search_by_intent(self, intent: Dict) -> List[Dict]:
        """Realiza búsqueda especializada según la intención"""
        intent_type = intent.get('type', 'general')
        results = []
        
        try:
            if intent_type == 'curriculum':
                # Buscar documentos con palabras clave de CV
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
            
            elif intent_type == 'technical':
                if hasattr(self.indexer, 'semantic_search'):
                    results = self.indexer.semantic_search(self.question, limit=10)
                else:
                    results = self.indexer.search(self.question, limit=10)
            
            else:
                # Búsqueda general
                if hasattr(self.indexer, 'semantic_search'):
                    results = self.indexer.semantic_search(self.question, limit=self.max_docs)
                else:
                    results = self.indexer.search(self.question, limit=self.max_docs)
        
        except Exception as e:
            logger.error(f"Error en búsqueda por intención: {e}")
        
        return results
    
    def _get_greeting_response(self) -> str:
        """Respuestas para saludos y preguntas sobre el asistente"""
        question = self.question.lower()
        
        if 'hola' in question or 'buenas' in question or 'saludos' in question:
            return """¡Hola! 👋 Soy tu asistente inteligente y puedo ayudarte a consultar información en **tus propios documentos**.

📌 **Cosas que puedo hacer:**
- 🔍 Buscar documentos por nombre, contenido o palabras clave
- 📊 Resumir información importante de tus archivos
- 💰 Identificar ideas de negocio o potencial de ingresos
- 📅 Recordarte fechas importantes de tus documentos
- ⭐ Mostrarte documentos de alta prioridad

💡 **Para empezar, prueba preguntando:**
- "¿Qué documentos tengo sobre [tema]?"
- "¿Cuál es mi currículum?" (si tienes uno indexado)
- "¿Qué fechas importantes debo recordar?"
- "¿Qué ideas de negocio tengo?"

¿En qué puedo ayudarte hoy?"""
        
        elif 'quién eres' in question or 'quien eres' in question:
            return """Soy un **Asistente Inteligente** integrado con tu indexador de documentos.

🔧 **Mi funcionamiento:**
1. Busco en **TUS documentos** (no tengo acceso a internet ni a información externa)
2. Encuentro los documentos más relevantes para tu pregunta
3. Uso DeepSeek (IA) para generar una respuesta basada SOLO en esos documentos

✅ **Ventajas:**
- Tus datos nunca salen de tu computadora (solo van a DeepSeek para generar la respuesta)
- Puedo encontrar información que una búsqueda normal pasaría por alto
- Entiendo el contexto y significado, no solo palabras exactas

⚠️ **Importante:** Si no encuentro documentos relevantes, te lo haré saber. ¡Escanea más documentos para mejorar mis respuestas!"""
        
        elif 'gracias' in question:
            return "¡De nada! 😊 ¿Hay algo más en lo que pueda ayudarte con tus documentos?"
        
        else:
            return None
    
    def run(self):
        try:
            # 1. Verificar si es un saludo
            if self._is_greeting():
                greeting_response = self._get_greeting_response()
                if greeting_response:
                    self.finished.emit(greeting_response, [])
                    return
            
            # 2. Detectar intención para búsqueda especializada
            self.progress.emit("🔍 Analizando tu pregunta...")
            intent = self._detect_intent()
            self.progress.emit(f"📋 Intención detectada: {intent['type']}")
            
            # 3. Buscar documentos según intención
            relevant_docs = self._search_by_intent(intent)
            
            if not relevant_docs:
                # Mensaje más útil cuando no hay resultados
                no_results_msg = f"""❌ No encontré documentos relevantes para: "{self.question}"

    💡 **Posibles soluciones:**

    1. **Escanea más documentos** (Herramientas → Escanear Ahora)
    2. **Usa palabras clave más específicas** - Ejemplo: en lugar de "hola", prueba "currículum Juan Pérez"
    3. **Activa la búsqueda semántica** (Herramientas → Reconstruir Índice Semántico)
    4. **Verifica que los documentos fueron indexados** (pestaña Documentos)

    📝 **Ejemplos de preguntas que sí puedo responder:**
    - "¿Qué documentos tengo sobre [tu_nombre]?"
    - "¿Dónde está mi currículum?"
    - "¿Qué ideas de negocio hay en mis documentos?"
    - "Resume mis documentos de alta prioridad"

    ¿Quieres reformular tu pregunta?"""
                self.finished.emit(no_results_msg, [])
                return
            
            # 4. Extraer contenido completo
            contexts = []
            documents_used = []
            
            for doc in relevant_docs[:self.max_docs]:
                doc_id = doc.get('id')
                doc_completo = self.indexer.db.get_documento(doc_id)
                
                if doc_completo and doc_completo.get('texto_extraido'):
                    texto = doc_completo['texto_extraido']
                    
                    # Limitar longitud para tokens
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
            
            # 5. Llamar a DeepSeek API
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
                
                # 6. AÑADIR IDEAS RELACIONADAS (después de la respuesta)
                if documents_used:
                    related_section = "\n\n## 🔗 Ideas Relacionadas Detectadas\n"
                    found_any = False
                    
                    for doc in documents_used[:3]:  # Máximo 3 documentos
                        try:
                            # Intentar obtener relaciones desde el indexer
                            if hasattr(self.indexer, 'get_related_ideas'):
                                relations = self.indexer.get_related_ideas(doc['id'], limit=3)
                            elif hasattr(self.indexer, 'db') and hasattr(self.indexer.db, 'get_related_ideas'):
                                relations = self.indexer.db.get_related_ideas(doc['id'], limit=3)
                            else:
                                relations = []
                            
                            if relations:
                                found_any = True
                                related_section += f"\n**📎 Relacionado con '{doc['nombre']}':**\n"
                                for rel in relations:
                                    nombre = rel.get('nombre', 'Sin título')
                                    similitud = rel.get('similitud', 0)
                                    # Convertir similitud a porcentaje si es necesario
                                    if similitud <= 1:
                                        similitud_pct = similitud * 100
                                    else:
                                        similitud_pct = similitud
                                    related_section += f"  • {nombre} (similitud: {similitud_pct:.1f}%)\n"
                        except Exception as e:
                            logger.warning(f"Error obteniendo relaciones para documento {doc.get('id')}: {e}")
                            continue
                    
                    if found_any:
                        answer += related_section
                    else:
                        # Opcional: mostrar mensaje de que no hay relaciones
                        pass
                
                self.finished.emit(answer, documents_used)
                
            else:
                error_msg = f"Error API: {response.status_code}\n{response.text[:200]}"
                self.error.emit(error_msg)
                
        except requests.exceptions.Timeout:
            self.error.emit("⏰ Timeout: La API de DeepSeek tardó demasiado en responder")
        except Exception as e:
            logger.error(f"Error en RAGWorker: {e}", exc_info=True)
            self.error.emit(str(e))
# El resto de la clase RAGChatWidget se mantiene igual...
# (copiar la clase RAGChatWidget del archivo anterior)