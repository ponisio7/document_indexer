# tasks_widget.py
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QListWidget, QListWidgetItem,
    QCheckBox, QPushButton, QHBoxLayout, QLabel, QDateEdit
)
from PyQt6.QtCore import Qt, QDate


class TasksWidget(QWidget):
    """Widget para mostrar y gestionar tareas pendientes"""
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.setup_ui()
        self.refresh_tasks()
    
    def setup_ui(self):
        layout = QVBoxLayout()
        
        # Header
        header = QHBoxLayout()
        header.addWidget(QLabel("📋 MIS TAREAS"))
        
        refresh_btn = QPushButton("🔄 Actualizar")
        refresh_btn.clicked.connect(self.refresh_tasks)
        header.addWidget(refresh_btn)
        
        layout.addLayout(header)
        
        # Lista de tareas
        self.task_list = QListWidget()
        self.task_list.itemClicked.connect(self.on_task_toggled)
        layout.addWidget(self.task_list)
        
        self.setLayout(layout)
    
    def refresh_tasks(self):
        """Actualiza la lista de tareas"""
        self.task_list.clear()
        tasks = self.indexer.db.get_pending_tasks(limit=100)
        
        if not tasks:
            self.task_list.addItem("✅ ¡No hay tareas pendientes!")
            return
        
        for task in tasks:
            # Crear item personalizado
            widget = QWidget()
            task_layout = QHBoxLayout()
            
            checkbox = QCheckBox()
            checkbox.setChecked(task['completada'] == 1)
            checkbox.setProperty("task_id", task['id'])
            checkbox.stateChanged.connect(lambda state, tid=task['id']: self.mark_task_completed(tid, state))
            
            task_text = QLabel(task['texto'])
            task_text.setWordWrap(True)
            
            # Info del documento origen
            doc_label = QLabel(f"📄 {task['doc_nombre'][:30]}")
            doc_label.setStyleSheet("color: gray; font-size: 9pt;")
            
            task_layout.addWidget(checkbox)
            task_layout.addWidget(task_text, 1)
            task_layout.addWidget(doc_label)
            
            widget.setLayout(task_layout)
            
            item = QListWidgetItem(self.task_list)
            item.setSizeHint(widget.sizeHint())
            self.task_list.addItem(item)
            self.task_list.setItemWidget(item, widget)
    
    def mark_task_completed(self, task_id: int, state: int):
        """Marca una tarea como completada"""
        is_completed = state == Qt.CheckState.Checked.value
        conn = self.indexer.db._get_conn()
        conn.execute("UPDATE tareas SET completada = ? WHERE id = ?", 
                     (1 if is_completed else 0, task_id))
        conn.commit()
        
        # Actualizar el documento original si se desea
        # (opcional: modificar el markdown original)