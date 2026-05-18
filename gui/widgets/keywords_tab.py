"""Widget de palabras clave"""
import logging
from typing import List, Tuple
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QSpinBox, QPushButton, QTableWidget, QTableWidgetItem,
    QGroupBox, QTextEdit, QHeaderView
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor

logger = logging.getLogger(f'{__name__}')

class KeywordsTab(QWidget):
    keyword_selected = pyqtSignal(str)
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.all_keywords = []
        self.setup_ui()
        self.load_keywords()
    
    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        # Barra de herramientas
        toolbar_layout = QHBoxLayout()
        toolbar_layout.addWidget(QLabel("🔍 Filtrar:"))
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Buscar palabra clave...")
        self.filter_input.textChanged.connect(self.apply_filter)
        toolbar_layout.addWidget(self.filter_input)
        
        toolbar_layout.addWidget(QLabel("Mostrar:"))
        self.limit_spinbox = QSpinBox()
        self.limit_spinbox.setRange(10, 500)
        self.limit_spinbox.setValue(100)
        self.limit_spinbox.valueChanged.connect(self.load_keywords)
        toolbar_layout.addWidget(self.limit_spinbox)
        
        refresh_btn = QPushButton("🔄 Actualizar")
        refresh_btn.clicked.connect(self.load_keywords)
        toolbar_layout.addWidget(refresh_btn)
        
        layout.addLayout(toolbar_layout)
        
        # Tabla
        self.keywords_table = QTableWidget()
        self.keywords_table.setColumnCount(3)
        self.keywords_table.setHorizontalHeaderLabels(["Palabra Clave", "Frecuencia", "Documentos"])
        self.keywords_table.setAlternatingRowColors(True)
        self.keywords_table.setSortingEnabled(True)
        self.keywords_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.keywords_table.itemDoubleClicked.connect(self.on_keyword_double_clicked)
        layout.addWidget(self.keywords_table)
        
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #aaa; padding: 5px;")
        layout.addWidget(self.status_label)
    
    def load_keywords(self):
        self.status_label.setText("📊 Cargando estadísticas...")
        self.keywords_table.setSortingEnabled(False)
        
        try:
            limit = self.limit_spinbox.value()
            min_occ = 1  # Podrías agregar un spinbox para esto
            self.all_keywords = self.indexer.get_keywords_statistics(limit, min_occ)
            self.apply_filter()
            self.status_label.setText(f"✅ Cargadas {len(self.all_keywords)} palabras clave")
        except Exception as e:
            self.status_label.setText(f"❌ Error: {e}")
        finally:
            self.keywords_table.setSortingEnabled(True)
    
    def apply_filter(self):
        filter_text = self.filter_input.text().lower().strip()
        filtered = [(kw, count) for kw, count in self.all_keywords if filter_text in kw.lower()]
        self.update_table(filtered)
    
    def update_table(self, keywords: List[Tuple[str, int]]):
        self.keywords_table.setRowCount(len(keywords))
        
        for row, (keyword, count) in enumerate(keywords):
            kw_item = QTableWidgetItem(keyword)
            self.keywords_table.setItem(row, 0, kw_item)
            
            count_item = QTableWidgetItem(str(count))
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.keywords_table.setItem(row, 1, count_item)
            
            view_btn = QPushButton(f"📄 Ver {count} documento(s)")
            view_btn.clicked.connect(lambda checked, kw=keyword: self.keyword_selected.emit(kw))
            self.keywords_table.setCellWidget(row, 2, view_btn)
        
        self.keywords_table.resizeRowsToContents()
    
    def on_keyword_double_clicked(self, item: QTableWidgetItem):
        row = item.row()
        keyword = self.keywords_table.item(row, 0).text()
        self.keyword_selected.emit(keyword)
    
    def refresh(self):
        self.load_keywords()