# indexer.py - Versión refactorizada y limpia
import sys
import json
import signal
import logging
import threading
from watcher import FileWatcher
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple

# Módulos internos
from config import Config
from database import Database
from extractor import TextExtractor
from classifier import DocumentClassifier
from scanner import DocumentScanner
from search import DocumentSearch
from integrity import IntegrityChecker


def setup_logging(config=None):
    """Configura el sistema de logging para la aplicación"""
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    
    log_file = log_dir / "monitor.log"
    
    log_level_str = "WARNING"
    if config:
        log_level_str = config.get("logging.level", "INFO")
    
    log_level = getattr(logging, log_level_str.upper(), logging.INFO)
    
    logging.basicConfig(
        level=log_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(funcName)s() - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    
    logger = logging.getLogger('indexer')
    logger.info("=" * 80)
    logger.info("=== INICIO DE APLICACIÓN INDEXER ===")
    logger.info(f"Archivo de log único: {log_file}")
    logger.info(f"Python version: {sys.version}")
    logger.info(f"Log level: {log_level_str}")
    logger.info("=" * 80)
    
    return logger


logger = None


class DocumentIndexer:
    """Clase principal que orquesta toda la aplicación"""
    
    def __init__(self, config_path: Optional[str] = None):
        """Inicializa el indexador con configuración y soporte de embeddings"""
        global logger
        
        self.logger = logging.getLogger('indexer.DocumentIndexer')
        self.logger.info("🚀 Inicializando DocumentIndexer V2 con soporte de embeddings...")
        
        try:
            # Cargar configuración
            self.config = Config(config_path)
            self.logger.debug(f"Configuración cargada desde: {config_path or 'default'}")
            
            # Inicializar base de datos
            db_path = self.config.get("database.path")
            self.logger.debug(f"Base de datos: {db_path}")
            self.db = Database(db_path)
            
            # Inicializar extractor de texto
            self.extractor = TextExtractor()
            self.logger.debug("TextExtractor inicializado")
            
            # Inicializar clasificador IA (DeepSeek) si hay API key
            api_key = self.config.get("deepseek.api_key")
            if api_key and api_key != "":
                try:
                    self.classifier = DocumentClassifier(api_key, self.config)
                    self.logger.info("✅ Clasificador IA inicializado correctamente")
                except Exception as e:
                    self.logger.error(f"Error inicializando clasificador: {e}", exc_info=True)
                    self.classifier = None
            else:
                self.classifier = None
                self.logger.warning("⚠️ No se encontró API key de DeepSeek. La clasificación automática no estará disponible.")
            
            # Inicializar scanner V2 (con soporte de embeddings)
            try:
                from scanner_v2 import DocumentScannerV2
                self.scanner = DocumentScannerV2(self.db, self.extractor, self.classifier, self.config)
                self.logger.info("✅ Scanner V2 inicializado con soporte de embeddings")
            except ImportError as e:
                self.logger.warning(f"No se pudo importar ScannerV2, usando Scanner original: {e}")
                self.scanner = DocumentScanner(self.db, self.extractor, self.classifier, self.config)
                self.logger.info("Scanner original inicializado (sin embeddings)")
            
            # Inicializar motor de búsqueda
            self.search_engine = DocumentSearch(self.db)
            self.logger.debug("DocumentSearch inicializado")
            
            # Inicializar verificador de integridad
            self.integrity_checker = IntegrityChecker(self.db, self.config)
            self._watcher: Optional[FileWatcher] = None
            self.logger.debug("IntegrityChecker inicializado")
            
            # Estado interno
            self._scanning = False
            self._stop_requested = False
            
            # Configurar manejador de señales
            signal.signal(signal.SIGINT, self._signal_handler)
            
            # Mostrar estado de embeddings
            if hasattr(self.scanner, 'embedding_engine') and self.scanner.embedding_engine:
                stats = self.scanner.embedding_engine.get_collection_stats()
                self.logger.info(f"✅ Motor de embeddings activo: {stats.get('total_documents', 0)} documentos indexados")
            else:
                self.logger.info("ℹ️ Motor de embeddings no disponible (opcional)")
            
            self.logger.info("✅ DocumentIndexer V2 inicializado correctamente")
            
        except Exception as e:
            self.logger.critical(f"❌ Error fatal inicializando DocumentIndexer: {e}", exc_info=True)
            raise
    
    def _signal_handler(self, signum, frame):
        self.logger.debug(f"Señal recibida: {signum}")
        if self._scanning:
            self.logger.info("Deteniendo escaneo por Ctrl+C...")
            print("\n🛑 Deteniendo escaneo...")
            self.stop_scan()
        else:
            self.logger.info("Saliendo por Ctrl+C...")
            print("\n👋 Saliendo...")
            sys.exit(0)

    # ==================== MANEJO DE ERRORES ====================
    
    def cleanup_old_errors(self, days_old: int = 30) -> int:
        """Limpia registros de error antiguos"""
        self.logger.info(f"Limpiando errores más antiguos que {days_old} días")
        
        try:
            conn = self.db._get_conn()
            cursor = conn.execute("""
                DELETE FROM errores_procesamiento 
                WHERE fecha < datetime('now', ?)
            """, (f'-{days_old} days',))
            conn.commit()
            
            deleted = cursor.rowcount
            self.logger.info(f"Eliminados {deleted} registros de error antiguos")
            return deleted
        except Exception as e:
            self.logger.error(f"Error limpiando errores: {e}")
            return 0

    def get_error_files(self, only_active: bool = True, days: int = 30) -> List[Dict]:
        """Obtiene lista de archivos con errores de procesamiento"""
        self.logger.info(f"Obteniendo archivos con error (activos={only_active}, días={days})")
        
        try:
            conn = self.db._get_conn()
            if only_active:
                cursor = conn.execute("""
                    SELECT id, ruta, error, fecha, solucionado
                    FROM errores_procesamiento
                    WHERE solucionado = 0 AND fecha > datetime('now', ?)
                    ORDER BY fecha DESC
                """, (f'-{days} days',))
            else:
                cursor = conn.execute("""
                    SELECT id, ruta, error, fecha, solucionado
                    FROM errores_procesamiento
                    ORDER BY fecha DESC
                    LIMIT 100
                """)
            
            return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            self.logger.error(f"Error obteniendo archivos con error: {e}")
            return []

    def retry_failed_file(self, filepath: str) -> bool:
        """Reintenta procesar un archivo que falló anteriormente"""
        self.logger.info(f"Reintentando archivo fallido: {filepath}")
        
        try:
            conn = self.db._get_conn()
            success = self.scanner._process_file(filepath, conn)
            
            if success:
                conn.execute("""
                    UPDATE errores_procesamiento 
                    SET solucionado = 1 
                    WHERE ruta = ?
                """, (filepath,))
                conn.commit()
                self.logger.info(f"✅ Reintento exitoso: {filepath}")
                return True
            else:
                self.logger.warning(f"❌ Reintento fallido: {filepath}")
                return False
        except Exception as e:
            self.logger.error(f"Error en reintento: {e}")
            return False

    def reprocess_errors(self, error_type: str = None) -> int:
        """Reintenta procesar archivos con error"""
        self.logger.info(f"Reintentando procesar archivos con error: {error_type or 'todos'}")
        
        try:
            conn = self.db._get_conn()
            
            if error_type:
                cursor = conn.execute("""
                    SELECT ruta FROM errores_procesamiento 
                    WHERE solucionado = 0 AND error LIKE ?
                """, (f'%{error_type}%',))
            else:
                cursor = conn.execute("""
                    SELECT ruta FROM errores_procesamiento 
                    WHERE solucionado = 0
                """)
            
            errors = cursor.fetchall()
            reprocessed = 0
            
            for row in errors:
                filepath = row['ruta']
                self.logger.info(f"Reintentando: {filepath}")
                success = self.scanner._process_file(filepath, conn)
                
                if success:
                    conn.execute("""
                        UPDATE errores_procesamiento 
                        SET solucionado = 1 
                        WHERE ruta = ?
                    """, (filepath,))
                    reprocessed += 1
                    self.logger.info(f"✅ Reintento exitoso: {filepath}")
                else:
                    self.logger.warning(f"❌ Reintento fallido: {filepath}")
            
            conn.commit()
            return reprocessed
        except Exception as e:
            self.logger.error(f"Error reintentando procesar: {e}")
            return 0
    
    # ==================== MÉTODOS DE ESCANEO ====================
    
    def scan_directory(self, directory: str, recursive: bool = True, 
                       force_reindex: bool = False) -> Dict:
        """Escanea un directorio y procesa documentos"""
        self._stop_requested = False
        
        self.logger.info(f"scan_directory() - directorio: {directory}, force_reindex={force_reindex}")
        
        if self._scanning:
            return {"error": "Ya hay un escaneo en progreso"}
        
        if not Path(directory).exists():
            return {"error": f"Directorio no existe: {directory}"}
        
        self._scanning = True
        inicio = datetime.now()
        thread_conn = None
        scan_id = -1
        
        try:
            thread_conn = self.db.get_connection_for_thread()
            scan_id = self._log_scan_start(directory, db_conn=thread_conn)
            
            stats = self.scanner.scan_directory(
                directory, 
                recursive=recursive,
                force_reindex=force_reindex,
                stop_callback=lambda: self._stop_requested,
                db_conn=thread_conn
            )
            
            fin = datetime.now()
            duracion = (fin - inicio).total_seconds()
            
            self._log_scan_end(scan_id, fin, stats.get('procesados', 0), 
                               stats.get('fallidos', 0), 'completado', db_conn=thread_conn)
            
            return {
                "success": True,
                "directorio": directory,
                "archivos_procesados": stats.get('procesados', 0),
                "archivos_fallidos": stats.get('fallidos', 0),
                "archivos_omitidos": stats.get('encontrados', 0) - stats.get('procesados', 0),
                "tiempo_segundos": duracion
            }
        except Exception as e:
            self.logger.error(f"❌ Error en escaneo: {e}", exc_info=True)
            self._log_scan_end(scan_id, datetime.now(), 0, 0, f'error: {str(e)}', db_conn=thread_conn)
            return {"error": str(e), "success": False}
        finally:
            self._scanning = False
            if thread_conn:
                try:
                    thread_conn.close()
                except Exception as e:
                    self.logger.warning(f"Error cerrando conexión: {e}")

    def stop_scan(self):
        """Detiene el escaneo actual"""
        self.logger.info("Deteniendo escaneo solicitado")
        self._stop_requested = True
    
    def is_scanning(self) -> bool:
        return self._scanning
    
    def scan_all_directories(self, force_reindex: bool = False) -> List[Dict]:
        """Escanea todos los directorios configurados"""
        self.logger.info(f"scan_all_directories() llamada, force_reindex={force_reindex}")
        
        results = []
        directories = self.config.get("scan_directories", [])
        exclude_dirs = {'lib', 'bin', 'obj', 'node_modules', '__pycache__', '.git', 'vendor'}
        
        for directory in directories:
            path_obj = Path(directory)
            if path_obj.name.lower() in exclude_dirs:
                self.logger.info(f"Omitiendo carpeta de sistema: {directory}")
                continue
                
            if path_obj.exists():
                result = self.scan_directory(directory, force_reindex=force_reindex)
                results.append(result)
        
        return results
    
    # ==================== MÉTODOS DE BÚSQUEDA ====================
    
    def search(self, query: str, limit: int = 100) -> List[Dict]:
        """Busca documentos por texto completo"""
        self.logger.debug(f"Búsqueda: '{query}' (limit: {limit})")
        try:
            return self.search_engine.search_fulltext(query, limit)
        except Exception as e:
            self.logger.error(f"Error en búsqueda: {e}", exc_info=True)
            return []
    
    def search_documents_by_name(self, name_query: str, limit: int = 20) -> List[Dict]:
        """Busca documentos por nombre"""
        self.logger.info(f"Buscando documentos con nombre: '{name_query}'")
        try:
            conn = self.db._get_conn()
            cursor = conn.execute("""
                SELECT id, nombre, ruta, categoria, prioridad_score, texto_extraido
                FROM documentos 
                WHERE nombre LIKE ? OR texto_extraido LIKE ?
                ORDER BY prioridad_score DESC
                LIMIT ?
            """, (f'%{name_query}%', f'%{name_query}%', limit))
            return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            self.logger.error(f"Error en search_documents_by_name: {e}")
            return []
    
    def get_documents_by_keyword(self, keyword: str, limit: int = 100) -> List[Dict]:
        """Obtiene documentos que contienen una palabra clave específica"""
        self.logger.info(f"Buscando documentos con palabra clave: '{keyword}'")
        try:
            return self.db.get_documents_by_keyword(keyword, limit)
        except Exception as e:
            self.logger.error(f"Error en get_documents_by_keyword: {e}")
            return []
    
    # ==================== BÚSQUEDA SEMÁNTICA ====================
    
    def semantic_search(self, query: str, limit: int = 20) -> List[Dict]:
        """Búsqueda semántica usando embeddings"""
        self.logger.info(f"🔍 Búsqueda semántica: '{query[:50]}'")
        try:
            if hasattr(self.scanner, 'semantic_search'):
                return self.scanner.semantic_search(query, limit)
            else:
                self.logger.warning("Scanner no soporta búsqueda semántica")
                return []
        except Exception as e:
            self.logger.error(f"Error en búsqueda semántica: {e}")
            return []

    def hybrid_search(self, query: str, limit: int = 20) -> List[Dict]:
        """Búsqueda híbrida (semántica + tradicional)"""
        self.logger.info(f"🔍 Búsqueda híbrida: '{query[:50]}'")
        try:
            if hasattr(self.scanner, 'hybrid_search'):
                return self.scanner.hybrid_search(query, limit)
            else:
                return self.search(query, limit)
        except Exception as e:
            self.logger.error(f"Error en búsqueda híbrida: {e}")
            return []
    
    # ==================== MÉTODOS DE INTEGRIDAD ====================
    
    def check_integrity(self) -> Dict:
        """Verifica la integridad de todos los documentos indexados"""
        self.logger.info("Verificando integridad de documentos")
        return self.integrity_checker.get_integrity_report()
    
    def get_missing_documents(self) -> List[Dict]:
        """Retorna lista de documentos que no existen en el sistema de archivos"""
        self.logger.debug("Obteniendo documentos faltantes")
        return self.integrity_checker.check_all_documents()
    
    def delete_missing_documents(self, missing_docs: List[Dict] = None) -> int:
        """Elimina documentos faltantes de la BD"""
        if missing_docs is None:
            missing_docs = self.get_missing_documents()
        
        if not missing_docs:
            return 0
        
        doc_ids = [doc['id'] for doc in missing_docs]
        return self.db.delete_documents_batch(doc_ids)
    
    def delete_missing_document(self, doc_id: int) -> bool:
        """Elimina un documento faltante de la base de datos"""
        self.logger.info(f"Eliminando documento faltante {doc_id}")
        return self.db.delete_document(doc_id)
    
    def cleanup_missing_documents(self) -> int:
        """Alias de delete_missing_documents para mantener compatibilidad"""
        return self.delete_missing_documents()
    
    def recover_missing_document(self, doc_id: int, new_path: str = None) -> bool:
        """Intenta recuperar un documento faltante desde la papelera"""
        self.logger.info(f"Intentando recuperar documento {doc_id}")
        doc = self.db.get_documento(doc_id)
        if not doc:
            self.logger.error(f"Documento {doc_id} no encontrado en BD")
            return False
        
        original_path = doc.get('ruta')
        if not original_path:
            self.logger.error(f"Documento {doc_id} no tiene ruta")
            return False
        
        return self.integrity_checker.attempt_recovery(doc_id, original_path, new_path)
    
    def fix_missing_documents(self, auto_recover: bool = True) -> Dict:
        """Intenta reparar automáticamente documentos faltantes"""
        self.logger.info(f"Iniciando reparación automática (auto_recover={auto_recover})")
        
        missing = self.get_missing_documents()
        result = {'total_found': len(missing), 'recovered': 0, 'deleted': 0, 'failed': 0, 'details': []}
        
        for doc in missing:
            if auto_recover:
                recovered = self.integrity_checker.attempt_recovery(doc['id'], doc['path'])
                if recovered:
                    result['recovered'] += 1
                    result['details'].append({'id': doc['id'], 'action': 'recovered'})
                else:
                    self.db.delete_document(doc['id'])
                    result['deleted'] += 1
                    result['details'].append({'id': doc['id'], 'action': 'deleted'})
            else:
                self.db.delete_document(doc['id'])
                result['deleted'] += 1
        
        result['failed'] = result['total_found'] - result['recovered'] - result['deleted']
        return result
    
    # ==================== MÉTODOS DE FILTRADO ====================
    
    def get_by_category(self, category: str, limit: int = 100) -> List[Dict]:
        """Obtiene documentos por categoría"""
        try:
            return self.db.get_by_category(category, limit)
        except Exception as e:
            self.logger.error(f"Error obteniendo por categoría: {e}")
            return []
    
    def get_priority_documents(self, min_score: int = 5, limit: int = 50) -> List[Dict]:
        """Obtiene documentos de alta prioridad"""
        try:
            return self.db.get_priority_documents(min_score, limit)
        except Exception as e:
            self.logger.error(f"Error obteniendo documentos prioritarios: {e}")
            return []
    
    def get_pending_income_ideas(self, limit: int = 50) -> List[Dict]:
        """Obtiene ideas con potencial de ingresos"""
        try:
            return self.db.get_pending_income_ideas(limit)
        except Exception as e:
            self.logger.error(f"Error obteniendo ideas de ingresos: {e}")
            return []
    
    def get_upcoming_dates(self, days_ahead: int = 30) -> List[Dict]:
        """Obtiene documentos con fechas importantes próximas"""
        try:
            return self.db.get_upcoming_dates(days_ahead)
        except Exception as e:
            self.logger.error(f"Error obteniendo fechas próximas: {e}")
            return []
    
    def get_recent_documents(self, days: int = 7, limit: int = 100) -> List[Dict]:
        """Obtiene documentos recientes"""
        try:
            return self.db.get_recent_documents(days, limit)
        except Exception as e:
            self.logger.error(f"Error obteniendo documentos recientes: {e}")
            return []
    
    def get_unread_documents(self, limit: int = 100) -> List[Dict]:
        """Obtiene documentos no accedidos"""
        try:
            return self.db.get_unread_documents(limit)
        except Exception as e:
            self.logger.error(f"Error en get_unread_documents: {e}")
            return []
    
    def get_documents_with_dates(self) -> List[Dict]:
        """Obtiene documentos con fechas importantes"""
        return self.db.get_documents_with_dates()
    
    def get_documents_by_date_status(self, days_ahead: int = 30) -> Dict:
        """Obtiene documentos organizados por estado de fecha"""
        self.logger.info(f"Obteniendo documentos por estado de fecha (days_ahead={days_ahead})")
        
        try:
            today = datetime.now().date()
            conn = self.db._get_conn()
            cursor = conn.execute("""
                SELECT id, nombre, categoria, fecha_importante, prioridad_score, 
                       potencial_ingresos, ruta, resumen
                FROM documentos 
                WHERE fecha_importante IS NOT NULL AND fecha_importante != ''
                ORDER BY fecha_importante ASC
            """)
            
            upcoming = []
            past = []
            
            for row in cursor.fetchall():
                doc = dict(row)
                try:
                    important_date = doc.get('fecha_importante')
                    if isinstance(important_date, str):
                        date_obj = None
                        for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%Y/%m/%d', '%d-%m-%Y',
                                    '%d/%m/%y', '%d-%m-%y', '%y/%m/%d', '%y-%m-%d']:
                            try:
                                date_obj = datetime.strptime(important_date, fmt).date()
                                break
                            except:
                                continue
                        
                        if date_obj:
                            doc['fecha_obj'] = date_obj
                            doc['fecha_str'] = date_obj.strftime('%Y-%m-%d')
                            doc['dias_diferencia'] = (date_obj - today).days
                            
                            if date_obj >= today:
                                doc['estado'] = 'upcoming'
                                doc['estado_texto'] = '📅 Próximo'
                                doc['estado_color'] = '#ffc107' if doc['dias_diferencia'] <= 7 else '#28a745'
                                upcoming.append(doc)
                            else:
                                doc['estado'] = 'past'
                                doc['estado_texto'] = '⏰ Vencido'
                                doc['estado_color'] = '#dc3545'
                                past.append(doc)
                except Exception as e:
                    self.logger.warning(f"Error parseando fecha para doc {doc.get('id')}: {e}")
                    continue
            
            upcoming.sort(key=lambda x: x.get('dias_diferencia', 999))
            past.sort(key=lambda x: x.get('dias_diferencia', -999), reverse=True)
            
            cursor_no_date = conn.execute("""
                SELECT COUNT(*) as count FROM documentos 
                WHERE fecha_importante IS NULL OR fecha_importante = ''
            """)
            no_date_count = cursor_no_date.fetchone()['count']
            
            return {
                'upcoming': upcoming,
                'past': past,
                'upcoming_count': len(upcoming),
                'past_count': len(past),
                'no_date_count': no_date_count,
                'today': today.strftime('%Y-%m-%d')
            }
        except Exception as e:
            self.logger.error(f"Error en get_documents_by_date_status: {e}")
            return {'upcoming': [], 'past': [], 'upcoming_count': 0, 'past_count': 0, 'no_date_count': 0}
    
    # ==================== MÉTODOS DE ACTUALIZACIÓN ====================
    
    def update_category(self, doc_id: int, category: str) -> bool:
        """Actualiza la categoría de un documento"""
        try:
            self.db.update_categoria(doc_id, category)
            return True
        except Exception as e:
            self.logger.error(f"Error actualizando categoría: {e}")
            return False
    
    def reclassify_document(self, doc_id: int) -> Optional[Dict]:
        """Reclasifica un documento específico"""
        if not self.classifier:
            print("❌ Clasificador no disponible")
            return None
        
        try:
            doc = self.db.get_documento(doc_id)
            if not doc or not doc.get('texto_extraido'):
                return None
            
            result = self.classifier.classify(doc['nombre'], doc['texto_extraido'])
            
            if result:
                self.db.update_categoria(doc_id, result['categoria'])
                self.db.update_document_metadata(doc_id, result['resumen'], 
                                                 result['palabras_clave'], result['confianza'])
                if 'sugerencias' in result:
                    self.db.update_sugerencias(doc_id, result['sugerencias'])
                self.db._get_conn().commit()
                return result
            return None
        except Exception as e:
            self.logger.error(f"Error en reclasificación: {e}")
            return None
    
    # ==================== ESTADÍSTICAS ====================
    
    def get_stats(self) -> Dict:
        """Obtiene estadísticas generales"""
        try:
            missing_count = len(self.get_missing_documents())
            return {
                "general": self.db.get_total_stats(),
                "por_categoria": self.db.get_categories_stats(),
                "recientes": len(self.db.get_recent_documents(7)),
                "no_accedidos": len(self.db.get_unread_documents()),
                "sugerencias": self.db.get_suggestions_summary(),
                "documentos_faltantes": missing_count
            }
        except Exception as e:
            self.logger.error(f"Error en estadísticas: {e}")
            return {}
    
    def get_dashboard_data(self) -> Dict:
        """Obtiene datos para el dashboard"""
        try:
            stats = self.db.get_total_stats()
            suggestions = self.db.get_suggestions_summary()
            categories = self.db.get_categories_stats()
            missing_count = len(self.get_missing_documents())
            
            return {
                "total_documentos": stats['total_documentos'],
                "documentos_prioritarios": stats['documentos_prioritarios'],
                "ideas_con_ingresos": stats['total_ideas_ingresos'],
                "documentos_con_fecha": suggestions.get('documentos_con_fecha', 0),
                "alta_prioridad": suggestions.get('alta_prioridad', 0),
                "por_categoria": categories,
                "proximas_fechas": self.get_upcoming_dates(14),
                "pendientes_ingresos": self.get_pending_income_ideas(10),
                "documentos_faltantes": missing_count
            }
        except Exception as e:
            self.logger.error(f"Error en dashboard: {e}")
            return {}
    
    def get_keywords_statistics(self, limit: int = 100, min_occurrence: int = 1) -> List[Tuple[str, int]]:
        """Obtiene estadísticas de palabras clave"""
        self.logger.debug(f"Obteniendo estadísticas de palabras clave (limit={limit})")
        try:
            return self.db.get_keywords_statistics(limit, min_occurrence)
        except Exception as e:
            self.logger.error(f"Error en get_keywords_statistics: {e}")
            return []
    
    def get_keyword_categories_summary(self) -> Dict:
        """Obtiene resumen de palabras clave por categoría"""
        self.logger.debug("Obteniendo resumen de palabras clave por categoría")
        try:
            return self.db.get_keyword_categories_summary()
        except Exception as e:
            self.logger.error(f"Error en get_keyword_categories_summary: {e}")
            return {}
    
    # ==================== EMBEDDINGS Y RELACIONES SEMÁNTICAS ====================
    
    def rebuild_embeddings(self) -> int:
        """Reconstruye el índice de embeddings"""
        self.logger.info("🔄 Reconstruyendo índice de embeddings...")
        try:
            if hasattr(self.scanner, 'rebuild_all_embeddings'):
                return self.scanner.rebuild_all_embeddings()
            else:
                self.logger.error("Scanner no soporta reconstrucción de embeddings")
                return 0
        except Exception as e:
            self.logger.error(f"Error reconstruyendo embeddings: {e}")
            return 0

    def get_embedding_stats(self) -> Dict:
        """Estadísticas del motor de embeddings"""
        try:
            if hasattr(self.scanner, 'embedding_engine') and self.scanner.embedding_engine:
                engine = self.scanner.embedding_engine
                return {
                    'available': True,
                    'total_documents': engine.collection.count(),
                    'model': engine.model_name,
                    'dimension': engine.model.get_embedding_dimension(),
                    'collection_name': engine.collection_name
                }
            else:
                return {'available': False, 'error': 'Embeddings no disponibles', 'total_documents': 0}
        except Exception as e:
            self.logger.error(f'Error en get_embedding_stats: {e}')
            return {'available': False, 'error': str(e), 'total_documents': 0}
    
    def get_related_ideas(self, doc_id: int, limit: int = 5) -> List[Dict]:
        """Obtiene ideas relacionadas semánticamente a un documento"""
        self.logger.info(f"Obteniendo ideas relacionadas para documento {doc_id}")
        try:
            return self.db.get_related_ideas(doc_id, limit)
        except Exception as e:
            self.logger.error(f"Error obteniendo ideas relacionadas: {e}")
            return []

    def rebuild_relations(self, similitud_minima: float = 0.55) -> int:
        """Reconstruye todas las relaciones semánticas (migración)"""
        self.logger.info("Reconstruyendo todas las relaciones semánticas...")
        try:
            if hasattr(self.scanner, 'rebuild_all_relations'):
                return self.scanner.rebuild_all_relations(similitud_minima)
            else:
                self.logger.error("Scanner no soporta reconstrucción de relaciones")
                return 0
        except Exception as e:
            self.logger.error(f"Error reconstruyendo relaciones: {e}")
            return 0

    def get_document_network(self, doc_id: int, depth: int = 2) -> Dict:
        """Obtiene la red de conexiones de un documento para visualización"""
        try:
            return self.db.get_document_network(doc_id, depth)
        except Exception as e:
            self.logger.error(f"Error obteniendo red de documento: {e}")
            return {'nodes': [], 'edges': []}
    
    # ==================== EXPORTACIÓN ====================
    
    def export_to_json(self, output_path: str, category: str = None) -> int:
        """Exporta documentos a JSON"""
        try:
            if category:
                docs = self.db.get_by_category(category, limit=999999)
            else:
                conn = self.db._get_conn()
                cursor = conn.execute("SELECT * FROM documentos")
                docs = [dict(row) for row in cursor.fetchall()]
            
            for doc in docs:
                if doc.get('sugerencias'):
                    try:
                        doc['sugerencias'] = json.loads(doc['sugerencias'])
                    except:
                        pass
                if doc.get('palabras_clave'):
                    try:
                        doc['palabras_clave'] = json.loads(doc['palabras_clave'])
                    except:
                        pass
            
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(docs, f, indent=2, ensure_ascii=False, default=str)
            
            return len(docs)
        except Exception as e:
            self.logger.error(f"Error exportando: {e}")
            return 0
    
    def vacuum_database(self) -> bool:
        """Optimiza la base de datos"""
        try:
            self.db.vacuum()
            return True
        except Exception as e:
            self.logger.error(f"Error en vacuum: {e}")
            return False
    
    # ==================== WATCHER ====================
    
    def start_watcher(self, on_file_processed=None):
        if self._watcher and self._watcher.is_running():
            self.logger.warning("Watcher ya está activo")
            return False
        self._watcher = FileWatcher(self.scanner, self.config, on_file_processed)
        self._watcher.start()
        return True

    def stop_watcher(self):
        if self._watcher:
            self._watcher.stop()
            self._watcher = None

    def watcher_status(self) -> dict:
        if not self._watcher or not self._watcher.is_running():
            return {"running": False, "queue_size": 0}
        return {"running": True, "queue_size": self._watcher.queue_size()}
    
    # ==================== LOGGING ====================
    
    def _log_scan_start(self, directory: str, db_conn=None) -> int:
        conn = db_conn if db_conn else self.db._get_conn()
        try:
            cursor = conn.execute("""
                INSERT INTO historial_escaneo (fecha_inicio, directorio, estado)
                VALUES (?, ?, ?)
            """, (datetime.now().isoformat(), directory, 'iniciado'))
            conn.commit()
            return cursor.lastrowid
        except Exception as e:
            self.logger.error(f"Error registrando inicio: {e}")
            return -1
    
    def _log_scan_end(self, scan_id: int, end_time: datetime, 
                      processed: int, failed: int, status: str, db_conn=None):
        if scan_id == -1:
            return
        conn = db_conn if db_conn else self.db._get_conn()
        try:
            conn.execute("""
                UPDATE historial_escaneo 
                SET fecha_fin = ?, archivos_procesados = ?, archivos_fallidos = ?, estado = ?
                WHERE id = ?
            """, (end_time.isoformat(), processed, failed, status, scan_id))
            conn.commit()
        except Exception as e:
            self.logger.error(f"Error registrando fin: {e}")
    
    # ==================== CIERRE ====================
    
    def close(self):
        """Cierra todas las conexiones"""
        self.logger.info("Cerrando DocumentIndexer...")
        try:
            if hasattr(self, 'db') and self.db:
                self.db.close()
        except Exception as e:
            self.logger.error(f"Error cerrando DB: {e}")


