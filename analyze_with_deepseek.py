# analyze_with_deepseek.py - DeepSeek analiza TUS documentos

from indexer import DocumentIndexer
import requests
import json
import os

class DocumentAnalyzer:
    """Usa DeepSeek para analizar documentos de TU base de datos"""
    
    def __init__(self):
        self.indexer = DocumentIndexer()
        self.api_key = os.getenv("DEEPSEEK_API_KEY")
    
    def analyze_document(self, doc_id: int) -> dict:
        """DeepSeek analiza un documento específico TUYO"""
        
        # Obtener documento de TU base de datos
        doc = self.indexer.db.get_documento(doc_id)
        if not doc:
            return {"error": "Documento no encontrado"}
        
        # Construir prompt con el contenido REAL de TU documento
        prompt = f"""
        Analiza este documento de mi base de datos personal:
        
        TÍTULO: {doc.get('nombre')}
        CATEGORÍA ACTUAL: {doc.get('categoria')}
        TEXTO:
        {doc.get('texto_extraido', '')[:3000]}
        
        Por favor, dime:
        1. ¿De qué trata realmente este documento?
        2. ¿Es importante? ¿Por qué?
        3. ¿Tiene potencial de generar ingresos?
        4. ¿Hay fechas importantes que deba recordar?
        5. ¿Debería reclasificarlo a otra categoría?
        
        Responde en español, de forma clara y concisa.
        """
        
        # Llamar a DeepSeek API
        response = requests.post(
            "https://api.deepseek.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.5
            }
        )
        
        return response.json()
    
    def bulk_analyze(self, category: str = None, limit: int = 10):
        """Analiza múltiples documentos de TU colección"""
        
        # Obtener documentos de TU base de datos
        if category:
            docs = self.indexer.get_by_category(category, limit)
        else:
            docs = self.indexer.search("*", limit)  # Todos
        
        resultados = []
        for doc in docs:
            print(f"📄 Analizando: {doc['nombre']}")
            analisis = self.analyze_document(doc['id'])
            resultados.append({
                "documento": doc['nombre'],
                "analisis_deepseek": analisis
            })
        
        return resultados