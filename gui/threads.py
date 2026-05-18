"""Hilos de trabajo para la GUI"""
import logging
import traceback
from typing import List, Dict
from PyQt6.QtCore import QThread, pyqtSignal

logger = logging.getLogger(f'{__name__}')

class ScanThread(QThread):
    progress = pyqtSignal(int)          # Porcentaje de progreso
    status = pyqtSignal(str)            # Mensaje de estado
    finished = pyqtSignal(dict)         # Resultado final
    error = pyqtSignal(str)             # Mensaje de error
    
    def __init__(self, indexer, directory: str = None, recursive: bool = True, force_reindex: bool = False):
        super().__init__()
        self.indexer = indexer
        self.directory = directory      # None = escanear todos los directorios configurados
        self.recursive = recursive
        self.force_reindex = force_reindex
        self._is_running = True
    
    def stop(self):
        """Detiene el escaneo"""
        self._is_running = False
        self.indexer.stop_scan()
    
    def run(self):
        try:
            self.status.emit("Iniciando escaneo...")
            
            if self.directory:
                # Escanear un solo directorio
                result = self.indexer.scan_directory(
                    self.directory, 
                    recursive=self.recursive, 
                    force_reindex=self.force_reindex
                )
                self.finished.emit(result)
            else:
                # Escanear todos los directorios configurados
                results = self.indexer.scan_all_directories(force_reindex=self.force_reindex)
                # Combinar resultados
                total_processed = sum(r.get('archivos_procesados', 0) for r in results if r.get('success'))
                total_failed = sum(r.get('archivos_fallidos', 0) for r in results if r.get('success'))
                total_omitted = sum(r.get('archivos_omitidos', 0) for r in results if r.get('success'))
                
                combined_result = {
                    "success": True,
                    "archivos_procesados": total_processed,
                    "archivos_fallidos": total_failed,
                    "archivos_omitidos": total_omitted,
                    "directorios_escaneados": len(results)
                }
                self.finished.emit(combined_result)
                
        except Exception as e:
            logger.error(f"Error en ScanThread: {e}", exc_info=True)
            self.error.emit(str(e))

