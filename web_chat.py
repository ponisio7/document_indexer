# web_chat.py - Interfaz web que habla con DeepSeek usando TUS documentos

from flask import Flask, request, jsonify, render_template_string
from indexer import DocumentIndexer
import requests
import os

app = Flask(__name__)
indexer = DocumentIndexer()
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")

HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Chat con mis documentos</title>
    <style>
        body { font-family: Arial; max-width: 800px; margin: 0 auto; padding: 20px; }
        #chat { height: 400px; overflow-y: auto; border: 1px solid #ccc; padding: 10px; margin-bottom: 10px; }
        .user { background: #007bff; color: white; padding: 8px; margin: 5px; border-radius: 8px; text-align: right; }
        .assistant { background: #28a745; color: white; padding: 8px; margin: 5px; border-radius: 8px; }
        .doc { font-size: 0.8em; color: #666; margin-left: 20px; }
        input { width: 80%; padding: 10px; }
        button { padding: 10px 20px; }
    </style>
</head>
<body>
    <h1>🤖 Chat con mis documentos (vía DeepSeek)</h1>
    <div id="chat"></div>
    <input type="text" id="question" placeholder="Pregúntame sobre tus documentos...">
    <button onclick="send()">Enviar</button>
    
    <script>
        async function send() {
            const question = document.getElementById('question').value;
            if (!question) return;
            
            // Mostrar pregunta
            const chat = document.getElementById('chat');
            chat.innerHTML += `<div class="user">👤 ${question}</div>`;
            document.getElementById('question').value = '';
            
            // Llamar API
            const response = await fetch('/ask', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({question: question})
            });
            const data = await response.json();
            
            // Mostrar respuesta
            let docsHtml = '';
            if (data.documentos_usados) {
                docsHtml = '<div class="doc">📚 Documentos usados:<br>' + 
                    data.documentos_usados.map(d => `📄 ${d.nombre} (${d.similitud}%)`).join('<br>') + 
                    '</div>';
            }
            chat.innerHTML += `<div class="assistant">🤖 ${data.respuesta}</div>${docsHtml}`;
            chat.scrollTop = chat.scrollHeight;
        }
    </script>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route('/ask', methods=['POST'])
def ask():
    question = request.json['question']
    
    # 1. Buscar en TUS documentos
    docs = indexer.semantic_search(question, limit=5)
    if not docs:
        docs = indexer.search(question, limit=5)
    
    # 2. Construir contexto
    context = ""
    documentos_usados = []
    for doc in docs:
        doc_completo = indexer.db.get_documento(doc['id'])
        if doc_completo and doc_completo.get('texto_extraido'):
            context += f"\nDOC: {doc_completo['nombre']}\n{doc_completo['texto_extraido'][:1000]}\n"
            documentos_usados.append({
                'nombre': doc_completo['nombre'],
                'similitud': doc.get('similarity_percent', 0)
            })
    
    # 3. Preguntar a DeepSeek
    response = requests.post(
        "https://api.deepseek.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
        json={
            "model": "deepseek-chat",
            "messages": [
                {"role": "system", "content": "Responde usando SOLO los documentos proporcionados."},
                {"role": "user", "content": f"Contexto:\n{context}\n\nPregunta: {question}"}
            ]
        }
    )
    
    return jsonify({
        'respuesta': response.json()['choices'][0]['message']['content'],
        'documentos_usados': documentos_usados
    })

if __name__ == '__main__':
    app.run(debug=True, port=5000)