def print_banner():
    print("""
╔══════════════════════════════════════════════════════════════╗
║     📚 INDEXADOR INTELIGENTE DE DOCUMENTOS con IA v2.1      ║
║                                                              ║
║  Clasificación automática + Sugerencias + Priorización      ║
║  + Verificación de Integridad + Recuperación desde Papelera ║
╚══════════════════════════════════════════════════════════════╝
    """)


def main():
    import argparse
    
    global logger
    logger = setup_logging()
    print_banner()
    
    parser = argparse.ArgumentParser(description="Indexador Inteligente de Documentos")
    parser.add_argument("--config", help="Ruta al archivo de configuración")
    subparsers = parser.add_subparsers(dest="command", help="Comandos")
    
    # Comandos de escaneo
    scan_parser = subparsers.add_parser("scan", help="Escanea documentos")
    scan_parser.add_argument("path", nargs="?", help="Directorio a escanear (opcional)")
    scan_parser.add_argument("--no-recursive", action="store_true", help="No escanear subdirectorios")
    scan_parser.add_argument("--force", action="store_true", help="Forzar reindexación aunque ya existan")
    
    # Búsqueda
    search_parser = subparsers.add_parser("search", help="Busca documentos")
    search_parser.add_argument("query", help="Término de búsqueda")
    search_parser.add_argument("--limit", type=int, default=20, help="Límite de resultados")
    
    # Búsqueda semántica
    semantic_parser = subparsers.add_parser("semantic", help="Búsqueda semántica con embeddings")
    semantic_parser.add_argument("query", help="Término de búsqueda")
    semantic_parser.add_argument("--limit", type=int, default=10, help="Límite de resultados")
    
    # Búsqueda híbrida
    hybrid_parser = subparsers.add_parser("hybrid", help="Búsqueda híbrida (semántica + texto)")
    hybrid_parser.add_argument("query", help="Término de búsqueda")
    hybrid_parser.add_argument("--limit", type=int, default=20, help="Límite de resultados")
    
    # Filtros
    subparsers.add_parser("priority", help="Muestra documentos prioritarios")
    subparsers.add_parser("income", help="Muestra ideas con potencial de ingresos")
    date_parser = subparsers.add_parser("dates", help="Muestra fechas importantes")
    date_parser.add_argument("--days", type=int, default=30, help="Días hacia adelante")
    
    # Clasificación
    reclas_parser = subparsers.add_parser("reclass", help="Reclasifica un documento")
    reclas_parser.add_argument("doc_id", type=int, help="ID del documento")
    
    # Estadísticas
    subparsers.add_parser("stats", help="Muestra estadísticas generales")
    subparsers.add_parser("dashboard", help="Muestra datos del dashboard")
    
    # Exportación
    export_parser = subparsers.add_parser("export", help="Exporta documentos a JSON")
    export_parser.add_argument("output", help="Archivo de salida")
    export_parser.add_argument("--category", help="Filtrar por categoría")
    
    # Integridad y mantenimiento
    integrity_parser = subparsers.add_parser("integrity", help="Verifica integridad de documentos")
    integrity_parser.add_argument("--fix", action="store_true", help="Reparar automáticamente")
    integrity_parser.add_argument("--delete-only", action="store_true", help="Solo eliminar faltantes")
    
    recover_parser = subparsers.add_parser("recover", help="Recupera documento faltante")
    recover_parser.add_argument("doc_id", type=int, nargs="?", help="ID del documento (opcional)")
    recover_parser.add_argument("--path", help="Nueva ruta del documento")
    
    delete_missing_parser = subparsers.add_parser("delete-missing", help="Elimina documentos faltantes")
    delete_missing_parser.add_argument("doc_id", type=int, nargs="?", help="ID específico (opcional)")
    
    subparsers.add_parser("cleanup", help="Limpia referencias huérfanas")
    subparsers.add_parser("vacuum", help="Optimiza la base de datos")
    
    # NUEVO: Reconstrucción de embeddings
    rebuild_embeddings_parser = subparsers.add_parser("rebuild-embeddings", 
        help="Reconstruye el índice de embeddings desde los documentos existentes")
    
    # NUEVO: Reconstrucción de relaciones semánticas
    relations_parser = subparsers.add_parser("build-relations", 
        help="Construye relaciones semánticas entre documentos")
    relations_parser.add_argument("--min-similarity", type=float, default=0.55, 
        help="Similitud mínima para conectar documentos (0-1)")
    relations_parser.add_argument("--rebuild", action="store_true", 
        help="Reconstruir desde cero (limpia relaciones existentes)")
    
    # NUEVO: Mostrar red de conexiones
    network_parser = subparsers.add_parser("network", 
        help="Muestra la red de conexiones de un documento")
    network_parser.add_argument("doc_id", type=int, help="ID del documento")
    network_parser.add_argument("--depth", type=int, default=2, 
        help="Profundidad de la red (1-3)")
    
    # NUEVO: Relaciones de un documento
    related_parser = subparsers.add_parser("related", 
        help="Muestra ideas relacionadas a un documento")
    related_parser.add_argument("doc_id", type=int, help="ID del documento")
    related_parser.add_argument("--limit", type=int, default=10, 
        help="Número de relaciones a mostrar")
    
    # NUEVO: Estadísticas de embeddings
    subparsers.add_parser("embedding-stats", 
        help="Muestra estadísticas del motor de embeddings")
    
    # NUEVO: Watcher
    watcher_parser = subparsers.add_parser("watcher", 
        help="Controla el watcher de archivos")
    watcher_parser.add_argument("action", choices=["start", "stop", "status"], 
        help="Acción a realizar")
    
    args = parser.parse_args()
    indexer = None
    
    try:
        indexer = DocumentIndexer(args.config if hasattr(args, 'config') else None)
        
        if args.command == "scan":
            if args.path:
                result = indexer.scan_directory(args.path, 
                    recursive=not args.no_recursive, 
                    force_reindex=args.force)
            else:
                result = indexer.scan_all_directories(force_reindex=args.force)
            print(json.dumps(result, indent=2, default=str))
        
        elif args.command == "search":
            results = indexer.search(args.query, args.limit)
            if results:
                print(f"\n🔍 Resultados para '{args.query}': ({len(results)} documentos)\n")
                for r in results[:20]:
                    print(f"📄 {r['nombre']}")
                    print(f"   Categoría: {r.get('categoria', 'sin_clasificar')}")
                    if r.get('snippet'):
                        print(f"   {r['snippet'][:200]}\n")
            else:
                print(f"\n❌ No se encontraron resultados")
        
        elif args.command == "semantic":
            results = indexer.semantic_search(args.query, args.limit)
            if results:
                print(f"\n🔍 Búsqueda semántica para '{args.query}': ({len(results)} resultados)\n")
                for r in results:
                    sim_pct = r.get('similarity_percent', r.get('similarity', 0) * 100)
                    print(f"📄 [{sim_pct:.1f}%] {r.get('nombre', 'Sin título')}")
                    print(f"   Categoría: {r.get('categoria', 'sin_clasificar')}\n")
            else:
                print(f"\n❌ No se encontraron resultados semánticos")
        
        elif args.command == "hybrid":
            results = indexer.hybrid_search(args.query, args.limit)
            if results:
                print(f"\n🔍 Búsqueda híbrida para '{args.query}': ({len(results)} resultados)\n")
                for r in results:
                    score = r.get('total_score', r.get('similarity', 0))
                    print(f"📄 [{score:.2f}] {r.get('nombre', 'Sin título')}")
                    print(f"   Categoría: {r.get('categoria', 'sin_clasificar')}")
                    if r.get('snippet'):
                        print(f"   {r['snippet'][:150]}\n")
            else:
                print(f"\n❌ No se encontraron resultados")
        
        elif args.command == "priority":
            docs = indexer.get_priority_documents(min_score=5, limit=30)
            if docs:
                print(f"\n⭐ DOCUMENTOS PRIORITARIOS ({len(docs)})\n")
                for doc in docs:
                    print(f"[{doc.get('prioridad_score', 0)}] {doc['nombre']}")
                    print(f"   Categoría: {doc['categoria']}")
                    if doc.get('potencial_ingresos'):
                        print(f"   💰 Potencial de ingresos\n")
            else:
                print("\n✅ No hay documentos prioritarios")
        
        elif args.command == "income":
            docs = indexer.get_pending_income_ideas(30)
            if docs:
                print(f"\n💰 IDEAS CON POTENCIAL DE INGRESOS ({len(docs)})\n")
                for doc in docs:
                    print(f"📄 {doc['nombre']}")
                    print(f"   Categoría: {doc['categoria']}")
                    if doc.get('fecha_importante'):
                        print(f"   📅 Fecha: {doc['fecha_importante']}\n")
            else:
                print("\n💡 No se encontraron ideas")
        
        elif args.command == "dates":
            docs = indexer.get_upcoming_dates(args.days)
            if docs:
                print(f"\n📅 FECHAS IMPORTANTES (próximos {args.days} días)\n")
                for doc in docs:
                    print(f"📅 {doc.get('fecha_importante', 'N/A')}: {doc['nombre']}")
                    print(f"   Categoría: {doc.get('categoria', 'N/A')}\n")
            else:
                print(f"\n📅 No hay fechas importantes en los próximos {args.days} días")
        
        elif args.command == "reclass":
            result = indexer.reclassify_document(args.doc_id)
            if result:
                print(f"\n✅ Documento reclasificado: {result['categoria']}")
                print(f"   Confianza: {result.get('confianza', 0):.1%}")
                print(f"   Resumen: {result.get('resumen', '')[:100]}")
            else:
                print(f"\n❌ No se pudo reclasificar el documento {args.doc_id}")
        
        elif args.command == "stats":
            stats = indexer.get_stats()
            general = stats.get('general', {})
            sugerencias = stats.get('sugerencias', {})
            
            print(f"\n📊 ESTADÍSTICAS GENERALES")
            print(f"   {'=' * 40}")
            print(f"   📄 Total documentos: {general.get('total_documentos', 0)}")
            print(f"   📂 Total categorías: {general.get('total_categorias', 0)}")
            print(f"   ⭐ Documentos prioritarios: {general.get('documentos_prioritarios', 0)}")
            print(f"   💰 Ideas con ingresos: {general.get('total_ideas_ingresos', 0)}")
            print(f"   📅 Documentos con fecha: {sugerencias.get('documentos_con_fecha', 0)}")
            print(f"   🗑️ Documentos faltantes: {stats.get('documentos_faltantes', 0)}")
            print(f"   📏 Bytes totales: {general.get('bytes_totales', 0):,}")
            
            por_categoria = stats.get('por_categoria', {})
            if por_categoria:
                print(f"\n📊 POR CATEGORÍA")
                for cat, data in sorted(por_categoria.items(), key=lambda x: x[1].get('total', 0), reverse=True):
                    print(f"   {cat}: {data.get('total', 0)} documentos")
        
        elif args.command == "dashboard":
            data = indexer.get_dashboard_data()
            print(f"\n📊 DASHBOARD")
            print(f"   📄 Total: {data.get('total_documentos', 0)}")
            print(f"   ⭐ Prioritarios: {data.get('documentos_prioritarios', 0)}")
            print(f"   💰 Ingresos: {data.get('ideas_con_ingresos', 0)}")
            print(f"   🗑️ Faltantes: {data.get('documentos_faltantes', 0)}")
        
        elif args.command == "export":
            count = indexer.export_to_json(args.output, args.category)
            print(f"✅ Exportados {count} documentos a {args.output}")
        
        elif args.command == "integrity":
            if args.fix:
                result = indexer.fix_missing_documents(auto_recover=not args.delete_only)
                print(f"\n✅ REPARACIÓN: {result['recovered']} recuperados, {result['deleted']} eliminados")
            else:
                report = indexer.check_integrity()
                print(f"\n📊 INTEGRIDAD")
                print(f"   Total faltantes: {report.get('total_missing', 0)}")
                print(f"   Recuperables: {report.get('recoverable', 0)}")
        
        elif args.command == "recover":
            if args.doc_id:
                success = indexer.recover_missing_document(args.doc_id, args.path)
                print(f"{'✅' if success else '❌'} Documento {args.doc_id} {'recuperado' if success else 'no recuperado'}")
            else:
                missing = indexer.get_missing_documents()
                recovered = sum(1 for doc in missing if indexer.recover_missing_document(doc['id']))
                print(f"✅ Recuperados {recovered} de {len(missing)} documentos")
        
        elif args.command == "delete-missing":
            if args.doc_id:
                success = indexer.delete_missing_document(args.doc_id)
                print(f"{'✅' if success else '❌'} Documento {args.doc_id} eliminado")
            else:
                count = indexer.delete_missing_documents()
                print(f"✅ Eliminados {count} documentos faltantes")
        
        elif args.command == "cleanup":
            count = indexer.delete_missing_documents()
            print(f"🧹 Eliminadas {count} referencias huérfanas")
        
        elif args.command == "vacuum":
            success = indexer.vacuum_database()
            print(f"{'✅' if success else '❌'} Base de datos optimizada")
        
        elif args.command == "rebuild-embeddings":
            print("🔄 Reconstruyendo índice de embeddings...")
            count = indexer.rebuild_embeddings()
            print(f"✅ Índice reconstruido: {count} documentos")
        
        elif args.command == "embedding-stats":
            stats = indexer.get_embedding_stats()
            if stats.get('available'):
                print(f"\n🔢 ESTADÍSTICAS DE EMBEDDINGS")
                print(f"   📊 Documentos: {stats.get('total_documents', 0)}")
                print(f"   🤖 Modelo: {stats.get('model', 'N/A')}")
                print(f"   📏 Dimensión: {stats.get('dimension', 0)}")
            else:
                print(f"\n❌ Embeddings no disponibles")
        
        elif args.command == "build-relations":
            if not args.rebuild:
                print("⚠️ Usa --rebuild para reconstruir todas las relaciones")
            else:
                print(f"🔄 Reconstruyendo relaciones semánticas...")
                count = indexer.rebuild_relations(args.min_similarity)
                print(f"✅ {count} relaciones construidas")
        
        elif args.command == "related":
            relations = indexer.get_related_ideas(args.doc_id, args.limit)
            if relations:
                print(f"\n🔗 IDEAS RELACIONADAS para documento ID {args.doc_id}")
                for r in relations:
                    sim = r.get('similitud', 0) * 100
                    print(f"   [{sim:.1f}%] {r.get('nombre', 'Sin título')}")
                    print(f"      Categoría: {r.get('categoria', 'N/A')}")
            else:
                print(f"\n❌ No se encontraron relaciones")
        
        elif args.command == "network":
            network = indexer.get_document_network(args.doc_id, min(args.depth, 3))
            print(f"\n🌐 RED para documento ID {args.doc_id}")
            print(f"   📊 Nodos: {network.get('total_nodes', 0)}")
            print(f"   🔗 Conexiones: {network.get('total_edges', 0)}")
        
        elif args.command == "watcher":
            if args.action == "start":
                if indexer.start_watcher():
                    print("✅ Watcher iniciado")
                else:
                    print("❌ No se pudo iniciar")
            elif args.action == "stop":
                indexer.stop_watcher()
                print("✅ Watcher detenido")
            elif args.action == "status":
                status = indexer.watcher_status()
                print(f"✅ Watcher {'activo' if status.get('running') else 'inactivo'}")
        
        else:
            parser.print_help()
    
    except Exception as e:
        logger.critical(f"Error fatal: {e}", exc_info=True)
        print(f"\n❌ Error fatal: {e}")
        return 1
    
    finally:
        if indexer:
            indexer.close()
    
    return 0


if __name__ == "__main__":
    sys.exit(main())