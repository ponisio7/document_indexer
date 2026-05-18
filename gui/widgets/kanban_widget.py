# widgets/kanban_widget.py
class KanbanWidget(QWidget):
    """Vista estilo Trello basada en tags y prioridades"""
    def __init__(self, indexer):
        self.columns = {
            'todo': [],      # - [ ] tarea
            'doing': [],     # #doing
            'done': []       # - [x] tarea
        }
    
    def sync_with_documents(self):
        """Lee tareas de todos los documentos indexados"""
        tasks = self.indexer.db.get_pending_tasks(limit=100)
        # Organizar por tag #doing, #todo, etc.