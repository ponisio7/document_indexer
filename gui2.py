#!/usr/bin/env python3
"""
Interfaz gráfica para el Indexador Inteligente de Documentos
Versión 2.1 - Con Verificador de Integridad y Recuperación desde Papelera
Requiere: PyQt6
"""

import sys
import os
import json
import threading
import logging
import traceback
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSplitter, QTableView, QLineEdit, QPushButton, QLabel, QTabWidget,
    QStatusBar, QProgressBar, QMenuBar, QMenu, QToolBar, QMessageBox,
    QFileDialog, QDialog, QFormLayout, QComboBox, QTextEdit, QSpinBox,
    QCheckBox, QListWidget, QListWidgetItem, QFrame, QHeaderView,
    QScrollArea, QGridLayout, QGroupBox, QRadioButton, QButtonGroup,
    QProgressDialog, QTableWidget, QTableWidgetItem
)
from PyQt6.QtCore import (
    Qt, QThread, pyqtSignal, QTimer, QModelIndex,
    QAbstractTableModel, QSize, QPropertyAnimation, QEasingCurve
)
from PyQt6.QtGui import (
    QAction, QIcon, QFont, QColor, QPalette, 
    QStandardItemModel, QStandardItem, QFontDatabase,
    QBrush, QTextCharFormat, QTextCursor
)

from indexer import DocumentIndexer

