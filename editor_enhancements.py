# Nuevo archivo: editor_enhancements.py
class WikilinkDetector:
    @staticmethod
    def find_wikilink_at_cursor(editor: QTextEdit) -> Optional[str]:
        cursor = editor.textCursor()
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        selected = cursor.selectedText()
        
        # Patrón [[nombre]]
        match = re.search(r'\[\[([^\]]+)\]\]', selected)
        if match:
            return match.group(1)
        return None
    
    @staticmethod
    def show_completer(editor, position, db):
        """Auto-completado de [[wikilinks]]"""
        completer = QCompleter()
        # Obtener títulos de la BD
        titles = db.get_all_document_titles()
        completer.setModel(QStringListModel(titles))
        completer.popup().setStyleSheet("background: #2d2d2d; color: white;")
        completer.activated.connect(lambda text: insert_wikilink(text))