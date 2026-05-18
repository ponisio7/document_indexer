# test_db.py
import sys
import logging
import traceback
from pathlib import Path
from datetime import datetime

def setup_logging():
    """Configura el sistema de logging para la aplicación"""
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    
    log_file = log_dir / f"test_db_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(funcName)s() - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    
    # Logger específico para test_db
    logger = logging.getLogger('test_db')
    logger.info(f"=== INICIO DE TEST DB ===")
    logger.info(f"Archivo de log: {log_file}")
    logger.info(f"Python version: {sys.version}")
    
    return logger

# Configurar logging al inicio
logger = setup_logging()

try:
    logger.info("Intentando importar Database...")
    from database import Database
    logger.info("✅ Database importado correctamente")
except Exception as e:
    logger.error(f"❌ Error importando Database: {e}")
    logger.error(f"Traceback: {traceback.format_exc()}")
    sys.exit(1)

try:
    logger.info("Definiendo path de la base de datos...")
    db_path = Path(__file__).parent / "index.db"
    logger.info(f"DB Path: {db_path.absolute()}")
    
    logger.info("Creando instancia de Database...")
    db = Database(str(db_path))
    logger.info("✅ Database instanciado correctamente")
    
    logger.info("Obteniendo conexión para el thread...")
    conn = db.get_connection_for_thread()
    logger.info("✅ Conexión obtenida correctamente")
    
    logger.info("Ejecutando consulta SQL...")
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = cursor.fetchall()
    
    table_names = [t['name'] for t in tables] if tables else []
    logger.info(f"Tablas encontradas: {table_names}")
    
    logger.info("Cerrando conexión...")
    conn.close()
    logger.info("✅ Conexión cerrada correctamente")
    
    print("✅ Conexión exitosa")
    logger.info("=== TEST COMPLETADO EXITOSAMENTE ===")
    
except Exception as e:
    logger.error(f"❌ ERROR EN TEST DB: {e}")
    logger.error(f"Traceback completo:\n{traceback.format_exc()}")
    
    # Intentar mostrar información adicional de depuración
    try:
        if 'conn' in locals():
            logger.error("La conexión estaba abierta pero falló")
    except:
        pass
    
    sys.exit(1)