# Configuración de logging
def setup_logging():
    """Configura el sistema de logging para la aplicación"""
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    
    log_file = log_dir / "monitor.log"
    
    logging.basicConfig(
        level=logging.WARNING,
        format='%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(funcName)s() - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    
    logger = logging.getLogger('gui')
    logger.info(f"=== INICIO DE APLICACIÓN GUI v2.1 ===")
    logger.info(f"Archivo de log único: {log_file}")
    logger.info(f"Python version: {sys.version}")
    logger.info(f"PyQt6 version: {Qt.PYQT_VERSION_STR if hasattr(Qt, 'PYQT_VERSION_STR') else 'desconocida'}")
    
    return logger

logger = setup_logging()


class ScanThread(QThread):
    """Hilo separado para escanear documentos"""
    progress = pyqtSignal(int, int)  # actual, total
    current_file = pyqtSignal(str)   # archivo actual
    status = pyqtSignal(str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    
    def __init__(self, indexer: DocumentIndexer, directory: str = None, recursive: bool = True):
        super().__init__()
        self.indexer = indexer
        self.directory = directory
        self.recursive = recursive
        self.logger = logging.getLogger(f'{__name__}.ScanThread')
    
    def run(self):
        self.logger.info(f"Iniciando ScanThread - directory={self.directory}, recursive={self.recursive}")
        try:
            if self.directory:
                self.logger.debug(f"Ejecutando scan_directory: {self.directory}")
                result = self.indexer.scan_directory(self.directory, self.recursive)
            else:
                self.logger.debug("Ejecutando scan_all_directories")
                result = self.indexer.scan_all_directories()
            
            if result and "error" in result:
                self.logger.error(f"Error en escaneo: {result['error']}")
                self.error.emit(result["error"])
            else:
                self.logger.info(f"Escaneo completado - archivos_procesados={result.get('archivos_procesados', 0) if result else 0}")
                self.finished.emit(result)
        except Exception as e:
            error_msg = f"Excepción en ScanThread: {str(e)}\n{traceback.format_exc()}"
            self.logger.error(error_msg)
            self.error.emit(str(e))


class IntegrityCheckThread(QThread):
    """Hilo para verificar integridad de documentos"""
    progress = pyqtSignal(int, int)
    status = pyqtSignal(str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    
    def __init__(self, indexer: DocumentIndexer):
        super().__init__()
        self.indexer = indexer
        self.logger = logging.getLogger(f'{__name__}.IntegrityCheckThread')
    
    def run(self):
        self.logger.info("Iniciando verificación de integridad")
        try:
            self.status.emit("Verificando documentos...")
            report = self.indexer.check_integrity()
            self.logger.info(f"Verificación completada: {report.get('total_missing', 0)} documentos faltantes")
            self.finished.emit(report)
        except Exception as e:
            self.logger.error(f"Error en verificación: {e}")
            self.error.emit(str(e))


class RecoveryThread(QThread):
    """Hilo para recuperar documentos faltantes"""
    progress = pyqtSignal(int, int, str)
    finished_signal = pyqtSignal(dict)
    error = pyqtSignal(str)
    
    def __init__(self, indexer: DocumentIndexer, doc_ids: List[int], auto_recover: bool = True):
        super().__init__()
        self.indexer = indexer
        self.doc_ids = doc_ids
        self.auto_recover = auto_recover
        self.logger = logging.getLogger(f'{__name__}.RecoveryThread')
    
    def run(self):
        self.logger.info(f"Iniciando recuperación de {len(self.doc_ids)} documentos")
        try:
            recovered = 0
            failed = 0
            details = []
            
            for i, doc_id in enumerate(self.doc_ids):
                self.progress.emit(i + 1, len(self.doc_ids), f"Recuperando documento {doc_id}...")
                
                if self.auto_recover:
                    success = self.indexer.recover_missing_document(doc_id)
                else:
                    # Solo eliminar
                    success = self.indexer.delete_missing_document(doc_id)
                    if success:
                        self.logger.info(f"Documento {doc_id} eliminado de la BD")
                
                if success:
                    recovered += 1
                    details.append({'id': doc_id, 'status': 'recovered' if self.auto_recover else 'deleted'})
                else:
                    failed += 1
                    details.append({'id': doc_id, 'status': 'failed'})
            
            result = {
                'total': len(self.doc_ids),
                'recovered' if self.auto_recover else 'deleted': recovered,
                'failed': failed,
                'details': details,
                'action': 'recovered' if self.auto_recover else 'deleted'
            }
            
            self.finished_signal.emit(result)
        except Exception as e:
            self.logger.error(f"Error en recuperación: {e}")
            self.error.emit(str(e))


class DocumentTableModel(QAbstractTableModel):
    """Modelo de tabla para mostrar documentos con prioridad - CON ORDENAMIENTO"""
    
    COLUMNS = ["⭐", "ID", "Nombre", "Categoría", "Resumen", "Fecha Modificación", "Ruta"]
    
    def __init__(self, documents: List[Dict] = None):
        super().__init__()
        self.documents = documents or []
        self.logger = logging.getLogger(f'{__name__}.DocumentTableModel')
        self.logger.debug(f"Inicializado con {len(self.documents)} documentos")
        
        # Variables para ordenamiento
        self._sort_column = 1  # Columna por defecto (ID)
        self._sort_order = Qt.SortOrder.AscendingOrder  # Orden ascendente por defecto
    
    def rowCount(self, parent=QModelIndex()):
        return len(self.documents)
    
    def columnCount(self, parent=QModelIndex()):
        return len(self.COLUMNS)
    
    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        try:
            if not index.isValid():
                return None
            
            doc = self.documents[index.row()]
            col = index.column()
            
            if role == Qt.ItemDataRole.DisplayRole:
                if col == 0:
                    score = doc.get('prioridad_score', 0)
                    if score >= 7:
                        return "🔴"
                    elif score >= 4:
                        return "🟡"
                    else:
                        return "⚪"
                elif col == 1:
                    return doc.get('id', '')
                elif col == 2:
                    return doc.get('nombre', '')
                elif col == 3:
                    return doc.get('categoria', 'sin_clasificar')
                elif col == 4:
                    resumen = doc.get('resumen', '')
                    return resumen[:100] + "..." if len(resumen) > 100 else resumen
                elif col == 5:
                    return doc.get('fecha_modificacion', '')[:10]
                elif col == 6:
                    return doc.get('ruta', '')
            
            elif role == Qt.ItemDataRole.ToolTipRole:
                tooltip = f"{doc.get('nombre', '')}\n"
                if doc.get('potencial_ingresos'):
                    tooltip += "💰 Potencial de ingresos\n"
                if doc.get('fecha_importante'):
                    tooltip += f"📅 Fecha importante: {doc['fecha_importante']}\n"
                tooltip += f"🎯 Prioridad: {doc.get('prioridad_score', 0)}/10"
                return tooltip
            
            elif role == Qt.ItemDataRole.ForegroundRole:
                if doc.get('potencial_ingresos'):
                    return QColor(39, 174, 96)
                elif doc.get('prioridad_score', 0) >= 7:
                    return QColor(231, 76, 60)
                return None
            
            elif role == Qt.ItemDataRole.BackgroundRole:
                # Marcar documentos que podrían estar faltantes (no verificados)
                if doc.get('ruta') and not Path(doc['ruta']).exists():
                    return QColor(85, 60, 60)  # Rojo oscuro sutil
                return None
            
            return None
        except Exception as e:
            self.logger.error(f"Error en data(): {e}\n{traceback.format_exc()}")
            return None
    
    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        
        # Indicador visual de ordenamiento en el encabezado
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        
        return None
    
    def update_documents(self, documents: List[Dict]):
        try:
            self.logger.debug(f"Actualizando documentos: {len(documents)} documentos")
            self.beginResetModel()
            self.documents = documents
            # Aplicar ordenamiento actual después de actualizar datos
            self._apply_sort()
            self.endResetModel()
            self.logger.debug("Modelo actualizado correctamente")
        except Exception as e:
            self.logger.error(f"Error en update_documents: {e}\n{traceback.format_exc()}")
    
    def sort(self, column: int, order: Qt.SortOrder):
        """Método llamado por el QTableView cuando se hace clic en un encabezado"""
        try:
            self.logger.debug(f"Ordenando por columna {column} - Orden: {'Ascendente' if order == Qt.SortOrder.AscendingOrder else 'Descendente'}")
            
            self._sort_column = column
            self._sort_order = order
            
            self._apply_sort()
            
            # Notificar que los datos cambiaron
            self.layoutChanged.emit()
            
        except Exception as e:
            self.logger.error(f"Error en sort(): {e}\n{traceback.format_exc()}")
    
    def _apply_sort(self):
        """Aplica el ordenamiento actual a self.documents"""
        if not self.documents:
            return
        
        column = self._sort_column
        reverse = (self._sort_order == Qt.SortOrder.DescendingOrder)
        
        # Definir función de clave de ordenamiento según la columna
        def get_sort_key(doc):
            if column == 0:  # ⭐ Prioridad (ícono)
                return doc.get('prioridad_score', 0)
            elif column == 1:  # ID
                return doc.get('id', 0)
            elif column == 2:  # Nombre
                return doc.get('nombre', '').lower()
            elif column == 3:  # Categoría
                return doc.get('categoria', '').lower()
            elif column == 4:  # Resumen
                return doc.get('resumen', '').lower()
            elif column == 5:  # Fecha Modificación
                fecha = doc.get('fecha_modificacion', '')
                return fecha if fecha else ''
            elif column == 6:  # Ruta
                return doc.get('ruta', '').lower()
            else:
                return 0
        
        # Aplicar ordenamiento
        self.documents.sort(key=get_sort_key, reverse=reverse)

class SearchWorker(QThread):
    """Hilo para búsquedas"""
    results = pyqtSignal(list)
    
    def __init__(self, indexer: DocumentIndexer, query: str, limit: int = 100):
        super().__init__()
        self.indexer = indexer
        self.query = query
        self.limit = limit
        self.logger = logging.getLogger(f'{__name__}.SearchWorker')
    
    def run(self):
        self.logger.info(f"Búsqueda iniciada: query='{self.query}', limit={self.limit}")
        try:
            results = self.indexer.search(self.query, self.limit)
            self.logger.info(f"Búsqueda completada: {len(results)} resultados")
            self.results.emit(results)
        except Exception as e:
            self.logger.error(f"Error en búsqueda: {e}\n{traceback.format_exc()}")
            self.results.emit([])


class PriorityWidget(QWidget):
    """Widget que muestra documentos prioritarios"""
    document_selected = pyqtSignal(int)
    
    def __init__(self, indexer: DocumentIndexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.logger = logging.getLogger(f'{__name__}.PriorityWidget')
        self.logger.debug("Inicializando PriorityWidget")
        self.setup_ui()
        self.load_priorities()
    
    def setup_ui(self):
        try:
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            
            title = QLabel("⭐ ALTA PRIORIDAD")
            title.setStyleSheet("font-size: 14px; font-weight: bold; color: #e74c3c; padding: 5px;")
            layout.addWidget(title)
            
            self.list_widget = QListWidget()
            self.list_widget.itemClicked.connect(self.on_item_clicked)
            layout.addWidget(self.list_widget)
            self.logger.debug("UI de PriorityWidget configurada")
        except Exception as e:
            self.logger.error(f"Error en setup_ui: {e}\n{traceback.format_exc()}")
    
    def load_priorities(self):
        try:
            self.logger.debug("Cargando documentos prioritarios")
            self.list_widget.clear()
            docs = self.indexer.get_priority_documents(min_score=5, limit=20)
            self.logger.debug(f"Obtenidos {len(docs)} documentos prioritarios")
            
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
            self.logger.debug("Prioridades cargadas correctamente")
        except Exception as e:
            self.logger.error(f"Error en load_priorities: {e}\n{traceback.format_exc()}")
    
    def on_item_clicked(self, item):
        try:
            doc_id = item.data(Qt.ItemDataRole.UserRole)
            self.logger.info(f"Documento prioritario seleccionado: id={doc_id}")
            self.document_selected.emit(doc_id)
        except Exception as e:
            self.logger.error(f"Error en on_item_clicked: {e}\n{traceback.format_exc()}")
    
    def refresh(self):
        self.logger.debug("Refrescando PriorityWidget")
        self.load_priorities()


class CategoryStatsWidget(QWidget):
    """Widget que muestra estadísticas por categoría como tarjetas"""
    category_clicked = pyqtSignal(str)
    
    def __init__(self, indexer: DocumentIndexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.logger = logging.getLogger(f'{__name__}.CategoryStatsWidget')
        self.logger.debug("Inicializando CategoryStatsWidget")
        self.setup_ui()
        self.load_stats()
    
    def setup_ui(self):
        try:
            layout = QVBoxLayout(self)
            layout.setSpacing(10)
            layout.setContentsMargins(0, 0, 0, 0)
            
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            
            self.cards_widget = QWidget()
            self.cards_layout = QVBoxLayout(self.cards_widget)
            self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            self.cards_layout.setSpacing(8)
            
            scroll.setWidget(self.cards_widget)
            layout.addWidget(scroll)
            self.logger.debug("UI de CategoryStatsWidget configurada")
        except Exception as e:
            self.logger.error(f"Error en setup_ui: {e}\n{traceback.format_exc()}")
    
    def load_stats(self):
        try:
            self.logger.debug("Cargando estadísticas de categorías")
            # Limpiar widgets existentes
            for i in reversed(range(self.cards_layout.count())):
                item = self.cards_layout.itemAt(i)
                if item and item.widget():
                    item.widget().deleteLater()
            
            stats = self.indexer.get_stats()
            categories = self.indexer.config.get("categories", {})
            category_stats = stats.get('por_categoria', {})
            
            self.logger.debug(f"Categorías encontradas: {len(categories)}")
            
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
            self.logger.debug("Estadísticas cargadas correctamente")
        except Exception as e:
            self.logger.error(f"Error en load_stats: {e}\n{traceback.format_exc()}")
    
    def _create_category_card(self, name: str, description: str, color: str, count: int, ideas_ingresos: int, category_id: str):
        try:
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
                self.logger.info(f"Categoría seleccionada: {cat_id}")
                self.category_clicked.emit(cat_id)
            
            card.mousePressEvent = mouse_press_event
            
            return card
        except Exception as e:
            self.logger.error(f"Error creando tarjeta de categoría: {e}\n{traceback.format_exc()}")
            return QFrame()


class IntegrityDialog(QDialog):
    """Diálogo para gestionar documentos faltantes con opciones de recuperación"""
    
    def __init__(self, indexer: DocumentIndexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.logger = logging.getLogger(f'{__name__}.IntegrityDialog')
        self.missing_docs = []
        self.recovery_thread = None
        self.integrity_thread = None
        self.setup_ui()
        self.load_missing_documents()
    
    def setup_ui(self):
        self.setWindowTitle("🔍 Verificador de Integridad")
        self.setMinimumSize(900, 600)
        
        layout = QVBoxLayout(self)
        
        # Título y descripción
        title = QLabel("🔍 Verificador de Integridad de Documentos")
        title.setStyleSheet("font-size: 18px; font-weight: bold; padding: 10px;")
        layout.addWidget(title)
        
        desc = QLabel(
            "Este módulo verifica que todos los documentos indexados existan físicamente en el sistema de archivos.\n"
            "Los documentos faltantes pueden ser recuperados desde la papelera o eliminados de la base de datos."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #aaa; padding: 5px 10px;")
        layout.addWidget(desc)
        
        # Barra de estado de integridad
        self.status_frame = QFrame()
        self.status_frame.setStyleSheet("background-color: #2d2d2d; border-radius: 8px; padding: 10px;")
        status_layout = QHBoxLayout(self.status_frame)
        
        self.status_icon = QLabel("🔍")
        self.status_icon.setStyleSheet("font-size: 24px;")
        status_layout.addWidget(self.status_icon)
        
        self.status_text = QLabel("Verificando integridad...")
        self.status_text.setStyleSheet("font-size: 14px;")
        status_layout.addWidget(self.status_text, 1)
        
        self.refresh_btn = QPushButton("🔄 Re-verificar")
        self.refresh_btn.clicked.connect(self.load_missing_documents)
        status_layout.addWidget(self.refresh_btn)
        
        layout.addWidget(self.status_frame)
        
        # Lista de documentos faltantes
        list_label = QLabel("📄 Documentos Faltantes:")
        list_label.setStyleSheet("font-weight: bold; margin-top: 10px;")
        layout.addWidget(list_label)
        
        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list_widget.setAlternatingRowColors(True)
        layout.addWidget(self.list_widget)
        
        # Panel de acciones
        actions_group = QGroupBox("Acciones")
        actions_layout = QVBoxLayout(actions_group)
        
        # Botones de acción principal
        btn_layout = QHBoxLayout()
        
        self.recover_btn = QPushButton("🔄 Recuperar Seleccionados")
        self.recover_btn.setToolTip("Buscar en la papelera y restaurar los documentos seleccionados")
        self.recover_btn.clicked.connect(self.recover_selected)
        btn_layout.addWidget(self.recover_btn)
        
        self.recover_all_btn = QPushButton("🔄 Recuperar Todos")
        self.recover_all_btn.setToolTip("Buscar en la papelera y restaurar todos los documentos faltantes")
        self.recover_all_btn.clicked.connect(self.recover_all)
        btn_layout.addWidget(self.recover_all_btn)
        
        btn_layout.addStretch()
        
        self.delete_btn = QPushButton("🗑️ Eliminar Seleccionados de BD")
        self.delete_btn.setToolTip("Eliminar solo las referencias de la base de datos (sin recuperar)")
        self.delete_btn.setStyleSheet("background-color: #dc3545;")
        self.delete_btn.clicked.connect(self.delete_selected)
        btn_layout.addWidget(self.delete_btn)
        
        self.delete_all_btn = QPushButton("🗑️ Eliminar Todos de BD")
        self.delete_all_btn.setToolTip("Eliminar todas las referencias de la base de datos")
        self.delete_all_btn.setStyleSheet("background-color: #dc3545;")
        self.delete_all_btn.clicked.connect(self.delete_all)
        btn_layout.addWidget(self.delete_all_btn)
        
        actions_layout.addLayout(btn_layout)
        
        # Separador
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("background-color: #3c3c3c;")
        actions_layout.addWidget(line)
        
        # Recuperación manual
        manual_label = QLabel("📂 Recuperación Manual:")
        manual_label.setStyleSheet("font-weight: bold;")
        actions_layout.addWidget(manual_label)
        
        manual_layout = QHBoxLayout()
        self.manual_path_input = QLineEdit()
        self.manual_path_input.setPlaceholderText("Selecciona una nueva ubicación para el documento...")
        manual_layout.addWidget(self.manual_path_input)
        
        self.browse_btn = QPushButton("📂 Examinar")
        self.browse_btn.clicked.connect(self.browse_manual_path)
        manual_layout.addWidget(self.browse_btn)
        
        self.apply_manual_btn = QPushButton("📌 Aplicar al Seleccionado")
        self.apply_manual_btn.setToolTip("Actualizar la ruta del documento seleccionado a la ubicación especificada")
        self.apply_manual_btn.clicked.connect(self.apply_manual_path)
        manual_layout.addWidget(self.apply_manual_btn)
        
        actions_layout.addLayout(manual_layout)
        
        layout.addWidget(actions_group)
        
        # Barra de progreso
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)
        
        # Botones de cierre
        close_btn = QPushButton("Cerrar")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)
        
        # Barra de estado
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #aaa; padding: 5px;")
        layout.addWidget(self.status_label)

        
    
    def load_missing_documents(self):
        """Carga la lista de documentos faltantes"""
        self.logger.info("Cargando documentos faltantes")
        self.status_label.setText("🔍 Verificando integridad...")
        self.refresh_btn.setEnabled(False)
        
        # Mostrar animación de carga
        self.status_icon.setText("⏳")
        self.status_text.setText("Verificando documentos...")
        
        # Ejecutar en hilo para no bloquear
        self.integrity_thread = IntegrityCheckThread(self.indexer)
        self.integrity_thread.finished.connect(self.on_integrity_checked)
        self.integrity_thread.error.connect(self.on_integrity_error)
        self.integrity_thread.start()
    
    def on_integrity_checked(self, report: dict):
        """Procesa el reporte de integridad"""
        self.missing_docs = report.get('missing_documents', [])
        self._update_list()
        
        total_missing = len(self.missing_docs)
        
        if total_missing == 0:
            self.status_icon.setText("✅")
            self.status_text.setText("¡Todos los documentos están presentes!")
            self.status_frame.setStyleSheet("background-color: #2d2d2d; border-radius: 8px; padding: 10px; border: 1px solid #27ae60;")
            self.recover_btn.setEnabled(False)
            self.recover_all_btn.setEnabled(False)
            self.delete_btn.setEnabled(False)
            self.delete_all_btn.setEnabled(False)
            self.apply_manual_btn.setEnabled(False)
        else:
            self.status_icon.setText("⚠️")
            self.status_text.setText(f"Se encontraron {total_missing} documentos faltantes")
            self.status_frame.setStyleSheet("background-color: #2d2d2d; border-radius: 8px; padding: 10px; border: 1px solid #e74c3c;")
            self.recover_btn.setEnabled(True)
            self.recover_all_btn.setEnabled(True)
            self.delete_btn.setEnabled(True)
            self.delete_all_btn.setEnabled(True)
            self.apply_manual_btn.setEnabled(True)
        
        self.refresh_btn.setEnabled(True)
        self.status_label.setText(f"✅ Verificación completada - {total_missing} documentos faltantes")
    
    def on_integrity_error(self, error: str):
        """Maneja errores de verificación"""
        self.logger.error(f"Error en verificación: {error}")
        self.status_icon.setText("❌")
        self.status_text.setText(f"Error al verificar: {error}")
        self.status_frame.setStyleSheet("background-color: #2d2d2d; border-radius: 8px; padding: 10px; border: 1px solid #dc3545;")
        self.refresh_btn.setEnabled(True)
        self.status_label.setText(f"❌ Error: {error}")
    
    def _update_list(self):
        """Actualiza la lista en la UI con información de recuperabilidad"""
        self.list_widget.clear()
        
        if not self.missing_docs:
            item = QListWidgetItem("✅ No se encontraron documentos faltantes")
            item.setForeground(QColor(39, 174, 96))
            self.list_widget.addItem(item)
            return
        
        recoverable_count = 0
        
        for doc in self.missing_docs:
            # Verificar si el archivo está en la papelera (recuperable)
            filename = Path(doc['filename']).name
            is_recoverable = len(self.indexer.integrity_checker.search_in_trash(filename)) > 0
            
            if is_recoverable:
                recoverable_count += 1
                icon = "♻️"
                problem = "RECUPERABLE - Está en la papelera"
                status_color = QColor(52, 152, 219)  # Azul
            elif not Path(doc['path']).parent.exists():
                icon = "📁❌"
                problem = "Directorio inexistente"
                status_color = QColor(231, 76, 60)  # Rojo
            else:
                icon = "📄❌"
                problem = "Archivo faltante (no está en papelera)"
                status_color = QColor(243, 156, 18)  # Naranja
            
            item_text = f"{icon} [{doc['id']}] {doc['filename']}\n   📁 {doc['path']}\n   ⚠️ {problem}"
            item = QListWidgetItem(item_text)
            item.setData(Qt.ItemDataRole.UserRole, doc['id'])
            item.setData(Qt.ItemDataRole.UserRole + 1, doc['path'])
            item.setForeground(status_color)
            self.list_widget.addItem(item)
        
        # Actualizar contador de recuperables
        if recoverable_count > 0:
            self.status_label.setText(f"📄 {len(self.missing_docs)} documentos faltantes, {recoverable_count} son recuperables desde la papelera")
            self.recover_btn.setText(f"🔄 Recuperar Seleccionados ({recoverable_count} recuperables)")
        else:
            self.status_label.setText(f"📄 {len(self.missing_docs)} documentos faltantes (ninguno es recuperable)")
            self.recover_btn.setEnabled(False)
            self.recover_all_btn.setEnabled(False)

    def get_selected_ids(self) -> List[int]:
        """Obtiene los IDs de los documentos seleccionados"""
        ids = []
        for item in self.list_widget.selectedItems():
            doc_id = item.data(Qt.ItemDataRole.UserRole)
            if doc_id:
                ids.append(doc_id)
        return ids
    
    def get_selected_paths(self) -> List[str]:
        """Obtiene las rutas de los documentos seleccionados"""
        paths = []
        for item in self.list_widget.selectedItems():
            path = item.data(Qt.ItemDataRole.UserRole + 1)
            if path:
                paths.append(path)
        return paths
    
    def recover_selected(self):
        """Recupera los documentos seleccionados"""
        selected_ids = self.get_selected_ids()
        if not selected_ids:
            QMessageBox.warning(self, "Sin selección", "Selecciona al menos un documento para recuperar")
            return
        
        reply = QMessageBox.question(self, "Confirmar recuperación",
            f"¿Recuperar {len(selected_ids)} documento(s) faltante(s)?\n\n"
            "El sistema buscará en la papelera y restaurará los archivos a sus ubicaciones originales.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        
        if reply == QMessageBox.StandardButton.Yes:
            self._recover_documents(selected_ids)
    
    def recover_all(self):
        """Recupera todos los documentos faltantes"""
        if not self.missing_docs:
            QMessageBox.information(self, "Sin documentos", "No hay documentos faltantes para recuperar")
            return
        
        reply = QMessageBox.question(self, "Recuperar todos",
            f"¿Recuperar los {len(self.missing_docs)} documentos faltantes?\n\n"
            "El sistema buscará en la papelera y restaurará los archivos a sus ubicaciones originales.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        
        if reply == QMessageBox.StandardButton.Yes:
            all_ids = [doc['id'] for doc in self.missing_docs]
            self._recover_documents(all_ids)
    
    def _recover_documents(self, doc_ids: List[int]):
        """Recupera una lista de documentos"""
        self.logger.info(f"Recuperando {len(doc_ids)} documentos")
        
        # Deshabilitar botones durante la operación
        self._set_buttons_enabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, len(doc_ids))
        
        self.recovery_thread = RecoveryThread(self.indexer, doc_ids, auto_recover=True)
        self.recovery_thread.progress.connect(self._on_recovery_progress)
        self.recovery_thread.finished_signal.connect(self._on_recovery_finished)
        self.recovery_thread.error.connect(self._on_recovery_error)
        self.recovery_thread.start()
    
    def _on_recovery_progress(self, current, total, message):
        """Actualiza progreso de recuperación"""
        self.progress_bar.setValue(current)
        self.progress_bar.setFormat(f"{message} ({current}/{total})")
        self.status_label.setText(message)
    
    def _on_recovery_finished(self, result: dict):
        """Maneja finalización de recuperación"""
        recovered = result.get('recovered', 0)
        failed = result.get('failed', 0)
        
        self.progress_bar.setVisible(False)
        self._set_buttons_enabled(True)
        
        # Recargar lista de documentos faltantes
        self.load_missing_documents()
        
        # Emitir señal para actualizar la ventana principal
        if self.parent():
            self.parent().refresh_all()
        
        QMessageBox.information(self, "Recuperación completada",
            f"📄 Documentos recuperados: {recovered}\n"
            f"❌ No recuperados: {failed}\n\n"
            "Los documentos no recuperados pueden ser eliminados de la base de datos o "
            "recuperados manualmente seleccionando una nueva ubicación.")
    
    def _on_recovery_error(self, error: str):
        """Maneja errores de recuperación"""
        self.progress_bar.setVisible(False)
        self._set_buttons_enabled(True)
        QMessageBox.critical(self, "Error", f"Error durante la recuperación:\n{error}")
    
    def delete_selected(self):
        """Elimina los documentos seleccionados de la BD"""
        selected_ids = self.get_selected_ids()
        if not selected_ids:
            QMessageBox.warning(self, "Sin selección", "Selecciona al menos un documento para eliminar")
            return
        
        reply = QMessageBox.warning(self, "Confirmar eliminación",
            f"¿Eliminar {len(selected_ids)} documento(s) de la base de datos?\n\n"
            "⚠️ Esta acción es irreversible. Los archivos físicos no se eliminarán,\n"
            "solo se eliminarán las referencias de la base de datos.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        
        if reply == QMessageBox.StandardButton.Yes:
            self._delete_documents(selected_ids)
    
    def delete_all(self):
        """Elimina todos los documentos faltantes de la BD"""
        if not self.missing_docs:
            QMessageBox.information(self, "Sin documentos", "No hay documentos faltantes para eliminar")
            return
        
        reply = QMessageBox.warning(self, "Eliminar todos",
            f"¿Eliminar los {len(self.missing_docs)} documentos faltantes de la base de datos?\n\n"
            "⚠️ Esta acción es irreversible.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        
        if reply == QMessageBox.StandardButton.Yes:
            all_ids = [doc['id'] for doc in self.missing_docs]
            self._delete_documents(all_ids)
    
    def _delete_documents(self, doc_ids: List[int]):
        """Elimina una lista de documentos de la BD"""
        self.logger.info(f"Eliminando {len(doc_ids)} documentos de la BD")
        
        self._set_buttons_enabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, len(doc_ids))
        
        self.recovery_thread = RecoveryThread(self.indexer, doc_ids, auto_recover=False)
        self.recovery_thread.progress.connect(self._on_delete_progress)
        self.recovery_thread.finished_signal.connect(self._on_delete_finished)
        self.recovery_thread.error.connect(self._on_recovery_error)
        self.recovery_thread.start()
    
    def _on_delete_progress(self, current, total, message):
        """Actualiza progreso de eliminación"""
        self.progress_bar.setValue(current)
        self.progress_bar.setFormat(f"{message} ({current}/{total})")
        self.status_label.setText(message)
    
    def _on_delete_finished(self, result: dict):
        """Maneja finalización de eliminación"""
        deleted = result.get('deleted', 0)
        failed = result.get('failed', 0)
        
        self.progress_bar.setVisible(False)
        self._set_buttons_enabled(True)
        
        # Recargar lista de documentos faltantes
        self.load_missing_documents()
        
        # Emitir señal para actualizar la ventana principal
        if self.parent():
            self.parent().refresh_all()
        
        QMessageBox.information(self, "Eliminación completada",
            f"🗑️ Documentos eliminados de la BD: {deleted}\n"
            f"❌ Fallidos: {failed}")
    
    def browse_manual_path(self):
        """Abre diálogo para seleccionar una ruta manual"""
        directory = QFileDialog.getExistingDirectory(self, "Seleccionar nueva ubicación para el documento")
        if directory:
            self.manual_path_input.setText(directory)
    
    def apply_manual_path(self):
        """Aplica una ruta manual al documento seleccionado"""
        selected_ids = self.get_selected_ids()
        if not selected_ids:
            QMessageBox.warning(self, "Sin selección", "Selecciona un documento primero")
            return
        
        if len(selected_ids) > 1:
            QMessageBox.warning(self, "Múltiples selección", 
                "Selecciona solo un documento para asignar ruta manual")
            return
        
        new_dir = self.manual_path_input.text().strip()
        if not new_dir:
            QMessageBox.warning(self, "Ruta requerida", "Selecciona o escribe una ruta de destino")
            return
        
        # Obtener el documento original
        doc_id = selected_ids[0]
        doc = next((d for d in self.missing_docs if d['id'] == doc_id), None)
        
        if not doc:
            return
        
        # Construir nueva ruta completa
        filename = doc['filename']
        new_path = Path(new_dir) / filename
        
        reply = QMessageBox.question(self, "Confirmar nueva ruta",
            f"¿Actualizar ruta del documento a?\n\n"
            f"📄 {filename}\n"
            f"📁 {new_path}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        
        if reply == QMessageBox.StandardButton.Yes:
            self.logger.info(f"Actualizando ruta manual: {doc_id} -> {new_path}")
            
            # Verificar si el archivo existe en la nueva ubicación
            if not new_path.exists():
                reply2 = QMessageBox.question(self, "Archivo no encontrado",
                    f"El archivo no existe en la ubicación especificada.\n\n"
                    f"¿Deseas actualizar la ruta de todos modos?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if reply2 != QMessageBox.StandardButton.Yes:
                    return
            
            success = self.indexer.recover_missing_document(doc_id, str(new_path))
            
            if success:
                QMessageBox.information(self, "Ruta actualizada", 
                    f"✅ Documento actualizado a nueva ruta")
                self.load_missing_documents()
                if self.parent():
                    self.parent().refresh_all()
            else:
                QMessageBox.critical(self, "Error", 
                    f"❌ No se pudo actualizar la ruta")
    
    def _set_buttons_enabled(self, enabled: bool):
        """Habilita/deshabilita botones durante operaciones"""
        self.recover_btn.setEnabled(enabled)
        self.recover_all_btn.setEnabled(enabled)
        self.delete_btn.setEnabled(enabled)
        self.delete_all_btn.setEnabled(enabled)
        self.apply_manual_btn.setEnabled(enabled)
        self.refresh_btn.setEnabled(enabled)
        self.browse_btn.setEnabled(enabled)


class KeywordsTab(QWidget):
    """Widget para mostrar estadísticas de palabras clave"""
    
    keyword_selected = pyqtSignal(str)
    
    def __init__(self, indexer: DocumentIndexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.logger = logging.getLogger(f'{__name__}.KeywordsTab')
        self.all_keywords = []
        self.setup_ui()
        self.load_keywords()

    
    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        # Barra de herramientas superior
        toolbar_layout = QHBoxLayout()
        
        # Filtro de búsqueda
        toolbar_layout.addWidget(QLabel("🔍 Filtrar:"))
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Buscar palabra clave...")
        self.filter_input.textChanged.connect(self.apply_filter)
        toolbar_layout.addWidget(self.filter_input)
        
        # Control de límite
        toolbar_layout.addWidget(QLabel("Mostrar:"))
        self.limit_spinbox = QSpinBox()
        self.limit_spinbox.setRange(10, 500)
        self.limit_spinbox.setValue(100)
        self.limit_spinbox.setSingleStep(10)
        self.limit_spinbox.valueChanged.connect(self.load_keywords)
        toolbar_layout.addWidget(self.limit_spinbox)
        
        # Frecuencia mínima
        toolbar_layout.addWidget(QLabel("Mín. ocurrencias:"))
        self.min_occurrence_spinbox = QSpinBox()
        self.min_occurrence_spinbox.setRange(1, 50)
        self.min_occurrence_spinbox.setValue(1)
        self.min_occurrence_spinbox.valueChanged.connect(self.load_keywords)
        toolbar_layout.addWidget(self.min_occurrence_spinbox)
        
        toolbar_layout.addStretch()
        
        refresh_btn = QPushButton("🔄 Actualizar")
        refresh_btn.clicked.connect(self.load_keywords)
        toolbar_layout.addWidget(refresh_btn)
        
        layout.addLayout(toolbar_layout)
        
        # Tabla de palabras clave
        self.keywords_table = QTableWidget()
        self.keywords_table.setColumnCount(3)
        self.keywords_table.setHorizontalHeaderLabels(["Palabra Clave", "Frecuencia", "Documentos"])
        self.keywords_table.setAlternatingRowColors(True)
        self.keywords_table.setSortingEnabled(True)
        self.keywords_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.keywords_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.keywords_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.keywords_table.itemDoubleClicked.connect(self.on_keyword_double_clicked)
        layout.addWidget(self.keywords_table)
        
        # Panel de resumen por categoría (opcional)
        summary_group = QGroupBox("📊 Resumen por Categoría")
        summary_layout = QVBoxLayout(summary_group)
        
        self.summary_text = QTextEdit()
        self.summary_text.setReadOnly(True)
        self.summary_text.setMaximumHeight(200)
        self.summary_text.setStyleSheet("font-size: 10pt;")
        summary_layout.addWidget(self.summary_text)
        
        layout.addWidget(summary_group)
        
        # Barra de estado
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #aaa; padding: 5px;")
        layout.addWidget(self.status_label)
    
    def load_keywords(self):
        """Carga las estadísticas de palabras clave"""
        self.logger.info("Cargando estadísticas de palabras clave")
        self.status_label.setText("📊 Cargando estadísticas...")
        self.keywords_table.setSortingEnabled(False)
        
        try:
            limit = self.limit_spinbox.value()
            min_occ = self.min_occurrence_spinbox.value()
            
            self.all_keywords = self.indexer.get_keywords_statistics(limit, min_occ)
            self.apply_filter()  # Aplicar filtro actual
            
            # Cargar resumen por categoría
            self.load_category_summary()
            
            self.status_label.setText(f"✅ Cargadas {len(self.all_keywords)} palabras clave únicas")
            self.logger.debug(f"Palabras clave cargadas: {len(self.all_keywords)}")
            
        except Exception as e:
            self.logger.error(f"Error cargando palabras clave: {e}")
            self.status_label.setText(f"❌ Error: {e}")
        finally:
            self.keywords_table.setSortingEnabled(True)
    
    def apply_filter(self):
        """Aplica filtro de búsqueda a la tabla"""
        filter_text = self.filter_input.text().lower().strip()
        
        filtered = self.all_keywords
        if filter_text:
            filtered = [(kw, count) for kw, count in self.all_keywords if filter_text in kw.lower()]
        
        self.update_table(filtered)
    
    def update_table(self, keywords: List[Tuple[str, int]]):
        """Actualiza la tabla con las palabras clave"""
        self.keywords_table.setRowCount(len(keywords))
        
        for row, (keyword, count) in enumerate(keywords):
            # Palabra clave
            kw_item = QTableWidgetItem(keyword)
            kw_item.setToolTip(f"Frecuencia: {count}")
            self.keywords_table.setItem(row, 0, kw_item)
            
            # Frecuencia
            count_item = QTableWidgetItem(str(count))
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            
            # Barra de progreso visual para frecuencia
            if self.all_keywords:
                max_count = max([c for _, c in self.all_keywords[:50]]) if self.all_keywords else 1
                intensity = min(100, int((count / max_count) * 100)) if max_count > 0 else 0
                count_item.setBackground(QBrush(QColor(40, 40 + intensity, 40)))
            
            self.keywords_table.setItem(row, 1, count_item)
            
            # Documentos relacionados (botón o texto)
            docs_btn = QPushButton(f"📄 Ver {count} documento(s)")
            docs_btn.setStyleSheet("background-color: #0d6efd; padding: 4px 8px;")
            docs_btn.clicked.connect(lambda checked, kw=keyword: self.on_view_documents(kw))
            self.keywords_table.setCellWidget(row, 2, docs_btn)
        
        # Ajustar alturas de fila
        self.keywords_table.resizeRowsToContents()
    
    def load_category_summary(self):
        """Carga y muestra resumen de palabras clave por categoría"""
        try:
            summary = self.indexer.get_keyword_categories_summary()
            
            html = "<table style='width:100%;'>"
            for categoria, keywords in summary.items():
                if keywords:
                    html += f"<tr><td style='padding:4px;'><b>{categoria}</b>: </td>"
                    kw_list = ", ".join([f"{kw} ({count})" for kw, count in keywords[:8]])
                    html += f"<td style='padding:4px;'>{kw_list}</td></tr>"
            
            html += "</table>"
            
            if not summary:
                html = "<p style='color:#aaa;'>No hay suficientes datos para mostrar resumen por categoría.</p>"
            
            self.summary_text.setHtml(html)
            
        except Exception as e:
            self.logger.error(f"Error cargando resumen por categoría: {e}")
            self.summary_text.setHtml(f"<p style='color:red;'>Error: {e}</p>")
    
    def on_view_documents(self, keyword: str):
        """Muestra documentos relacionados con una palabra clave"""
        self.logger.info(f"Mostrando documentos para palabra clave: {keyword}")
        # Emitir señal para que la ventana principal maneje la búsqueda
        self.keyword_selected.emit(keyword)
    
    def on_keyword_double_clicked(self, item: QTableWidgetItem):
        """Maneja doble clic en una palabra clave"""
        row = item.row()
        keyword = self.keywords_table.item(row, 0).text()
        self.on_view_documents(keyword)
    
    def refresh(self):
        """Refresca los datos de la pestaña"""
        self.load_keywords()


class DocumentIndexerGUI(QMainWindow):
    """Ventana principal de la aplicación con todas las funcionalidades"""
    
    def __init__(self):
        super().__init__()
        self.logger = logging.getLogger(f'{__name__}.DocumentIndexerGUI')
        self.logger.info("=== INICIALIZANDO DocumentIndexerGUI v2.1 ===")
        
        try:
            self.indexer = DocumentIndexer()
            self.logger.info("DocumentIndexer inicializado correctamente")
        except Exception as e:
            self.logger.error(f"Error inicializando DocumentIndexer: {e}\n{traceback.format_exc()}")
            raise
        
        self.scan_thread = None
        self.search_worker = None
        self.missing_count = 0
        
        self.logger.debug("Configurando UI...")
        self.setup_ui()
        self.logger.debug("Configurando conexiones...")
        self.setup_connections()
        self.logger.debug("Cargando datos iniciales...")
        self.load_initial_data()
        self.logger.info("=== INICIALIZACIÓN COMPLETADA ===")
    
    def setup_ui(self):
        try:
            self.setWindowTitle("📚 Indexador Inteligente de Documentos con IA v2.1")
            self.setMinimumSize(1400, 850)
            
            # Estilo oscuro mejorado
            self.setStyleSheet("""
                QMainWindow { background-color: #1e1e1e; }
                QWidget { background-color: #1e1e1e; color: #e0e0e0; font-family: 'Segoe UI'; font-size: 10pt; }
                QTableWidget, QTreeView, QListView, QTableView {
                    background-color: #2d2d2d;
                    alternate-background-color: #252525;
                    gridline-color: #3c3c3c;
                    selection-background-color: #0d6efd;
                }
                QHeaderView::section {
                    background-color: #3c3c3c;
                    padding: 6px;
                    border: none;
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
                QPushButton:pressed { background-color: #0a58ca; }
                QGroupBox {
                    border: 1px solid #3c3c3c;
                    border-radius: 8px;
                    margin-top: 10px;
                    padding-top: 10px;
                }
                QGroupBox::title {
                    subcontrol-origin: margin;
                    left: 10px;
                    padding: 0 5px;
                }
                QTabWidget::pane { border: 1px solid #3c3c3c; background-color: #1e1e1e; }
                QTabBar::tab {
                    background-color: #2d2d2d;
                    padding: 8px 16px;
                    margin-right: 2px;
                }
                QTabBar::tab:selected { background-color: #0d6efd; }
                QTabBar::tab:hover { background-color: #3d3d3d; }
                QProgressBar {
                    border: 1px solid #3c3c3c;
                    border-radius: 4px;
                    text-align: center;
                }
                QProgressBar::chunk { background-color: #0d6efd; border-radius: 3px; }
                QScrollBar:vertical {
                    background-color: #2d2d2d;
                    width: 12px;
                    border-radius: 6px;
                }
                QScrollBar::handle:vertical {
                    background-color: #5a5a5a;
                    border-radius: 6px;
                    min-height: 20px;
                }
                QScrollBar::handle:vertical:hover { background-color: #7a7a7a; }
                QMenuBar { background-color: #2d2d2d; }
                QMenuBar::item:selected { background-color: #0d6efd; }
                QMenu { background-color: #2d2d2d; border: 1px solid #3c3c3c; }
                QMenu::item:selected { background-color: #0d6efd; }
                QListWidget::item { padding: 5px; }
                QListWidget::item:selected { background-color: #0d6efd; }
                QTableWidget::item:selected { background-color: #0d6efd; }
            """)
            
            # Menu bar
            self._setup_menubar()
            
            # Toolbar
            self._setup_toolbar()
            
            # Status bar
            self.status_bar = QStatusBar()
            self.setStatusBar(self.status_bar)
            self.status_bar.showMessage("✅ Listo")
            
            # Central widget
            central = QWidget()
            self.setCentralWidget(central)
            main_layout = QVBoxLayout(central)
            main_layout.setContentsMargins(0, 0, 0, 0)
            
            # Splitter principal
            splitter = QSplitter(Qt.Orientation.Horizontal)
            main_layout.addWidget(splitter)
            
            # Panel izquierdo: Prioridades + Categorías
            left_panel = QWidget()
            left_layout = QVBoxLayout(left_panel)
            left_layout.setContentsMargins(5, 5, 5, 5)
            left_layout.setSpacing(10)
            
            # Widget de prioridades
            self.priority_widget = PriorityWidget(self.indexer)
            left_layout.addWidget(self.priority_widget)
            
            # Separador
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setStyleSheet("background-color: #3c3c3c; max-height: 1px;")
            left_layout.addWidget(line)
            
            # Categorías
            categories_title = QLabel("📂 Categorías")
            categories_title.setStyleSheet("font-size: 14px; font-weight: bold; padding: 5px;")
            left_layout.addWidget(categories_title)
            
            self.categories_widget = CategoryStatsWidget(self.indexer)
            left_layout.addWidget(self.categories_widget)
            
            splitter.addWidget(left_panel)
            
            # Panel derecho: Tabs
            self.tab_widget = QTabWidget()
            self.tab_widget.setTabPosition(QTabWidget.TabPosition.North)
            
            # Tab: Documentos
            self.documents_tab = QWidget()
            doc_layout = QVBoxLayout(self.documents_tab)
            
            # Filtros rápidos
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
            # IMPORTANTE: Habilitar ordenamiento en el QTableView
            self.documents_table.setSortingEnabled(True)
            # COMENTA ESTA LÍNEA:
            # self.documents_table.horizontalHeader().sortIndicatorChanged.connect(self.on_sort_indicator_changed)
            self.documents_table.setWordWrap(True)
            doc_layout.addWidget(self.documents_table)
            
            self.tab_widget.addTab(self.documents_tab, "📄 Documentos")
            
            # Tab: Sugerencias IA
            self.suggestions_tab = QWidget()
            suggestions_layout = QVBoxLayout(self.suggestions_tab)
            self.suggestions_text = QTextEdit()
            self.suggestions_text.setReadOnly(True)
            suggestions_layout.addWidget(self.suggestions_text)
            self.tab_widget.addTab(self.suggestions_tab, "💡 Sugerencias IA")
            
            # Tab: Palabras Clave
            self.keywords_tab = KeywordsTab(self.indexer)
            self.keywords_tab.keyword_selected.connect(self.search_by_keyword)
            self.tab_widget.addTab(self.keywords_tab, "🏷️ Palabras Clave")
            
            # Tab: Detalle
            self.detail_tab = QWidget()
            detail_layout = QVBoxLayout(self.detail_tab)
            self.detail_text = QTextEdit()
            self.detail_text.setReadOnly(True)
            detail_layout.addWidget(self.detail_text)
            self.tab_widget.addTab(self.detail_tab, "ℹ️ Detalle")
            
            # Tab: Estadísticas
            self.stats_tab = QWidget()
            stats_layout = QVBoxLayout(self.stats_tab)
            self.stats_text = QTextEdit()
            self.stats_text.setReadOnly(True)
            stats_layout.addWidget(self.stats_text)
            self.tab_widget.addTab(self.stats_tab, "📊 Estadísticas")
            
            splitter.addWidget(self.tab_widget)
            
            # Ajustar proporciones
            splitter.setSizes([350, 1050])
            
            # Modelo de tabla
            self.table_model = DocumentTableModel()
            self.documents_table.setModel(self.table_model)
            
            # Ajustar columnas
            header = self.documents_table.horizontalHeader()
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
            
            # Timer para actualizar estadísticas
            self.refresh_timer = QTimer()
            self.refresh_timer.timeout.connect(self.refresh_stats)
            self.refresh_timer.start(30000)  # Cada 30 segundos
            
            self.logger.info("UI configurada correctamente")
        except Exception as e:
            self.logger.error(f"Error en setup_ui: {e}\n{traceback.format_exc()}")
            raise
    
    def _setup_menubar(self):
        try:
            menubar = self.menuBar()
            
            # Archivo menu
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
            
            # Herramientas menu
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
            
            vacuum_action = QAction("🔧 Optimizar Base de Datos", self)
            vacuum_action.triggered.connect(self.vacuum_database)
            tools_menu.addAction(vacuum_action)
            
            tools_menu.addSeparator()
            
            config_action = QAction("⚙️ Configuración", self)
            config_action.setShortcut("Ctrl+,")
            config_action.triggered.connect(self.show_config_dialog)
            tools_menu.addAction(config_action)
            
            # Ayuda menu
            help_menu = menubar.addMenu("❓ Ayuda")
            
            about_action = QAction("📖 Acerca de", self)
            about_action.setShortcut("F1")
            about_action.triggered.connect(self.show_about)
            help_menu.addAction(about_action)
            
            self.logger.debug("Menubar configurado")
        except Exception as e:
            self.logger.error(f"Error en _setup_menubar: {e}\n{traceback.format_exc()}")
    
    def _setup_toolbar(self):
        try:
            toolbar = QToolBar()
            toolbar.setMovable(False)
            toolbar.setIconSize(QSize(24, 24))
            self.addToolBar(toolbar)
            
            # Barra de búsqueda
            search_label = QLabel("🔍 ")
            toolbar.addWidget(search_label)
            
            self.search_input = QLineEdit()
            self.search_input.setPlaceholderText("Buscar documentos...")
            self.search_input.setMinimumWidth(400)
            toolbar.addWidget(self.search_input)
            
            self.search_btn = QPushButton("Buscar")
            self.search_btn.setShortcut("Ctrl+F")
            toolbar.addWidget(self.search_btn)
            
            toolbar.addSeparator()
            
            self.scan_btn = QPushButton("🔍 Escanear Ahora")
            self.scan_btn.setShortcut("Ctrl+Shift+S")
            toolbar.addWidget(self.scan_btn)
            
            toolbar.addSeparator()
            
            # Botones rápidos
            priority_btn = QPushButton("⭐ Prioridades")
            priority_btn.clicked.connect(self.show_priority_documents)
            # Ejemplo de conexión (ajusta los nombres de tus variables de botones)
            #self.priority_btn.clicked.connect(lambda: self.filter_by_dashboard_stat("prioridades"))
            
            toolbar.addWidget(priority_btn)
            
            income_btn = QPushButton("💰 Ingresos")
            income_btn.clicked.connect(self.show_income_ideas)
            #self.income_btn.clicked.connect(lambda: self.filter_by_dashboard_stat("ingresos"))
            toolbar.addWidget(income_btn)
            
            dates_btn = QPushButton("📅 Fechas")
            dates_btn.clicked.connect(self.show_upcoming_dates)
            toolbar.addWidget(dates_btn)
            
            keywords_btn = QPushButton("🏷️ Palabras Clave")
            keywords_btn.clicked.connect(lambda: self.tab_widget.setCurrentWidget(self.keywords_tab))
            toolbar.addWidget(keywords_btn)
            
            integrity_btn = QPushButton("🔍 Verificar Integridad")
            integrity_btn.clicked.connect(self.show_integrity_dialog)
            toolbar.addWidget(integrity_btn)
            
            toolbar.addSeparator()
            
            # Indicador de integridad
            self.integrity_indicator = QLabel("🔍")
            self.integrity_indicator.setToolTip("Verificando integridad...")
            toolbar.addWidget(self.integrity_indicator)
            
            # Progress bar
            self.progress_bar = QProgressBar()
            self.progress_bar.setVisible(False)
            self.progress_bar.setMaximumWidth(200)
            toolbar.addWidget(self.progress_bar)
            
            self.logger.debug("Toolbar configurada")
        except Exception as e:
            self.logger.error(f"Error en _setup_toolbar: {e}\n{traceback.format_exc()}")
    
    def setup_connections(self):
        try:
            self.search_btn.clicked.connect(self.do_search)
            self.search_input.returnPressed.connect(self.do_search)
            self.scan_btn.clicked.connect(self.start_scan)
            self.categories_widget.category_clicked.connect(self.filter_by_category)
            self.priority_widget.document_selected.connect(self.show_document_by_id)
            self.documents_table.clicked.connect(self.show_document_detail)
            self.filter_combo.currentTextChanged.connect(self.apply_filter)
            self.logger.debug("Conexiones configuradas")
        except Exception as e:
            self.logger.error(f"Error en setup_connections: {e}\n{traceback.format_exc()}")

    def on_sort_indicator_changed(self, logical_index: int, order: Qt.SortOrder):
        """Maneja el cambio en el indicador de ordenamiento del encabezado"""
        self.logger.debug(f"Indicador de orden cambiado - Columna: {logical_index}, Orden: {order}")
        # El modelo ya maneja el ordenamiento, solo actualizamos la barra de estado
        column_name = self.table_model.COLUMNS[logical_index] if logical_index < len(self.table_model.COLUMNS) else f"Columna {logical_index}"
        order_text = "Ascendente" if order == Qt.SortOrder.AscendingOrder else "Descendente"
        self.status_bar.showMessage(f"📊 Ordenando por: {column_name} ({order_text})", 2000)
    
    def load_initial_data(self):
        try:
            self.logger.info("Cargando datos iniciales...")
            self.refresh_documents()
            self.update_stats_tab()
            self.update_suggestions_tab()
            self.check_integrity_background()
            self.status_bar.showMessage("✅ Aplicación lista")
            self.logger.info("Datos iniciales cargados")
        except Exception as e:
            self.logger.error(f"Error en load_initial_data: {e}\n{traceback.format_exc()}")
            self.status_bar.showMessage("❌ Error al cargar datos iniciales")
    
    def refresh_all(self):
        """Refresca todos los datos de la UI"""
        self.logger.debug("Refrescando todos los datos")
        self.refresh_documents()
        self.update_stats_tab()
        self.update_suggestions_tab()
        self.categories_widget.load_stats()
        self.priority_widget.refresh()
        self.keywords_tab.refresh()
    
    def refresh_documents(self):
        try:
            self.logger.debug("Refrescando documentos...")
            
            # Resetear el filtro a "Todos"
            self.filter_combo.setCurrentText("Todos")
            
            recent = self.indexer.get_recent_documents(100)
            # El modelo aplicará el ordenamiento automáticamente
            self.table_model.update_documents(recent)
            self.status_bar.showMessage(f"📄 Mostrando {len(recent)} documentos recientes")
            self.logger.debug(f"Documentos refrescados: {len(recent)}")
        except Exception as e:
            self.logger.error(f"Error en refresh_documents: {e}\n{traceback.format_exc()}")
            self.status_bar.showMessage("❌ Error al refrescar documentos")
    
    def refresh_stats(self):
        try:
            self.logger.debug("Refrescando estadísticas (timer)")
            self.update_stats_tab()
            self.update_suggestions_tab()
            self.categories_widget.load_stats()
            self.priority_widget.refresh()
            self.keywords_tab.refresh()
            self.check_integrity_background()
        except Exception as e:
            self.logger.error(f"Error en refresh_stats: {e}\n{traceback.format_exc()}")
    
    def update_suggestions_tab(self):
        try:
            self.logger.debug("Actualizando pestaña de sugerencias")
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
                    <li>💰 Ideas con potencial de ingresos: <b>{suggestions.get('ideas_con_ingresos', 0)}</b></li>
                    <li>📅 Documentos con fechas importantes: <b>{suggestions.get('documentos_con_fecha', 0)}</b></li>
                    <li>🔴 Alta prioridad para revisar: <b>{suggestions.get('alta_prioridad', 0)}</b></li>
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
                    <p>Usa el botón <b>🔍 Verificar Integridad</b> en la barra de herramientas para gestionarlos.</p>
                </div>
                """
            
            self.suggestions_text.setHtml(html)
            self.logger.debug("Sugerencias actualizadas")
        except Exception as e:
            self.logger.error(f"Error en update_suggestions_tab: {e}\n{traceback.format_exc()}")
            self.suggestions_text.setHtml("<p style='color:red'>Error al cargar sugerencias</p>")
    
    def apply_filter(self, filter_text: str):
        try:
            self.logger.info(f"Aplicando filtro: {filter_text}")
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
            self.logger.debug(f"Filtro aplicado: {len(docs)} documentos")
        except Exception as e:
            self.logger.error(f"Error en apply_filter: {e}\n{traceback.format_exc()}")
    
    def do_search(self):
        try:
            query = self.search_input.text().strip()
            if not query:
                self.logger.warning("Búsqueda vacía ignorada")
                return
            
            self.logger.info(f"Realizando búsqueda: '{query}'")
            self.status_bar.showMessage(f"🔍 Buscando: {query}...")
            self.search_btn.setEnabled(False)
            
            self.search_worker = SearchWorker(self.indexer, query)
            self.search_worker.results.connect(self.on_search_results)
            self.search_worker.start()
        except Exception as e:
            self.logger.error(f"Error en do_search: {e}\n{traceback.format_exc()}")
            self.search_btn.setEnabled(True)

    
    
    def on_search_results(self, results: List[Dict]):
        try:
            self.logger.info(f"Resultados de búsqueda: {len(results)} documentos")
            self.table_model.update_documents(results)
            self.status_bar.showMessage(f"✅ Encontrados {len(results)} documentos")
            self.search_btn.setEnabled(True)
            self.tab_widget.setCurrentIndex(0)
            self.search_worker = None
        except Exception as e:
            self.logger.error(f"Error en on_search_results: {e}\n{traceback.format_exc()}")
            self.search_btn.setEnabled(True)
    
    def search_by_keyword(self, keyword: str):
        """Busca documentos por palabra clave y actualiza la vista"""
        self.logger.info(f"Iniciando búsqueda por etiqueta: {keyword}")
        
        try:
            # Verificación dinámica para evitar el AttributeError
            if hasattr(self.indexer, 'get_documents_by_keyword'):
                docs = self.indexer.get_documents_by_keyword(keyword)
            else:
                self.logger.warning("Backend no actualizado. Usando búsqueda general.")
                docs = self.indexer.search(keyword) # Usa el FTS5 que ya tienes
            
            if docs:
                self.table_model.update_documents(docs)
                self.tab_widget.setCurrentIndex(0) # Salta a la pestaña de resultados
                self.status_bar.showMessage(f"Resultados para: {keyword} ({len(docs)} encontrados)")
            else:
                QMessageBox.information(self, "Sin coincidencias", f"No se hallaron documentos con la etiqueta: {keyword}")
                
        except Exception as e:
            self.logger.error(f"Fallo en la búsqueda visual: {e}")

    def filter_dashboard_action(self, filter_type: str):
        """Maneja los clics de los botones del dashboard"""
        self.logger.info(f"Filtrando dashboard por: {filter_type}")
        docs = []
        message = ""

        if filter_type == "prioridades":
            docs = self.indexer.get_high_priority_documents()
            message = "🔥 Mostrando documentos de Alta Prioridad"
        elif filter_type == "ingresos":
            docs = self.indexer.get_revenue_documents()
            message = "💰 Mostrando documentos con Potencial de Ingresos"

        if docs:
            # 1. Actualizar la tabla
            self.table_model.update_documents(docs)
            # 2. Cambiar a la pestaña de Documentos (usualmente índice 0)
            self.tab_widget.setCurrentIndex(0)
            # 3. Informar al usuario
            self.status_bar.showMessage(f"{message} ({len(docs)} encontrados)")
        else:
            QMessageBox.information(self, "Sin resultados", f"No se encontraron documentos para: {filter_type}")
    
    def filter_by_category(self, category_name: str):
        """
        Se activa al hacer clic en una categoría del dashboard.
        Filtra la tabla y salta a la pestaña de Documentos.
        """
        self.logger.info(f"Navegando a categoría: {category_name}")
        
        try:
            # 1. Obtener los documentos del indexer
            if hasattr(self.indexer, 'get_documents_by_category'):
                docs = self.indexer.get_documents_by_category(category_name)
            else:
                # Fallback usando búsqueda general si no has actualizado indexer.py
                docs = self.indexer.search(f"categoria:{category_name}") 

            # 2. Actualizar el modelo de la tabla
            if docs:
                self.table_model.update_documents(docs)
                
                # 3. UI Feedback: Cambiar a la pestaña de "Documentos" (índice 0 usualmente)
                self.tab_widget.setCurrentIndex(0) 
                
                # 4. Actualizar barra de estado y limpiar filtros visuales
                self.status_bar.showMessage(f"📂 Filtrado por categoría: {category_name}")
                self.filter_combo.setCurrentText("Todos") # Resetear combo de filtro si existe
            else:
                QMessageBox.information(self, "Aviso", f"No hay documentos en la categoría: {category_name}")
                
        except Exception as e:
            self.logger.error(f"Error al navegar por categoría: {e}")
    
    def show_priority_documents(self):
        """Filtra por alta prioridad y salta a la pestaña de documentos"""
        self.logger.info("Filtrando documentos por Alta Prioridad")
        try:
            # 1. Obtener datos del indexer (Prioridad >= 7)
            if hasattr(self.indexer, 'get_high_priority_documents'):
                docs = self.indexer.get_high_priority_documents()
            else:
                # Fallback si aún no has actualizado indexer.py
                docs = self.indexer.search("prioridad >= 7") 
            
            if docs:
                self.table_model.update_documents(docs)
                self.tab_widget.setCurrentIndex(0)  # Salta a pestaña 'Documentos'
                self.status_bar.showMessage(f"🔥 Mostrando {len(docs)} documentos de alta prioridad")
            else:
                QMessageBox.information(self, "Información", "No se encontraron documentos con prioridad alta (>= 7).")
        except Exception as e:
            self.logger.error(f"Error al mostrar prioridades: {e}")
    
    def show_income_ideas(self):
        """Filtra por potencial de ingresos y salta a la pestaña de documentos"""
        self.logger.info("Filtrando documentos por Potencial de Ingresos")
        try:
            # 1. Obtener datos del indexer
            if hasattr(self.indexer, 'get_revenue_documents'):
                docs = self.indexer.get_revenue_documents()
            else:
                # Fallback si aún no has actualizado indexer.py
                docs = self.indexer.search("ingresos:si")

            if docs:
                self.table_model.update_documents(docs)
                self.tab_widget.setCurrentIndex(0)  # Salta a pestaña 'Documentos'
                self.status_bar.showMessage(f"💰 Mostrando {len(docs)} documentos con potencial de ingresos")
            else:
                QMessageBox.information(self, "Información", "No se encontraron documentos marcados con potencial de ingresos.")
        except Exception as e:
            self.logger.error(f"Error al mostrar ingresos: {e}")
    
    def show_upcoming_dates(self):
        """Muestra el diálogo completo de documentos organizados por fechas próximas y pasadas"""
        self.logger.info("Abriendo panel de fechas importantes")
        
        try:
            dialog = DateDocumentsDialog(self.indexer, self)
            dialog.document_selected.connect(self.show_document_by_id)
            dialog.exec()
        except Exception as e:
            self.logger.error(f"Error abriendo panel de fechas: {e}\n{traceback.format_exc()}")
            QMessageBox.critical(self, "Error", f"No se pudo abrir el panel de fechas:\n{e}")

    def on_scan_progress(self, current, total):
        """Actualiza progreso del escaneo"""
        if hasattr(self, 'progress_dialog') and self.progress_dialog:
            self.progress_dialog.setMaximum(total)
            self.progress_dialog.setValue(current)
            self.progress_dialog.setLabelText(f"Procesando archivos...\n{current} de {total}")
        
        # También actualizar barra de estado
        self.status_bar.showMessage(f"🔍 Escaneando: {current}/{total} archivos...")
    
    def start_scan(self):
        try:
            self.logger.info("Iniciando escaneo manual")
            self.scan_btn.setEnabled(False)
            
            # Crear diálogo de progreso
            self.progress_dialog = QProgressDialog("Preparando escaneo...", "Cancelar", 0, 0, self)
            self.progress_dialog.setWindowTitle("Escaneando Documentos")
            self.progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
            self.progress_dialog.setMinimumDuration(0)
            self.progress_dialog.setAutoClose(False)
            self.progress_dialog.canceled.connect(self.cancel_scan)
            self.progress_dialog.show()
            
            # IMPORTANTE: force_reindex=False para escaneo normal
            self.scan_thread = ScanThread(self.indexer, force_reindex=False)
            self.scan_thread.progress.connect(self.on_scan_progress)
            self.scan_thread.current_file.connect(self.on_scan_current_file)
            self.scan_thread.finished.connect(self.on_scan_finished)
            self.scan_thread.error.connect(self.on_scan_error)
            self.scan_thread.start()
            
        except Exception as e:
            self.logger.error(f"Error en start_scan: {e}")
            self.scan_btn.setEnabled(True)
    
    def on_scan_finished(self, result: dict):
        try:
            self.logger.info(f"Escaneo finalizado: {result}")
            self.progress_bar.setVisible(False)
            self.scan_btn.setEnabled(True)
            
            if result and result.get("success"):
                self.status_bar.showMessage(f"✅ Escaneo completado: {result.get('archivos_procesados', 0)} documentos indexados")
                self.refresh_all()
            else:
                self.status_bar.showMessage("⚠️ Escaneo completado con advertencias")
            
            QMessageBox.information(self, "Escaneo Completado", 
                f"📄 Archivos procesados: {result.get('archivos_procesados', 0)}\n"
                f"❌ Archivos fallidos: {result.get('archivos_fallidos', 0)}\n"
                f"⏱️ Tiempo: {result.get('tiempo_segundos', 0):.1f} segundos")
        except Exception as e:
            self.logger.error(f"Error en on_scan_finished: {e}\n{traceback.format_exc()}")
            self.progress_bar.setVisible(False)
            self.scan_btn.setEnabled(True)
    
    def on_scan_error(self, error: str):
        try:
            self.logger.error(f"Error en escaneo: {error}")
            self.progress_bar.setVisible(False)
            self.scan_btn.setEnabled(True)
            QMessageBox.critical(self, "Error de Escaneo", error)
        except Exception as e:
            self.logger.error(f"Error en on_scan_error: {e}\n{traceback.format_exc()}")
    
    def show_document_detail(self, index: QModelIndex):
        try:
            if index.row() < len(self.table_model.documents):
                doc = self.table_model.documents[index.row()]
                doc_id = doc.get('id')
                self.logger.info(f"Mostrando detalle del documento id={doc_id}")
                self.show_document_by_id(doc_id)
        except Exception as e:
            self.logger.error(f"Error en show_document_detail: {e}\n{traceback.format_exc()}")
    
    def show_document_by_id(self, doc_id: int):
        try:
            self.logger.info(f"Mostrando documento id={doc_id}")
            doc = self.indexer.db.get_documento(doc_id)
            if not doc:
                self.logger.warning(f"Documento {doc_id} no encontrado")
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
            
            # Verificar si el archivo existe físicamente
            file_exists = Path(doc.get('ruta', '')).exists()
            existencia_icon = "✅" if file_exists else "❌"
            existencia_text = "Existe" if file_exists else "NO EXISTE (faltante)"
            existencia_color = "#27ae60" if file_exists else "#e74c3c"
            
            html = f"""
            <h2>📄 {doc.get('nombre', '')}</h2>
            
            <table style="width:100%; border-collapse: collapse;">
                <tr style="background-color:#2d2d2d;">
                    <td style="padding:8px;"><b>Ruta:</b></td>
                    <td style="padding:8px;">{doc.get('ruta', '')} {existencia_icon}</td>
                </tr>
                <tr style="background-color:#2d2d2d;">
                    <td style="padding:8px;"><b>Categoría:</b></td>
                    <td style="padding:8px;">{doc.get('categoria', 'sin_clasificar')}</td>
                </tr>
                <tr style="background-color:#2d2d2d;">
                    <td style="padding:8px;"><b>Prioridad:</b></td>
                    <td style="padding:8px;">{prioridad_text} ({prioridad}/10)</td>
                </tr>
                <tr style="background-color:#2d2d2d;">
                    <td style="padding:8px;"><b>Confianza IA:</b></td>
                    <td style="padding:8px;">{doc.get('confianza', 0)*100:.1f}%</td>
                </tr>
                <tr style="background-color:#2d2d2d;">
                    <td style="padding:8px;"><b>Modificado:</b></td>
                    <td style="padding:8px;">{doc.get('fecha_modificacion', '')}</td>
                </tr>
                <tr style="background-color:#2d2d2d;">
                    <td style="padding:8px;"><b>Accesos:</b></td>
                    <td style="padding:8px;">{doc.get('veces_accedido', 0)}</td>
                </tr>
                <tr style="background-color:#2d2d2d;">
                    <td style="padding:8px;"><b>Estado físico:</b></td>
                    <td style="padding:8px; color: {existencia_color};"><b>{existencia_text}</b></td>
                </tr>
            </table>
            """
            
            if not file_exists:
                html += """
                <div style="background-color:#856404; border-radius:8px; padding:15px; margin-top:15px;">
                    <h3>⚠️ Documento Faltante</h3>
                    <p>Este documento no existe en la ubicación especificada.</p>
                    <p>Usa el <b>Verificador de Integridad</b> (Ctrl+I) para recuperarlo desde la papelera o actualizar su ruta.</p>
                </div>
                """
            
            if sugerencias:
                html += """
                <div style="background-color:#2d2d2d; border-radius:8px; padding:15px; margin-top:15px;">
                    <h3>🤖 Sugerencias de IA</h3>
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
            
            <h3>📄 Vista previa (primeros 1000 caracteres)</h3>
            <pre style="background-color:#2d2d2d; padding:15px; border-radius:8px; overflow-x:auto;">{doc.get('texto_extraido', '')[:1000]}</pre>
            """
            
            self.detail_text.setHtml(html)
            self.tab_widget.setCurrentIndex(3)  # Cambiar a pestaña de detalle
            self.logger.debug(f"Detalle del documento {doc_id} mostrado")
        except Exception as e:
            self.logger.error(f"Error en show_document_by_id: {e}\n{traceback.format_exc()}")
    
    def update_stats_tab(self):
        try:
            self.logger.debug("Actualizando pestaña de estadísticas")
            stats = self.indexer.get_stats()
            categories = self.indexer.config.get("categories", {})
            general = stats.get('general', {})
            missing_count = stats.get('documentos_faltantes', 0)
            
            html = f"""
            <h2>📊 Estadísticas Generales</h2>
            <div style="background-color:#2d2d2d; border-radius:8px; padding:15px; margin-bottom:15px;">
                <table style="width:100%">
            """
            
            html += f"""
                <tr><td style="padding:5px;"><b>📄 Total documentos:</b></td><td style="padding:5px;">{general.get('total_documentos', 0)}</td></tr>
                <tr><td style="padding:5px;"><b>🏷️ Categorías:</b></td><td style="padding:5px;">{general.get('total_categorias', 0)}</td></tr>
                <tr><td style="padding:5px;"><b>💾 Espacio total:</b></td><td style="padding:5px;">{general.get('bytes_totales', 0) / (1024*1024):.1f} MB</td></tr>
                <tr><td style="padding:5px;"><b>🎯 Confianza promedio:</b></td><td style="padding:5px;">{general.get('confianza_promedio', 0)*100:.1f}%</td></tr>
                <tr><td style="padding:5px;"><b>💰 Ideas con ingresos:</b></td><td style="padding:5px;">{general.get('total_ideas_ingresos', 0)}</td></tr>
                <tr><td style="padding:5px;"><b>⭐ Documentos prioritarios:</b></td><td style="padding:5px;">{general.get('documentos_prioritarios', 0)}</td></tr>
                <tr><td style="padding:5px;"><b>📅 Recientes (7d):</b></td><td style="padding:5px;">{stats.get('recientes', 0)}</td></tr>
                <tr><td style="padding:5px;"><b>🆕 No accedidos:</b></td><td style="padding:5px;">{stats.get('no_accedidos', 0)}</td></tr>
                <tr style="background-color:#3c2c2c;">
                    <td style="padding:5px;"><b>⚠️ Documentos faltantes:</b></td>
                    <td style="padding:5px; color:#e74c3c;"><b>{missing_count}</b></td>
                </tr>
            </table></div>
            """
            
            if missing_count > 0:
                html += """
                <div style="background-color:#856404; border-radius:8px; padding:15px; margin-bottom:15px;">
                    <h3>⚠️ Acción Recomendada</h3>
                    <p>Hay documentos que no existen físicamente. Usa <b>Verificar Integridad</b> (Ctrl+I) para gestionarlos.</p>
                </div>
                """
            
            # Mostrar top palabras clave en estadísticas
            top_keywords = self.indexer.get_keywords_statistics(limit=20, min_occurrence=2)
            if top_keywords:
                html += """
                <h2>🏷️ Top Palabras Clave</h2>
                <div style="background-color:#2d2d2d; border-radius:8px; padding:15px; margin-bottom:15px;">
                    <table style="width:100%">
                """
                for keyword, count in top_keywords[:15]:
                    html += f"""
                    <tr>
                        <td style="padding:4px;"><b>{keyword}</b></td>
                        <td style="padding:4px; text-align:center;">{count}</td>
                        <td style="padding:4px;">
                            <div style="background-color:#0d6efd; height:8px; border-radius:4px; width:{min(100, count * 3)}px;"></div>
                        </td>
                    </tr>
                    """
                html += """
                    </table>
                </div>
                """
            
            html += "<h2>📂 Por Categoría</h2>"
            for cat_id, data in stats.get('por_categoria', {}).items():
                cat_name = categories.get(cat_id, {}).get('nombre', cat_id)
                color = categories.get(cat_id, {}).get('color', '#808080')
                html += f"""
                <div style="background-color:#2d2d2d; border-radius:8px; padding:10px; margin-bottom:8px; border-left: 4px solid {color};">
                    <b>{cat_name}</b><br>
                    📄 {data.get('total', 0)} documentos | 💾 {data.get('bytes', 0) / (1024*1024):.1f} MB
                    {f' | 💰 {data.get("ideas_ingresos", 0)} ideas con ingresos' if data.get('ideas_ingresos', 0) > 0 else ''}
                </div>
                """
            
            self.stats_text.setHtml(html)
            self.logger.debug("Estadísticas actualizadas")
        except Exception as e:
            self.logger.error(f"Error en update_stats_tab: {e}\n{traceback.format_exc()}")
            self.stats_text.setHtml("<p style='color:red'>Error al cargar estadísticas</p>")
    
    def show_scan_dialog(self):
        try:
            self.logger.info("Mostrando diálogo de escaneo")
            directory = QFileDialog.getExistingDirectory(self, "Seleccionar directorio para escanear")
            if directory:
                self.logger.info(f"Directorio seleccionado: {directory}")
                self.scan_thread = ScanThread(self.indexer, directory)
                self.scan_thread.finished.connect(self.on_scan_finished)
                self.scan_thread.error.connect(self.on_scan_error)
                self.scan_thread.start()
                self.progress_bar.setVisible(True)
                self.progress_bar.setRange(0, 0)
        except Exception as e:
            self.logger.error(f"Error en show_scan_dialog: {e}\n{traceback.format_exc()}")
    
    def export_documents(self):
        try:
            self.logger.info("Exportando documentos a JSON")
            filepath, _ = QFileDialog.getSaveFileName(
                self, "Exportar Documentos", 
                f"documentos_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                "JSON Files (*.json)"
            )
            if filepath:
                count = self.indexer.export_to_json(filepath)
                self.logger.info(f"Exportados {count} documentos a {filepath}")
                QMessageBox.information(self, "Exportación Completada", f"✅ Se exportaron {count} documentos")
        except Exception as e:
            self.logger.error(f"Error en export_documents: {e}\n{traceback.format_exc()}")
            QMessageBox.critical(self, "Error", f"Error al exportar: {e}")
    
    def check_integrity_background(self):
        """Verifica integridad en segundo plano y actualiza indicador"""
        try:
            self.logger.debug("Verificando integridad en segundo plano")
            missing = self.indexer.get_missing_documents()
            self.missing_count = len(missing)
            
            if self.missing_count > 0:
                self.integrity_indicator.setText(f"⚠️ {self.missing_count}")
                self.integrity_indicator.setToolTip(f"{self.missing_count} documentos faltantes. Haz clic en 'Verificar Integridad'")
                self.integrity_indicator.setStyleSheet("color: #e74c3c; font-weight: bold;")
                self.status_bar.showMessage(f"⚠️ {self.missing_count} documentos faltantes encontrados", 5000)
            else:
                self.integrity_indicator.setText("✅")
                self.integrity_indicator.setToolTip("Todos los documentos están presentes")
                self.integrity_indicator.setStyleSheet("color: #27ae60;")
        except Exception as e:
            self.logger.error(f"Error en check_integrity_background: {e}")
    
    def show_integrity_dialog(self):
        """Muestra el diálogo de verificación de integridad"""
        self.logger.info("Abriendo diálogo de integridad")
        dialog = IntegrityDialog(self.indexer, self)
        dialog.exec()
        self.refresh_all()
    
    def cleanup_orphaned(self):
        """Limpia referencias huérfanas (legacy)"""
        try:
            self.logger.info("Limpiando referencias huérfanas")
            reply = QMessageBox.question(self, "Limpiar Referencias", 
                "🗑️ ¿Eliminar referencias a archivos que ya no existen?\n\n"
                "Nota: Para más opciones (recuperación desde papelera), usa 'Verificar Integridad'.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            
            if reply == QMessageBox.StandardButton.Yes:
                count = self.indexer.cleanup_orphaned()
                self.logger.info(f"Eliminadas {count} referencias huérfanas")
                QMessageBox.information(self, "Limpieza Completada", f"🧹 Se eliminaron {count} referencias")
                self.refresh_all()
        except Exception as e:
            self.logger.error(f"Error en cleanup_orphaned: {e}\n{traceback.format_exc()}")
            QMessageBox.critical(self, "Error", f"Error al limpiar: {e}")
    
    def vacuum_database(self):
        """Optimiza la base de datos"""
        try:
            self.logger.info("Optimizando base de datos")
            reply = QMessageBox.question(self, "Optimizar Base de Datos",
                "🔧 ¿Optimizar la base de datos?\n\n"
                "Esto compactará la base de datos y mejorará el rendimiento.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            
            if reply == QMessageBox.StandardButton.Yes:
                self.status_bar.showMessage("🔧 Optimizando base de datos...")
                success = self.indexer.vacuum_database()
                if success:
                    QMessageBox.information(self, "Optimización", "✅ Base de datos optimizada correctamente")
                    self.status_bar.showMessage("✅ Base de datos optimizada")
                else:
                    QMessageBox.warning(self, "Optimización", "⚠️ La optimización no se completó correctamente")
                    self.status_bar.showMessage("⚠️ Error en optimización")
        except Exception as e:
            self.logger.error(f"Error en vacuum_database: {e}\n{traceback.format_exc()}")
            QMessageBox.critical(self, "Error", f"Error al optimizar: {e}")
    
    def show_reclassify_dialog(self):
        try:
            self.logger.info("Mostrando diálogo de reclasificación")
            dialog = QDialog(self)
            dialog.setWindowTitle("🔄 Reclasificar Documentos")
            dialog.setMinimumWidth(600)
            dialog.setMinimumHeight(400)
            
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel("Selecciona documentos para reclasificar:"))
            
            list_widget = QListWidget()
            cursor = self.indexer.db._get_conn().execute("""
                SELECT id, nombre, categoria, confianza 
                FROM documentos 
                WHERE categoria = 'sin_clasificar' OR confianza < 0.7
                ORDER BY confianza ASC
                LIMIT 100
            """)
            
            for row in cursor.fetchall():
                item = QListWidgetItem(f"{row['nombre'][:60]} (confianza: {row['confianza']*100:.0f}%) - {row['categoria']}")
                item.setData(Qt.ItemDataRole.UserRole, row['id'])
                list_widget.addItem(item)
            
            layout.addWidget(list_widget)
            
            buttons_layout = QHBoxLayout()
            reclassify_btn = QPushButton("🔄 Reclasificar Seleccionados")
            cancel_btn = QPushButton("❌ Cancelar")
            buttons_layout.addWidget(reclassify_btn)
            buttons_layout.addWidget(cancel_btn)
            layout.addLayout(buttons_layout)
            
            def do_reclassify():
                try:
                    count = 0
                    for item in list_widget.selectedItems():
                        doc_id = item.data(Qt.ItemDataRole.UserRole)
                        result = self.indexer.reclassify_document(doc_id)
                        if result:
                            count += 1
                            new_cat = result.get('categoria', 'desconocida')
                            item.setText(f"{item.text()} → {new_cat}")
                    
                    self.logger.info(f"Reclasificados {count} documentos")
                    QMessageBox.information(dialog, "Reclasificación", f"✅ Se reclasificaron {count} documentos")
                    self.refresh_all()
                    dialog.accept()
                except Exception as e:
                    self.logger.error(f"Error en do_reclassify: {e}\n{traceback.format_exc()}")
                    QMessageBox.critical(dialog, "Error", f"Error al reclasificar: {e}")
            
            reclassify_btn.clicked.connect(do_reclassify)
            cancel_btn.clicked.connect(dialog.reject)
            dialog.exec()
        except Exception as e:
            self.logger.error(f"Error en show_reclassify_dialog: {e}\n{traceback.format_exc()}")
            QMessageBox.critical(self, "Error", f"Error: {e}")
    
    def show_config_dialog(self):
        """Muestra el diálogo de configuración"""
        try:
            self.logger.info("Mostrando diálogo de configuración")
            dialog = QDialog(self)
            dialog.setWindowTitle("⚙️ Configuración")
            dialog.setMinimumWidth(650)
            dialog.setMinimumHeight(500)
            
            layout = QVBoxLayout(dialog)
            tabs = QTabWidget()
            layout.addWidget(tabs)
            
            # Tab: IA
            ia_tab = QWidget()
            ia_layout = QFormLayout(ia_tab)
            ia_layout.setSpacing(10)
            
            api_key_input = QLineEdit()
            api_key_input.setText(self.indexer.config.get("deepseek.api_key", ""))
            api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
            api_key_input.setMinimumWidth(400)
            ia_layout.addRow("🔑 API Key:", api_key_input)
            
            model_input = QLineEdit()
            model_input.setText(self.indexer.config.get("deepseek.model", "deepseek-chat"))
            ia_layout.addRow("🤖 Modelo:", model_input)
            
            tabs.addTab(ia_tab, "IA")
            
            # Tab: Directorios
            dirs_tab = QWidget()
            dirs_layout = QVBoxLayout(dirs_tab)
            
            dirs_list = QListWidget()
            for d in self.indexer.config.get("scan_directories", []):
                dirs_list.addItem(d)
            dirs_layout.addWidget(dirs_list)
            
            dirs_buttons = QHBoxLayout()
            add_dir_btn = QPushButton("➕ Añadir")
            remove_dir_btn = QPushButton("➖ Eliminar")
            dirs_buttons.addWidget(add_dir_btn)
            dirs_buttons.addWidget(remove_dir_btn)
            dirs_layout.addLayout(dirs_buttons)
            
            def add_directory():
                directory = QFileDialog.getExistingDirectory(dialog, "Añadir directorio")
                if directory:
                    dirs_list.addItem(directory)
                    self.logger.info(f"Directorio añadido a configuración: {directory}")
            
            def remove_directory():
                for item in dirs_list.selectedItems():
                    dirs_list.takeItem(dirs_list.row(item))
                    self.logger.info("Directorio eliminado de configuración")
            
            add_dir_btn.clicked.connect(add_directory)
            remove_dir_btn.clicked.connect(remove_directory)
            
            tabs.addTab(dirs_tab, "📁 Directorios")
            
            # Tab: Integridad
            integrity_tab = QWidget()
            integrity_layout = QFormLayout(integrity_tab)
            
            auto_check = QCheckBox("Verificar integridad automáticamente al iniciar")
            auto_check.setChecked(self.indexer.config.get("integrity.auto_check", True))
            integrity_layout.addRow("", auto_check)
            
            auto_recover = QCheckBox("Intentar recuperar automáticamente documentos faltantes")
            auto_recover.setChecked(self.indexer.config.get("integrity.auto_recover", False))
            integrity_layout.addRow("", auto_recover)
            
            tabs.addTab(integrity_tab, "🔍 Integridad")
            
            # Botones
            buttons_layout = QHBoxLayout()
            save_btn = QPushButton("💾 Guardar")
            cancel_btn = QPushButton("❌ Cancelar")
            buttons_layout.addWidget(save_btn)
            buttons_layout.addWidget(cancel_btn)
            layout.addLayout(buttons_layout)
            
            def save_config():
                try:
                    self.indexer.config.set("deepseek.api_key", api_key_input.text())
                    self.indexer.config.set("deepseek.model", model_input.text())
                    
                    directories = [dirs_list.item(i).text() for i in range(dirs_list.count())]
                    self.indexer.config.data["scan_directories"] = directories
                    
                    if not hasattr(self.indexer.config.data, 'integrity'):
                        self.indexer.config.data['integrity'] = {}
                    self.indexer.config.data['integrity']['auto_check'] = auto_check.isChecked()
                    self.indexer.config.data['integrity']['auto_recover'] = auto_recover.isChecked()
                    
                    self.indexer.config.save()
                    
                    self.logger.info("Configuración guardada")
                    QMessageBox.information(dialog, "Configuración", "✅ Configuración guardada")
                    dialog.accept()
                except Exception as e:
                    self.logger.error(f"Error guardando configuración: {e}\n{traceback.format_exc()}")
                    QMessageBox.critical(dialog, "Error", f"Error al guardar: {e}")
            
            save_btn.clicked.connect(save_config)
            cancel_btn.clicked.connect(dialog.reject)
            
            dialog.exec()
        except Exception as e:
            self.logger.error(f"Error en show_config_dialog: {e}\n{traceback.format_exc()}")
            QMessageBox.critical(self, "Error", f"Error: {e}")
    
    def show_about(self):
        QMessageBox.about(self, "Acerca de Indexador Inteligente",
            """
            <h2>📚 Indexador Inteligente de Documentos</h2>
            <p><b>Versión 2.1.0</b></p>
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
            <br>
            <p><b>🛠️ Tecnologías:</b></p>
            <ul>
                <li>Python 3.10+</li>
                <li>PyQt6</li>
                <li>DeepSeek API</li>
                <li>SQLite + FTS5</li>
            </ul>
            """
        )

    def cancel_scan(self):
        """Detiene el proceso de escaneo en curso"""
        self.logger.info("Solicitud de cancelación de escaneo recibida")
        
        if hasattr(self, 'indexer') and self.indexer:
            # Si tu indexador tiene un método stop o flag de parada
            # La mayoría de los indexadores usan un threading.Event o similar
            self.indexer.stop_scan = True 
            
        self.status_bar.showMessage("🛑 Escaneo cancelado por el usuario")
        
        # Opcional: Mostrar un mensaje de confirmación
        QMessageBox.warning(self, "Escaneo", "El proceso de escaneo se está deteniendo...")

        #---------------------------------------
    
class DateDocumentsDialog(QDialog):
    """Diálogo para mostrar documentos organizados por fechas pasadas y futuras"""
    
    document_selected = pyqtSignal(int)
    
    def __init__(self, indexer: DocumentIndexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.logger = logging.getLogger(f'{__name__}.DateDocumentsDialog')
        self.setup_ui()
        self.load_documents()
    
    def setup_ui(self):
        self.setWindowTitle("📅 Documentos por Fechas Importantes")
        self.setMinimumSize(1000, 700)
        
        layout = QVBoxLayout(self)
        
        # Título
        title = QLabel("📅 Calendario Inteligente de Documentos")
        title.setStyleSheet("font-size: 18px; font-weight: bold; padding: 10px;")
        layout.addWidget(title)
        
        # Resumen
        self.summary_frame = QFrame()
        self.summary_frame.setStyleSheet("background-color: #2d2d2d; border-radius: 8px; padding: 10px;")
        summary_layout = QHBoxLayout(self.summary_frame)
        self.summary_label = QLabel("Cargando...")
        self.summary_label.setStyleSheet("font-size: 12px;")
        summary_layout.addWidget(self.summary_label)
        layout.addWidget(self.summary_frame)
        
        # Tab widgets para separar futuras y pasadas
        self.date_tabs = QTabWidget()
        
        # Tab: Fechas Próximas (Futuro)
        self.upcoming_tab = QWidget()
        upcoming_layout = QVBoxLayout(self.upcoming_tab)
        
        # Información de próximas fechas
        upcoming_info = QLabel("⏰ Documentos con fechas próximas que requieren atención")
        upcoming_info.setStyleSheet("color: #ffc107; padding: 5px;")
        upcoming_layout.addWidget(upcoming_info)
        
        # Tabla de fechas próximas
        self.upcoming_table = QTableWidget()
        self.upcoming_table.setColumnCount(6)
        self.upcoming_table.setHorizontalHeaderLabels(["Prioridad", "Documento", "Categoría", "Fecha", "Días", "Acciones"])
        self.upcoming_table.setAlternatingRowColors(True)
        self.upcoming_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.upcoming_table.itemDoubleClicked.connect(lambda item: self.on_document_clicked(item, 'upcoming'))
        upcoming_layout.addWidget(self.upcoming_table)
        
        # Botones para fechas próximas
        upcoming_buttons = QHBoxLayout()
        mark_reviewed_btn = QPushButton("✅ Marcar como Revisado")
        mark_reviewed_btn.clicked.connect(lambda: self.mark_selected_as_reviewed('upcoming'))
        postpone_btn = QPushButton("⏰ Posponer 7 días")
        postpone_btn.clicked.connect(lambda: self.postpone_selected('upcoming'))
        export_upcoming_btn = QPushButton("📤 Exportar Lista")
        export_upcoming_btn.clicked.connect(lambda: self.export_date_list('upcoming'))
        
        upcoming_buttons.addWidget(mark_reviewed_btn)
        upcoming_buttons.addWidget(postpone_btn)
        upcoming_buttons.addWidget(export_upcoming_btn)
        upcoming_buttons.addStretch()
        upcoming_layout.addLayout(upcoming_buttons)
        
        # Tab: Fechas Pasadas (Histórico)
        self.past_tab = QWidget()
        past_layout = QVBoxLayout(self.past_tab)
        
        past_info = QLabel("📜 Documentos con fechas que ya pasaron - Revisar si requieren acción")
        past_info.setStyleSheet("color: #dc3545; padding: 5px;")
        past_layout.addWidget(past_info)
        
        # Tabla de fechas pasadas
        self.past_table = QTableWidget()
        self.past_table.setColumnCount(6)
        self.past_table.setHorizontalHeaderLabels(["Prioridad", "Documento", "Categoría", "Fecha", "Días", "Acciones"])
        self.past_table.setAlternatingRowColors(True)
        self.past_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.past_table.itemDoubleClicked.connect(lambda item: self.on_document_clicked(item, 'past'))
        past_layout.addWidget(self.past_table)
        
        # Botones para fechas pasadas
        past_buttons = QHBoxLayout()
        archive_btn = QPushButton("📦 Archivar/Resolver")
        archive_btn.clicked.connect(lambda: self.archive_selected())
        update_date_btn = QPushButton("📅 Actualizar Fecha")
        update_date_btn.clicked.connect(lambda: self.update_selected_date())
        ignore_btn = QPushButton("🚫 Ignurar Fecha")
        ignore_btn.clicked.connect(lambda: self.clear_selected_date())
        
        past_buttons.addWidget(archive_btn)
        past_buttons.addWidget(update_date_btn)
        past_buttons.addWidget(ignore_btn)
        past_buttons.addStretch()
        past_layout.addLayout(past_buttons)
        
        self.date_tabs.addTab(self.upcoming_tab, "⏰ Próximas Fechas")
        self.date_tabs.addTab(self.past_tab, "📜 Fechas Pasadas")
        
        layout.addWidget(self.date_tabs)
        
        # Barra de estado
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #aaa; padding: 5px;")
        layout.addWidget(self.status_label)
        
        # Botón cerrar
        close_btn = QPushButton("Cerrar")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)
    
    def load_documents(self):
        """Carga y muestra los documentos organizados por fecha"""
        self.logger.info("Cargando documentos por fecha")
        self.status_label.setText("📅 Cargando documentos...")
        
        try:
            data = self.indexer.get_documents_by_date_status(days_ahead=90)
            
            # Actualizar resumen
            summary_text = f"""
            📊 Resumen de Documentos con Fechas Importantes
            • ⏰ Próximos: {data['upcoming_count']} documentos que requieren atención
            • 📜 Pasados: {data['past_count']} documentos para revisar
            • 📄 Sin fecha: {data['no_date_count']} documentos
            • 📅 Hoy: {data['today']}
            """
            self.summary_label.setText(summary_text)
            
            # Mostrar en tablas
            self.display_upcoming_documents(data['upcoming'])
            self.display_past_documents(data['past'])
            
            self.status_label.setText(f"✅ Cargados {data['upcoming_count']} próximos, {data['past_count']} pasados")
            
        except Exception as e:
            self.logger.error(f"Error cargando documentos por fecha: {e}")
            self.status_label.setText(f"❌ Error: {e}")
    
    def display_upcoming_documents(self, documents: List[Dict]):
        """Muestra documentos con fechas futuras"""
        self.upcoming_table.setRowCount(len(documents))
        
        for row, doc in enumerate(documents):
            # Prioridad
            priority = doc.get('prioridad_score', 0)
            priority_text = "🔴" if priority >= 7 else "🟡" if priority >= 4 else "⚪"
            priority_item = QTableWidgetItem(priority_text)
            priority_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.upcoming_table.setItem(row, 0, priority_item)
            
            # Nombre del documento
            name_item = QTableWidgetItem(doc.get('nombre', '')[:80])
            name_item.setToolTip(doc.get('nombre', ''))
            name_item.setData(Qt.ItemDataRole.UserRole, doc.get('id'))
            self.upcoming_table.setItem(row, 1, name_item)
            
            # Categoría
            cat_item = QTableWidgetItem(doc.get('categoria', 'sin_clasificar'))
            self.upcoming_table.setItem(row, 2, cat_item)
            
            # Fecha
            days = doc.get('dias_diferencia', 0)
            fecha_item = QTableWidgetItem(doc.get('fecha_str', ''))
            if days <= 7:
                fecha_item.setForeground(QBrush(QColor(255, 193, 7)))  # Amarillo para urgente
            elif days <= 30:
                fecha_item.setForeground(QBrush(QColor(40, 167, 69)))  # Verde
            self.upcoming_table.setItem(row, 3, fecha_item)
            
            # Días restantes
            days_text = f"Hoy" if days == 0 else f"En {days} días" if days > 0 else f"Hace {-days} días"
            days_item = QTableWidgetItem(days_text)
            if days == 0:
                days_item.setForeground(QBrush(QColor(220, 53, 69)))  # Rojo para hoy
            elif days <= 7:
                days_item.setForeground(QBrush(QColor(255, 193, 7)))  # Amarillo
            self.upcoming_table.setItem(row, 4, days_item)
            
            # Botón de acción
            view_btn = QPushButton("📖 Ver")
            view_btn.clicked.connect(lambda checked, d=doc: self.view_document(d))
            self.upcoming_table.setCellWidget(row, 5, view_btn)
        
        # Ajustar alturas
        self.upcoming_table.resizeRowsToContents()
    
    def display_past_documents(self, documents: List[Dict]):
        """Muestra documentos con fechas pasadas"""
        self.past_table.setRowCount(len(documents))
        
        for row, doc in enumerate(documents):
            # Prioridad
            priority = doc.get('prioridad_score', 0)
            priority_text = "🔴" if priority >= 7 else "🟡" if priority >= 4 else "⚪"
            priority_item = QTableWidgetItem(priority_text)
            priority_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.past_table.setItem(row, 0, priority_item)
            
            # Nombre del documento
            name_item = QTableWidgetItem(doc.get('nombre', '')[:80])
            name_item.setToolTip(doc.get('nombre', ''))
            name_item.setData(Qt.ItemDataRole.UserRole, doc.get('id'))
            self.past_table.setItem(row, 1, name_item)
            
            # Categoría
            cat_item = QTableWidgetItem(doc.get('categoria', 'sin_clasificar'))
            self.past_table.setItem(row, 2, cat_item)
            
            # Fecha
            fecha_item = QTableWidgetItem(doc.get('fecha_str', ''))
            fecha_item.setForeground(QBrush(QColor(220, 53, 69)))  # Rojo
            self.past_table.setItem(row, 3, fecha_item)
            
            # Días vencidos
            days = abs(doc.get('dias_diferencia', 0))
            days_text = f"Hace {days} días" if days > 0 else "Hoy"
            days_item = QTableWidgetItem(days_text)
            days_item.setForeground(QBrush(QColor(220, 53, 69)))  # Rojo
            self.past_table.setItem(row, 4, days_item)
            
            # Botón de acción
            view_btn = QPushButton("📖 Ver")
            view_btn.clicked.connect(lambda checked, d=doc: self.view_document(d))
            self.past_table.setCellWidget(row, 5, view_btn)
        
        self.past_table.resizeRowsToContents()
    
    def get_selected_document(self, table_type: str) -> Optional[Dict]:
        """Obtiene el documento seleccionado de la tabla especificada"""
        table = self.upcoming_table if table_type == 'upcoming' else self.past_table
        current_row = table.currentRow()
        
        if current_row >= 0:
            name_item = table.item(current_row, 1)
            if name_item:
                doc_id = name_item.data(Qt.ItemDataRole.UserRole)
                # Buscar el documento completo
                if table_type == 'upcoming':
                    for doc in self.upcoming_docs:
                        if doc.get('id') == doc_id:
                            return doc
                else:
                    for doc in self.past_docs:
                        if doc.get('id') == doc_id:
                            return doc
        return None
    
    def mark_selected_as_reviewed(self, table_type: str):
        """Marca el documento seleccionado como revisado"""
        doc = self.get_selected_document(table_type)
        if doc:
            # Actualizar en BD (añadir campo fecha_revisado)
            self.indexer.db.mark_date_as_reviewed(doc['id'])
            QMessageBox.information(self, "Actualizado", f"✅ Documento marcado como revisado")
            self.load_documents()  # Recargar
    
    def postpone_selected(self, table_type: str):
        """Posponer la fecha del documento seleccionado"""
        doc = self.get_selected_document(table_type)
        if doc:
            # Calcular nueva fecha (7 días después)
            from datetime import timedelta
            current_date = doc.get('fecha_obj')
            if current_date:
                new_date = current_date + timedelta(days=7)
                self.indexer.db.update_important_date(doc['id'], new_date.strftime('%Y-%m-%d'))
                QMessageBox.information(self, "Actualizado", f"⏰ Fecha pospuesta al {new_date.strftime('%Y-%m-%d')}")
                self.load_documents()  # Recargar
    
    def archive_selected(self):
        """Archiva el documento seleccionado de fechas pasadas"""
        doc = self.get_selected_document('past')
        if doc:
            reply = QMessageBox.question(self, "Archivar", 
                f"¿Archivar este documento como resuelto?\n\n{doc.get('nombre')}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            
            if reply == QMessageBox.StandardButton.Yes:
                # Limpiar fecha importante o marcar como resuelto
                self.indexer.db.clear_important_date(doc['id'])
                QMessageBox.information(self, "Archivado", "✅ Documento archivado")
                self.load_documents()
    
    def update_selected_date(self):
        """Actualiza la fecha del documento seleccionado"""
        doc = self.get_selected_document('past')
        if doc:
            # Abrir selector de fecha
            from PyQt6.QtWidgets import QDateEdit
            from PyQt6.QtCore import QDate
            
            dialog = QDialog(self)
            dialog.setWindowTitle("Actualizar Fecha")
            layout = QVBoxLayout(dialog)
            
            layout.addWidget(QLabel(f"Documento: {doc.get('nombre')}"))
            
            date_edit = QDateEdit()
            date_edit.setCalendarPopup(True)
            date_edit.setDate(QDate.currentDate())
            layout.addWidget(date_edit)
            
            buttons = QHBoxLayout()
            ok_btn = QPushButton("OK")
            cancel_btn = QPushButton("Cancelar")
            buttons.addWidget(ok_btn)
            buttons.addWidget(cancel_btn)
            layout.addLayout(buttons)
            
            ok_btn.clicked.connect(dialog.accept)
            cancel_btn.clicked.connect(dialog.reject)
            
            if dialog.exec() == QDialog.DialogCode.Accepted:
                new_date = date_edit.date().toString("yyyy-MM-dd")
                self.indexer.db.update_important_date(doc['id'], new_date)
                QMessageBox.information(self, "Actualizado", f"📅 Fecha actualizada a {new_date}")
                self.load_documents()
    
    def clear_selected_date(self):
        """Limpia la fecha importante del documento"""
        doc = self.get_selected_document('past')
        if doc:
            reply = QMessageBox.question(self, "Limpiar Fecha",
                f"¿Eliminar la fecha importante de este documento?\n\n{doc.get('nombre')}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            
            if reply == QMessageBox.StandardButton.Yes:
                self.indexer.db.clear_important_date(doc['id'])
                QMessageBox.information(self, "Actualizado", "✅ Fecha eliminada")
                self.load_documents()
    
    def view_document(self, doc: Dict):
        """Abre el documento para verlo"""
        self.document_selected.emit(doc['id'])
        self.accept()  # Cerrar diálogo
    
    def on_document_clicked(self, item: QTableWidgetItem, table_type: str):
        """Maneja doble clic en documento"""
        row = item.row()
        table = self.upcoming_table if table_type == 'upcoming' else self.past_table
        name_item = table.item(row, 1)
        if name_item:
            doc_id = name_item.data(Qt.ItemDataRole.UserRole)
            self.document_selected.emit(doc_id)
            self.accept()
    
    def export_date_list(self, list_type: str):
        """Exporta la lista de fechas a CSV/HTML"""
        from datetime import datetime
        
        data = self.upcoming_docs if list_type == 'upcoming' else self.past_docs
        if not data:
            QMessageBox.warning(self, "Sin datos", "No hay documentos para exportar")
            return
        
        filename = f"documentos_fechas_{list_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        filepath, _ = QFileDialog.getSaveFileName(self, "Exportar Lista", filename, "CSV Files (*.csv)")
        
        if filepath:
            import csv
            with open(filepath, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(["ID", "Documento", "Categoría", "Fecha", "Días", "Prioridad"])
                for doc in data:
                    writer.writerow([
                        doc.get('id'),
                        doc.get('nombre'),
                        doc.get('categoria'),
                        doc.get('fecha_str'),
                        doc.get('dias_diferencia'),
                        doc.get('prioridad_score', 0)
                    ])
            
            QMessageBox.information(self, "Exportado", f"✅ Lista exportada a {filepath}")

def main():
    app = QApplication(sys.argv)
    
    try:
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        if font:
            font.setPointSize(10)
            app.setFont(font)
            logger.info("Fuente configurada")
    except Exception as e:
        logger.warning(f"No se pudo configurar la fuente: {e}")
    
    try:
        window = DocumentIndexerGUI()
        window.show()
        logger.info("Ventana principal mostrada")
        sys.exit(app.exec())
    except Exception as e:
        logger.critical(f"Error fatal en main: {e}\n{traceback.format_exc()}")
        QMessageBox.critical(None, "Error Fatal", f"La aplicación no pudo iniciar:\n{e}")
        sys.exit(1)


if __name__ == "__main__":
    main()