#!/usr/bin/env python3
"""
Interfaz gráfica para el Indexador Inteligente de Documentos
Versión 2.1 - Modularizada
"""
import sys
import traceback
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontDatabase

from gui.main_window import DocumentIndexerGUI
from gui.utils import logger

def main():
    app = QApplication(sys.argv)
    
    try:
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        if font:
            font.setPointSize(10)
            app.setFont(font)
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