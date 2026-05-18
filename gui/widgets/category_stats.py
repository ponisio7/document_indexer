"""Widget de estadísticas por categoría"""
import logging
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QScrollArea, QFrame, QHBoxLayout, QLabel
from PyQt6.QtCore import Qt, pyqtSignal

logger = logging.getLogger(f'{__name__}')

class CategoryStatsWidget(QWidget):
    category_clicked = pyqtSignal(str)
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.setup_ui()
        self.load_stats()
    
    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(0, 0, 0, 0)
        
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        
        self.cards_widget = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_widget)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        
        scroll.setWidget(self.cards_widget)
        layout.addWidget(scroll)
    
    def load_stats(self):
        # Limpiar widgets existentes
        for i in reversed(range(self.cards_layout.count())):
            item = self.cards_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()
        
        stats = self.indexer.get_stats()
        categories = self.indexer.config.get("categories", {})
        category_stats = stats.get('por_categoria', {})
        
        for cat_id, cat_data in categories.items():
            total = category_stats.get(cat_id, {}).get('total', 0)
            ideas_ingresos = category_stats.get(cat_id, {}).get('ideas_ingresos', 0)
            card = self._create_category_card(
                cat_data['nombre'],
                cat_data.get('descripcion', ''),
                cat_data.get('color', '#808080'),
                total,
                ideas_ingresos,
                cat_id
            )
            self.cards_layout.addWidget(card)
        
        self.cards_layout.addStretch()
    
    def _create_category_card(self, name: str, description: str, color: str, count: int, ideas_ingresos: int, category_id: str):
        card = QFrame()
        card.setFrameShape(QFrame.Shape.Box)
        card.setStyleSheet(f"""
            QFrame {{
                border: 1px solid #3c3c3c;
                border-radius: 8px;
                padding: 8px;
                background-color: #2d2d2d;
            }}
            QFrame:hover {{
                background-color: #3d3d3d;
                border-color: {color};
            }}
        """)
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        
        layout = QHBoxLayout(card)
        layout.setSpacing(8)
        
        color_bar = QLabel()
        color_bar.setFixedWidth(4)
        color_bar.setFixedHeight(40)
        color_bar.setStyleSheet(f"background-color: {color}; border-radius: 2px;")
        layout.addWidget(color_bar)
        
        content_layout = QVBoxLayout()
        content_layout.setSpacing(2)
        
        title = QLabel(name)
        title.setStyleSheet("font-size: 13px; font-weight: bold;")
        
        count_label = QLabel(f"📄 {count} documentos")
        count_label.setStyleSheet("font-size: 11px; color: #aaa;")
        
        content_layout.addWidget(title)
        content_layout.addWidget(count_label)
        
        if ideas_ingresos > 0:
            income_label = QLabel(f"💰 {ideas_ingresos} ideas con ingresos")
            income_label.setStyleSheet("font-size: 10px; color: #27ae60;")
            content_layout.addWidget(income_label)
        
        layout.addLayout(content_layout, 1)
        
        def mouse_press_event(event, cat_id=category_id):
            self.category_clicked.emit(cat_id)
        
        card.mousePressEvent = mouse_press_event
        return card