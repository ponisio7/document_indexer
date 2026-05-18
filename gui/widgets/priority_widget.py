"""Widget de documentos prioritarios"""
import logging
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QListWidget, QListWidgetItem
from PyQt6.QtCore import Qt, pyqtSignal

logger = logging.getLogger(f'{__name__}')

class PriorityWidget(QWidget):
    document_selected = pyqtSignal(int)
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.setup_ui()
        self.load_priorities()
    
    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        title = QLabel("⭐ ALTA PRIORIDAD")
        title.setStyleSheet("font-size: 14px; font-weight: bold; color: #e74c3c; padding: 5px;")
        layout.addWidget(title)
        
        self.list_widget = QListWidget()
        self.list_widget.itemClicked.connect(self.on_item_clicked)
        layout.addWidget(self.list_widget)
    
    def load_priorities(self):
        self.list_widget.clear()
        docs = self.indexer.get_priority_documents(min_score=5, limit=20)
        
        for doc in docs:
            score = doc.get('prioridad_score', 0)
            stars = "🔴" if score >= 7 else "🟡"
            text = f"{stars} {doc['nombre'][:50]}"
            
            if doc.get('potencial_ingresos'):
                text += " 💰"
            if doc.get('fecha_importante'):
                text += f" 📅"
            
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, doc['id'])
            self.list_widget.addItem(item)
    
    def on_item_clicked(self, item):
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        self.document_selected.emit(doc_id)
    
    def refresh(self):
        self.load_priorities()