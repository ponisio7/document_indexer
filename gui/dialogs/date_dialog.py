"""Diálogo para mostrar documentos organizados por fechas importantes"""
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget,
    QTableWidgetItem, QPushButton, QFrame, QTabWidget, QFileDialog,
    QMessageBox, QHeaderView, QDateEdit, QWidget
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor

logger = logging.getLogger(f'{__name__}')


class DateDocumentsDialog(QDialog):
    """Diálogo para mostrar documentos organizados por fechas pasadas y futuras"""
    
    document_selected = pyqtSignal(int)
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.logger = logging.getLogger(f'{__name__}.DateDocumentsDialog')
        self.upcoming_docs = []
        self.past_docs = []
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
        
        upcoming_info = QLabel("⏰ Documentos con fechas próximas que requieren atención")
        upcoming_info.setStyleSheet("color: #ffc107; padding: 5px;")
        upcoming_layout.addWidget(upcoming_info)
        
        self.upcoming_table = QTableWidget()
        self.upcoming_table.setColumnCount(6)
        self.upcoming_table.setHorizontalHeaderLabels(["Prioridad", "Documento", "Categoría", "Fecha", "Días", "Acciones"])
        self.upcoming_table.setAlternatingRowColors(True)
        self.upcoming_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.upcoming_table.itemDoubleClicked.connect(lambda item: self.on_document_clicked(item, 'upcoming'))
        upcoming_layout.addWidget(self.upcoming_table)
        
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
        
        self.past_table = QTableWidget()
        self.past_table.setColumnCount(6)
        self.past_table.setHorizontalHeaderLabels(["Prioridad", "Documento", "Categoría", "Fecha", "Días", "Acciones"])
        self.past_table.setAlternatingRowColors(True)
        self.past_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.past_table.itemDoubleClicked.connect(lambda item: self.on_document_clicked(item, 'past'))
        past_layout.addWidget(self.past_table)
        
        past_buttons = QHBoxLayout()
        archive_btn = QPushButton("📦 Archivar/Resolver")
        archive_btn.clicked.connect(self.archive_selected)
        update_date_btn = QPushButton("📅 Actualizar Fecha")
        update_date_btn.clicked.connect(self.update_selected_date)
        ignore_btn = QPushButton("🚫 Ignurar Fecha")
        ignore_btn.clicked.connect(self.clear_selected_date)
        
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
            self.upcoming_docs = data.get('upcoming', [])
            self.past_docs = data.get('past', [])
            
            summary_text = f"""
            📊 Resumen de Documentos con Fechas Importantes
            • ⏰ Próximos: {data.get('upcoming_count', 0)} documentos que requieren atención
            • 📜 Pasados: {data.get('past_count', 0)} documentos para revisar
            • 📄 Sin fecha: {data.get('no_date_count', 0)} documentos
            • 📅 Hoy: {data.get('today', 0)}
            """
            self.summary_label.setText(summary_text)
            
            self.display_upcoming_documents(self.upcoming_docs)
            self.display_past_documents(self.past_docs)
            
            self.status_label.setText(f"✅ Cargados {data.get('upcoming_count', 0)} próximos, {data.get('past_count', 0)} pasados")
            
        except Exception as e:
            self.logger.error(f"Error cargando documentos por fecha: {e}")
            self.status_label.setText(f"❌ Error: {e}")
    
    def display_upcoming_documents(self, documents: List[Dict]):
        """Muestra documentos con fechas futuras"""
        self.upcoming_table.setRowCount(len(documents))
        
        for row, doc in enumerate(documents):
            priority = doc.get('prioridad_score', 0)
            priority_text = "🔴" if priority >= 7 else "🟡" if priority >= 4 else "⚪"
            priority_item = QTableWidgetItem(priority_text)
            priority_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.upcoming_table.setItem(row, 0, priority_item)
            
            name_item = QTableWidgetItem(doc.get('nombre', '')[:80])
            name_item.setToolTip(doc.get('nombre', ''))
            name_item.setData(Qt.ItemDataRole.UserRole, doc.get('id'))
            self.upcoming_table.setItem(row, 1, name_item)
            
            cat_item = QTableWidgetItem(doc.get('categoria', 'sin_clasificar'))
            self.upcoming_table.setItem(row, 2, cat_item)
            
            days = doc.get('dias_diferencia', 0)
            fecha_item = QTableWidgetItem(doc.get('fecha_str', ''))
            if days <= 7:
                fecha_item.setForeground(QBrush(QColor(255, 193, 7)))
            elif days <= 30:
                fecha_item.setForeground(QBrush(QColor(40, 167, 69)))
            self.upcoming_table.setItem(row, 3, fecha_item)
            
            days_text = "Hoy" if days == 0 else f"En {days} días" if days > 0 else f"Hace {-days} días"
            days_item = QTableWidgetItem(days_text)
            if days == 0:
                days_item.setForeground(QBrush(QColor(220, 53, 69)))
            elif days <= 7:
                days_item.setForeground(QBrush(QColor(255, 193, 7)))
            self.upcoming_table.setItem(row, 4, days_item)
            
            view_btn = QPushButton("📖 Ver")
            view_btn.clicked.connect(lambda checked, d=doc: self.view_document(d))
            self.upcoming_table.setCellWidget(row, 5, view_btn)
        
        self.upcoming_table.resizeRowsToContents()
    
    def display_past_documents(self, documents: List[Dict]):
        """Muestra documentos con fechas pasadas"""
        self.past_table.setRowCount(len(documents))
        
        for row, doc in enumerate(documents):
            priority = doc.get('prioridad_score', 0)
            priority_text = "🔴" if priority >= 7 else "🟡" if priority >= 4 else "⚪"
            priority_item = QTableWidgetItem(priority_text)
            priority_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.past_table.setItem(row, 0, priority_item)
            
            name_item = QTableWidgetItem(doc.get('nombre', '')[:80])
            name_item.setToolTip(doc.get('nombre', ''))
            name_item.setData(Qt.ItemDataRole.UserRole, doc.get('id'))
            self.past_table.setItem(row, 1, name_item)
            
            cat_item = QTableWidgetItem(doc.get('categoria', 'sin_clasificar'))
            self.past_table.setItem(row, 2, cat_item)
            
            fecha_item = QTableWidgetItem(doc.get('fecha_str', ''))
            fecha_item.setForeground(QBrush(QColor(220, 53, 69)))
            self.past_table.setItem(row, 3, fecha_item)
            
            days = abs(doc.get('dias_diferencia', 0))
            days_text = f"Hace {days} días" if days > 0 else "Hoy"
            days_item = QTableWidgetItem(days_text)
            days_item.setForeground(QBrush(QColor(220, 53, 69)))
            self.past_table.setItem(row, 4, days_item)
            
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
                docs = self.upcoming_docs if table_type == 'upcoming' else self.past_docs
                for doc in docs:
                    if doc.get('id') == doc_id:
                        return doc
        return None
    
    def mark_selected_as_reviewed(self, table_type: str):
        doc = self.get_selected_document(table_type)
        if doc:
            self.indexer.db.mark_date_as_reviewed(doc['id'])
            QMessageBox.information(self, "Actualizado", "✅ Documento marcado como revisado")
            self.load_documents()
    
    def postpone_selected(self, table_type: str):
        doc = self.get_selected_document(table_type)
        if doc:
            current_date = doc.get('fecha_obj')
            if current_date:
                new_date = current_date + timedelta(days=7)
                self.indexer.db.update_important_date(doc['id'], new_date.strftime('%Y-%m-%d'))
                QMessageBox.information(self, "Actualizado", f"⏰ Fecha pospuesta al {new_date.strftime('%Y-%m-%d')}")
                self.load_documents()
    
    def archive_selected(self):
        doc = self.get_selected_document('past')
        if doc:
            reply = QMessageBox.question(self, "Archivar",
                f"¿Archivar este documento como resuelto?\n\n{doc.get('nombre')}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.indexer.db.clear_important_date(doc['id'])
                QMessageBox.information(self, "Archivado", "✅ Documento archivado")
                self.load_documents()
    
    def update_selected_date(self):
        doc = self.get_selected_document('past')
        if doc:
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
        self.document_selected.emit(doc['id'])
        self.accept()
    
    def on_document_clicked(self, item: QTableWidgetItem, table_type: str):
        row = item.row()
        table = self.upcoming_table if table_type == 'upcoming' else self.past_table
        name_item = table.item(row, 1)
        if name_item:
            doc_id = name_item.data(Qt.ItemDataRole.UserRole)
            self.document_selected.emit(doc_id)
            self.accept()
    
    def export_date_list(self, list_type: str):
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