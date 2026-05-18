"""Diálogo de verificación de integridad y recuperación"""
import logging
from pathlib import Path
from typing import List, Dict
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, 
    QListWidgetItem, QPushButton, QProgressBar, QFrame, 
    QGroupBox, QLineEdit, QFileDialog, QMessageBox
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from ..threads import IntegrityCheckThread, RecoveryThread

logger = logging.getLogger(f'{__name__}')

class IntegrityDialog(QDialog):
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.missing_docs = []
        self.recovery_thread = None
        self.integrity_thread = None
        self.setup_ui()
        self.load_missing_documents()
    
    def setup_ui(self):
        self.setWindowTitle("🔍 Verificador de Integridad")
        self.setMinimumSize(900, 600)
        
        layout = QVBoxLayout(self)
        
        # Título
        title = QLabel("🔍 Verificador de Integridad de Documentos")
        title.setStyleSheet("font-size: 18px; font-weight: bold; padding: 10px;")
        layout.addWidget(title)
        
        # Barra de estado
        self.status_frame = QFrame()
        self.status_frame.setStyleSheet("background-color: #2d2d2d; border-radius: 8px; padding: 10px;")
        status_layout = QHBoxLayout(self.status_frame)
        
        self.status_icon = QLabel("🔍")
        self.status_icon.setStyleSheet("font-size: 24px;")
        status_layout.addWidget(self.status_icon)
        
        self.status_text = QLabel("Verificando integridad...")
        status_layout.addWidget(self.status_text, 1)
        
        self.refresh_btn = QPushButton("🔄 Re-verificar")
        self.refresh_btn.clicked.connect(self.load_missing_documents)
        status_layout.addWidget(self.refresh_btn)
        
        layout.addWidget(self.status_frame)
        
        # Lista de documentos
        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        layout.addWidget(self.list_widget)
        
        # Panel de acciones
        actions_group = QGroupBox("Acciones")
        actions_layout = QVBoxLayout(actions_group)
        
        btn_layout = QHBoxLayout()
        self.recover_btn = QPushButton("🔄 Recuperar Seleccionados")
        self.recover_btn.clicked.connect(self.recover_selected)
        btn_layout.addWidget(self.recover_btn)
        
        self.delete_btn = QPushButton("🗑️ Eliminar Seleccionados de BD")
        self.delete_btn.clicked.connect(self.delete_selected)
        btn_layout.addWidget(self.delete_btn)
        
        actions_layout.addLayout(btn_layout)
        layout.addWidget(actions_group)
        
        # Barra de progreso
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)
        
        # Botón cerrar
        close_btn = QPushButton("Cerrar")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

        # ... dentro de setup_ui(), después de añadir status_frame al layout ...
        
        # Añadir status_label (faltaba)
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #aaa; padding: 5px;")
        layout.addWidget(self.status_label)
    
    def load_missing_documents(self):
        self.status_label.setText("🔍 Verificando integridad...")
        self.refresh_btn.setEnabled(False)
        
        self.integrity_thread = IntegrityCheckThread(self.indexer)
        self.integrity_thread.finished.connect(self.on_integrity_checked)
        self.integrity_thread.error.connect(self.on_integrity_error)  # ← ahora existe
        self.integrity_thread.start()

    def on_integrity_error(self, error_msg):
        """Maneja errores durante la verificación de integridad"""
        logger.error(f"Error en verificación de integridad: {error_msg}")
        self.status_label.setText(f"❌ Error: {error_msg}")
        self.status_label.setStyleSheet("color: #e74c3c; padding: 5px;")
        self.refresh_btn.setEnabled(True)
        
        QMessageBox.warning(self, "Error de Verificación", 
                           f"No se pudo completar la verificación:\n\n{error_msg}")
            
    def on_integrity_checked(self, report: dict):
        self.missing_docs = report.get('missing_documents', [])
        self._update_list()
        self.refresh_btn.setEnabled(True)
        self.status_label.setText(f"✅ Verificación completa: {len(self.missing_docs)} documentos faltantes")
        self.status_label.setStyleSheet("color: #27ae60; padding: 5px;")
    
    def _update_list(self):
        self.list_widget.clear()
        for doc in self.missing_docs:
            item_text = f"[{doc['id']}] {doc['filename']}\n   📁 {doc['path']}"
            item = QListWidgetItem(item_text)
            item.setData(Qt.ItemDataRole.UserRole, doc['id'])
            self.list_widget.addItem(item)
    
    def get_selected_ids(self) -> List[int]:
        ids = []
        for item in self.list_widget.selectedItems():
            doc_id = item.data(Qt.ItemDataRole.UserRole)
            if doc_id:
                ids.append(doc_id)
        return ids
    
    def recover_selected(self):
        selected_ids = self.get_selected_ids()
        if not selected_ids:
            QMessageBox.warning(self, "Sin selección", "Selecciona al menos un documento")
            return
        
        reply = QMessageBox.question(self, "Confirmar", f"¿Recuperar {len(selected_ids)} documento(s)?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self._recover_documents(selected_ids)
    
    def _recover_documents(self, doc_ids: List[int]):
        self._set_buttons_enabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, len(doc_ids))
        
        self.recovery_thread = RecoveryThread(self.indexer, doc_ids, auto_recover=True)
        self.recovery_thread.progress.connect(self._on_recovery_progress)
        self.recovery_thread.finished_signal.connect(self._on_recovery_finished)
        self.recovery_thread.error.connect(self._on_recovery_error)
        self.recovery_thread.start()
    
    def _on_recovery_progress(self, current, total, message):
        self.progress_bar.setValue(current)
    
    def _on_recovery_finished(self, result: dict):
        self.progress_bar.setVisible(False)
        self._set_buttons_enabled(True)
        self.load_missing_documents()
        
        if self.parent():
            self.parent().refresh_all()
        
        QMessageBox.information(self, "Completado", f"Recuperados: {result.get('recovered', 0)}")
    
    def _on_recovery_error(self, error: str):
        self.progress_bar.setVisible(False)
        self._set_buttons_enabled(True)
        QMessageBox.critical(self, "Error", error)
    
    def delete_selected(self):
        selected_ids = self.get_selected_ids()
        if not selected_ids:
            return
        
        reply = QMessageBox.warning(self, "Confirmar", f"¿Eliminar {len(selected_ids)} documento(s) de la BD?",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self._delete_documents(selected_ids)
    
    def _delete_documents(self, doc_ids: List[int]):
        self._set_buttons_enabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, len(doc_ids))
        
        self.recovery_thread = RecoveryThread(self.indexer, doc_ids, auto_recover=False)
        self.recovery_thread.progress.connect(self._on_delete_progress)
        self.recovery_thread.finished_signal.connect(self._on_delete_finished)
        self.recovery_thread.error.connect(self._on_recovery_error)
        self.recovery_thread.start()
    
    def _on_delete_progress(self, current, total, message):
        self.progress_bar.setValue(current)
    
    def _on_delete_finished(self, result: dict):
        self.progress_bar.setVisible(False)
        self._set_buttons_enabled(True)
        self.load_missing_documents()
        
        if self.parent():
            self.parent().refresh_all()
        
        QMessageBox.information(self, "Completado", f"Eliminados: {result.get('deleted', 0)}")
    
    def _set_buttons_enabled(self, enabled: bool):
        self.recover_btn.setEnabled(enabled)
        self.delete_btn.setEnabled(enabled)
        self.refresh_btn.setEnabled(enabled)