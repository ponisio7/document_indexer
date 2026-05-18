# gui/dialogs/quick_capture.py
import re
import logging
import threading
from datetime import datetime
from pathlib import Path

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QTextEdit, QPushButton,
    QHBoxLayout, QLineEdit, QLabel
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut

# Importación condicional de pynput (para hotkey global)
try:
    from pynput import keyboard
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False
    keyboard = None

logger = logging.getLogger(__name__)


class QuickCaptureDialog(QDialog):
    """Ventana flotante para capturar ideas rápidas"""
    
    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self.indexer = indexer
        self.hotkey_listener = None
        self.setup_ui()
        self.setup_shortcuts()
        self.setup_global_hotkey()
    
    def setup_ui(self):
        self.setWindowTitle("Captura Rápida de Idea")
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.FramelessWindowHint)
        self.setFixedSize(550, 350)
        
        # Estilo
        self.setStyleSheet("""
            QDialog {
                background-color: #2d2d2d;
                border-radius: 10px;
                border: 1px solid #555;
            }
            QTextEdit {
                background-color: #3c3c3c;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px;
                font-size: 12pt;
            }
            QLineEdit {
                background-color: #3c3c3c;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 5px;
            }
            QPushButton {
                background-color: #4CAF50;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 8px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
            QPushButton#cancel {
                background-color: #f44336;
            }
            QPushButton#cancel:hover {
                background-color: #da190b;
            }
        """)
        
        layout = QVBoxLayout()
        
        # Campo de título
        layout.addWidget(QLabel("📌 Título:"))
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Título de tu idea...")
        layout.addWidget(self.title_input)
        
        # Área de contenido
        layout.addWidget(QLabel("📝 Contenido:"))
        self.content_edit = QTextEdit()
        self.content_edit.setPlaceholderText(
            "Escribe tu idea aquí...\n\n"
            "📌 Tips:\n"
            "  • Usa #tags para etiquetas\n"
            "  • Usa [[nombre]] para enlazar a otros documentos\n"
            "  • Usa - [ ] para tareas pendientes\n\n"
            "⌨️ Atajos:\n"
            "  • Ctrl+Enter: Guardar\n"
            "  • Ctrl+Shift+I: Abrir desde cualquier lugar\n"
            "  • Esc: Cancelar"
        )
        layout.addWidget(self.content_edit)
        
        # Tags detectados automáticamente
        layout.addWidget(QLabel("🏷️ Tags detectados:"))
        self.tags_label = QLabel("")
        self.tags_label.setStyleSheet("color: #4CAF50; font-size: 10pt; padding: 5px;")
        self.tags_label.setWordWrap(True)
        layout.addWidget(self.tags_label)
        
        # Botones
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("💾 Guardar Idea (Ctrl+Enter)")
        save_btn.clicked.connect(self.save_idea)
        cancel_btn = QPushButton("✖ Cancelar (Esc)")
        cancel_btn.setObjectName("cancel")
        cancel_btn.clicked.connect(self.reject)
        
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        
        self.setLayout(layout)
        
        # Conectar señal para detectar tags automáticamente
        self.content_edit.textChanged.connect(self.detect_tags)
        
        # Dar foco al título
        self.title_input.setFocus()
    
    def setup_shortcuts(self):
        """Configura atajos de teclado dentro del diálogo"""
        # Ctrl+Enter para guardar
        self.save_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        self.save_shortcut.activated.connect(self.save_idea)
        
        # Ctrl+Enter alternativo
        self.save_shortcut2 = QShortcut(QKeySequence("Ctrl+Enter"), self)
        self.save_shortcut2.activated.connect(self.save_idea)
    
    def setup_global_hotkey(self):
        """Configura hotkey global solo si pynput está disponible"""
        if not PYNPUT_AVAILABLE:
            self.show_alternative_hotkey_note()
            return
        
        try:
            def on_activate():
                QTimer.singleShot(0, self.show_window)
            
            # Configurar hotkey: Ctrl+Alt+I
            hotkey = keyboard.HotKey(
                keyboard.HotKey.parse('<ctrl>+<alt>+i'),
                on_activate
            )
            
            # Iniciar listener en un hilo separado
            def run_listener():
                with keyboard.Listener(on_press=hotkey.press, on_release=hotkey.release) as listener:
                    self.hotkey_listener = listener
                    listener.join()
            
            listener_thread = threading.Thread(target=run_listener, daemon=True)
            listener_thread.start()
            logger.info("✅ Hotkey global configurado: Ctrl+Alt+I")
            
            # Mostrar indicador
            hotkey_note = QLabel("✨ Hotkey global activo: Ctrl+Alt+I")
            hotkey_note.setStyleSheet("color: #4CAF50; font-size: 9pt; padding: 2px;")
            self.layout().insertWidget(0, hotkey_note)
            
        except Exception as e:
            logger.warning(f"No se pudo configurar hotkey global: {e}")
            self.show_alternative_hotkey_note()
    
    def show_alternative_hotkey_note(self):
        """Muestra nota sobre hotkey alternativo"""
        note = QLabel(
            "ℹ️ Hotkey global no disponible.\n"
            "Usa el botón '💡 Capturar Idea' en la barra de herramientas."
        )
        note.setStyleSheet("color: #ff9800; font-size: 9pt; padding: 5px; background-color: #3c3c3c; border-radius: 3px;")
        note.setWordWrap(True)
        self.layout().insertWidget(0, note)
    
    def detect_tags(self):
        """Detecta tags #hashtag en el texto"""
        text = self.content_edit.toPlainText()
        tags = re.findall(r'#(\w+)', text)
        
        if tags:
            unique_tags = list(set(tags))
            self.tags_label.setText(" ".join([f"🔖 #{t}" for t in unique_tags]))
        else:
            self.tags_label.setText("(No se detectaron tags. Escribe #tag para etiquetar)")
    
    def show_window(self):
        """Muestra la ventana (desde hotkey global)"""
        self.show()
        self.raise_()
        self.activateWindow()
        self.title_input.setFocus()
    
    def keyPressEvent(self, event):
        """Maneja teclas dentro del diálogo"""
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(event)
    
    def save_idea(self):
        """Guarda la idea como una nota nativa"""
        titulo = self.title_input.text().strip()
        contenido = self.content_edit.toPlainText().strip()
        
        if not titulo:
            titulo = f"Idea_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        # Extraer tags del contenido
        tags = re.findall(r'#(\w+)', contenido)
        
        # Crear directorio de notas si no existe
        notes_dir = Path("data/notas_rapidas")
        notes_dir.mkdir(parents=True, exist_ok=True)
        
        # Crear archivo Markdown
        safe_title = re.sub(r'[^\w\-]', '_', titulo)
        markdown_path = notes_dir / f"{safe_title}.md"
        
        # Evitar sobrescribir
        counter = 1
        original_path = markdown_path
        while markdown_path.exists():
            markdown_path = notes_dir / f"{safe_title}_{counter}.md"
            counter += 1
        
        # Contenido con frontmatter
        with open(markdown_path, 'w', encoding='utf-8') as f:
            f.write(f"---\n")
            f.write(f"titulo: {titulo}\n")
            f.write(f"fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            if tags:
                f.write(f"tags: {', '.join(tags)}\n")
            f.write(f"tipo: idea_rapida\n")
            f.write(f"---\n\n")
            f.write(f"# {titulo}\n\n")
            f.write(f"{contenido}\n\n")
            
            # Añadir tags al final
            if tags:
                f.write(f"\n---\nTags: {' '.join(f'#{t}' for t in tags)}\n")
        
        # Escanear la nueva nota
        if hasattr(self.indexer, 'scan_directory'):
            QTimer.singleShot(500, lambda: self.indexer.scan_directory(str(notes_dir), recursive=False))
        
        self.accept()
        
        # Mostrar mensaje de éxito (en la consola o en la barra de estado)
        print(f"✅ Idea guardada: {markdown_path.name}")
        if hasattr(self.parent(), 'statusBar'):
            self.parent().statusBar().showMessage(f"✅ Idea guardada: {titulo}", 3000)
    
    def closeEvent(self, event):
        """Limpia recursos al cerrar"""
        if self.hotkey_listener:
            try:
                self.hotkey_listener.stop()
            except:
                pass
        event.accept()