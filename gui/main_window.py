"""Ventana principal de la aplicación"""
import sys
import json
import logging
import traceback
from pathlib import Path
from datetime import datetime
from typing import List, Dict
from .dialogs.rag_chat import RAGChatWidget
from .dialogs.quick_capture import QuickCaptureDialog  # ← Nueva importación

# También importar los workers nuevos
from .threads import (
    ScanThread, SearchWorker, IntegrityCheckThread, RecoveryThread,
    SemanticSearchWorker, HybridSearchWorker, RebuildEmbeddingsThread
)

import subprocess

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QScrollArea,
    QTableView, QLineEdit, QPushButton, QLabel, QTabWidget,
    QStatusBar, QProgressBar, QMenuBar, QToolBar, QMessageBox,
    QFileDialog, QDialog, QComboBox, QTextEdit, QHeaderView,
    QFrame, QProgressDialog, QListWidget, QCheckBox, QFormLayout, QListWidgetItem
)
from PyQt6.QtCore import Qt, QTimer, QModelIndex, QSize, QUrl
from PyQt6.QtGui import QAction, QIcon, QDesktopServices


from indexer import DocumentIndexer
from .models import DocumentTableModel
from .threads import (
    ScanThread, 
    SearchWorker, 
    IntegrityCheckThread, 
    RecoveryThread,
    SemanticSearchWorker,      # Nuevo
    HybridSearchWorker,        # Nuevo
    RebuildEmbeddingsThread,   # Nuevo
    EmbeddingStatsWorker,      # Nuevo
    RelatedDocumentsWorker     # Nuevo (opcional)
)
from .widgets import PriorityWidget, CategoryStatsWidget, KeywordsTab
from .dialogs.integrity_dialog import IntegrityDialog
from .dialogs.date_dialog import DateDocumentsDialog
from .utils import logger


