# widgets/tags_widget.py - Nuevo widget
class TagsWidget(QWidget):
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.setup_ui()
        self.load_tags()
    
    def load_tags(self):
        """Carga nube de tags desde la BD"""
        conn = self.indexer.db._get_conn()
        cursor = conn.execute("""
            SELECT t.nombre, COUNT(dt.doc_id) as frecuencia
            FROM tags t
            JOIN documento_tags dt ON dt.tag_id = t.id
            GROUP BY t.id
            ORDER BY frecuencia DESC
            LIMIT 50
        """)
        
        layout = QFlowLayout()  # Layout que fluye como nube
        for row in cursor.fetchall():
            tag_btn = QPushButton(f"#{row['nombre']} ({row['frecuencia']})")
            tag_btn.clicked.connect(lambda checked, t=row['nombre']: self.filter_by_tag(t))
            layout.addWidget(tag_btn)