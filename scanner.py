# scanner.py - VERSIÓN PARALELA CON THREADPOOLEXECUTOR
import os
import json
import logging
import sys
import traceback
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime
from typing import Dict, Optional, Callable, Set, List, Tuple
from datetime import datetime, timedelta
import time

# Configurar logger para este módulo
logger = logging.getLogger(__name__)

def setup_logging():
    """Configura el sistema de logging para la aplicación"""
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    
    log_file = log_dir / "monitor.log"
    
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.DEBUG,
            format='%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(funcName)s() - %(message)s',
            handlers=[
                logging.FileHandler(log_file, encoding='utf-8'),
                logging.StreamHandler()
            ]
        )
    
    scanner_logger = logging.getLogger('scanner')
    scanner_logger.info(f"=== INICIO DE MÓDULO SCANNER ===")
    scanner_logger.info(f"Archivo de log único: {log_file}")
    scanner_logger.info(f"Python version: {sys.version}")
    
    return scanner_logger

# Inicializar logging al cargar el módulo
scanner_logger = setup_logging()


class DocumentScanner:
    def __init__(self, db, extractor, classifier, config):
        self.logger = logging.getLogger(f'scanner.DocumentScanner')
        self.logger.debug("Inicializando DocumentScanner")
        
        self.db = db
        self.extractor = extractor
        self.classifier = classifier
        
        # Extraer config como diccionario
        try:
            if hasattr(config, 'data'):
                self.config = config.data
                self.logger.debug(f"Config extraída de config.data: {type(self.config)}")
            elif isinstance(config, dict):
                self.config = config
                self.logger.debug(f"Config es dict directamente: {len(self.config)} keys")
            else:
                self.config = {}
                self.logger.warning(f"Config es de tipo {type(config)}, usando dict vacío")
        except Exception as e:
            self.logger.error(f"Error extrayendo config: {e}", exc_info=True)
            self.config = {}
        
        # ✅ PRIMERO: Obtener configuración del scanner
        scanner_config = self.config.get('scanner', {})
        
        # ✅ SEGUNDO: Configuración de paralelismo y rate limiting
        self.max_workers = scanner_config.get('max_workers', 4)
        self.batch_size = scanner_config.get('batch_size', 50)
        self.timeout_per_file = scanner_config.get('timeout_per_file', 300)
        self.api_calls_per_minute = scanner_config.get('api_calls_per_minute', 45)
        self.retry_on_rate_limit = scanner_config.get('retry_on_rate_limit', True)
        self.retry_delay_seconds = scanner_config.get('retry_delay_seconds', 60)
        self.max_retries_per_file = scanner_config.get('max_retries_per_file', 2)
        
        self.logger.info(f"Scanner configurado con {self.max_workers} workers paralelos, "
                        f"rate limit: {self.api_calls_per_minute} llamadas/minuto")
        
        # Rate limiting: lista de timestamps de llamadas a API
        self._api_call_times = []
        self._api_lock = threading.Lock()
        
        # Cargar lista de directorios a ignorar desde configuración
        self.ignore_dirs = self._get_ignore_dirs()
        self.logger.info(f"Directorios a ignorar: {self.ignore_dirs}")
        
        # Locks para contadores thread-safe
        self._stats_lock = threading.Lock()
    
    def _get_ignore_dirs(self) -> Set[str]:
        """Obtiene la lista de directorios a ignorar de la configuración"""
        default_ignore = {
            '.git', 'venv', '__pycache__', 'lib', 'libs', 'bin', 
            'include', 'node_modules', 'site-packages', 'dist', 
            'build', 'temp', 'tmp', 'cache', '.idea', '.vscode',
            '.pytest_cache', '.mypy_cache', '.coverage', 'logs',
            '__pycache__', '*.egg-info', 'dist-packages'
        }
        
        config_ignore = self.config.get('scanner', {}).get('ignore_dirs', [])
        if config_ignore:
            ignore_set = set(config_ignore)
            self.logger.info(f"Usando directorios ignorados desde configuración: {ignore_set}")
            return ignore_set
        else:
            self.logger.info(f"Usando directorios ignorados por defecto: {default_ignore}")
            return default_ignore
    
    def _get_supported_extensions(self) -> set:
        """Obtiene todas las extensiones soportadas del config"""
        self.logger.debug("Obteniendo extensiones soportadas")
        extensions = set()
        try:
            extensions_config = self.config.get('extensions', {})
            for ext_list in extensions_config.values():
                extensions.update(ext_list)
            self.logger.info(f"Extensiones soportadas: {extensions}")
        except Exception as e:
            self.logger.error(f"Error obteniendo extensiones: {e}", exc_info=True)
        return extensions

    def scan_directory(self, root_dir: str, recursive: bool = True, 
                       force_reindex: bool = False,
                       stop_callback: Optional[Callable] = None,
                       db_conn=None) -> Dict:
        """
        Escanea directorio con procesamiento paralelo
        """
        self.logger.info(f"Iniciando scan_directory paralelo: root_dir={root_dir}, "
                        f"recursive={recursive}, force_reindex={force_reindex}")
        
        stats = {'encontrados': 0, 'procesados': 0, 'fallidos': 0, 'omitidos': 0, 
                 'omitidos_por_error': 0, 'directorios_ignorados': 0}
        
        try:
            if not os.path.exists(root_dir):
                self.logger.error(f"Directorio raíz no existe: {root_dir}")
                return stats
            
            extensions = self._get_supported_extensions()
            
            # FASE 1: Recopilar todos los archivos pendientes (rápido, sin procesar)
            pending_files = self._collect_pending_files(
                root_dir, recursive, extensions, 
                force_reindex, stop_callback
            )
            
            if not pending_files:
                self.logger.info("No hay archivos pendientes para procesar")
                return stats
            
            self.logger.info(f"Recopilados {len(pending_files)} archivos para procesar en paralelo")
            stats['encontrados'] = len(pending_files)
            
            # FASE 2: Procesar en paralelo con ThreadPoolExecutor
            with ThreadPoolExecutor(
                max_workers=self.max_workers, 
                thread_name_prefix="ScanWorker"
            ) as executor:
                futures = {}
                
                for filepath in pending_files:
                    if stop_callback and stop_callback():
                        self.logger.warning("Escaneo detenido por usuario")
                        break
                    
                    future = executor.submit(
                        self._process_file_isolated, 
                        filepath, 
                        force_reindex
                    )
                    futures[future] = filepath
                
                # Procesar resultados conforme terminan
                for future in as_completed(futures):
                    filepath = futures[future]
                    try:
                        result = future.result(timeout=self.timeout_per_file)
                        
                        with self._stats_lock:
                            if result['success']:
                                stats['procesados'] += 1
                                self.logger.info(f"✅ [{stats['procesados']}/{len(pending_files)}] {Path(filepath).name}")
                            else:
                                stats['fallidos'] += 1
                                self.logger.warning(f"❌ Falló: {filepath} - {result.get('error', 'Unknown')}")
                                
                    except Exception as e:
                        self.logger.error(f"Error en future de {filepath}: {e}")
                        with self._stats_lock:
                            stats['fallidos'] += 1
            
            self.logger.info(f"Scan completado. Procesados: {stats['procesados']}, "
                           f"Fallidos: {stats['fallidos']}, Omitidos: {stats['omitidos']}")
            return stats
            
        except Exception as e:
            self.logger.critical(f"Error crítico en scan_directory: {e}", exc_info=True)
            return stats
    
    def _collect_pending_files(self, root_dir: str, recursive: bool, 
                               extensions: set, force_reindex: bool,
                               stop_callback: Optional[Callable]) -> List[str]:
        """Recopila archivos pendientes sin procesarlos todavía"""
        pending = []
        indexed_paths = set()
        error_paths = set()
        
        # Obtener rutas indexadas y con error (usando conexión temporal)
        temp_conn = self.db.get_connection_for_thread()
        try:
            if not force_reindex:
                cursor = temp_conn.execute("SELECT ruta FROM documentos")
                indexed_paths = {row['ruta'] for row in cursor.fetchall()}
                self.logger.debug(f"Documentos ya indexados: {len(indexed_paths)}")
                
                cursor = temp_conn.execute("""
                    SELECT ruta FROM errores_procesamiento 
                    WHERE solucionado = 0
                    AND fecha > datetime('now', '-30 days')
                """)
                error_paths = {row['ruta'] for row in cursor.fetchall()}
                self.logger.debug(f"Documentos con error permanente: {len(error_paths)}")
        finally:
            temp_conn.close()
        
        for dirpath, dirnames, filenames in os.walk(root_dir):
            if stop_callback and stop_callback():
                self.logger.info("Recolección detenida por usuario")
                break
            
            # Filtrar directorios ignorados
            dirnames[:] = [d for d in dirnames if d.lower() not in self.ignore_dirs]
            
            if not recursive and dirpath != root_dir:
                continue
            
            for filename in filenames:
                if stop_callback and stop_callback():
                    break
                
                filepath = os.path.join(dirpath, filename)
                ext = Path(filename).suffix.lower()
                
                if ext not in extensions:
                    continue
                
                # Verificar si debe procesarse
                if not force_reindex:
                    if filepath in indexed_paths:
                        continue
                    if filepath in error_paths:
                        continue
                
                pending.append(filepath)
        
        return pending
    
    def _process_file_isolated(self, filepath: str, force_reindex: bool) -> Dict:
        """
        Procesa un archivo en un hilo aislado.
        Crea su propia conexión a BD para ser thread-safe.
        """
        thread_name = threading.current_thread().name
        self.logger.debug(f"[{thread_name}] Procesando: {filepath}")
        
        result = {'success': False, 'error': None}
        conn = None
        
        try:
            # Crear conexión exclusiva para este hilo
            conn = self.db.get_connection_for_thread()
            
            # Verificar existencia y permisos
            if not os.path.exists(filepath):
                return {'success': False, 'error': 'ARCHIVO_NO_EXISTE'}
            
            if not os.access(filepath, os.R_OK):
                return {'success': False, 'error': 'PERMISO_DENEGADO'}
            
            # Extraer texto
            try:
                extracted = self.extractor.extract(filepath)
            except Exception as e:
                self.logger.error(f"[{thread_name}] Error en extractor: {e}")
                self._register_failed_file(filepath, f"EXTRACCION_FALLIDA: {e}", conn)
                return {'success': False, 'error': str(e)}
            
            if not extracted or not extracted.get('texto'):
                ext = Path(filepath).suffix.lower()
                if ext in ['.jpg', '.jpeg', '.png', '.bmp', '.tiff']:
                    error_type = "IMAGEN_SIN_OCR"
                elif ext in ['.pdf']:
                    error_type = "PDF_SIN_TEXTO_EXTRAIBLE"
                else:
                    error_type = "EXTRACCION_FALLIDA"
                
                self._register_failed_file(filepath, error_type, conn)
                return {'success': False, 'error': error_type}
            
            # ✅ Clasificación con IA + Rate Limiter
            classification = None
            if self.classifier:
                try:
                    # ⚠️ ESPERAR POR RATE LIMIT ANTES DE LLAMAR A LA API
                    self._wait_for_api_slot()
                    
                    classification = self.classifier.classify(
                        filename=Path(filepath).name,
                        content=extracted['texto']
                    )
                except Exception as e:
                    self.logger.error(f"[{thread_name}] Error en clasificación: {e}")
            
            if not classification:
                classification = {
                    'categoria': 'sin_clasificar',
                    'confianza': 0.0,
                    'palabras_clave': [],
                    'resumen': Path(filepath).name[:150],
                    'sugerencias': {}
                }
            
            # Guardar en BD (usando la conexión del hilo)
            self._save_to_db(filepath, extracted, classification, conn)
            
            result['success'] = True
            self.logger.info(f"[{thread_name}] ✅ Procesado: {Path(filepath).name}")
            
        except Exception as e:
            self.logger.error(f"[{thread_name}] Error procesando {filepath}: {e}", exc_info=True)
            result['error'] = str(e)
            if conn:
                try:
                    self._register_failed_file(filepath, f"ERROR_GENERAL: {str(e)[:100]}", conn)
                except:
                    pass
        finally:
            if conn:
                try:
                    conn.close()
                except:
                    pass
        
        return result

    def _register_failed_file(self, filepath: str, reason: str, conn):
        """Registra un archivo fallido en la tabla de errores"""
        try:
            cursor = conn.execute("""
                SELECT id FROM errores_procesamiento 
                WHERE ruta = ? AND solucionado = 0
            """, (filepath,))
            
            if cursor.fetchone():
                self.logger.debug(f"Archivo fallido ya registrado: {filepath}")
                return
            
            conn.execute("""
                INSERT INTO errores_procesamiento (ruta, error, solucionado)
                VALUES (?, ?, 0)
            """, (filepath, reason))
            conn.commit()
            self.logger.info(f"Archivo fallido registrado: {filepath} - {reason}")
            
        except Exception as e:
            self.logger.error(f"Error registrando archivo fallido: {e}")
    
    def _save_to_db(self, filepath: str, extracted: Dict, classification: Dict, conn):
        """Guarda documento en la base de datos"""
        self.logger.debug(f"Guardando a BD: {filepath}")
        
        try:
            # Obtener estadísticas del archivo
            try:
                stat = os.stat(filepath)
            except Exception as e:
                self.logger.warning(f"No se pudo obtener stat de {filepath}: {e}")
                stat = None
            
            # Palabras clave como JSON
            palabras_clave = classification.get('palabras_clave', [])
            if isinstance(palabras_clave, list):
                try:
                    palabras_clave = json.dumps(palabras_clave, ensure_ascii=False)
                except Exception as e:
                    self.logger.error(f"Error serializando palabras_clave: {e}")
                    palabras_clave = "[]"
            
            # Sugerencias
            sugerencias = classification.get('sugerencias', {})
            sugerencias_json = None
            if sugerencias:
                try:
                    sugerencias_json = json.dumps(sugerencias, ensure_ascii=False)
                except Exception as e:
                    self.logger.error(f"Error serializando sugerencias: {e}")
            
            fecha_importante = None
            potencial_ingresos = 0
            if sugerencias:
                fecha_importante = sugerencias.get('fecha_texto') or sugerencias.get('fecha_iso')
                potencial_ingresos = 1 if sugerencias.get('potencial_ingresos') else 0
            
            # Prioridad
            prioridad = sugerencias.get('prioridad', 'baja') if sugerencias else 'baja'
            if prioridad == 'alta':
                prioridad_score = 8
            elif prioridad == 'media':
                prioridad_score = 5
            else:
                prioridad_score = 2
            
            if sugerencias and sugerencias.get('tiene_fecha_importante'):
                prioridad_score += 2
            if sugerencias and sugerencias.get('potencial_ingresos'):
                prioridad_score += 3
            prioridad_score = min(prioridad_score, 10)
            
            # Fechas del archivo
            fecha_creacion = None
            fecha_modificacion = None
            tamanio_bytes = None
            if stat:
                tamanio_bytes = stat.st_size
                fecha_creacion = datetime.fromtimestamp(stat.st_ctime).isoformat()
                fecha_modificacion = datetime.fromtimestamp(stat.st_mtime).isoformat()
            
            # Ejecutar INSERT
            conn.execute("""
                INSERT OR REPLACE INTO documentos 
                (ruta, nombre, extension, tamanio_bytes, fecha_creacion, fecha_modificacion,
                 texto_extraido, resumen, palabras_clave, categoria, confianza, hash_contenido,
                 sugerencias, prioridad_score, fecha_importante, potencial_ingresos)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                filepath,
                Path(filepath).name,
                Path(filepath).suffix,
                tamanio_bytes,
                fecha_creacion,
                fecha_modificacion,
                extracted.get('texto', ''),
                classification.get('resumen', ''),
                palabras_clave,
                classification.get('categoria', 'sin_clasificar'),
                classification.get('confianza', 0.0),
                extracted.get('hash', ''),
                sugerencias_json,
                prioridad_score,
                fecha_importante,
                potencial_ingresos
            ))
            
            conn.commit()
            
        except Exception as e:
            self.logger.error(f"Error en _save_to_db para {filepath}: {e}", exc_info=True)
            raise
    # Método para esperar slot disponible
    def _wait_for_api_slot(self):
        """Espera hasta que haya un slot disponible para llamar a la API (versión iterativa sin recursión)"""
        while True:
            with self._api_lock:
                now = datetime.now()
                # Limpiar timestamps más antiguos de 1 minuto
                self._api_call_times = [
                    t for t in self._api_call_times 
                    if now - t < timedelta(minutes=1)
                ]
                
                if len(self._api_call_times) < self.api_calls_per_minute:
                    self._api_call_times.append(now)
                    return  # ✅ Slot disponible, salir
                
                # Calcular tiempo de espera necesario
                oldest = min(self._api_call_times)
                wait_seconds = 60 - (now - oldest).total_seconds() + 0.5  # +0.5 buffer
            
            # ⚠️ Esperar FUERA del lock para no bloquear otros hilos
            if wait_seconds > 0:
                self.logger.debug(f"Rate limit alcanzado, esperando {wait_seconds:.1f} segundos")
                time.sleep(wait_seconds)
            # Continuar el bucle para reintentar