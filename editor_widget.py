# editor_widget.py
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTextEdit, QToolBar,
    QPushButton, QLabel, QComboBox, QSplitter, QListWidget
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QTextCursor, QAction, QKeySequence


class MarkdownEditor(QWidget):
    """Editor Markdown con vista previa en vivo y auto-guardado"""
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.current_doc_id = None
        self.auto_save_timer = QTimer()
        self.auto_save_timer.timeout.connect(self.auto_save)
        self.auto_save_timer.start(5000)  # Auto-guardar cada 5 segundos
        
        self.setup_ui()
        self.setup_shortcuts()

        self.embedding_update_thread = None
        self.debounce_timer = QTimer()
        self.debounce_timer.setSingleShot(True)
        self.debounce_timer.timeout.connect(self._delayed_sync)
    
    def setup_ui(self):
        layout = QVBoxLayout()
        
        # Barra de herramientas
        toolbar = QToolBar()
        
        # Botones de formato
        bold_btn = QPushButton("B")
        bold_btn.setToolTip("Negrita (Ctrl+B)")
        bold_btn.clicked.connect(lambda: self.insert_format("**", "**"))
        
        italic_btn = QPushButton("I")
        italic_btn.clicked.connect(lambda: self.insert_format("*", "*"))
        
        code_btn = QPushButton("</>")
        code_btn.clicked.connect(lambda: self.insert_format("`", "`"))
        
        link_btn = QPushButton("🔗")
        link_btn.clicked.connect(self.insert_link)
        
        task_btn = QPushButton("☐")
        task_btn.clicked.connect(self.insert_task)
        
        heading_combo = QComboBox()
        heading_combo.addItems(["Normal", "H1", "H2", "H3", "H4"])
        heading_combo.currentTextChanged.connect(self.change_heading)
        
        for w in [bold_btn, italic_btn, code_btn, link_btn, task_btn, heading_combo]:
            toolbar.addWidget(w)
        
        # Splitter para editor/vista previa
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # Editor
        self.editor = QTextEdit()
        self.editor.setFont(QFont("Monospace", 10))
        self.editor.textChanged.connect(self.on_text_changed)
        
        # Vista previa
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(QFont("Sans Serif", 10))
        
        splitter.addWidget(self.editor)
        splitter.addWidget(self.preview)
        splitter.setSizes([400, 400])
        
        # Panel lateral para backlinks
        right_panel = QWidget()
        right_layout = QVBoxLayout()
        right_layout.addWidget(QLabel("🔗 Backlinks"))
        
        self.backlinks_list = QListWidget()
        self.backlinks_list.itemClicked.connect(self.on_backlink_clicked)
        right_layout.addWidget(self.backlinks_list)
        
        right_panel.setLayout(right_layout)
        right_panel.setMaximumWidth(250)
        
        # Splitter principal
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        main_splitter.addWidget(splitter)
        main_splitter.addWidget(right_panel)
        
        layout.addWidget(toolbar)
        layout.addWidget(main_splitter)
        
        self.setLayout(layout)
    
    def setup_shortcuts(self):
        # Atajos de teclado
        self.bold_shortcut = QAction(self)
        self.bold_shortcut.setShortcut(QKeySequence("Ctrl+B"))
        self.bold_shortcut.triggered.connect(lambda: self.insert_format("**", "**"))
        self.addAction(self.bold_shortcut)
        
        self.save_shortcut = QAction(self)
        self.save_shortcut.setShortcut(QKeySequence("Ctrl+S"))
        self.save_shortcut.triggered.connect(self.save_document)
        self.addAction(self.save_shortcut)
    
    def load_document(self, doc_id: int):
        """Carga un documento existente o crea uno nuevo"""
        self.current_doc_id = doc_id
        doc = self.indexer.db.get_documento(doc_id)
        
        if doc and doc.get('texto_extraido'):
            self.editor.setPlainText(doc['texto_extraido'])
        else:
            self.editor.clear()
        
        self.update_preview()
        self.load_backlinks()
    
    def load_backlinks(self):
        """Carga y muestra los backlinks del documento actual"""
        if not self.current_doc_id:
            return
        
        backlinks = self.indexer.db.get_backlinks(self.current_doc_id)
        self.backlinks_list.clear()
        
        for bl in backlinks:
            item_text = f"📄 {bl['nombre']} ({bl['tipo']})"
            self.backlinks_list.addItem(item_text)
            # Guardar ID como data
            self.backlinks_list.item(self.backlinks_list.count() - 1).setData(Qt.ItemDataRole.UserRole, bl['id'])
        
        # También mostrar relaciones semánticas sugeridas
        semantic_relations = self.indexer.db.get_related_ideas(self.current_doc_id, limit=5)
        if semantic_relations:
            self.backlinks_list.addItem("--- SUGERIDAS POR IA ---")
            for rel in semantic_relations:
                sim_pct = rel.get('similitud', 0) * 100
                item_text = f"🤖 {rel['nombre']} ({sim_pct:.0f}%)"
                self.backlinks_list.addItem(item_text)
                self.backlinks_list.item(self.backlinks_list.count() - 1).setData(
                    Qt.ItemDataRole.UserRole, rel['id_relacionado']
                )
    
    def on_backlink_clicked(self, item):
        """Navega al documento del backlink"""
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self.load_document(doc_id)
            # Emitir señal para actualizar otras vistas
            if hasattr(self.parent(), 'on_document_changed'):
                self.parent().on_document_changed(doc_id)
    
    def insert_format(self, prefix: str, suffix: str):
        """Inserta formato alrededor del texto seleccionado"""
        cursor = self.editor.textCursor()
        selected = cursor.selectedText()
        
        if selected:
            cursor.insertText(f"{prefix}{selected}{suffix}")
        else:
            cursor.insertText(f"{prefix}{suffix}")
            cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.MoveAnchor, len(suffix))
        
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
    
    def insert_link(self):
        """Inserta un enlace estilo Markdown [texto](url)"""
        cursor = self.editor.textCursor()
        cursor.insertText("[]()")
        cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.MoveAnchor, 3)
        self.editor.setTextCursor(cursor)
    
    def insert_task(self):
        """Inserta una tarea pendiente - [ ] """
        cursor = self.editor.textCursor()
        cursor.insertText("- [ ] ")
    
    def change_heading(self, level: str):
        """Cambia el nivel de heading de la línea actual"""
        if level == "Normal":
            prefix = ""
        else:
            hash_count = int(level[1])
            prefix = "#" * hash_count + " "
        
        cursor = self.editor.textCursor()
        cursor.select(QTextCursor.SelectionType.LineUnderCursor)
        current_line = cursor.selectedText()
        
        # Remover headings existentes
        import re
        cleaned = re.sub(r'^#+\s+', '', current_line)
        
        cursor.insertText(f"{prefix}{cleaned}")
    
    def on_text_changed(self):
        """Maneja cambios en el texto"""
        self.update_preview()
        # El auto-guardado se maneja con el timer
    
    def update_preview(self):
        """Actualiza la vista previa HTML (convertir Markdown a HTML)"""
        try:
            import markdown
            html = markdown.markdown(
                self.editor.toPlainText(),
                extensions=['extra', 'codehilite', 'tables', 'fenced_code']
            )
            self.preview.setHtml(f"""
            <html>
            <head>
                <style>
                    body {{ font-family: sans-serif; max-width: 800px; margin: 20px auto; }}
                    pre {{ background: #f4f4f4; padding: 10px; border-radius: 5px; }}
                    code {{ background: #f4f4f4; padding: 2px 4px; border-radius: 3px; }}
                    blockquote {{ border-left: 3px solid #ccc; margin-left: 0; padding-left: 15px; color: #666; }}
                    .task-list-item {{ list-style: none; }}
                    .task-list-item-checkbox {{ margin-right: 8px; }}
                </style>
            </head>
            <body>{html}</body>
            </html>
            """)
        except ImportError:
            self.preview.setPlainText(self.editor.toPlainText())
    
    def auto_save(self):
        """Auto-guarda el documento actual"""
        if self.current_doc_id and self.editor.document().isModified():
            self.save_document()
    
    def save_document(self):
        """Guarda el documento en la base de datos"""
        if not self.current_doc_id:
            return
        
        contenido = self.editor.toPlainText()
        
        # Actualizar en la BD
        conn = self.indexer.db._get_conn()
        conn.execute("""
            UPDATE documentos 
            SET texto_extraido = ?, 
                fecha_modificacion = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (contenido, self.current_doc_id))
        conn.commit()
        
        # Actualizar índice FTS
        conn.execute("INSERT OR REPLACE INTO documentos_fts(rowid, texto) VALUES (?, ?)",
                     (self.current_doc_id, contenido))
        conn.commit()
        
        # Regenerar embedding
        if hasattr(self.indexer.scanner, 'embedding_engine'):
            metadata = {
                'categoria': self.indexer.db.get_documento(self.current_doc_id).get('categoria', ''),
                'nombre': self.indexer.db.get_documento(self.current_doc_id).get('nombre', '')
            }
            self.indexer.scanner.embedding_engine.add_document(
                self.current_doc_id, contenido, metadata
            )
        
        # Extraer tareas de este documento
        self.indexer.db.extract_tasks_from_document(self.current_doc_id, contenido)
        
        # Extraer wikilinks y crear enlaces
        self.extract_and_link_wikilinks(contenido)

        #Guardado normal
        self.sync_with_embeddings()

        self.editor.document().setModified(False)
        self.log_status(f"✅ Documento guardado: {self.current_doc_id}")

    def sync_with_embeddings(self):
        """Hilo separado para no bloquear UI"""
        if self.embedding_update_thread and self.embedding_update_thread.isRunning():
            return
            
        self.embedding_update_thread = QThread()
        worker = EmbeddingSyncWorker(self.current_doc_id, self.editor.toPlainText(), self.indexer)
        worker.moveToThread(self.embedding_update_thread)
        worker.finished.connect(self.embedding_update_thread.quit)
        self.embedding_update_thread.started.connect(worker.run)
        self.embedding_update_thread.start()
    
    def extract_and_link_wikilinks(self, content: str):
        """Extrae [[wikilinks]] y los convierte en enlaces en la BD"""
        import re
        wiki_pattern = r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]'
        links = re.findall(wiki_pattern, content)
        
        for link_target in set(links):  # set para evitar duplicados
            # Buscar documento por título
            target_doc = self.indexer.db.get_document_by_title(link_target)
            if target_doc:
                self.indexer.db.add_explicit_link(self.current_doc_id, target_doc['id'], 'wikilink')
    
    def log_status(self, message: str):
        """Muestra mensaje de estado"""
        if hasattr(self.parent(), 'statusBar'):
            self.parent().statusBar().showMessage(message, 2000)