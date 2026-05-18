# graph_widget.py
import os
import tempfile
from PyQt6.QtCore import Qt, QTimer  # ← Añadir QTimer aquí
from PyQt6.QtWidgets import QWidget, QVBoxLayout
from PyQt6.QtWebEngineWidgets import QWebEngineView
from pyvis.network import Network


class KnowledgeGraphWidget(QWidget):
    """Visualizador de grafo de conocimiento usando pyvis"""
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.web_view.loadFinished.connect(self.setup_web_channel)
        self.setup_ui()
    
    def setup_ui(self):
        layout = QVBoxLayout()
        self.web_view = QWebEngineView()
        layout.addWidget(self.web_view)
        self.setLayout(layout)
    
    def render_graph(self, center_doc_id: int = None, depth: int = 2):
        """Renderiza el grafo de conocimiento"""
        net = Network(height="600px", width="100%", notebook=False)
        net.set_options("""
        var options = {
            "nodes": {
                "font": {"size": 12},
                "shape": "dot"
            },
            "edges": {
                "smooth": true,
                "arrows": {"to": {"enabled": false}}
            },
            "physics": {
                "enabled": true,
                "stabilization": {"iterations": 100}
            }
        }
        """)
        
        if center_doc_id:
            # Obtener red desde el centro
            network_data = self.indexer.db.get_document_network(center_doc_id, depth)
        else:
            # Obtener top N documentos más conectados
            network_data = self.indexer.db.get_global_network(limit=50)
        
        # Colores por categoría
        category_colors = {}
        color_palette = ['#FF6B6B', '#4ECDC4', '#45B7D1', '#96CEB4', '#FFEAA7', '#DDA0DD']
        
        for node in network_data.get('nodes', []):
            category = node.get('categoria', 'sin_clasificar')
            if category not in category_colors:
                category_colors[category] = color_palette[len(category_colors) % len(color_palette)]
            
            # Tamaño según prioridad
            size = 20 + (node.get('prioridad', 0) * 2)
            
            net.add_node(
                node['id'],
                label=node['nombre'][:30],
                title=f"{node['nombre']}\nCategoría: {category}\nPrioridad: {node.get('prioridad', 0)}",
                color=category_colors[category],
                size=size
            )
        
        for edge in network_data.get('edges', []):
            similitud = edge.get('similitud', 0.5)
            # Grosor y color según similitud
            width = 1 + (similitud * 3)
            color = f"rgba(100, 100, 100, {0.3 + similitud * 0.7})"
            
            net.add_edge(edge['source'], edge['target'], 
                        title=f"Similitud: {similitud:.1%}",
                        width=width, color=color)
        
        # Guardar y cargar
        with tempfile.NamedTemporaryFile(suffix='.html', delete=False) as tmp:
            net.save_graph(tmp.name)
            self.web_view.load(tmp.name)
            # Limpiar después de cargar
            QTimer.singleShot(2000, lambda: os.unlink(tmp.name))

    def setup_web_channel(self):
        """Conecta JS con Python"""
        self.channel = QWebChannel()
        self.web_view.page().setWebChannel(self.channel)
        self.channel.registerObject("pyBridge", PyBridge(self.indexer))
        
        # Inyectar JS en el HTML generado
        self.web_view.page().runJavaScript("""
            // Código JS para manejar clicks
            network.on("click", function(params) {
                if(params.nodes.length > 0) {
                    pyBridge.openDocument(params.nodes[0]);
                }
            });
        """)

class PyBridge(QObject):
    """Puente Python-JS"""
    @pyqtSlot(int)
    def openDocument(self, doc_id):
        self.parent().open_document_signal.emit(doc_id)