class IntegrityCheckThread(QThread):
    progress = pyqtSignal(int, int)
    status = pyqtSignal(str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    
    def __init__(self, indexer):
        super().__init__()
        self.indexer = indexer
    
    def run(self):
        try:
            self.status.emit("Verificando documentos...")
            report = self.indexer.check_integrity()
            self.finished.emit(report)
        except Exception as e:
            self.error.emit(str(e))

class RecoveryThread(QThread):
    progress = pyqtSignal(int, int, str)
    finished_signal = pyqtSignal(dict)
    error = pyqtSignal(str)
    
    def __init__(self, indexer, doc_ids: List[int], auto_recover: bool = True):
        super().__init__()
        self.indexer = indexer
        self.doc_ids = doc_ids
        self.auto_recover = auto_recover
    
    def run(self):
        try:
            recovered = 0
            failed = 0
            details = []
            
            for i, doc_id in enumerate(self.doc_ids):
                self.progress.emit(i + 1, len(self.doc_ids), f"Recuperando documento {doc_id}...")
                
                if self.auto_recover:
                    success = self.indexer.recover_missing_document(doc_id)
                else:
                    success = self.indexer.delete_missing_document(doc_id)
                
                if success:
                    recovered += 1
                    details.append({'id': doc_id, 'status': 'recovered' if self.auto_recover else 'deleted'})
                else:
                    failed += 1
                    details.append({'id': doc_id, 'status': 'failed'})
            
            result = {
                'total': len(self.doc_ids),
                'recovered' if self.auto_recover else 'deleted': recovered,
                'failed': failed,
                'details': details,
                'action': 'recovered' if self.auto_recover else 'deleted'
            }
            self.finished_signal.emit(result)
        except Exception as e:
            self.error.emit(str(e))

class SearchWorker(QThread):
    results = pyqtSignal(list)
    
    def __init__(self, indexer, query: str, limit: int = 100):
        super().__init__()
        self.indexer = indexer
        self.query = query
        self.limit = limit
    
    def run(self):
        try:
            results = self.indexer.search(self.query, self.limit)
            self.results.emit(results)
        except Exception as e:
            self.results.emit([])

# Añadir al final de gui/threads.py

class SemanticSearchWorker(QThread):
    """Worker para búsqueda semántica (conceptos/significado)"""
    results = pyqtSignal(list)
    finished = pyqtSignal()
    error = pyqtSignal(str)
    
    def __init__(self, indexer, query: str, limit: int = 50):
        super().__init__()
        self.indexer = indexer
        self.query = query
        self.limit = limit
        self._is_running = True
    
    def stop(self):
        """Detiene la búsqueda"""
        self._is_running = False
    
    def run(self):
        try:
            if not self._is_running:
                return
            
            # Verificar si el indexador soporta búsqueda semántica
            if hasattr(self.indexer, 'semantic_search'):
                results = self.indexer.semantic_search(self.query, self.limit)
                if self._is_running:
                    self.results.emit(results)
            else:
                self.error.emit("Búsqueda semántica no disponible. Ejecuta: python migrate_embeddings.py")
                
        except Exception as e:
            logger.error(f"Error en SemanticSearchWorker: {e}", exc_info=True)
            if self._is_running:
                self.error.emit(str(e))
        finally:
            self.finished.emit()


class HybridSearchWorker(QThread):
    """Worker para búsqueda híbrida (semántica + texto completo)"""
    results = pyqtSignal(list)
    finished = pyqtSignal()
    error = pyqtSignal(str)
    
    def __init__(self, indexer, query: str, limit: int = 50):
        super().__init__()
        self.indexer = indexer
        self.query = query
        self.limit = limit
        self._is_running = True
    
    def stop(self):
        """Detiene la búsqueda"""
        self._is_running = False
    
    def run(self):
        try:
            if not self._is_running:
                return
            
            # Verificar si el indexador soporta búsqueda híbrida
            if hasattr(self.indexer, 'hybrid_search'):
                results = self.indexer.hybrid_search(self.query, self.limit)
                if self._is_running:
                    self.results.emit(results)
            elif hasattr(self.indexer, 'semantic_search'):
                # Fallback a semántica pura
                results = self.indexer.semantic_search(self.query, self.limit)
                if self._is_running:
                    self.results.emit(results)
            else:
                # Último fallback: búsqueda normal
                results = self.indexer.search(self.query, self.limit)
                if self._is_running:
                    self.results.emit(results)
                    
        except Exception as e:
            logger.error(f"Error en HybridSearchWorker: {e}", exc_info=True)
            if self._is_running:
                self.error.emit(str(e))
        finally:
            self.finished.emit()


class RebuildEmbeddingsThread(QThread):
    """Thread para reconstruir el índice de embeddings"""
    progress = pyqtSignal(int, str)  # porcentaje, mensaje
    finished = pyqtSignal(int)       # número de documentos indexados
    error = pyqtSignal(str)
    
    def __init__(self, indexer):
        super().__init__()
        self.indexer = indexer
        self._is_running = True
    
    def stop(self):
        """Detiene la reconstrucción"""
        self._is_running = False
        if hasattr(self.indexer, 'scanner') and hasattr(self.indexer.scanner, 'embedding_engine'):
            # Intentar detener de forma graceful
            pass
    
    def run(self):
        try:
            self.progress.emit(5, "Inicializando motor de embeddings...")
            
            if not self._is_running:
                self.finished.emit(0)
                return
            
            # Verificar soporte
            if not hasattr(self.indexer, 'rebuild_embeddings'):
                self.error.emit("Esta versión del indexador no soporta reconstrucción de embeddings")
                self.finished.emit(0)
                return
            
            self.progress.emit(10, "Cargando documentos desde la base de datos...")
            
            if not self._is_running:
                self.finished.emit(0)
                return
            
            self.progress.emit(20, "Generando embeddings (esto puede tomar varios minutos)...")
            
            # Reconstruir embeddings
            count = self.indexer.rebuild_embeddings()
            
            if not self._is_running:
                self.finished.emit(0)
                return
            
            self.progress.emit(100, f"✅ Completado: {count} documentos indexados")
            self.finished.emit(count)
            
        except Exception as e:
            logger.error(f"Error en RebuildEmbeddingsThread: {e}", exc_info=True)
            self.error.emit(str(e))
            self.finished.emit(0)


class EmbeddingStatsWorker(QThread):
    """Worker para obtener estadísticas de embeddings"""
    stats = pyqtSignal(dict)
    finished = pyqtSignal()
    error = pyqtSignal(str)
    
    def __init__(self, indexer):
        super().__init__()
        self.indexer = indexer
    
    def run(self):
        try:
            if hasattr(self.indexer, 'get_embedding_stats'):
                stats = self.indexer.get_embedding_stats()
                self.stats.emit(stats)
            else:
                self.stats.emit({'available': False, 'error': 'No soportado'})
        except Exception as e:
            logger.error(f"Error en EmbeddingStatsWorker: {e}", exc_info=True)
            self.error.emit(str(e))
        finally:
            self.finished.emit()


class RelatedDocumentsWorker(QThread):
    """Worker para encontrar documentos relacionados (recomendaciones)"""
    results = pyqtSignal(list)
    finished = pyqtSignal()
    error = pyqtSignal(str)
    
    def __init__(self, indexer, doc_id: int, limit: int = 10):
        super().__init__()
        self.indexer = indexer
        self.doc_id = doc_id
        self.limit = limit
    
    def run(self):
        try:
            # Obtener el documento actual
            doc = self.indexer.db.get_documento(self.doc_id)
            if not doc or not doc.get('texto_extraido'):
                self.results.emit([])
                return
            
            # Usar búsqueda semántica para encontrar relacionados
            if hasattr(self.indexer, 'semantic_search'):
                # Usar el título + primeras 500 chars como consulta
                query = f"{doc.get('nombre', '')} {doc.get('texto_extraido', '')[:500]}"
                results = self.indexer.semantic_search(query, self.limit + 1)
                
                # Filtrar el mismo documento
                results = [r for r in results if r['id'] != self.doc_id][:self.limit]
                self.results.emit(results)
            else:
                self.results.emit([])
                
        except Exception as e:
            logger.error(f"Error en RelatedDocumentsWorker: {e}", exc_info=True)
            self.results.emit([])
        finally:
            self.finished.emit()