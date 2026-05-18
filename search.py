# Búsqueda y consultas - Versión COMPLETA y thread-safe con logging
# search.py
import sqlite3
import threading
import json
import logging
from typing import Dict, List, Optional
from datetime import datetime

# Configurar logger para este módulo
logger = logging.getLogger(__name__)


class DocumentSearch:
    """Clase para búsqueda y consultas de documentos - Thread-safe"""
    
    def __init__(self, db):
        """
        Args:
            db: Puede ser una instancia de Database o una ruta a la BD
        """
        logger.debug(f"=== INICIO DocumentSearch.__init__ ===")
        logger.debug(f"Tipo de db recibido: {type(db)}")
        
        # ✅ CORREGIDO: Inicializar logger como atributo de instancia
        self.logger = logging.getLogger(__name__)
        
        if isinstance(db, str):
            self.db_path = db
            self._owns_conn = True
            self.logger.info(f"Inicializando DocumentSearch con ruta de BD: {db}")
        else:
            self.db_path = db.db_path
            self._owns_conn = False
            self.logger.info(f"Inicializando DocumentSearch con objeto Database: {self.db_path}")
        
        # Almacenamiento local de conexiones por hilo
        self._local = threading.local()
        logger.debug(f"Thread local storage inicializado")
        logger.debug(f"=== FIN DocumentSearch.__init__ ===")
    
    def _get_conn(self):
        """Obtiene una conexión dedicada para el hilo actual"""
        thread_name = threading.current_thread().name
        logger.debug(f"[Hilo: {thread_name}] _get_conn() iniciado")
        
        try:
            if not hasattr(self._local, 'conn'):
                logger.debug(f"[Hilo: {thread_name}] Creando nueva conexión a BD")
                self._local.conn = sqlite3.connect(self.db_path)
                self._local.conn.row_factory = sqlite3.Row
                # Habilitar claves foráneas
                self._local.conn.execute("PRAGMA foreign_keys = ON")
                logger.debug(f"[Hilo: {thread_name}] Conexión creada exitosamente")
            else:
                logger.debug(f"[Hilo: {thread_name}] Reutilizando conexión existente")
            return self._local.conn
        except Exception as e:
            logger.error(f"[Hilo: {thread_name}] Error al obtener conexión: {e}", exc_info=True)
            raise
    
    def _close_conn(self):
        """Cierra la conexión del hilo actual (si existe)"""
        thread_name = threading.current_thread().name
        logger.debug(f"[Hilo: {thread_name}] _close_conn() iniciado")
        
        if hasattr(self._local, 'conn'):
            try:
                self._local.conn.close()
                logger.debug(f"[Hilo: {thread_name}] Conexión cerrada")
                delattr(self._local, 'conn')
            except Exception as e:
                logger.error(f"[Hilo: {thread_name}] Error al cerrar conexión: {e}", exc_info=True)
        else:
            logger.debug(f"[Hilo: {thread_name}] No hay conexión para cerrar")
    
    def by_category(self, category: str, limit: int = 100) -> List[Dict]:
        """Obtiene todos los documentos de una categoría"""
        logger.debug(f"by_category() - category='{category}', limit={limit}")
        
        try:
            conn = self._get_conn()
            logger.debug(f"Ejecutando consulta SQL para categoría '{category}'")
            
            cursor = conn.execute("""
                SELECT id, ruta, nombre, resumen, palabras_clave, 
                       fecha_modificacion, prioridad_score, potencial_ingresos
                FROM documentos
                WHERE categoria = ?
                ORDER BY prioridad_score DESC, fecha_modificacion DESC
                LIMIT ?
            """, (category, limit))
            
            results = []
            rows = cursor.fetchall()
            logger.info(f"Encontrados {len(rows)} documentos en categoría '{category}'")
            
            for row in rows:
                doc = dict(row)
                # Parsear palabras_clave si es JSON
                if doc.get('palabras_clave'):
                    try:
                        doc['palabras_clave'] = json.loads(doc['palabras_clave'])
                        logger.debug(f"Palabras clave parseadas para doc {doc.get('id')}")
                    except json.JSONDecodeError as e:
                        logger.warning(f"Error parseando palabras_clave para doc {doc.get('id')}: {e}")
                    except Exception as e:
                        logger.error(f"Error inesperado parseando palabras_clave: {e}", exc_info=True)
                results.append(doc)
            
            logger.debug(f"by_category() retornando {len(results)} resultados")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en by_category: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en by_category: {e}", exc_info=True)
            raise
    
    def by_keyword(self, keyword: str, limit: int = 50) -> List[Dict]:
        """Búsqueda por palabra clave (búsqueda LIKE simple)"""
        logger.debug(f"by_keyword() - keyword='{keyword}', limit={limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, categoria, resumen, prioridad_score
                FROM documentos
                WHERE palabras_clave LIKE ? OR nombre LIKE ?
                ORDER BY prioridad_score DESC
                LIMIT ?
            """, (f'%{keyword}%', f'%{keyword}%', limit))
            
            results = []
            rows = cursor.fetchall()
            logger.info(f"Búsqueda por keyword '{keyword}': {len(rows)} resultados")
            
            for row in rows:
                doc = dict(row)
                if doc.get('palabras_clave'):
                    try:
                        doc['palabras_clave'] = json.loads(doc['palabras_clave'])
                    except json.JSONDecodeError as e:
                        logger.warning(f"Error parseando palabras_clave: {e}")
                    except Exception as e:
                        logger.error(f"Error inesperado parseando palabras_clave: {e}", exc_info=True)
                results.append(doc)
            
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en by_keyword: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en by_keyword: {e}", exc_info=True)
            raise

    # search.py - Asegurar que existe el método search()
    # En la clase DocumentSearch, CAMBIA el método search():
    def search(self, query_str: str, limit: int = 50) -> List[Dict]:
        """Método principal de búsqueda (alias de search_fulltext)"""
        logger.debug(f"search() llamado con: '{query_str}'")  # ← CAMBIADO: logger global, no self.logger
        return self.search_fulltext(query_str, limit)
    
    def search_fulltext(self, query: str, limit: int = 50) -> List[Dict]:
        """Búsqueda de texto completo con FTS5 - campos consistentes"""
        try:
            conn = self._get_conn()
            
            cursor = conn.execute("""
                SELECT 
                    d.id, d.ruta, d.nombre, d.categoria, d.resumen, d.palabras_clave,
                    d.prioridad_score, d.potencial_ingresos, d.fecha_importante,
                    snippet(documentos_fts, 0, '<mark>', '</mark>', '...', 50) as snippet
                FROM documentos_fts fts
                JOIN documentos d ON fts.rowid = d.id
                WHERE documentos_fts MATCH ?
                ORDER BY d.prioridad_score DESC, rank
                LIMIT ?
            """, (query, limit))
            
            results = []
            for row in cursor.fetchall():
                doc = dict(row)
                if 'snippet' not in doc:
                    doc['snippet'] = doc.get('resumen', '')[:150]
                results.append(doc)
            
            return results
            
        except Exception as e:
            # ✅ CORREGIDO: Usar self.logger en lugar de logger global
            self.logger.error(f"Error en search_fulltext: {e}")
            return self._search_like(query, limit)

    def _search_like(self, query: str, limit: int = 50) -> List[Dict]:
        """Búsqueda LIKE como fallback"""
        logger.debug(f"_search_like() - query='{query}', limit={limit} (FALLBACK)")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, categoria, resumen, palabras_clave,
                       prioridad_score, potencial_ingresos
                FROM documentos
                WHERE texto_extraido LIKE ? OR nombre LIKE ?
                ORDER BY prioridad_score DESC
                LIMIT ?
            """, (f'%{query}%', f'%{query}%', limit))
            
            results = []
            rows = cursor.fetchall()
            logger.info(f"Búsqueda LIKE (fallback) '{query}': {len(rows)} resultados")
            
            for row in rows:
                doc = dict(row)
                if doc.get('palabras_clave'):
                    try:
                        doc['palabras_clave'] = json.loads(doc['palabras_clave'])
                    except json.JSONDecodeError as e:
                        logger.warning(f"Error parseando palabras_clave: {e}")
                    except Exception as e:
                        logger.error(f"Error inesperado parseando palabras_clave: {e}", exc_info=True)
                # Añadir snippet simulado
                doc['snippet'] = f"... {doc.get('resumen', '')[:100]} ..."
                results.append(doc)
            return results
            
        except Exception as e:
            logger.error(f"Error en _search_like: {e}", exc_info=True)
            return []
    
    def get_by_date_range(self, start_date: str, end_date: str) -> List[Dict]:
        """Obtiene documentos modificados en un rango de fechas"""
        logger.debug(f"get_by_date_range() - start='{start_date}', end='{end_date}'")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, categoria, fecha_modificacion, prioridad_score
                FROM documentos
                WHERE date(fecha_modificacion) BETWEEN date(?) AND date(?)
                ORDER BY fecha_modificacion DESC
            """, (start_date, end_date))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.info(f"Rango de fechas: {len(results)} documentos encontrados")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_by_date_range: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_by_date_range: {e}", exc_info=True)
            raise
    
    def get_high_priority(self, min_score: int = 5, limit: int = 50) -> List[Dict]:
        """Obtiene documentos de alta prioridad (score >= min_score)"""
        logger.debug(f"get_high_priority() - min_score={min_score}, limit={limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, categoria, resumen, prioridad_score,
                       potencial_ingresos, fecha_importante
                FROM documentos
                WHERE prioridad_score >= ?
                ORDER BY prioridad_score DESC
                LIMIT ?
            """, (min_score, limit))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.info(f"Documentos alta prioridad (>= {min_score}): {len(results)} encontrados")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_high_priority: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_high_priority: {e}", exc_info=True)
            raise
    
    def get_unread(self, limit: int = 50) -> List[Dict]:
        """Obtiene documentos no leídos (veces_accedido = 0)"""
        logger.debug(f"get_unread() - limit={limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, categoria, prioridad_score, fecha_indexacion
                FROM documentos
                WHERE veces_accedido = 0
                ORDER BY prioridad_score DESC, fecha_indexacion DESC
                LIMIT ?
            """, (limit,))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.info(f"Documentos no leídos: {len(results)} encontrados")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_unread: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_unread: {e}", exc_info=True)
            raise
    
    def get_income_ideas(self, limit: int = 50) -> List[Dict]:
        """Obtiene documentos con potencial de ingresos"""
        logger.debug(f"get_income_ideas() - limit={limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, resumen, prioridad_score, fecha_importante
                FROM documentos
                WHERE potencial_ingresos = 1
                ORDER BY prioridad_score DESC
                LIMIT ?
            """, (limit,))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.info(f"Ideas de ingresos: {len(results)} encontradas")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_income_ideas: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_income_ideas: {e}", exc_info=True)
            raise
    
    def get_upcoming_dates(self, days_ahead: int = 30, limit: int = 50) -> List[Dict]:
        """Obtiene documentos con fechas importantes próximas"""
        logger.debug(f"get_upcoming_dates() - days_ahead={days_ahead}, limit={limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, resumen, fecha_importante, prioridad_score
                FROM documentos
                WHERE fecha_importante IS NOT NULL AND fecha_importante != ''
                ORDER BY fecha_importante ASC
                LIMIT ?
            """, (limit,))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.info(f"Fechas importantes: {len(results)} encontradas")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_upcoming_dates: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_upcoming_dates: {e}", exc_info=True)
            raise
    
    def get_stats(self) -> Dict:
        """Estadísticas completas del índice"""
        logger.debug("get_stats() iniciado")
        
        try:
            conn = self._get_conn()
            
            # Estadísticas por categoría
            logger.debug("Obteniendo estadísticas por categoría")
            cursor = conn.execute("""
                SELECT 
                    categoria,
                    COUNT(*) as total,
                    SUM(tamanio_bytes) as bytes_totales,
                    AVG(confianza) as confianza_promedio,
                    SUM(potencial_ingresos) as total_ingresos
                FROM documentos
                GROUP BY categoria
                ORDER BY total DESC
            """)
            
            category_stats = {}
            for row in cursor.fetchall():
                category_stats[row['categoria']] = {
                    'total': row['total'],
                    'bytes': row['bytes_totales'] or 0,
                    'confianza': row['confianza_promedio'] or 0,
                    'ingresos': row['total_ingresos'] or 0
                }
            logger.debug(f"Estadísticas por categoría: {len(category_stats)} categorías")
            
            # Estadísticas generales
            logger.debug("Obteniendo estadísticas generales")
            cursor = conn.execute("""
                SELECT 
                    COUNT(*) as total_documentos,
                    SUM(tamanio_bytes) as bytes_totales,
                    COUNT(DISTINCT categoria) as total_categorias,
                    AVG(confianza) as confianza_promedio,
                    SUM(potencial_ingresos) as total_ideas_ingresos,
                    COUNT(CASE WHEN prioridad_score >= 5 THEN 1 END) as documentos_prioritarios,
                    COUNT(CASE WHEN veces_accedido = 0 THEN 1 END) as no_accedidos
                FROM documentos
            """)
            general = dict(cursor.fetchone())
            
            logger.info(f"Estadísticas generales: {general['total_documentos']} documentos, "
                       f"{general['total_categorias']} categorías")
            
            return {
                'general': general,
                'por_categoria': category_stats
            }
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_stats: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_stats: {e}", exc_info=True)
            raise
    
    def get_document_by_id(self, doc_id: int) -> Optional[Dict]:
        """Obtiene un documento por su ID"""
        logger.debug(f"get_document_by_id() - doc_id={doc_id}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("SELECT * FROM documentos WHERE id = ?", (doc_id,))
            row = cursor.fetchone()
            
            if row:
                logger.info(f"Documento {doc_id} encontrado")
                doc = dict(row)
                # Parsear JSONs
                if doc.get('palabras_clave'):
                    try:
                        doc['palabras_clave'] = json.loads(doc['palabras_clave'])
                    except json.JSONDecodeError as e:
                        logger.warning(f"Error parseando palabras_clave para doc {doc_id}: {e}")
                if doc.get('sugerencias'):
                    try:
                        doc['sugerencias'] = json.loads(doc['sugerencias'])
                    except json.JSONDecodeError as e:
                        logger.warning(f"Error parseando sugerencias para doc {doc_id}: {e}")
                return doc
            else:
                logger.warning(f"Documento {doc_id} no encontrado")
                return None
                
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_document_by_id: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_document_by_id: {e}", exc_info=True)
            raise
    
    def search_advanced(self, filters: Dict) -> List[Dict]:
        """
        Búsqueda avanzada con múltiples filtros
        
        Args:
            filters: Diccionario con filtros como:
                - category: str
                - min_priority: int
                - max_priority: int
                - has_income: bool
                - has_date: bool
                - date_before: str
                - date_after: str
                - text: str
        """
        logger.debug(f"search_advanced() - filters={filters}")
        
        try:
            conn = self._get_conn()
            conditions = []
            params = []
            
            if filters.get('category'):
                conditions.append("categoria = ?")
                params.append(filters['category'])
                logger.debug(f"Filtro category: {filters['category']}")
            
            if filters.get('min_priority'):
                conditions.append("prioridad_score >= ?")
                params.append(filters['min_priority'])
                logger.debug(f"Filtro min_priority: {filters['min_priority']}")
            
            if filters.get('max_priority'):
                conditions.append("prioridad_score <= ?")
                params.append(filters['max_priority'])
                logger.debug(f"Filtro max_priority: {filters['max_priority']}")
            
            if filters.get('has_income'):
                conditions.append("potencial_ingresos = 1")
                logger.debug("Filtro has_income: True")
            
            if filters.get('has_date'):
                conditions.append("fecha_importante IS NOT NULL")
                logger.debug("Filtro has_date: True")
            
            if filters.get('date_before'):
                conditions.append("date(fecha_modificacion) <= date(?)")
                params.append(filters['date_before'])
                logger.debug(f"Filtro date_before: {filters['date_before']}")
            
            if filters.get('date_after'):
                conditions.append("date(fecha_modificacion) >= date(?)")
                params.append(filters['date_after'])
                logger.debug(f"Filtro date_after: {filters['date_after']}")
            
            where_clause = " AND ".join(conditions) if conditions else "1=1"
            
            query = f"""
                SELECT id, ruta, nombre, categoria, resumen, 
                       prioridad_score, potencial_ingresos, fecha_importante
                FROM documentos
                WHERE {where_clause}
                ORDER BY prioridad_score DESC
                LIMIT 100
            """
            
            logger.debug(f"Consulta SQL: {query}")
            logger.debug(f"Parámetros: {params}")
            
            cursor = conn.execute(query, params)
            results = [dict(row) for row in cursor.fetchall()]
            
            logger.info(f"Búsqueda avanzada: {len(results)} resultados")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en search_advanced: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en search_advanced: {e}", exc_info=True)
            raise
    
    def get_dashboard_data(self) -> Dict:
        """Obtiene datos para el dashboard"""
        logger.debug("get_dashboard_data() iniciado")
        
        try:
            conn = self._get_conn()
            
            # Documentos por día (últimos 7 días)
            logger.debug("Obteniendo documentos por día")
            cursor = conn.execute("""
                SELECT 
                    date(fecha_indexacion) as dia,
                    COUNT(*) as total
                FROM documentos
                WHERE date(fecha_indexacion) >= date('now', '-7 days')
                GROUP BY date(fecha_indexacion)
                ORDER BY dia DESC
            """)
            documentos_por_dia = [dict(row) for row in cursor.fetchall()]
            logger.debug(f"Documentos por día: {len(documentos_por_dia)} días")
            
            # Top categorías
            logger.debug("Obteniendo top categorías")
            cursor = conn.execute("""
                SELECT categoria, COUNT(*) as total
                FROM documentos
                GROUP BY categoria
                ORDER BY total DESC
                LIMIT 5
            """)
            top_categorias = [dict(row) for row in cursor.fetchall()]
            logger.debug(f"Top categorías: {len(top_categorias)} categorías")
            
            # Resumen rápido
            logger.debug("Obteniendo resumen rápido")
            cursor = conn.execute("""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN prioridad_score >= 7 THEN 1 ELSE 0 END) as alta,
                    SUM(CASE WHEN prioridad_score >= 4 AND prioridad_score < 7 THEN 1 ELSE 0 END) as media,
                    SUM(CASE WHEN potencial_ingresos = 1 THEN 1 ELSE 0 END) as ingresos
                FROM documentos
            """)
            resumen = dict(cursor.fetchone())
            
            logger.info(f"Datos dashboard: {resumen['total']} total, "
                       f"{resumen['alta']} alta prioridad, {resumen['ingresos']} ideas ingresos")
            
            return {
                'documentos_por_dia': documentos_por_dia,
                'top_categorias': top_categorias,
                'resumen': resumen
            }
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_dashboard_data: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_dashboard_data: {e}", exc_info=True)
            raise
    
    def get_categories_list(self) -> List[Dict]:
        """Obtiene lista de todas las categorías con sus conteos"""
        logger.debug("get_categories_list() iniciado")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT 
                    categoria,
                    COUNT(*) as total,
                    SUM(potencial_ingresos) as ideas_ingresos
                FROM documentos
                GROUP BY categoria
                ORDER BY total DESC
            """)
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.info(f"Categorías encontradas: {len(results)}")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en get_categories_list: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en get_categories_list: {e}", exc_info=True)
            raise
    
    def search_by_content_length(self, min_chars: int = 1000, max_chars: int = None) -> List[Dict]:
        """Busca documentos por longitud de contenido"""
        logger.debug(f"search_by_content_length() - min_chars={min_chars}, max_chars={max_chars}")
        
        try:
            conn = self._get_conn()
            if max_chars:
                cursor = conn.execute("""
                    SELECT id, ruta, nombre, categoria, length(texto_extraido) as longitud
                    FROM documentos
                    WHERE length(texto_extraido) BETWEEN ? AND ?
                    ORDER BY longitud DESC
                    LIMIT 50
                """, (min_chars, max_chars))
            else:
                cursor = conn.execute("""
                    SELECT id, ruta, nombre, categoria, length(texto_extraido) as longitud
                    FROM documentos
                    WHERE length(texto_extraido) >= ?
                    ORDER BY longitud DESC
                    LIMIT 50
                """, (min_chars,))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.info(f"Búsqueda por longitud: {len(results)} documentos encontrados")
            return results
            
        except sqlite3.Error as e:
            logger.error(f"Error SQL en search_by_content_length: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error inesperado en search_by_content_length: {e}", exc_info=True)
            raise
    
    def close(self):
        """Cierra la conexión del hilo actual"""
        logger.debug("close() llamado - cerrando conexión del hilo actual")
        self._close_conn()
    
    def close_all(self):
        """Cierra todas las conexiones (uso interno)"""
        logger.debug("close_all() llamado - (cada hilo maneja su propia conexión)")
        # Cada hilo maneja su propia conexión
        pass
    
    def get_related_ideas(self, doc_id: int, limit: int = 5) -> List[Dict]:
        """Obtiene ideas relacionadas semánticamente"""
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT 
                    CASE 
                        WHEN r.doc_id_a = ? THEN r.doc_id_b
                        ELSE r.doc_id_a
                    END as id_relacionado,
                    r.similitud,
                    d.nombre,
                    d.categoria,
                    d.resumen,
                    d.prioridad_score,
                    d.potencial_ingresos,
                    d.fecha_importante
                FROM documento_relaciones r
                JOIN documentos d ON d.id = CASE 
                    WHEN r.doc_id_a = ? THEN r.doc_id_b
                    ELSE r.doc_id_a
                END
                WHERE (r.doc_id_a = ? OR r.doc_id_b = ?)
                ORDER BY r.similitud DESC
                LIMIT ?
            """, (doc_id, doc_id, doc_id, doc_id, limit))
            
            return [dict(row) for row in cursor.fetchall()]
        except sqlite3.Error as e:
            logger.error(f"Error en get_related_ideas: {e}")
            return []