class DocumentIndexerGUI(QMainWindow):
    def __init__(self):
        super().__init__()
        self.logger = logger
        self.logger.info("=== INICIALIZANDO DocumentIndexerGUI v2.1 ===")
        
        try:
            self.indexer = DocumentIndexer()
        except Exception as e:
            self.logger.error(f"Error inicializando DocumentIndexer: {e}")
            raise
        
        self.scan_thread = None
        self.search_worker = None
        self.missing_count = 0
        self.progress_dialog = None
        
        self.setup_ui()
        self.setup_connections()
        self.load_initial_data()
    
    def setup_ui(self):
        self.setWindowTitle("📚 Indexador Inteligente de Documentos con IA v2.1")
        self.setMinimumSize(1400, 850)
        
        # Estilo oscuro
        self.setStyleSheet("""
            QMainWindow { background-color: #1e1e1e; }
            QWidget { background-color: #1e1e1e; color: #e0e0e0; font-family: 'Segoe UI'; font-size: 10pt; }
            QTableView {
                background-color: #2d2d2d;
                alternate-background-color: #252525;
                gridline-color: #3c3c3c;
                selection-background-color: #0d6efd;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                padding: 6px;
                font-weight: bold;
            }
            QLineEdit, QTextEdit, QComboBox {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 6px;
            }
            QLineEdit:focus, QTextEdit:focus { border-color: #0d6efd; }
            QPushButton {
                background-color: #0d6efd;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #0b5ed7; }
            QGroupBox {
                border: 1px solid #3c3c3c;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
            }
            QTabWidget::pane { border: 1px solid #3c3c3c; }
            QTabBar::tab {
                background-color: #2d2d2d;
                padding: 8px 16px;
            }
            QTabBar::tab:selected { background-color: #0d6efd; }
            QProgressBar::chunk { background-color: #0d6efd; }
            QProgressBar {
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                text-align: center;
            }
        """)
        
        self._setup_menubar()
        self._setup_toolbar()
        
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(splitter)
        
        # Panel izquierdo
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(5, 5, 5, 5)
        
        self.priority_widget = PriorityWidget(self.indexer)
        left_layout.addWidget(self.priority_widget)
        
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("background-color: #3c3c3c;")
        left_layout.addWidget(line)
        
        self.categories_widget = CategoryStatsWidget(self.indexer)
        left_layout.addWidget(self.categories_widget)
        
        splitter.addWidget(left_panel)
        
        # Panel derecho con tabs
        self.tab_widget = QTabWidget()
        
        # Tab Documentos
        self.documents_tab = QWidget()
        doc_layout = QVBoxLayout(self.documents_tab)
        
        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("Filtro:"))
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["Todos", "Alta Prioridad", "Potencial Ingresos", "Con Fecha Importante", "Sin Leer"])
        filter_layout.addWidget(self.filter_combo)
        filter_layout.addStretch()
        
        refresh_btn = QPushButton("🔄 Actualizar")
        refresh_btn.clicked.connect(self.refresh_documents)
        filter_layout.addWidget(refresh_btn)
        
        doc_layout.addLayout(filter_layout)
        
        self.documents_table = QTableView()
        self.documents_table.setAlternatingRowColors(True)
        self.documents_table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.documents_table.setSortingEnabled(True)
        doc_layout.addWidget(self.documents_table)
        
        self.tab_widget.addTab(self.documents_tab, "📄 Documentos")
        
        # Tab Sugerencias
        self.suggestions_tab = QWidget()
        suggestions_layout = QVBoxLayout(self.suggestions_tab)
        self.suggestions_text = QTextEdit()
        self.suggestions_text.setReadOnly(True)
        suggestions_layout.addWidget(self.suggestions_text)
        self.tab_widget.addTab(self.suggestions_tab, "💡 Sugerencias IA")
        
        # Tab Palabras Clave
        self.keywords_tab = KeywordsTab(self.indexer)
        self.keywords_tab.keyword_selected.connect(self.search_by_keyword)
        self.tab_widget.addTab(self.keywords_tab, "🏷️ Palabras Clave")
        
        # Tab Detalle - Usando QTextBrowser
        #self.detail_tab = QWidget()
        #detail_layout = QVBoxLayout(self.detail_tab)
        #self.detail_text = QTextBrowser()  # ← Cambiar de QTextEdit a QTextBrowser
        #self.detail_text.setOpenExternalLinks(True)  # ← Ahora sí funciona
        #self.detail_text.anchorClicked.connect(self.open_document_link)  # ← Ahora sí existe
        #detail_layout.addWidget(self.detail_text)
        #self.tab_widget.addTab(self.detail_tab, "ℹ️ Detalle")

        # Tab Detalle - Debe usar detail_label, no detail_text
        self.detail_tab = QWidget()
        detail_layout = QVBoxLayout(self.detail_tab)

        self.detail_label = QLabel()  # ← Nombre correcto
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextFormat(Qt.TextFormat.RichText)
        self.detail_label.setOpenExternalLinks(False)
        self.detail_label.linkActivated.connect(self.open_document_link)
        self.detail_label.setStyleSheet("""
            QLabel {
                background-color: #2d2d2d;
                padding: 15px;
                border-radius: 8px;
            }
        """)

        scroll_area = QScrollArea()
        scroll_area.setWidget(self.detail_label)
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("QScrollArea { border: none; background-color: #1e1e1e; }")

        detail_layout.addWidget(scroll_area)
        self.tab_widget.addTab(self.detail_tab, "ℹ️ Detalle")
        
        # Tab Estadísticas
        self.stats_tab = QWidget()
        stats_layout = QVBoxLayout(self.stats_tab)
        self.stats_text = QTextEdit()
        self.stats_text.setReadOnly(True)
        stats_layout.addWidget(self.stats_text)
        self.tab_widget.addTab(self.stats_tab, "📊 Estadísticas")

        self.rag_tab = RAGChatWidget(self.indexer, self)
        self.tab_widget.addTab(self.rag_tab, "🤖 Asistente IA")
        
        splitter.addWidget(self.tab_widget)
        splitter.setSizes([350, 1050])
        
        # Modelo de tabla
        self.table_model = DocumentTableModel()
        self.documents_table.setModel(self.table_model)
        
        header = self.documents_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        
        self.refresh_timer = QTimer()
        self.refresh_timer.timeout.connect(self.refresh_stats)
        self.refresh_timer.start(30000)
    
    def open_document_link(self, link: str):
        """Abre el documento al hacer clic en el enlace"""
        try:
            from urllib.parse import unquote
            
            file_path = unquote(link.replace('file://', ''))
            path_obj = Path(file_path)
            
            if not path_obj.exists():
                QMessageBox.warning(self, "Archivo no encontrado", f"No existe:\n{file_path}")
                return
            
            # Extensiones de imagen
            image_extensions = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tiff', '.webp', '.svg'}
            
            if path_obj.suffix.lower() in image_extensions:
                # Usar feh (o el que hayas instalado)
                viewers = ['feh', 'shotwell', 'nomacs', 'eog', 'display', 'gimp']
                opened = False
                
                for viewer in viewers:
                    try:
                        # Verificar si el visor está instalado
                        result = subprocess.run(['which', viewer], capture_output=True, text=True)
                        if result.returncode == 0 and result.stdout.strip():
                            self.logger.info(f"Abriendo imagen con: {viewer}")
                            subprocess.Popen([viewer, str(path_obj)])
                            opened = True
                            break
                    except Exception as e:
                        self.logger.debug(f"Error con {viewer}: {e}")
                        continue
                
                if not opened:
                    QMessageBox.warning(self, "Visor no encontrado", 
                                    "No se encontró un visor de imágenes instalado.\n"
                                    "Instala uno con: sudo apt install feh")
            else:
                # Para documentos de texto, PDF, etc.
                subprocess.run(['xdg-open', str(path_obj)])
                
        except Exception as e:
            self.logger.error(f"Error abriendo documento: {e}")
            QMessageBox.critical(self, "Error", f"No se pudo abrir:\n{e}")

    def _setup_menubar(self):
        menubar = self.menuBar()
        
        file_menu = menubar.addMenu("📁 Archivo")
        
        scan_action = QAction("🔍 Escanear Directorios...", self)
        scan_action.setShortcut("Ctrl+S")
        scan_action.triggered.connect(self.show_scan_dialog)
        file_menu.addAction(scan_action)
        
        file_menu.addSeparator()
        
        export_action = QAction("📤 Exportar a JSON...", self)
        export_action.setShortcut("Ctrl+E")
        export_action.triggered.connect(self.export_documents)
        file_menu.addAction(export_action)
        
        file_menu.addSeparator()
        
        exit_action = QAction("❌ Salir", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        tools_menu = menubar.addMenu("🛠️ Herramientas")
        
        integrity_action = QAction("🔍 Verificar Integridad", self)
        integrity_action.setShortcut("Ctrl+I")
        integrity_action.triggered.connect(self.show_integrity_dialog)
        tools_menu.addAction(integrity_action)
        
        cleanup_action = QAction("🧹 Limpiar Referencias Huérfanas", self)
        cleanup_action.triggered.connect(self.cleanup_orphaned)
        tools_menu.addAction(cleanup_action)
        
        reclassify_action = QAction("🔄 Reclasificar Documentos", self)
        reclassify_action.setShortcut("Ctrl+R")
        reclassify_action.triggered.connect(self.show_reclassify_dialog)
        tools_menu.addAction(reclassify_action)
        
        tools_menu.addSeparator()

        # Nuevas acciones de embeddings
        rebuild_embed_action = QAction("🧠 Reconstruir Índice Semántico", self)
        rebuild_embed_action.setShortcut("Ctrl+Shift+R")
        rebuild_embed_action.triggered.connect(self.rebuild_embeddings)
        tools_menu.addAction(rebuild_embed_action)
        
        embed_stats_action = QAction("📊 Estadísticas de Embeddings", self)
        embed_stats_action.triggered.connect(self.show_embedding_stats)
        tools_menu.addAction(embed_stats_action)

        tools_menu.addSeparator()
        
        vacuum_action = QAction("🔧 Optimizar Base de Datos", self)
        vacuum_action.triggered.connect(self.vacuum_database)
        tools_menu.addAction(vacuum_action)
        
        tools_menu.addSeparator()
        
        config_action = QAction("⚙️ Configuración", self)
        config_action.setShortcut("Ctrl+,")
        config_action.triggered.connect(self.show_config_dialog)
        tools_menu.addAction(config_action)
        
        help_menu = menubar.addMenu("❓ Ayuda")
        
        about_action = QAction("📖 Acerca de", self)
        about_action.setShortcut("F1")
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)
    
    def _setup_toolbar(self):
        toolbar = QToolBar()
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(24, 24))
        self.addToolBar(toolbar)
        
        search_label = QLabel("🔍 ")
        toolbar.addWidget(search_label)
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar documentos...")
        self.search_input.setMinimumWidth(350)
        toolbar.addWidget(self.search_input)
        
        # ✅ NUEVO: Selector de tipo de búsqueda
        self.search_mode_combo = QComboBox()
        self.search_mode_combo.addItems([
            "🔍 Textual (FTS)", 
            "🧠 Semántica", 
            "🔀 Híbrida (Recomendado)"
        ])
        self.search_mode_combo.setToolTip(
            "Textual: busca palabras exactas\n"
            "Semántica: busca por concepto/significado\n"
            "Híbrida: combina ambas (mejor resultado)"
        )
        self.search_mode_combo.setMaximumWidth(180)
        toolbar.addWidget(self.search_mode_combo)
        
        # Botón de búsqueda
        self.search_btn = QPushButton("Buscar")
        self.search_btn.setShortcut("Ctrl+F")
        toolbar.addWidget(self.search_btn)

        toolbar.addSeparator()
        
        # Botón de búsqueda semántica
        self.semantic_btn = QPushButton("🧠 Semántica")
        self.semantic_btn.setShortcut("Ctrl+Shift+F")
        self.semantic_btn.setToolTip("Búsqueda por concepto/significado (no solo palabras exactas)")
        toolbar.addWidget(self.semantic_btn)
        
        # Botón de búsqueda híbrida
        self.hybrid_btn = QPushButton("🔀 Híbrida")
        self.hybrid_btn.setShortcut("Ctrl+H")
        self.hybrid_btn.setToolTip("Combina búsqueda semántica + texto completo")
        toolbar.addWidget(self.hybrid_btn)
        
        toolbar.addSeparator()
        
        self.scan_btn = QPushButton("🔍 Escanear Ahora")
        self.scan_btn.setShortcut("Ctrl+Shift+S")
        toolbar.addWidget(self.scan_btn)
        
        toolbar.addSeparator()
        
        priority_btn = QPushButton("⭐ Prioridades")
        priority_btn.clicked.connect(self.show_priority_documents)
        toolbar.addWidget(priority_btn)
        
        income_btn = QPushButton("💰 Ingresos")
        income_btn.clicked.connect(self.show_income_ideas)
        toolbar.addWidget(income_btn)
        
        dates_btn = QPushButton("📅 Fechas")
        dates_btn.clicked.connect(self.show_upcoming_dates)
        toolbar.addWidget(dates_btn)
        
        toolbar.addSeparator()
    
        # ✅ NUEVO: Botón de captura rápida
        capture_btn = QPushButton("💡 Capturar Idea")
        capture_btn.setToolTip("Capturar idea rápida (Ctrl+Shift+I)")
        capture_btn.clicked.connect(self.show_quick_capture)
        toolbar.addWidget(capture_btn)
        
        integrity_btn = QPushButton("🔍 Verificar Integridad")
        integrity_btn.clicked.connect(self.show_integrity_dialog)
        toolbar.addWidget(integrity_btn)
        
        toolbar.addSeparator()
        
        self.integrity_indicator = QLabel("🔍")
        self.integrity_indicator.setToolTip("Verificando integridad...")
        toolbar.addWidget(self.integrity_indicator)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMaximumWidth(200)
        toolbar.addWidget(self.progress_bar)
    
    
    def setup_connections(self):
        self.semantic_btn.clicked.connect(self.semantic_search)  # Nuevo
        self.hybrid_btn.clicked.connect(self.hybrid_search)      # Nuevo
        self.search_btn.clicked.connect(self.do_search)
        self.search_input.returnPressed.connect(self.do_search)
        self.scan_btn.clicked.connect(self.start_scan)
        self.categories_widget.category_clicked.connect(self.filter_by_category)
        self.priority_widget.document_selected.connect(self.show_document_by_id)
        self.documents_table.clicked.connect(self.show_document_detail)
        self.filter_combo.currentTextChanged.connect(self.apply_filter)
    
    def refresh_documents(self):
        recent = self.indexer.get_recent_documents(100)
        self.table_model.update_documents(recent)
        self.filter_combo.setCurrentIndex(0) # pestana Documentos
        self.status_bar.showMessage(f"📄 Mostrando {len(recent)} documentos recientes")
    
    def refresh_stats(self):
        self.update_stats_tab()
        self.update_suggestions_tab()
        self.categories_widget.load_stats()
        self.priority_widget.refresh()
        self.keywords_tab.refresh()
        self.check_integrity_background()
    
    def refresh_all(self):
        self.refresh_documents()
        self.update_stats_tab()
        self.update_suggestions_tab()
        self.categories_widget.load_stats()
        self.priority_widget.refresh()
        self.keywords_tab.refresh()
    
    def update_stats_tab(self):
        stats = self.indexer.get_stats()
        general = stats.get('general', {})
        missing_count = stats.get('documentos_faltantes', 0)
        
        html = f"""
        <h2>📊 Estadísticas Generales</h2>
        <div style="background-color:#2d2d2d; border-radius:8px; padding:15px;">
            <table style="width:100%">
                <tr><td><b>📄 Total documentos:</b></td><td>{general.get('total_documentos', 0)}</td></tr>
                <tr><td><b>🏷️ Categorías:</b></td><td>{general.get('total_categorias', 0)}</td></tr>
                <tr><td><b>🎯 Confianza promedio:</b></td><td>{general.get('confianza_promedio', 0)*100:.1f}%</td></tr>
                <tr><td><b>💰 Ideas con ingresos:</b></td><td>{general.get('total_ideas_ingresos', 0)}</td></tr>
                <tr><td><b>⭐ Documentos prioritarios:</b></td><td>{general.get('documentos_prioritarios', 0)}</td></tr>
                <tr style="background-color:#3c2c2c;">
                    <td><b>⚠️ Documentos faltantes:</b></td>
                    <td style="color:#e74c3c;"><b>{missing_count}</b></td>
                </tr>
            </table>
        </div>
        """
        self.stats_text.setHtml(html)
    
    def update_suggestions_tab(self):
        suggestions = self.indexer.db.get_suggestions_summary()
        priority_docs = self.indexer.get_priority_documents(min_score=6, limit=5)
        income_docs = self.indexer.get_pending_income_ideas(5)
        upcoming_dates = self.indexer.get_upcoming_dates(14)
        missing_count = len(self.indexer.get_missing_documents())
        
        html = f"""
        <h2>💡 Sugerencias Inteligentes de IA</h2>
        
        <div style="background-color:#2d2d2d; border-radius:8px; padding:15px; margin-bottom:15px;">
            <h3>📊 Resumen</h3>
            <ul>
                <li>💰 Ideas con ingresos: <b>{suggestions.get('ideas_con_ingresos', 0)}</b></li>
                <li>📅 Documentos con fechas: <b>{suggestions.get('documentos_con_fecha', 0)}</b></li>
                <li>🔴 Alta prioridad: <b>{suggestions.get('alta_prioridad', 0)}</b></li>
                <li>🟡 Media prioridad: <b>{suggestions.get('media_prioridad', 0)}</b></li>
                <li>⚠️ Documentos faltantes: <b>{missing_count}</b></li>
            </ul>
        </div>
        """
        if priority_docs:
            html += """
            <div style="background-color:#2d2d2d; border-radius:8px; padding:15px; margin-bottom:15px;">
                <h3>⭐ Documentos de Alta Prioridad</h3>
                <ul>
            """
            for doc in priority_docs[:5]:
                html += f"<li><b>{doc['nombre'][:60]}</b> - Prioridad: {doc.get('prioridad_score', 0)}/10</li>"
            html += "</ul></div>"
            
        if income_docs:
            html += """
            <div style="background-color:#2d2d2d; border-radius:8px; padding:15px; margin-bottom:15px;">
                <h3>💰 Ideas con Potencial de Ingresos</h3>
                <ul>
            """
            for doc in income_docs[:5]:
                html += f"<li><b>{doc['nombre'][:60]}</b></li>"
            html += "</ul></div>"
            
        if upcoming_dates:
            html += """
            <div style="background-color:#2d2d2d; border-radius:8px; padding:15px;">
                <h3>📅 Próximas Fechas Importantes</h3>
                <ul>
            """
            for doc in upcoming_dates[:5]:
                fecha = doc.get('fecha_importante', 'Fecha no especificada')
                html += f"<li><b>{fecha}</b>: {doc['nombre'][:60]}</li>"
            html += "</ul></div>"
            
        if missing_count > 0:
            html += f"""
            <div style="background-color:#856404; border-radius:8px; padding:15px; margin-top:15px;">
                <h3>⚠️ Documentos Faltantes Detectados</h3>
                <p>Se encontraron {missing_count} documentos que no existen físicamente.</p>
                <p>Usa el botón <b>🔍 Verificar Integridad</b> para gestionarlos.</p>
            </div>
            """
        self.suggestions_text.setHtml(html)
    
    def apply_filter(self, filter_text: str):
        if filter_text == "Todos":
            docs = self.indexer.get_recent_documents(100)
        elif filter_text == "Alta Prioridad":
            docs = self.indexer.get_priority_documents(min_score=5, limit=100)
        elif filter_text == "Potencial Ingresos":
            docs = self.indexer.get_pending_income_ideas(100)
        elif filter_text == "Con Fecha Importante":
            docs = self.indexer.get_upcoming_dates(365)
        elif filter_text == "Sin Leer":
            docs = self.indexer.db.get_unread_documents()
        else:
            docs = self.indexer.get_recent_documents(100)
            
        self.table_model.update_documents(docs)
        self.status_bar.showMessage(f"📄 Mostrando {len(docs)} documentos - Filtro: {filter_text}")
        
    def filter_by_category(self, category_name: str):
        docs = self.indexer.get_documents_by_category(category_name)
        if docs:
            self.table_model.update_documents(docs)
            self.tab_widget.setCurrentIndex(0)
            self.status_bar.showMessage(f"📂 Filtrado por categoría: {category_name} ({len(docs)} documentos)")

    def search_by_keyword(self, keyword: str):
        docs = self.indexer.get_documents_by_keyword(keyword)
        if docs:
            self.table_model.update_documents(docs)
            self.tab_widget.setCurrentIndex(0)
            self.status_bar.showMessage(f"🏷️ Documentos con palabra clave: {keyword} ({len(docs)} documentos)")
        else:
            QMessageBox.information(self, "Sin coincidencias", f"No se encontraron documentos con la palabra clave: {keyword}")

    def do_search(self):
        """Ejecuta búsqueda según el modo seleccionado"""
        query = self.search_input.text().strip()
        if not query:
            self.refresh_documents()
            return
        
        self.tab_widget.setCurrentIndex(0)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        
        # Obtener modo seleccionado
        mode = self.search_mode_combo.currentText()
        
        if mode.startswith("🧠"):
            # Búsqueda semántica
            self.status_bar.showMessage(f"🧠 Búsqueda semántica: '{query}'...")
            if hasattr(self.indexer, 'semantic_search'):
                self.search_worker = SemanticSearchWorker(self.indexer, query)
                self.search_worker.results.connect(self.on_search_results)
                self.search_worker.error.connect(self.on_search_error)
                self.search_worker.finished.connect(lambda: self.progress_bar.setVisible(False))
                self.search_worker.start()
            else:
                self.progress_bar.setVisible(False)
                QMessageBox.warning(self, "No disponible", 
                    "Búsqueda semántica no disponible. Ve a Herramientas → Reconstruir Índice Semántico")
        
        elif mode.startswith("🔀"):
            # Búsqueda híbrida
            self.status_bar.showMessage(f"🔀 Búsqueda híbrida: '{query}'...")
            if hasattr(self.indexer, 'hybrid_search'):
                self.search_worker = HybridSearchWorker(self.indexer, query)
                self.search_worker.results.connect(self.on_search_results)
                self.search_worker.error.connect(self.on_search_error)
                self.search_worker.finished.connect(lambda: self.progress_bar.setVisible(False))
                self.search_worker.start()
            else:
                # Fallback a semántica si híbrida no disponible
                self.status_bar.showMessage(f"🧠 Búsqueda semántica (fallback): '{query}'...")
                self.search_worker = SemanticSearchWorker(self.indexer, query)
                self.search_worker.results.connect(self.on_search_results)
                self.search_worker.error.connect(self.on_search_error)
                self.search_worker.finished.connect(lambda: self.progress_bar.setVisible(False))
                self.search_worker.start()
        
        else:
            # Búsqueda textual normal
            self.status_bar.showMessage(f"🔍 Búsqueda textual: '{query}'...")
            self.search_worker = SearchWorker(self.indexer, query)
            self.search_worker.results.connect(self.on_search_results)
            self.search_worker.finished.connect(lambda: self.progress_bar.setVisible(False))
            self.search_worker.start()

    def on_search_results(self, results: List[Dict]):
        """Muestra resultados de búsqueda"""
        self.progress_bar.setVisible(False)
        self.table_model.update_documents(results)
        
        mode = self.search_mode_combo.currentText()
        
        if results:
            # Calcular estadísticas adicionales para búsqueda semántica
            if mode.startswith("🧠") and results and 'similarity_percent' in results[0]:
                avg_sim = sum(r.get('similarity_percent', 0) for r in results) / len(results)
                self.status_bar.showMessage(
                    f"{mode}: {len(results)} resultados | "
                    f"Similitud promedio: {avg_sim:.1f}%"
                )
            else:
                self.status_bar.showMessage(f"{mode}: {len(results)} resultados encontrados")
        else:
            self.status_bar.showMessage(f"{mode}: No se encontraron resultados")

    def show_document_detail(self, index: QModelIndex):
        if not index.isValid():
            return
        if index.row() < len(self.table_model.documents):
            doc = self.table_model.documents[index.row()]
            doc_id = doc.get('id')
            if doc_id:
                self.show_document_by_id(doc_id)

    def show_document_by_id(self, doc_id: int):
        doc = self.indexer.db.get_documento(doc_id)
        if not doc:
            return
        
        self.indexer.db.record_access(doc_id)
        
        sugerencias = doc.get('sugerencias', {})
        if isinstance(sugerencias, str):
            try:
                sugerencias = json.loads(sugerencias)
            except:
                sugerencias = {}
        
        prioridad = doc.get('prioridad_score', 0)
        prioridad_text = "🔴 ALTA" if prioridad >= 7 else "🟡 MEDIA" if prioridad >= 4 else "⚪ BAJA"
        
        file_exists = Path(doc.get('ruta', '')).exists()
        existencia_icon = "✅" if file_exists else "❌"
        existencia_text = "Existe" if file_exists else "NO EXISTE (faltante)"
        existencia_color = "#27ae60" if file_exists else "#e74c3c"
        
        ruta_documento = doc.get('ruta', '')
        file_url = ""
        if ruta_documento:
            file_url = Path(ruta_documento).as_uri()
        
        html = f"""
        <h2>📄 {doc.get('nombre', '')}</h2>
        <table style="width:100%">
            <tr>
                <td style="width: 120px;"><b>Ruta:</b></td>
                <td>
                    <a href="{file_url}" style="color: #0d6efd; text-decoration: underline;">
                        📁 {ruta_documento if ruta_documento else 'No especificada'}
                    </a>
                    {existencia_icon}
                </td>
            </tr>
            <tr>
                <td><b>Categoría:</b></td>
                <td>{doc.get('categoria', 'sin_clasificar')}</td>
            </tr>
            <tr>
                <td><b>Prioridad:</b></td>
                <td>{prioridad_text} ({prioridad}/10)</td>
            </tr>
            <tr>
                <td><b>Confianza IA:</b></td>
                <td>{doc.get('confianza', 0)*100:.1f}%</td>
            </tr>
            <tr>
                <td><b>Modificado:</b></td>
                <td>{doc.get('fecha_modificacion', '')}</td>
            </tr>
            <tr>
                <td><b>Accesos:</b></td>
                <td>{doc.get('veces_accedido', 0)}</td>
            </tr>
            <tr>
                <td><b>Estado físico:</b></td>
                <td style="color: {existencia_color};"><b>{existencia_text}</b></td>
            </tr>
        </table>
        """
        
        if not file_exists:
            html += """
            <div style="background-color:#856404; border-radius:8px; padding:15px; margin-top:15px;">
                <h3>⚠️ Documento Faltante</h3>
                <p>Usa el <b>Verificador de Integridad</b> (Ctrl+I) para recuperarlo desde la papelera.</p>
            </div>
            """
        elif ruta_documento and file_exists:
            html += """
            <div style="background-color:#2d6a4f; border-radius:8px; padding:15px; margin-top:15px;">
                <h3>📂 Abrir documento</h3>
                <p>Haz clic en la ruta de arriba para abrir el documento directamente.</p>
            </div>
            """
        
        if sugerencias:
            html += """
            <h3>🤖 Sugerencias de IA</h3>
            <div style="background-color:#2d2d2d; border-radius:8px; padding:15px;">
                <ul>
            """
            if sugerencias.get('potencial_ingresos'):
                html += f"<li>💰 <b>Potencial de ingresos:</b> {sugerencias.get('explicacion_ingresos', 'Sí detectado')}</li>"
            if sugerencias.get('tiene_fecha_importante'):
                html += f"<li>📅 <b>Fecha importante:</b> {sugerencias.get('fecha_texto', 'Detectada')}</li>"
            if sugerencias.get('requiere_accion'):
                html += f"<li>⚡ <b>Acción sugerida:</b> {sugerencias.get('accion_sugerida', 'Revisar este documento')}</li>"
            html += "</ul></div>"
        
        html += f"""
        <h3>📝 Resumen</h3>
        <div style="background-color:#2d2d2d; border-radius:8px; padding:15px;">
            {doc.get('resumen', 'No disponible')}
        </div>
        <h3>🏷️ Palabras Clave</h3>
        <div style="background-color:#2d2d2d; border-radius:8px; padding:15px;">
            {doc.get('palabras_clave', '[]')}
        </div>
        """
        
        # ✅ CORREGIDO: Usar setText() en lugar de setHtml()
        self.detail_label.setText(html)  # ← Este es el cambio clave
        self.tab_widget.setCurrentIndex(3)  # Ajusta el índice según tu tab

    def show_scan_dialog(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Seleccionar Directorio para Escanear")
        if dir_path:
            self.start_scan(dir_path)

    def start_scan(self, target_dir=None):
        if self.scan_thread and self.scan_thread.isRunning():
            QMessageBox.warning(self, "Escaneo en ejecución", "Ya se está realizando un escaneo de directorios.")
            return
            
        if not target_dir:
            # Escanear todos los directorios configurados
            directories = self.indexer.config.get("scan_directories", [])
            if not directories:
                self.show_scan_dialog()
                return
            # target_dir se mantiene como None para escanear todos
        else:
            # Si se selecciona un directorio específico, añadirlo a la configuración
            self.indexer.config.add_scan_directory(target_dir)
            
        self.progress_dialog = QProgressDialog("Buscando e indexando documentos con IA...", "Cancelar", 0, 100, self)
        self.progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress_dialog.setMinimumDuration(500)
        self.progress_dialog.canceled.connect(self.cancel_scan)
        
        # ✅ Crear thread con el directorio (None = todos los configurados)
        self.scan_thread = ScanThread(self.indexer, directory=target_dir, recursive=True, force_reindex=False)
        self.scan_thread.progress.connect(self.on_scan_progress)
        self.scan_thread.status.connect(self.on_scan_status)
        self.scan_thread.finished.connect(self.on_scan_finished)
        self.scan_thread.error.connect(self.on_scan_error)
        self.scan_thread.start()

    def on_scan_error(self, error_msg: str):
        if self.progress_dialog:
            self.progress_dialog.close()
        QMessageBox.critical(self, "Error en Escaneo", f"Ocurrió un error:\n{error_msg}")

    def cancel_scan(self):
        if self.scan_thread:
            self.scan_thread.stop()
            self.status_bar.showMessage("⚠️ Escaneo cancelado por el usuario")

    def on_scan_progress(self, val: int):
        if self.progress_dialog:
            self.progress_dialog.setValue(val)

    def on_scan_status(self, msg: str):
        if self.progress_dialog:
            self.progress_dialog.setLabelText(msg)
        self.status_bar.showMessage(msg)

    def on_scan_finished(self, summary: dict):
        if self.progress_dialog:
            self.progress_dialog.close()
        self.refresh_all()
        
        # ✅ Usar las claves correctas
        processed = summary.get('archivos_procesados', 0)
        failed = summary.get('archivos_fallidos', 0)
        omitted = summary.get('archivos_omitidos', 0)
        
        QMessageBox.information(
            self, "Escaneo Finalizado",
            f"📊 Resumen del escaneo:\n\n"
            f"🔹 Procesados: {processed}\n"
            f"🔹 Fallidos: {failed}\n"
            f"🔹 Omitidos (ya indexados): {omitted}\n"
            f"🔹 Total encontrados: {processed + omitted}"
        )

    def show_integrity_dialog(self):
        dialog = IntegrityDialog(self.indexer, self)
        dialog.accepted.connect(self.refresh_all)
        dialog.exec()

    def check_integrity_background(self):
        try:
            missing = self.indexer.get_missing_documents()
            self.missing_count = len(missing)
            if self.missing_count > 0:
                self.integrity_indicator.setText(f"⚠️ {self.missing_count} faltantes")
                self.integrity_indicator.setStyleSheet("color: #e74c3c; font-weight: bold;")
                self.integrity_indicator.setToolTip(f"¡Atención! Hay {self.missing_count} documentos indexados que no existen físicamente.")
            else:
                self.integrity_indicator.setText("✅ OK")
                self.integrity_indicator.setStyleSheet("color: #27ae60;")
                self.integrity_indicator.setToolTip("Integridad correcta: Todos los documentos existen físicamente.")
        except Exception as e:
            self.logger.error(f"Error en verificación de integridad en segundo plano: {e}")

    def cleanup_orphaned(self):
        reply = QMessageBox.question(
            self, "Confirmar Limpieza",
            "¿Estás seguro de que deseas eliminar permanentemente todas las referencias de la base de datos de archivos que ya no existen?\n\nEsta acción no se puede deshacer.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            count = self.indexer.cleanup_missing_documents()
            self.refresh_all()
            QMessageBox.information(self, "Limpieza Finalizada", f"Se eliminaron {count} referencias huérfanas de la base de datos.")

    def show_reclassify_dialog(self):
        reply = QMessageBox.question(
            self, "Reclasificar Todo",
            "¿Deseas volver a ejecutar el clasificador de IA para todos los documentos?\n\nEsto consumirá tokens/recursos de IA.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.status_bar.showMessage("🔄 Reclasificando documentos...")
            self.indexer.reclassify_all_documents()
            self.refresh_all()
            QMessageBox.information(self, "Éxito", "Todos los documentos han sido reanalizados por la IA.")

    def vacuum_database(self):
        try:
            self.indexer.db.vacuum()
            QMessageBox.information(self, "Base de Datos Optimizada", "Se ha ejecutado la operación VACUUM con éxito.\nEl espacio en disco ha sido optimizado.")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo optimizar la base de datos:\n{e}")

    def export_documents(self):
        file_path, _ = QFileDialog.getSaveFileName(self, "Exportar Documentos", "", "JSON Files (*.json)")
        if file_path:
            try:
                docs = self.indexer.get_recent_documents(10000)
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(docs, f, ensure_ascii=False, indent=4)
                QMessageBox.information(self, "Exportación Correcta", f"Se exportaron {len(docs)} documentos correctamente.")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"No se pudo exportar:\n{e}")

    def show_config_dialog(self):
        QMessageBox.information(self, "Configuración v2.1", "La configuración se gestiona en el archivo config.json de la raíz de la aplicación.")

    def show_priority_documents(self):
        self.filter_combo.setCurrentText("Alta Prioridad")

    def show_income_ideas(self):
        self.filter_combo.setCurrentText("Potencial Ingresos")

    def show_upcoming_dates(self):
        dialog = DateDocumentsDialog(self.indexer, self)
        dialog.document_selected.connect(self.show_document_by_id)
        dialog.exec()

    def show_about(self):
        QMessageBox.about(
            self, "Acerca de Indexador Inteligente v2.1",
            """
            <h3>📚 Indexador Inteligente de Documentos con IA v2.1</h3>
            <p>Un asistente IA que organiza automáticamente tus documentos<br>
            usando IA para clasificación y extracción de información.</p>
            <br>
            <p><b>✨ Novedades en v2.1:</b></p>
            <ul>
                <li>🔍 Verificador de integridad de documentos</li>
                <li>♻️ Recuperación desde papelera del sistema</li>
                <li>📂 Recuperación manual con selección de ruta</li>
                <li>🏷️ Estadísticas de palabras clave</li>
                <li>⚠️ Indicador visual de documentos faltantes</li>
                <li>🔧 Optimización de base de datos (VACUUM)</li>
                <li>📅 Calendario de fechas importantes</li>
            </ul>
            <br>
            <p><b>✨ Características:</b></p>
            <ul>
                <li>🔍 Clasificación automática con IA</li>
                <li>⭐ Priorización inteligente de documentos</li>
                <li>💰 Detección de ideas con potencial de ingresos</li>
                <li>📅 Extracción de fechas importantes</li>
                <li>🔎 Búsqueda de texto completo (FTS5)</li>
                <li>🏷️ Análisis de palabras clave</li>
                <li>📊 Dashboard interactivo</li>
            </ul>
            """
        )
    
    def load_initial_data(self):
        self.refresh_documents()
        self.update_stats_tab()
        self.update_suggestions_tab()
        self.check_integrity_background()
        
        # ✅ Verificar estado de embeddings
        if hasattr(self.indexer, 'get_embedding_stats'):
            stats = self.indexer.get_embedding_stats()
            if stats.get('available') and stats.get('total_documents', 0) > 0:
                self.status_bar.showMessage(
                    f"✅ Motor semántico activo: {stats['total_documents']} documentos indexados | "
                    f"Usa '🔀 Híbrida' para mejores resultados"
                )
            elif stats.get('available'):
                self.status_bar.showMessage(
                    "⚠️ Motor semántico disponible pero sin documentos. "
                    "Ve a Herramientas → Reconstruir Índice Semántico"
                )
            else:
                self.status_bar.showMessage(
                    "ℹ️ Búsqueda semántica no disponible. "
                    "Instala sentence-transformers y reconstruye el índice"
                )
        else:
            self.status_bar.showMessage("✅ Aplicación lista")

    # Añade estos métodos a la clase DocumentIndexerGUI en main_window.py

    def semantic_search(self):
        """Realiza búsqueda semántica usando embeddings"""
        query = self.search_input.text().strip()
        if not query:
            QMessageBox.warning(self, "Búsqueda vacía", "Por favor, ingresa un texto para buscar")
            return
        
        self.tab_widget.setCurrentIndex(0)  # Cambiar a pestaña Documentos
        self.status_bar.showMessage(f"🧠 Búsqueda semántica: '{query[:50]}'...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        
        # Verificar si el indexador soporta búsqueda semántica
        if hasattr(self.indexer, 'semantic_search'):
            self.search_worker = SemanticSearchWorker(self.indexer, query)
            self.search_worker.results.connect(self.on_semantic_results)
            self.search_worker.error.connect(self.on_search_error)
            self.search_worker.finished.connect(lambda: self.progress_bar.setVisible(False))
            self.search_worker.start()
        else:
            self.progress_bar.setVisible(False)
            QMessageBox.warning(
                self, "No disponible", 
                "La búsqueda semántica no está disponible.\n\n"
                "Para habilitarla:\n"
                "1. Instala: pip install sentence-transformers chromadb\n"
                "2. Ve a Herramientas → Reconstruir Índice Semántico"
            )

    def hybrid_search(self):
        """Realiza búsqueda híbrida (semántica + tradicional)"""
        query = self.search_input.text().strip()
        if not query:
            QMessageBox.warning(self, "Búsqueda vacía", "Por favor, ingresa un texto para buscar")
            return
        
        self.tab_widget.setCurrentIndex(0)
        self.status_bar.showMessage(f"🔀 Búsqueda híbrida: '{query}'...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        
        if hasattr(self.indexer, 'hybrid_search'):
            self.search_worker = HybridSearchWorker(self.indexer, query)
            self.search_worker.results.connect(self.on_semantic_results)
            self.search_worker.finished.connect(lambda: self.progress_bar.setVisible(False))
            self.search_worker.start()
        else:
            self.progress_bar.setVisible(False)
            QMessageBox.warning(self, "No disponible", 
                            "La búsqueda híbrida no está disponible.\n"
                            "Ejecuta: python migrate_embeddings.py para habilitarla.")

    def on_semantic_results(self, results: List[Dict]):
        """Muestra resultados de búsqueda semántica"""
        self.progress_bar.setVisible(False)
        self.table_model.update_documents(results)
        
        if results:
            # Mostrar scores de similitud en la barra de estado
            avg_similarity = sum(r.get('similarity_percent', 0) for r in results) / len(results)
            self.status_bar.showMessage(
                f"🧠 Búsqueda semántica: {len(results)} resultados | "
                f"Similitud promedio: {avg_similarity:.1f}%"
            )
        else:
            self.status_bar.showMessage("❌ No se encontraron resultados conceptuales")

    def rebuild_embeddings(self):
        """Reconstruye el índice de embeddings"""
        reply = QMessageBox.question(
            self, "Reconstruir Embeddings",
            "¿Deseas reconstruir el índice de búsqueda semántica?\n\n"
            "Esto procesará todos los documentos existentes para generar embeddings.\n"
            "Puede tomar varios minutos dependiendo de la cantidad de documentos.\n\n"
            "¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.status_bar.showMessage("🔄 Reconstruyendo índice de embeddings...")
            
            # Ejecutar en thread separado
            self.rebuild_thread = RebuildEmbeddingsThread(self.indexer)
            self.rebuild_thread.progress.connect(self.on_rebuild_progress)
            self.rebuild_thread.finished.connect(self.on_rebuild_finished)
            self.rebuild_thread.start()
            
            # Mostrar diálogo de progreso
            self.rebuild_dialog = QProgressDialog("Reconstruyendo índice de búsqueda semántica...", 
                                                "Cancelar", 0, 100, self)
            self.rebuild_dialog.setWindowModality(Qt.WindowModality.WindowModal)
            self.rebuild_dialog.canceled.connect(self.rebuild_thread.stop)
            self.rebuild_dialog.show()

    def on_rebuild_progress(self, value: int, message: str):
        """Actualiza progreso de reconstrucción"""
        if hasattr(self, 'rebuild_dialog') and self.rebuild_dialog:
            self.rebuild_dialog.setValue(value)
            self.rebuild_dialog.setLabelText(message)
        self.status_bar.showMessage(message)

    def on_search_error(self, error_msg: str):
        """Maneja errores de búsqueda"""
        self.progress_bar.setVisible(False)
        QMessageBox.warning(self, "Error en búsqueda", error_msg)

    def on_rebuild_finished(self, count: int):
        """Finaliza reconstrucción de embeddings"""
        if hasattr(self, 'rebuild_dialog') and self.rebuild_dialog:
            self.rebuild_dialog.close()
        
        if count > 0:
            QMessageBox.information(
                self, "Índice Reconstruido",
                f"✅ Índice de búsqueda semántica reconstruido exitosamente.\n\n"
                f"📊 Documentos indexados: {count}\n"
                f"🔍 Ya puedes usar la búsqueda semántica."
            )
            self.status_bar.showMessage(f"✅ Índice de embeddings reconstruido: {count} documentos")
        else:
            QMessageBox.warning(
                self, "Error",
                "No se pudo reconstruir el índice de embeddings.\n"
                "Verifica que el motor de embeddings esté correctamente instalado."
            )
            self.status_bar.showMessage("❌ Error reconstruyendo embeddings")

    def show_embedding_stats(self):
        """Muestra estadísticas del motor de embeddings"""
        if hasattr(self.indexer, 'get_embedding_stats'):
            stats = self.indexer.get_embedding_stats()
            
            if stats.get('available'):
                QMessageBox.information(
                    self, "Estadísticas de Embeddings",
                    f"🧠 MOTOR DE BÚSQUEDA SEMÁNTICA\n\n"
                    f"📊 Documentos indexados: {stats.get('total_documents', 0)}\n"
                    f"🤖 Modelo: {stats.get('model', 'N/A')}\n"
                    f"📐 Dimensión: {stats.get('dimension', 0)}\n"
                    f"💾 Colección: {stats.get('collection_name', 'N/A')}\n\n"
                    f"💡 La búsqueda semántica entiende CONCEPTOS, no solo palabras exactas."
                )
            else:
                QMessageBox.warning(
                    self, "Embeddings No Disponibles",
                    "El motor de búsqueda semántica no está disponible.\n\n"
                    "Para habilitarlo:\n"
                    "1. Instala: pip install sentence-transformers chromadb\n"
                    "2. Reconstruye el índice: Herramientas → Reconstruir Embeddings"
                )
        else:
            QMessageBox.warning(self, "No Disponible", "Esta función no está disponible en la versión actual.")

    # main_window.py - Añadir este método
    def show_quick_capture(self):
        """Muestra el diálogo de captura rápida de ideas"""
        try:
            from .dialogs.quick_capture import QuickCaptureDialog
            dialog = QuickCaptureDialog(self.indexer, self)
            dialog.exec()
        except ImportError as e:
            self.logger.error(f"No se pudo importar QuickCaptureDialog: {e}")
            QMessageBox.warning(self, "No disponible", 
                            "La captura rápida no está disponible.\n"
                            "Asegúrate de tener instalado: pip install pynput")
        except Exception as e:
            self.logger.error(f"Error en captura rápida: {e}")
            QMessageBox.warning(self, "Error", f"No se pudo abrir captura rápida:\n{e}")

if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    window = DocumentIndexerGUI()
    window.show()
    sys.exit(app.exec())