"""Modelos de datos para la GUI"""
import logging
import traceback
from pathlib import Path
from typing import List, Dict
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QColor

logger = logging.getLogger(f'{__name__}')

class DocumentTableModel(QAbstractTableModel):
    """Modelo de tabla para mostrar documentos con ordenamiento"""
    
    COLUMNS = ["⭐", "ID", "Nombre", "Categoría", "Resumen", "Fecha Modificación", "Ruta"]
    
    def __init__(self, documents: List[Dict] = None):
        super().__init__()
        self.documents = documents or []
        self._sort_column = 1
        self._sort_order = Qt.SortOrder.AscendingOrder
    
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
                if doc.get('ruta') and not Path(doc['ruta']).exists():
                    return QColor(85, 60, 60)
                return None
            
            return None
        except Exception as e:
            logger.error(f"Error en data(): {e}")
            return None
    
    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        return None
    
    def update_documents(self, documents: List[Dict]):
        try:
            self.beginResetModel()
            self.documents = documents
            self._apply_sort()
            self.endResetModel()
        except Exception as e:
            logger.error(f"Error en update_documents: {e}")
    
    def sort(self, column: int, order: Qt.SortOrder):
        self._sort_column = column
        self._sort_order = order
        self._apply_sort()
        self.layoutChanged.emit()
    
    def _apply_sort(self):
        if not self.documents:
            return
        
        column = self._sort_column
        reverse = (self._sort_order == Qt.SortOrder.DescendingOrder)
        
        def get_sort_key(doc):
            if column == 0:
                return doc.get('prioridad_score', 0)
            elif column == 1:
                return doc.get('id', 0)
            elif column == 2:
                return doc.get('nombre', '').lower()
            elif column == 3:
                return doc.get('categoria', '').lower()
            elif column == 4:
                return doc.get('resumen', '').lower()
            elif column == 5:
                return doc.get('fecha_modificacion', '')
            elif column == 6:
                return doc.get('ruta', '').lower()
            return 0
        
        self.documents.sort(key=get_sort_key, reverse=reverse)