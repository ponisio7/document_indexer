# scanner_v2.py - Pipeline de escaneo mejorado con embeddings
import os
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, Optional, Callable, Set, List
import time

from embeddings import EmbeddingEngine

logger = logging.getLogger(__name__)


class DocumentScannerV2:
    """
    Versión mejorada del scanner con integración de embeddings.
    Pipeline: Extraer → Clasificar (IA) → Embed → Guardar
    """
    
    # scanner_v2.py - __init__ corregido

    def __init__(self, db, extractor, classifier, config):
        self.logger = logging.getLogger(f'scanner.DocumentScannerV2')
        self.logger.info("🚀 Inicializando DocumentScannerV2 con soporte de embeddings")
        
        self.db = db
        self.extractor = extractor
        self.classifier = classifier
        
        # Extraer config
        if hasattr(config, 'data'):
            self.config = config.data
        elif isinstance(config, dict):
            self.config = config
        else:
            self.config = {}
        
        # ✅ Inicializar extractor de Markdown (esto SÍ va en __init__)
        try:
            from extractor_markdown import MarkdownExtractor
            self.markdown_extractor = MarkdownExtractor()
            self.logger.info("✅ MarkdownExtractor inicializado")
        except ImportError as e:
            self.logger.warning(f"No se pudo importar MarkdownExtractor: {e}")
            self.markdown_extractor = None
        
        # Inicializar motor de embeddings
        embeddings_config = self.config.get('embeddings', {})
        embeddings_enabled = embeddings_config.get('enabled', True)
        
        if embeddings_enabled:
            try:
                model_name = embeddings_config.get('model', 'all-MiniLM-L6-v2')
                chroma_path = embeddings_config.get('chroma_path', 'data/chromadb')
                self.embedding_engine = EmbeddingEngine(
                    db_path=chroma_path,
                    model_name=model_name
                )
                self.logger.info("✅ Motor de embeddings inicializado")
            except Exception as e:
                self.logger.error(f"❌ Error inicializando embeddings: {e}")
                self.embedding_engine = None
        else:
            self.embedding_engine = None
            self.logger.info("Embeddings deshabilitados por configuración")
        
        # Configuración de paralelismo
        scanner_config = self.config.get('scanner', {})
        self.max_workers = scanner_config.get('max_workers', 4)
        self.batch_size = scanner_config.get('batch_size', 50)
        self.timeout_per_file = scanner_config.get('timeout_per_file', 300)
        self.api_calls_per_minute = scanner_config.get('api_calls_per_minute', 45)
        
        # Rate limiting
        self._api_call_times = []
        self._api_lock = threading.Lock()
        
        # Directorios ignorados
        self.ignore_dirs = self._get_ignore_dirs()
        
        # Estadísticas y locks
        self._stats_lock = threading.Lock()
        
        self.logger.info(f"ScannerV2 configurado: {self.max_workers} workers, "
                        f"embeddings={'✅' if self.embedding_engine else '❌'}")
    
    def _get_ignore_dirs(self) -> Set[str]:
        """Obtiene directorios a ignorar"""
        default_ignore = {
            '.git', 'venv', '__pycache__', 'lib', 'bin', 'node_modules',
            'site-packages', 'dist', 'build', 'temp', 'tmp', 'cache',
            '.idea', '.vscode', 'logs', '__pycache__'
        }
        config_ignore = self.config.get('scanner', {}).get('ignore_dirs', [])
        return set(config_ignore) if config_ignore else default_ignore
    
    def _get_supported_extensions(self) -> set:
        """Obtiene extensiones soportadas"""
        extensions = set()
        try:
            extensions_config = self.config.get('extensions', {})
            for ext_list in extensions_config.values():
                extensions.update(ext_list)
        except Exception as e:
            self.logger.error(f"Error obteniendo extensiones: {e}")
        return extensions
    
    def scan_directory(self, root_dir: str, recursive: bool = True,
                      force_reindex: bool = False,
                      stop_callback: Optional[Callable] = None,
                      db_conn=None) -> Dict:
        """
        Escanea directorio con pipeline completo: extracción → IA → embeddings
        """
        self.logger.info(f"📂 Iniciando escaneo V2: {root_dir}")
        
        stats = {
            'encontrados': 0, 'procesados': 0, 'fallidos': 0,
            'omitidos': 0, 'embeddings_generados': 0
        }
        
        try:
            if not os.path.exists(root_dir):
                self.logger.error(f"Directorio no existe: {root_dir}")
                return stats
            
            extensions = self._get_supported_extensions()
            
            # Recopilar archivos pendientes
            pending_files = self._collect_pending_files(
                root_dir, recursive, extensions, force_reindex, stop_callback
            )
            
            if not pending_files:
                self.logger.info("No hay archivos para procesar")
                return stats
            
            self.logger.info(f"📋 {len(pending_files)} archivos para procesar")
            stats['encontrados'] = len(pending_files)
            
            # Procesar en paralelo
            with ThreadPoolExecutor(max_workers=self.max_workers,
                                   thread_name_prefix="ScanV2") as executor:
                futures = {}
                
                for filepath in pending_files:
                    if stop_callback and stop_callback():
                        break
                    
                    future = executor.submit(
                        self._process_file_pipeline,
                        filepath, force_reindex
                    )
                    futures[future] = filepath
                
                # Procesar resultados
                for future in as_completed(futures):
                    filepath = futures[future]
                    try:
                        result = future.result(timeout=self.timeout_per_file)
                        
                        with self._stats_lock:
                            if result['success']:
                                stats['procesados'] += 1
                                if result.get('embedding_generated'):
                                    stats['embeddings_generados'] += 1
                                self.logger.info(
                                    f"✅ [{stats['procesados']}/{len(pending_files)}] "
                                    f"{Path(filepath).name} | IA: {result.get('categoria', '?')} | "
                                    f"Embed: {'✓' if result.get('embedding_generated') else '✗'}"
                                )
                            else:
                                stats['fallidos'] += 1
                                self.logger.warning(
                                    f"❌ Falló: {filepath} - {result.get('error', 'Unknown')}"
                                )
                                
                    except Exception as e:
                        self.logger.error(f"Error en future de {filepath}: {e}")
                        with self._stats_lock:
                            stats['fallidos'] += 1
            
            self.logger.info(
                f"✅ Escaneo completado. Procesados: {stats['procesados']}, "
                f"Embeddings: {stats['embeddings_generados']}, Fallidos: {stats['fallidos']}"
            )
            return stats
            
        except Exception as e:
            self.logger.error(f"Error crítico en scan_directory: {e}", exc_info=True)
            return stats
    
    # scanner_v2.py - Método _process_file_pipeline completo

    def _process_file_pipeline(self, filepath: str, force_reindex: bool) -> Dict:
        """
        Pipeline completo para un archivo:
        1. Extracción de texto
        2. Clasificación con IA (DeepSeek)
        3. Procesamiento de Markdown (tareas, tags, wikilinks)
        4. Guardado en base de datos
        5. Generación de embedding local
        6. Encontrar relaciones semánticas
        """
        thread_name = threading.current_thread().name
        result = {
            'success': False,
            'error': None,
            'embedding_generated': False,
            'categoria': None,
            'relations_found': 0
        }
        
        conn = None
        
        try:
            # Verificar archivo
            if not os.path.exists(filepath):
                return {'success': False, 'error': 'ARCHIVO_NO_EXISTE'}
            
            if not os.access(filepath, os.R_OK):
                return {'success': False, 'error': 'PERMISO_DENEGADO'}
            
            # 1. Extraer texto
            self.logger.debug(f"[{thread_name}] Extrayendo: {Path(filepath).name}")
            extracted = self.extractor.extract(filepath)
            
            if not extracted or not extracted.get('texto'):
                ext = Path(filepath).suffix.lower()
                error_type = "EXTRACCION_FALLIDA"
                if ext in ['.jpg', '.jpeg', '.png']:
                    error_type = "IMAGEN_SIN_OCR"
                elif ext == '.pdf':
                    error_type = "PDF_SIN_TEXTO"
                
                self._register_failed_file(filepath, error_type, conn)
                return {'success': False, 'error': error_type}
            
            texto = extracted['texto']
            self.logger.debug(f"[{thread_name}] Texto extraído: {len(texto)} caracteres")
            
            # 2. Clasificación con IA
            classification = None
            if self.classifier:
                try:
                    self._wait_for_api_slot()
                    classification = self.classifier.classify(
                        filename=Path(filepath).name,
                        content=texto
                    )
                    self.logger.debug(f"[{thread_name}] IA clasificó como: {classification.get('categoria')}")
                except Exception as e:
                    self.logger.error(f"[{thread_name}] Error en IA: {e}")
            
            if not classification:
                classification = {
                    'categoria': 'sin_clasificar',
                    'confianza': 0.0,
                    'palabras_clave': [],
                    'resumen': Path(filepath).name[:150],
                    'sugerencias': {}
                }
            
            result['categoria'] = classification.get('categoria')
            
            # 3. Guardar en BD (obtener ID)
            conn = self.db.get_connection_for_thread()
            doc_id = self._save_to_db_with_return(filepath, extracted, classification, conn)
            
            if not doc_id:
                raise Exception("No se pudo obtener ID del documento guardado")
            
            # ✅ 4. PROCESAMIENTO DE MARKDOWN (NUEVO)
            if self.markdown_extractor and filepath.endswith(('.md', '.markdown')):
                try:
                    self.logger.debug(f"[{thread_name}] Procesando características Markdown...")
                    md_features = self.markdown_extractor.extract_markdown_features(filepath)
                    
                    # Procesar frontmatter (metadatos YAML)
                    if md_features.frontmatter:
                        self.logger.debug(f"[{thread_name}] Frontmatter detectado: {list(md_features.frontmatter.keys())}")
                        
                        # Actualizar prioridad si viene en frontmatter
                        if 'prioridad' in md_features.frontmatter:
                            prioridad_map = {'alta': 8, 'media': 5, 'baja': 2}
                            prioridad_val = prioridad_map.get(
                                md_features.frontmatter['prioridad'].lower(), 
                                classification.get('prioridad_score', 5)
                            )
                            conn.execute("UPDATE documentos SET prioridad_score = ? WHERE id = ?",
                                    (prioridad_val, doc_id))
                            self.logger.debug(f"[{thread_name}] Prioridad actualizada a {prioridad_val}")
                        
                        # Actualizar fecha importante
                        if 'fecha' in md_features.frontmatter:
                            fecha_norm = self.db._normalize_fecha(md_features.frontmatter['fecha'])
                            if fecha_norm:
                                conn.execute("UPDATE documentos SET fecha_importante = ? WHERE id = ?",
                                        (fecha_norm, doc_id))
                                self.logger.debug(f"[{thread_name}] Fecha importante: {fecha_norm}")
                        
                        # Actualizar tags del frontmatter
                        if 'tags' in md_features.frontmatter:
                            tags = md_features.frontmatter['tags']
                            if isinstance(tags, str):
                                tags = [t.strip() for t in tags.split(',')]
                            for tag_name in tags:
                                tag_id = self.db.add_tag(tag_name.strip())
                                self.db.tag_document(doc_id, tag_id)
                            self.logger.debug(f"[{thread_name}] Tags añadidos: {tags}")
                    
                    # Extraer y guardar tareas (checklists)
                    if md_features.tasks:
                        tasks_count = self.db.extract_tasks_from_document(doc_id, texto)
                        self.logger.debug(f"[{thread_name}] Extraídas {tasks_count} tareas pendientes")
                        result['tasks_extracted'] = tasks_count
                    
                    # Extraer tags inline (#tags)
                    if md_features.tags:
                        for tag_name in md_features.tags:
                            try:
                                tag_id = self.db.add_tag(tag_name)
                                self.db.tag_document(doc_id, tag_id)
                            except Exception as e:
                                self.logger.debug(f"Error añadiendo tag {tag_name}: {e}")
                        self.logger.debug(f"[{thread_name}] Tags inline: {md_features.tags}")
                    
                    # Extraer wikilinks y crear enlaces explícitos
                    if md_features.links:
                        links_found = 0
                        for link_target in md_features.links:
                            target_doc = self._find_document_by_title(link_target)
                            if target_doc:
                                self.db.add_explicit_link(doc_id, target_doc['id'], 'wikilink')
                                links_found += 1
                        if links_found:
                            self.logger.debug(f"[{thread_name}] Creados {links_found} enlaces desde wikilinks")
                            result['links_created'] = links_found
                    
                    conn.commit()
                    
                except Exception as e:
                    self.logger.warning(f"[{thread_name}] Error procesando características Markdown: {e}", exc_info=True)
            
            # 5. Generar embedding (si está habilitado)
            if self.embedding_engine and doc_id and texto:
                metadata = {
                    'categoria': classification.get('categoria', 'sin_clasificar'),
                    'prioridad_score': self._calculate_priority(classification),
                    'potencial_ingresos': classification.get('sugerencias', {}).get('potencial_ingresos', 0),
                    'nombre': Path(filepath).name,
                    'fecha_importante': classification.get('sugerencias', {}).get('fecha_iso', '')
                }
                
                # Usar texto preparado para IA (más limpio)
                text_for_embedding = self.extractor.prepare_for_ai(texto, max_chars=2000)
                
                if self.embedding_engine.add_document(doc_id, text_for_embedding, metadata):
                    result['embedding_generated'] = True
                    self.logger.debug(f"[{thread_name}] Embedding generado para documento {doc_id}")
                else:
                    self.logger.warning(f"[{thread_name}] No se pudo generar embedding para {filepath}")
                
                # 6. Encontrar relaciones semánticas (SOLO si el embedding se generó correctamente)
                if result['embedding_generated']:
                    try:
                        # Buscar documentos similares
                        similar_docs = self.embedding_engine.search_semantic(
                            text_for_embedding, 
                            limit=10  # Buscar hasta 10 similares
                        )
                        
                        # Filtrar y convertir IDs a enteros correctamente
                        similar_docs_filtered = []
                        for doc in similar_docs:
                            try:
                                # Obtener ID del documento similar
                                other_id_raw = doc.get('id')
                                if other_id_raw is None:
                                    continue
                                
                                # Convertir a entero (ChromaDB puede devolver string)
                                other_id = int(other_id_raw)
                                
                                # No relacionar consigo mismo
                                if other_id == doc_id:
                                    continue
                                
                                # Obtener similitud
                                similitud = doc.get('similarity', doc.get('similarity_percent', 0))
                                if isinstance(similitud, str):
                                    similitud = float(similitud.rstrip('%')) / 100
                                elif isinstance(similitud, (int, float)):
                                    # Si es porcentaje (>1), convertir a decimal
                                    if similitud > 1:
                                        similitud = similitud / 100
                                
                                similar_docs_filtered.append({
                                    'id': other_id,
                                    'similarity': similitud
                                })
                            except (ValueError, TypeError) as e:
                                self.logger.debug(f"[{thread_name}] ID inválido ignorado: {doc.get('id')} - {e}")
                                continue
                        
                        if similar_docs_filtered:
                            # Guardar relaciones en BD (asegurar que doc_id es entero)
                            relations_saved = self.db.save_document_relations(
                                int(doc_id),  # Asegurar que es entero
                                similar_docs_filtered,
                                similitud_minima=0.55  # Umbral de conexión
                            )
                            result['relations_found'] = relations_saved
                            self.logger.info(
                                f"[{thread_name}] 🔗 {relations_saved} relaciones encontradas "
                                f"para documento {doc_id}"
                            )
                        else:
                            self.logger.debug(f"[{thread_name}] No se encontraron relaciones válidas para {doc_id}")
                            
                    except Exception as e:
                        self.logger.warning(f"[{thread_name}] Error en detección de relaciones: {e}", exc_info=True)
            
            result['success'] = True
            self.logger.info(f"[{thread_name}] ✅ Pipeline completado: {Path(filepath).name}")
            
        except Exception as e:
            self.logger.error(f"[{thread_name}] Error en pipeline: {e}", exc_info=True)
            result['error'] = str(e)
            if conn:
                try:
                    self._register_failed_file(filepath, f"ERROR_PIPELINE: {str(e)[:100]}", conn)
                except:
                    pass
        finally:
            if conn:
                try:
                    conn.commit()  # Asegurar que todos los cambios se guarden
                    conn.close()
                except:
                    pass
        
        return result

    def _save_to_db_with_return(self, filepath: str, extracted: Dict,
                            classification: Dict, conn) -> Optional[int]:
        """Guarda documento y retorna su ID como entero"""
        try:
            import json
            from pathlib import Path
            from datetime import datetime
            
            # Procesar sugerencias
            sugerencias = classification.get('sugerencias', {})
            sugerencias_json = json.dumps(sugerencias, ensure_ascii=False) if sugerencias else None
            
            fecha_importante = sugerencias.get('fecha_iso')
            potencial_ingresos = 1 if sugerencias.get('potencial_ingresos') else 0
            
            # Calcular prioridad
            prioridad_score = self._calculate_priority(classification)
            
            # Palabras clave
            palabras_clave = classification.get('palabras_clave', [])
            if isinstance(palabras_clave, list):
                palabras_clave = json.dumps(palabras_clave, ensure_ascii=False)
            
            # Metadatos del archivo
            try:
                stat = os.stat(filepath)
                tamanio_bytes = stat.st_size
                fecha_creacion = datetime.fromtimestamp(stat.st_ctime).isoformat()
                fecha_modificacion = datetime.fromtimestamp(stat.st_mtime).isoformat()
            except:
                tamanio_bytes = fecha_creacion = fecha_modificacion = None
            
            # Insertar
            cursor = conn.execute("""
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
            doc_id = cursor.lastrowid
            
            # Actualizar FTS
            if extracted.get('texto'):
                conn.execute(
                    "INSERT OR REPLACE INTO documentos_fts(rowid, texto) VALUES (?, ?)",
                    (doc_id, extracted['texto'])
                )
                conn.commit()
            
            # Retornar como entero explícitamente
            return int(doc_id) if doc_id is not None else None
            
        except Exception as e:
            self.logger.error(f"Error guardando en BD: {e}")
            raise

    def _calculate_priority(self, classification: Dict) -> int:
        """Calcula prioridad basada en clasificación"""
        sugerencias = classification.get('sugerencias', {})
        
        score = 0
        
        # Prioridad base
        prioridad_base = sugerencias.get('prioridad', 'baja')
        if prioridad_base == 'alta':
            score += 8
        elif prioridad_base == 'media':
            score += 5
        else:
            score += 2
        
        # Fecha importante
        if sugerencias.get('tiene_fecha_importante'):
            score += 2
        
        # Potencial de ingresos
        if sugerencias.get('potencial_ingresos'):
            score += 3
        
        # Confianza
        confianza = classification.get('confianza', 0.0)
        if confianza >= 0.9:
            score += 2
        elif confianza >= 0.7:
            score += 1
        
        return min(score, 10)
    
    def _collect_pending_files(self, root_dir: str, recursive: bool,
                               extensions: set, force_reindex: bool,
                               stop_callback: Optional[Callable]) -> List[str]:
        """Recopila archivos pendientes de procesar"""
        pending = []
        indexed_paths = set()
        
        temp_conn = self.db.get_connection_for_thread()
        try:
            if not force_reindex:
                cursor = temp_conn.execute("SELECT ruta FROM documentos")
                indexed_paths = {row['ruta'] for row in cursor.fetchall()}
        finally:
            temp_conn.close()
        
        for dirpath, dirnames, filenames in os.walk(root_dir):
            if stop_callback and stop_callback():
                break
            
            dirnames[:] = [d for d in dirnames if d.lower() not in self.ignore_dirs]
            
            if not recursive and dirpath != root_dir:
                continue
            
            for filename in filenames:
                filepath = os.path.join(dirpath, filename)
                ext = Path(filename).suffix.lower()
                
                if ext not in extensions:
                    continue
                
                if not force_reindex and filepath in indexed_paths:
                    continue
                
                pending.append(filepath)
        
        return pending
    
    def _register_failed_file(self, filepath: str, reason: str, conn):
        """Registra archivo fallido"""
        try:
            if conn:
                conn.execute("""
                    INSERT OR IGNORE INTO errores_procesamiento (ruta, error, solucionado)
                    VALUES (?, ?, 0)
                """, (filepath, reason))
                conn.commit()
        except Exception as e:
            self.logger.error(f"Error registrando fallo: {e}")
    
    def _wait_for_api_slot(self):
        """Rate limiting para API de IA"""
        while True:
            with self._api_lock:
                now = datetime.now()
                self._api_call_times = [
                    t for t in self._api_call_times
                    if now - t < timedelta(minutes=1)
                ]
                
                if len(self._api_call_times) < self.api_calls_per_minute:
                    self._api_call_times.append(now)
                    return
                
                oldest = min(self._api_call_times)
                wait_seconds = 60 - (now - oldest).total_seconds() + 0.5
            
            if wait_seconds > 0:
                self.logger.debug(f"Rate limit: esperando {wait_seconds:.1f}s")
                time.sleep(wait_seconds)
    
    def rebuild_all_embeddings(self) -> int:
        """Reconstruye todos los embeddings desde la BD existente"""
        if not self.embedding_engine:
            self.logger.warning("Embeddings no disponibles")
            return 0
        
        self.logger.info("🔄 Reconstruyendo todos los embeddings...")
        return self.embedding_engine.rebuild_from_database(self.db)
    
    def semantic_search(self, query: str, limit: int = 10) -> List[Dict]:
        """Búsqueda semántica rápida"""
        if not self.embedding_engine:
            self.logger.warning("Embeddings no disponibles")
            return []
        
        return self.embedding_engine.search_semantic(query, limit)
    
    def hybrid_search(self, query: str, limit: int = 20) -> List[Dict]:
        """Búsqueda híbrida (semántica + texto completo)"""
        if not self.embedding_engine:
            from search import DocumentSearch
            search_engine = DocumentSearch(self.db)
            return search_engine.search_fulltext(query, limit)
        
        return self.embedding_engine.hybrid_search(query, self.db, limit)
    
    # NUEVO MÉTODO: Reconstruir relaciones para documentos existentes
    def rebuild_all_relations(self, similitud_minima: float = 0.55) -> int:
        """
        Reconstruye la tabla de relaciones para todos los documentos existentes.
        Útil después de migrar o añadir esta funcionalidad.
        """
        self.logger.info("🔄 Reconstruyendo todas las relaciones semánticas existentes...")
        
        if not self.embedding_engine:
            self.logger.error("EmbeddingEngine no disponible para reconstruir relaciones")
            return 0
        
        try:
            return self.db.rebuild_all_relations(self.embedding_engine, similitud_minima)
        except Exception as e:
            self.logger.error(f"Error reconstruyendo relaciones: {e}")
            return 0
        
    # scanner_v2.py - Método helper para encontrar documentos por título

    def _find_document_by_title(self, title: str) -> Optional[Dict]:
        """
        Busca un documento por su título/nombre (para resolver wikilinks)
        """
        try:
            conn = self.db._get_conn()
            
            # Búsqueda exacta primero
            cursor = conn.execute(
                "SELECT id, nombre, ruta FROM documentos WHERE nombre = ? LIMIT 1",
                (f"{title}.md",)
            )
            row = cursor.fetchone()
            
            if not row:
                # Búsqueda parcial
                cursor = conn.execute(
                    "SELECT id, nombre, ruta FROM documentos WHERE nombre LIKE ? LIMIT 1",
                    (f'%{title}%',)
                )
                row = cursor.fetchone()
            
            return dict(row) if row else None
            
        except Exception as e:
            self.logger.debug(f"[_find_document_by_title] Error buscando '{title}': {e}")
            return None