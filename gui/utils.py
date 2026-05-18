"""Utilidades y logging para la GUI"""
import logging
import sys
from pathlib import Path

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
    
    return logger

logger = setup_logging()