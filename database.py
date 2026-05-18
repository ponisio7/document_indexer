# database.py
# SQLite + FTS5 - Versión COMPLETA y CORREGIDA con LOGGING
import sqlite3
import json
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any
from datetime import datetime, timedelta
import threading
import logging
import sys
import traceback
import os

# Configurar logging para este módulo
def setup_database_logging():
    """Configura el logging específico para database.py"""
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    
    # Cambio: Nombre de archivo estático en lugar de usar datetime
    log_file = log_dir / "monitor.log"
    
    # Crear logger para database
    db_logger = logging.getLogger('database')
    db_logger.setLevel(logging.WARNING)
    
    # Evitar duplicados si ya hay handlers
    if not db_logger.handlers:
        # Handler para archivo
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(logging.WARNING)
        
        # Handler para consola
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        
        # Formato detallado
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(funcName)s() - %(message)s'
        )
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)
        
        db_logger.addHandler(file_handler)
        db_logger.addHandler(console_handler)
    
    db_logger.info(f"=== INICIALIZANDO MÓDULO DATABASE ===")
    db_logger.info(f"Archivo de log único: {log_file}")
    
    return db_logger

# Inicializar logger
logger = setup_database_logging()

class Database:
    """Gestor de base de datos SQLite con FTS5 - Thread-safe"""
    
    def __init__(self, db_path: str):
        logger.info(f"Inicializando Database con db_path: {db_path}")
        self.db_path = db_path
        self.conn = None
        self._local = threading.local()
        # ESTA ES LA LÍNEA QUE FALTA:
        # Obtenemos el logger configurado para este módulo y lo asignamos a la instancia
        self.logger = logging.getLogger('database')
        
        try:
            self._initialize()
            logger.info(f"Database inicializada correctamente en: {db_path}")
            self.create_knowledge_tables()
        except Exception as e:
            logger.error(f"Error al inicializar Database: {e}")
            logger.error(traceback.format_exc())
            raise
    
    @staticmethod
    def _normalize_fecha(fecha_str):
        """
        Normaliza una cadena de fecha a formato ISO 'YYYY-MM-DD'.
        Soporta años de 2 dígitos (00-68 -> 2000-2068, 69-99 -> 1969-1999).
        Devuelve None si no puede parsear.
        """
        if not fecha_str or not isinstance(fecha_str, str):
            return fecha_str
        fecha_str = fecha_str.strip()
        for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%Y/%m/%d', '%d-%m-%Y',
                    '%d/%m/%y', '%d-%m-%y', '%y/%m/%d', '%y-%m-%d']:
            try:
                return datetime.strptime(fecha_str, fmt).strftime('%Y-%m-%d')
            except ValueError:
                continue
        logger.warning(f"No se pudo normalizar la fecha: '{fecha_str}'")
        return fecha_str

    def _get_conn(self):
        """Obtiene conexión dedicada para el hilo actual"""
        logger.debug(f"Obteniendo conexión para hilo: {threading.current_thread().name}")
        
        try:
            if not hasattr(self._local, 'conn'):
                logger.debug(f"Creando nueva conexión para hilo {threading.current_thread().name}")
                self._local.conn = sqlite3.connect(self.db_path)
                self._local.conn.row_factory = sqlite3.Row
                self._local.conn.execute("PRAGMA foreign_keys = ON")
                logger.debug(f"Conexión creada exitosamente para hilo {threading.current_thread().name}")
            else:
                logger.debug(f"Reutilizando conexión existente para hilo {threading.current_thread().name}")
            
            return self._local.conn
        except Exception as e:
            logger.error(f"Error al obtener conexión para hilo {threading.current_thread().name}: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def _initialize(self):
        """Inicializa la base de datos y crea tablas si no existen"""
        logger.info("Iniciando inicialización de la base de datos")
        
        try:
            conn = self._get_conn()
            self._create_tables(conn)
            self._create_fts(conn)
            self._create_triggers(conn)
            self._create_relations_table(conn)  
            self._upgrade_schema(conn)
            self._migrate_fechas(conn)
            logger.info("Inicialización completada exitosamente")
        except Exception as e:
            logger.error(f"Error en _initialize: {e}")
            raise
    
    def _create_tables(self, conn):
        """Crea las tablas principales"""
        logger.debug("Ejecutando creación de tablas principales")
        
        try:
            conn.executescript("""
                -- Tabla principal de documentos
                CREATE TABLE IF NOT EXISTS documentos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ruta TEXT UNIQUE NOT NULL,
                    nombre TEXT NOT NULL,
                    extension TEXT,
                    tamanio_bytes INTEGER,
                    fecha_creacion TEXT,
                    fecha_modificacion TEXT,
                    fecha_indexacion TEXT DEFAULT CURRENT_TIMESTAMP,
                    texto_extraido TEXT,
                    resumen TEXT,
                    palabras_clave TEXT,
                    categoria TEXT,
                    confianza REAL,
                    hash_contenido TEXT,
                    ultimo_acceso TEXT,
                    veces_accedido INTEGER DEFAULT 0,
                    sugerencias TEXT,
                    prioridad_score INTEGER DEFAULT 0,
                    fecha_importante TEXT,
                    potencial_ingresos INTEGER DEFAULT 0
                );
                
                -- Índices para búsqueda rápida
                CREATE INDEX IF NOT EXISTS idx_categoria ON documentos(categoria);
                CREATE INDEX IF NOT EXISTS idx_extension ON documentos(extension);
                CREATE INDEX IF NOT EXISTS idx_fecha_mod ON documentos(fecha_modificacion);
                CREATE INDEX IF NOT EXISTS idx_prioridad ON documentos(prioridad_score DESC);
                CREATE INDEX IF NOT EXISTS idx_fecha_importante ON documentos(fecha_importante);
                CREATE INDEX IF NOT EXISTS idx_potencial_ingresos ON documentos(potencial_ingresos);
                CREATE INDEX IF NOT EXISTS idx_prioridad_ingresos ON documentos(prioridad_score DESC, potencial_ingresos);
                CREATE INDEX IF NOT EXISTS idx_categoria_prioridad ON documentos(categoria, prioridad_score DESC);
                
                -- Tabla de historial de escaneos
                CREATE TABLE IF NOT EXISTS historial_escaneo (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fecha_inicio TEXT,
                    fecha_fin TEXT,
                    directorio TEXT,
                    archivos_procesados INTEGER,
                    archivos_fallidos INTEGER,
                    estado TEXT
                );
                
                -- Tabla de etiquetas personalizadas
                CREATE TABLE IF NOT EXISTS etiquetas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT UNIQUE NOT NULL,
                    color TEXT,
                    fecha_creacion TEXT DEFAULT CURRENT_TIMESTAMP
                );
                
                -- Relación documentos-etiquetas
                CREATE TABLE IF NOT EXISTS documento_etiqueta (
                    documento_id INTEGER,
                    etiqueta_id INTEGER,
                    FOREIGN KEY (documento_id) REFERENCES documentos(id) ON DELETE CASCADE,
                    FOREIGN KEY (etiqueta_id) REFERENCES etiquetas(id) ON DELETE CASCADE,
                    PRIMARY KEY (documento_id, etiqueta_id)
                );
                
                -- Tabla de errores de procesamiento
                CREATE TABLE IF NOT EXISTS errores_procesamiento (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ruta TEXT,
                    error TEXT,
                    fecha TEXT DEFAULT CURRENT_TIMESTAMP,
                    solucionado INTEGER DEFAULT 0
                );
            """)
            conn.commit()
            logger.debug("Tablas principales creadas/verificadas exitosamente")
            
        except sqlite3.Error as e:
            logger.error(f"Error SQLite al crear tablas: {e}")
            logger.error(traceback.format_exc())
            raise
        except Exception as e:
            logger.error(f"Error inesperado al crear tablas: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def _create_fts(self, conn):
        """Crea tabla de búsqueda de texto completo FTS5"""
        logger.debug("Creando/verificando tabla FTS5")
        
        try:
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS documentos_fts USING fts5(
                    texto,
                    tokenize='porter unicode61'
                )
            """)
            conn.commit()
            logger.debug("Tabla FTS5 creada/verificada exitosamente")
            
            # Poblar FTS con datos existentes
            logger.debug("Poblando FTS con datos existentes...")
            cursor = conn.execute("SELECT id, texto_extraido FROM documentos WHERE texto_extraido IS NOT NULL")
            count = 0
            for row in cursor:
                if row['texto_extraido']:
                    conn.execute(
                        "INSERT OR REPLACE INTO documentos_fts(rowid, texto) VALUES (?, ?)",
                        (row['id'], row['texto_extraido'])
                    )
                    count += 1
            conn.commit()
            logger.info(f"FTS poblado con {count} documentos existentes")
            
        except sqlite3.OperationalError as e:
            if "already exists" in str(e):
                logger.debug(f"Tabla FTS5 ya existe: {e}")
            else:
                logger.error(f"Error al crear tabla FTS5: {e}")
                logger.error(traceback.format_exc())
                raise
        except Exception as e:
            logger.error(f"Error inesperado en _create_fts: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def _create_triggers(self, conn):
        """Crea triggers para mantener FTS sincronizado"""
        logger.debug("Creando/verificando triggers FTS5")
        
        try:
            cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name='documentos_fts_ai'")
            if not cursor.fetchone():
                logger.debug("Triggers no encontrados, creándolos...")
                conn.executescript("""
                    CREATE TRIGGER documentos_fts_ai AFTER INSERT ON documentos BEGIN
                        INSERT INTO documentos_fts(rowid, texto) 
                        VALUES (new.id, new.texto_extraido);
                    END;
                    
                    CREATE TRIGGER documentos_fts_ad AFTER DELETE ON documentos BEGIN
                        DELETE FROM documentos_fts WHERE rowid = old.id;
                    END;
                    
                    CREATE TRIGGER documentos_fts_au AFTER UPDATE ON documentos BEGIN
                        DELETE FROM documentos_fts WHERE rowid = old.id;
                        INSERT INTO documentos_fts(rowid, texto) 
                        VALUES (new.id, new.texto_extraido);
                    END;
                """)
                conn.commit()
                logger.info("✅ Triggers FTS5 creados correctamente")
            else:
                logger.debug("Triggers FTS5 ya existen")
                
        except Exception as e:
            logger.error(f"Error al crear triggers: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def _upgrade_schema(self, conn):
        """Actualiza el esquema para versiones anteriores"""
        logger.debug("Verificando y actualizando esquema si es necesario")
        
        try:
            cursor = conn.execute("PRAGMA table_info(documentos)")
            columns = [row['name'] for row in cursor.fetchall()]
            logger.debug(f"Columnas actuales en tabla documentos: {columns}")
            
            upgrades = []
            if 'sugerencias' not in columns:
                upgrades.append("ALTER TABLE documentos ADD COLUMN sugerencias TEXT")
                logger.debug("Columna 'sugerencias' no existe, se agregará")
            if 'prioridad_score' not in columns:
                upgrades.append("ALTER TABLE documentos ADD COLUMN prioridad_score INTEGER DEFAULT 0")
                logger.debug("Columna 'prioridad_score' no existe, se agregará")
            if 'fecha_importante' not in columns:
                upgrades.append("ALTER TABLE documentos ADD COLUMN fecha_importante TEXT")
                logger.debug("Columna 'fecha_importante' no existe, se agregará")
            if 'potencial_ingresos' not in columns:
                upgrades.append("ALTER TABLE documentos ADD COLUMN potencial_ingresos INTEGER DEFAULT 0")
                logger.debug("Columna 'potencial_ingresos' no existe, se agregará")
            
            if upgrades:
                logger.info(f"Aplicando {len(upgrades)} actualizaciones al esquema")
                for upgrade in upgrades:
                    logger.debug(f"Ejecutando: {upgrade}")
                    conn.execute(upgrade)
                conn.commit()
                logger.info("Actualizaciones de esquema completadas")
            else:
                logger.debug("No se requieren actualizaciones de esquema")
                
        except Exception as e:
            logger.error(f"Error al actualizar esquema: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def _calculate_priority_score(self, sugerencias: Dict, confianza: float = 0.0) -> int:
        """
        Calcula puntuación de prioridad (0-10)
        Basado en múltiples factores
        """
        logger.debug(f"Calculando prioridad - sugerencias: {sugerencias}, confianza: {confianza}")
        
        try:
            score = 0
            
            # Factor 1: Prioridad base de la IA (0-8)
            prioridad_base = sugerencias.get('prioridad', 'baja')
            if prioridad_base == 'alta':
                score += 8
                logger.debug("Prioridad base: alta (+8)")
            elif prioridad_base == 'media':
                score += 5
                logger.debug("Prioridad base: media (+5)")
            else:  # baja
                score += 2
                logger.debug("Prioridad base: baja (+2)")
            
            # Factor 2: Fecha importante (+2 puntos)
            if sugerencias.get('tiene_fecha_importante'):
                score += 2
                logger.debug("Fecha importante detectada (+2)")
            
            # Factor 3: Potencial de ingresos (+3 puntos - muy importante)
            if sugerencias.get('potencial_ingresos'):
                score += 3
                logger.debug("Potencial de ingresos detectado (+3)")
            
            # Factor 4: Requiere acción inmediata (+2 puntos)
            if sugerencias.get('requiere_accion'):
                score += 2
                logger.debug("Requiere acción inmediata (+2)")
            
            # Factor 5: Confianza de la IA (0-2 puntos extra)
            if confianza >= 0.9:
                score += 2
                logger.debug(f"Confianza alta ({confianza}) (+2)")
            elif confianza >= 0.7:
                score += 1
                logger.debug(f"Confianza media ({confianza}) (+1)")
            
            # Limitar a máximo 10
            final_score = min(score, 10)
            logger.debug(f"Puntuación final: {final_score}")
            return final_score
            
        except Exception as e:
            logger.error(f"Error al calcular prioridad: {e}")
            logger.error(traceback.format_exc())
            return 0
    
    def _migrate_fechas(self, conn):
        """Normaliza a YYYY-MM-DD todas las fechas_importantes ya guardadas en formato no-ISO."""
        try:
            cursor = conn.execute(
                "SELECT id, fecha_importante FROM documentos "
                "WHERE fecha_importante IS NOT NULL AND fecha_importante != ''"
            )
            rows = cursor.fetchall()
            updated = 0
            for row in rows:
                doc_id, fecha_raw = row['id'], row['fecha_importante']
                fecha_norm = self._normalize_fecha(fecha_raw)
                if fecha_norm and fecha_norm != fecha_raw:
                    conn.execute(
                        "UPDATE documentos SET fecha_importante = ? WHERE id = ?",
                        (fecha_norm, doc_id)
                    )
                    updated += 1
            if updated:
                conn.commit()
                logger.info(f"_migrate_fechas: normalizadas {updated} fechas")
        except Exception as e:
            logger.warning(f"Error en _migrate_fechas: {e}")

    def insert_documento(self, documento: Dict) -> int:
        """Inserta o actualiza un documento"""
        logger.info(f"Insertando documento: {documento.get('nombre', 'sin_nombre')} - Ruta: {documento.get('ruta', 'sin_ruta')}")
        
        try:
            conn = self._get_conn()
            
            # Procesar sugerencias
            sugerencias_json = None
            fecha_importante = None
            potencial_ingresos = 0
            prioridad_score = 0
            
            if 'sugerencias' in documento and documento['sugerencias']:
                sugerencias = documento['sugerencias']
                sugerencias_json = json.dumps(sugerencias, ensure_ascii=False)
                fecha_importante = self._normalize_fecha(sugerencias.get('fecha_texto'))
                potencial_ingresos = 1 if sugerencias.get('potencial_ingresos') else 0
                prioridad_score = self._calculate_priority_score(
                    sugerencias, 
                    documento.get('confianza', 0.0)
                )
                logger.debug(f"Sugerencias procesadas - Prioridad: {prioridad_score}, Ingresos: {potencial_ingresos}, Fecha: {fecha_importante}")
            
            # Palabras clave como JSON
            palabras_clave = documento.get('palabras_clave', [])
            if isinstance(palabras_clave, list):
                palabras_clave = json.dumps(palabras_clave, ensure_ascii=False)
            
            # Obtener metadatos del archivo si no vienen en el dict
            if 'tamanio_bytes' not in documento and 'ruta' in documento:
                logger.debug(f"Obteniendo metadatos del archivo: {documento['ruta']}")
                try:
                    stat = os.stat(documento['ruta'])
                    documento['tamanio_bytes'] = stat.st_size
                    documento['fecha_creacion'] = datetime.fromtimestamp(stat.st_ctime).isoformat()
                    documento['fecha_modificacion'] = datetime.fromtimestamp(stat.st_mtime).isoformat()
                    logger.debug(f"Metadatos obtenidos - Tamaño: {documento['tamanio_bytes']} bytes")
                except Exception as e:
                    logger.warning(f"No se pudieron obtener metadatos del archivo: {e}")
            
            cursor = conn.execute("""
                INSERT OR REPLACE INTO documentos 
                (ruta, nombre, extension, tamanio_bytes, fecha_creacion, fecha_modificacion,
                 texto_extraido, resumen, palabras_clave, categoria, confianza, hash_contenido,
                 sugerencias, prioridad_score, fecha_importante, potencial_ingresos)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                documento.get('ruta'),
                documento.get('nombre'),
                documento.get('extension'),
                documento.get('tamanio_bytes'),
                documento.get('fecha_creacion'),
                documento.get('fecha_modificacion'),
                documento.get('texto_extraido'),
                documento.get('resumen'),
                palabras_clave,
                documento.get('categoria', 'sin_clasificar'),
                documento.get('confianza', 0.0),
                documento.get('hash_contenido'),
                sugerencias_json,
                prioridad_score,
                fecha_importante,
                potencial_ingresos
            ))
            conn.commit()
            
            doc_id = cursor.lastrowid
            logger.info(f"Documento insertado/actualizado con ID: {doc_id}")
            
            # Actualizar FTS
            texto = documento.get('texto_extraido')
            if texto:
                logger.debug(f"Actualizando índice FTS para documento {doc_id}")
                conn.execute(
                    "INSERT OR REPLACE INTO documentos_fts(rowid, texto) VALUES (?, ?)",
                    (doc_id, texto)
                )
                conn.commit()
                logger.debug(f"Índice FTS actualizado para documento {doc_id}")
            
            return doc_id
            
        except sqlite3.Error as e:
            logger.error(f"Error SQLite al insertar documento: {e}")
            logger.error(traceback.format_exc())
            raise
        except Exception as e:
            logger.error(f"Error inesperado al insertar documento: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def update_sugerencias(self, documento_id: int, sugerencias: Dict):
        """Actualiza solo las sugerencias y campos derivados"""
        logger.info(f"Actualizando sugerencias para documento ID: {documento_id}")
        
        try:
            conn = self._get_conn()
            sugerencias_json = json.dumps(sugerencias, ensure_ascii=False)
            prioridad_score = self._calculate_priority_score(sugerencias)
            potencial_ingresos = 1 if sugerencias.get('potencial_ingresos') else 0
            fecha_importante = self._normalize_fecha(sugerencias.get('fecha_texto'))
            
            logger.debug(f"Nuevos valores - Prioridad: {prioridad_score}, Ingresos: {potencial_ingresos}, Fecha: {fecha_importante}")
            
            conn.execute("""
                UPDATE documentos 
                SET sugerencias = ?, prioridad_score = ?, potencial_ingresos = ?, fecha_importante = ?
                WHERE id = ?
            """, (sugerencias_json, prioridad_score, potencial_ingresos, fecha_importante, documento_id))
            conn.commit()
            
            logger.info(f"Sugerencias actualizadas para documento ID: {documento_id}")
            
        except Exception as e:
            logger.error(f"Error al actualizar sugerencias: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def update_categoria(self, documento_id: int, categoria: str):
        """Actualiza la categoría de un documento"""
        logger.info(f"Actualizando categoría del documento {documento_id} a: {categoria}")
        
        try:
            conn = self._get_conn()
            conn.execute("UPDATE documentos SET categoria = ? WHERE id = ?", (categoria, documento_id))
            conn.commit()
            logger.info(f"Categoría actualizada exitosamente para documento {documento_id}")
            
        except Exception as e:
            logger.error(f"Error al actualizar categoría: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def get_documento(self, doc_id: int) -> Optional[Dict]:
        """Obtiene un documento por ID (alias mantenido por compatibilidad)"""
        return self.get_document_by_id(doc_id)
    
    def get_documento_by_ruta(self, ruta: str) -> Optional[Dict]:
        """Obtiene un documento por su ruta"""
        logger.debug(f"Buscando documento por ruta: {ruta}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("SELECT * FROM documentos WHERE ruta = ?", (ruta,))
            row = cursor.fetchone()
            
            if row:
                doc = dict(row)
                logger.debug(f"Documento encontrado: {doc.get('nombre', 'sin_nombre')}")
                
                if doc.get('sugerencias'):
                    try:
                        doc['sugerencias'] = json.loads(doc['sugerencias'])
                    except Exception as e:
                        logger.warning(f"Error al parsear sugerencias JSON: {e}")
                
                return doc
            else:
                logger.debug(f"No se encontró documento con ruta: {ruta}")
                return None
                
        except Exception as e:
            logger.error(f"Error al obtener documento por ruta: {e}")
            logger.error(traceback.format_exc())
            return None
    
    def record_access(self, documento_id: int):
        """Registra acceso a documento"""
        logger.debug(f"Registrando acceso al documento {documento_id}")
        
        try:
            conn = self._get_conn()
            conn.execute("""
                UPDATE documentos 
                SET veces_accedido = veces_accedido + 1,
                    ultimo_acceso = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (documento_id,))
            conn.commit()
            logger.debug(f"Acceso registrado para documento {documento_id}")
            
        except Exception as e:
            logger.error(f"Error al registrar acceso: {e}")
            logger.error(traceback.format_exc())
    
    def get_by_category(self, categoria: str, limit: int = 100) -> List[Dict]:
        """Obtiene documentos por categoría"""
        logger.debug(f"Obteniendo documentos por categoría: {categoria}, limit: {limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, resumen, palabras_clave, fecha_modificacion,
                       prioridad_score, potencial_ingresos, fecha_importante
                FROM documentos
                WHERE categoria = ?
                ORDER BY prioridad_score DESC, fecha_modificacion DESC
                LIMIT ?
            """, (categoria, limit))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.debug(f"Encontrados {len(results)} documentos en categoría {categoria}")
            return results
            
        except Exception as e:
            logger.error(f"Error al obtener documentos por categoría: {e}")
            logger.error(traceback.format_exc())
            return []
    
    def get_priority_documents(self, min_score: int = 5, limit: int = 50) -> List[Dict]:
        """Obtiene documentos de alta prioridad"""
        logger.debug(f"Obteniendo documentos prioritarios - min_score: {min_score}, limit: {limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, categoria, resumen, prioridad_score,
                       potencial_ingresos, fecha_importante, sugerencias
                FROM documentos
                WHERE prioridad_score >= ?
                ORDER BY prioridad_score DESC
                LIMIT ?
            """, (min_score, limit))
            
            results = []
            for row in cursor.fetchall():
                doc = dict(row)
                if doc.get('sugerencias'):
                    try:
                        doc['sugerencias'] = json.loads(doc['sugerencias'])
                    except Exception as e:
                        logger.warning(f"Error al parsear sugerencias: {e}")
                results.append(doc)
            
            logger.debug(f"Encontrados {len(results)} documentos prioritarios")
            return results
            
        except Exception as e:
            logger.error(f"Error al obtener documentos prioritarios: {e}")
            logger.error(traceback.format_exc())
            return []
    
    def get_pending_income_ideas(self, limit: int = 50) -> List[Dict]:
        """Obtiene documentos con potencial de ingresos"""
        logger.debug(f"Obteniendo ideas de ingresos - limit: {limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, resumen, prioridad_score, fecha_importante, categoria
                FROM documentos
                WHERE potencial_ingresos = 1
                ORDER BY prioridad_score DESC
                LIMIT ?
            """, (limit,))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.debug(f"Encontrados {len(results)} documentos con potencial de ingresos")
            return results
            
        except Exception as e:
            logger.error(f"Error al obtener ideas de ingresos: {e}")
            logger.error(traceback.format_exc())
            return []
    
    def get_upcoming_dates(self, days_ahead: int = 30, limit: int = 50) -> List[Dict]:
        """
        Obtiene documentos con fechas importantes próximas
        Filtra correctamente por fechas futuras
        """
        logger.debug(f"Obteniendo fechas próximas - days_ahead: {days_ahead}, limit: {limit}")
        
        try:
            conn = self._get_conn()
            
            # Obtener fecha actual y límite
            today = datetime.now().date()
            future_date = today + timedelta(days=days_ahead)
            logger.debug(f"Rango de fechas: {today} hasta {future_date}")
            
            cursor = conn.execute("""
                SELECT id, ruta, nombre, resumen, fecha_importante, prioridad_score, categoria
                FROM documentos
                WHERE fecha_importante IS NOT NULL 
                AND fecha_importante != ''
                AND DATE(fecha_importante) >= DATE(?)
                AND DATE(fecha_importante) <= DATE(?)
                ORDER BY fecha_importante ASC
                LIMIT ?
            """, (today.isoformat(), future_date.isoformat(), limit))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.debug(f"Encontrados {len(results)} documentos con fechas próximas")
            return results
            
        except Exception as e:
            logger.error(f"Error al obtener fechas próximas: {e}")
            logger.error(traceback.format_exc())
            return []
    
    def get_all_upcoming_dates(self, limit: int = 100) -> List[Dict]:
        """Obtiene todos los documentos con fechas importantes (sin filtrar por futuro)"""
        logger.debug(f"Obteniendo todas las fechas importantes - limit: {limit}")
        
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
            logger.debug(f"Encontrados {len(results)} documentos con fechas importantes")
            return results
            
        except Exception as e:
            logger.error(f"Error al obtener todas las fechas importantes: {e}")
            logger.error(traceback.format_exc())
            return []
    
    def get_recent_documents(self, days: int = 7, limit: int = 100) -> List[Dict]:
        """Documentos indexados en los últimos N días"""
        logger.debug(f"Obteniendo documentos recientes - days: {days}, limit: {limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, categoria, fecha_indexacion, prioridad_score,
                       potencial_ingresos, fecha_importante
                FROM documentos
                WHERE julianday('now') - julianday(fecha_indexacion) <= ?
                ORDER BY fecha_indexacion DESC
                LIMIT ?
            """, (days, limit))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.debug(f"Encontrados {len(results)} documentos recientes")
            return results
            
        except Exception as e:
            logger.error(f"Error al obtener documentos recientes: {e}")
            logger.error(traceback.format_exc())
            return []
    
    def get_unread_documents(self, limit: int = 100) -> List[Dict]:
        """Documentos no accedidos (veces_accedido = 0 o NULL)"""
        logger.debug(f"Obteniendo documentos no leídos - limit: {limit}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, ruta, nombre, categoria, prioridad_score, fecha_indexacion,
                       potencial_ingresos, fecha_importante
                FROM documentos
                WHERE veces_accedido = 0 OR veces_accedido IS NULL
                ORDER BY prioridad_score DESC, fecha_indexacion DESC
                LIMIT ?
            """, (limit,))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.debug(f"Encontrados {len(results)} documentos no leídos")
            return results
            
        except Exception as e:
            logger.error(f"Error al obtener documentos no leídos: {e}")
            logger.error(traceback.format_exc())
            return []
    
    def get_categories_stats(self) -> Dict:
        """Estadísticas por categoría"""
        logger.debug("Obteniendo estadísticas por categoría")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT 
                    categoria,
                    COUNT(*) as total,
                    SUM(tamanio_bytes) as bytes_totales,
                    AVG(confianza) as confianza_promedio,
                    SUM(prioridad_score) as suma_prioridad,
                    SUM(potencial_ingresos) as ideas_con_ingresos
                FROM documentos
                GROUP BY categoria
                ORDER BY total DESC
            """)
            
            results = {row['categoria']: {
                'total': row['total'],
                'bytes': row['bytes_totales'] or 0,
                'confianza': row['confianza_promedio'] or 0,
                'prioridad_total': row['suma_prioridad'] or 0,
                'ideas_ingresos': row['ideas_con_ingresos'] or 0
            } for row in cursor.fetchall()}
            
            logger.debug(f"Estadísticas obtenidas para {len(results)} categorías")
            return results
            
        except Exception as e:
            logger.error(f"Error al obtener estadísticas por categoría: {e}")
            logger.error(traceback.format_exc())
            return {}
    
    def get_suggestions_summary(self) -> Dict:
        """Resumen de sugerencias de IA"""
        logger.debug("Obteniendo resumen de sugerencias")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT 
                    COUNT(CASE WHEN potencial_ingresos = 1 THEN 1 END) as ideas_con_ingresos,
                    COUNT(CASE WHEN fecha_importante IS NOT NULL AND fecha_importante != '' THEN 1 END) as documentos_con_fecha,
                    COUNT(CASE WHEN prioridad_score >= 7 THEN 1 END) as alta_prioridad,
                    COUNT(CASE WHEN prioridad_score >= 4 AND prioridad_score < 7 THEN 1 END) as media_prioridad
                FROM documentos
            """)
            row = cursor.fetchone()
            
            result = {
                'ideas_con_ingresos': row['ideas_con_ingresos'] or 0,
                'documentos_con_fecha': row['documentos_con_fecha'] or 0,
                'alta_prioridad': row['alta_prioridad'] or 0,
                'media_prioridad': row['media_prioridad'] or 0
            }
            
            logger.debug(f"Resumen de sugerencias: {result}")
            return result
            
        except Exception as e:
            logger.error(f"Error al obtener resumen de sugerencias: {e}")
            logger.error(traceback.format_exc())
            return {}
    
    def get_total_stats(self) -> Dict:
        """Estadísticas generales"""
        logger.debug("Obteniendo estadísticas generales")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT 
                    COUNT(*) as total_documentos,
                    SUM(tamanio_bytes) as bytes_totales,
                    COUNT(DISTINCT categoria) as total_categorias,
                    AVG(confianza) as confianza_promedio,
                    SUM(potencial_ingresos) as total_ideas_ingresos,
                    COUNT(CASE WHEN prioridad_score >= 5 THEN 1 END) as documentos_prioritarios
                FROM documentos
            """)
            row = cursor.fetchone()
            
            result = {
                'total_documentos': row['total_documentos'] or 0,
                'bytes_totales': row['bytes_totales'] or 0,
                'total_categorias': row['total_categorias'] or 0,
                'confianza_promedio': row['confianza_promedio'] or 0,
                'total_ideas_ingresos': row['total_ideas_ingresos'] or 0,
                'documentos_prioritarios': row['documentos_prioritarios'] or 0
            }
            
            logger.debug(f"Estadísticas generales: {result}")
            return result
            
        except Exception as e:
            logger.error(f"Error al obtener estadísticas generales: {e}")
            logger.error(traceback.format_exc())
            return {}
    
    def add_etiqueta(self, nombre: str, color: str = "#808080") -> int:
        """Añade etiqueta"""
        logger.debug(f"Añadiendo etiqueta: {nombre}, color: {color}")
        
        try:
            conn = self._get_conn()
            conn.execute("INSERT OR IGNORE INTO etiquetas (nombre, color) VALUES (?, ?)", (nombre, color))
            conn.commit()
            cursor = conn.execute("SELECT id FROM etiquetas WHERE nombre = ?", (nombre,))
            etiqueta_id = cursor.fetchone()['id']
            logger.debug(f"Etiqueta añadida/obtenida con ID: {etiqueta_id}")
            return etiqueta_id
            
        except Exception as e:
            logger.error(f"Error al añadir etiqueta: {e}")
            logger.error(traceback.format_exc())
            return -1
    
    def log_error(self, ruta: str, error: str):
        """Registra error de procesamiento"""
        logger.warning(f"Registrando error para archivo: {ruta} - Error: {error}")
        
        try:
            conn = self._get_conn()
            conn.execute("INSERT INTO errores_procesamiento (ruta, error) VALUES (?, ?)", (ruta, error))
            conn.commit()
            logger.debug("Error registrado exitosamente")
            
        except Exception as e:
            logger.error(f"Error al registrar error: {e}")
            logger.error(traceback.format_exc())
    
    def vacuum(self):
        """Optimiza la base de datos"""
        logger.info("Iniciando optimización VACUUM de la base de datos")
        
        try:
            conn = self._get_conn()
            conn.execute("VACUUM")
            logger.info("VACUUM completado exitosamente")
            
        except Exception as e:
            logger.error(f"Error en VACUUM: {e}")
            logger.error(traceback.format_exc())
    
    def get_connection_for_thread(self):
        """Obtiene una conexión independiente para un nuevo hilo"""
        logger.debug(f"Creando conexión independiente para hilo: {threading.current_thread().name}")
        
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            logger.debug("Conexión independiente creada exitosamente")
            return conn
            
        except Exception as e:
            logger.error(f"Error al crear conexión independiente: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def cleanup_orphaned(self) -> int:
        """Elimina referencias a archivos que ya no existen"""
        logger.info("Iniciando limpieza de documentos huérfanos")
        
        try:
            conn = self._get_conn()
            
            cursor = conn.execute("SELECT id, ruta FROM documentos")
            orphaned = []
            
            for row in cursor.fetchall():
                if not Path(row['ruta']).exists():
                    logger.debug(f"Documento huérfano encontrado: ID {row['id']} - Ruta: {row['ruta']}")
                    orphaned.append(row['id'])
            
            for doc_id in orphaned:
                conn.execute("DELETE FROM documentos WHERE id = ?", (doc_id,))
            
            conn.commit()
            logger.info(f"Limpieza completada: {len(orphaned)} documentos huérfanos eliminados")
            return len(orphaned)
            
        except Exception as e:
            logger.error(f"Error al limpiar documentos huérfanos: {e}")
            logger.error(traceback.format_exc())
            return 0
    
    def get_dashboard_data(self) -> Dict:
        """Obtiene datos para el dashboard"""
        logger.debug("Obteniendo datos para dashboard")
        
        try:
            conn = self._get_conn()
            
            # Documentos por día (últimos 7 días)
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
            
            # Top categorías
            cursor = conn.execute("""
                SELECT categoria, COUNT(*) as total
                FROM documentos
                GROUP BY categoria
                ORDER BY total DESC
                LIMIT 5
            """)
            top_categorias = [dict(row) for row in cursor.fetchall()]
            
            # Resumen rápido
            cursor = conn.execute("""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN prioridad_score >= 7 THEN 1 ELSE 0 END) as alta,
                    SUM(CASE WHEN prioridad_score >= 4 AND prioridad_score < 7 THEN 1 ELSE 0 END) as media,
                    SUM(CASE WHEN potencial_ingresos = 1 THEN 1 ELSE 0 END) as ingresos
                FROM documentos
            """)
            resumen = dict(cursor.fetchone())
            
            result = {
                'documentos_por_dia': documentos_por_dia,
                'top_categorias': top_categorias,
                'resumen': resumen
            }
            
            logger.debug(f"Datos dashboard obtenidos - Total documentos: {resumen.get('total', 0)}")
            return result
            
        except Exception as e:
            logger.error(f"Error al obtener datos del dashboard: {e}")
            logger.error(traceback.format_exc())
            return {}
    
    def export_all_documents(self) -> List[Dict]:
        """Exporta todos los documentos para JSON"""
        logger.info("Iniciando exportación de todos los documentos")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("SELECT * FROM documentos")
            docs = []
            
            for row in cursor.fetchall():
                doc = dict(row)
                if doc.get('sugerencias'):
                    try:
                        doc['sugerencias'] = json.loads(doc['sugerencias'])
                    except Exception as e:
                        logger.warning(f"Error al parsear sugerencias para documento {doc.get('id')}: {e}")
                
                if doc.get('palabras_clave'):
                    try:
                        doc['palabras_clave'] = json.loads(doc['palabras_clave'])
                    except Exception as e:
                        logger.warning(f"Error al parsear palabras_clave para documento {doc.get('id')}: {e}")
                
                docs.append(doc)
            
            logger.info(f"Exportación completada: {len(docs)} documentos exportados")
            return docs
            
        except Exception as e:
            logger.error(f"Error al exportar documentos: {e}")
            logger.error(traceback.format_exc())
            return []
    
    def update_document_metadata(self, doc_id: int, resumen: str, palabras_clave: List[str], confianza: float):
        """Actualiza metadatos del documento"""
        logger.info(f"Actualizando metadatos para documento ID: {doc_id}")
        
        try:
            conn = self._get_conn()
            conn.execute("""
                UPDATE documentos 
                SET resumen = ?, palabras_clave = ?, confianza = ?
                WHERE id = ?
            """, (resumen, json.dumps(palabras_clave, ensure_ascii=False), confianza, doc_id))
            conn.commit()
            
            logger.debug(f"Metadatos actualizados - Resumen: {resumen[:50]}..., Palabras clave: {len(palabras_clave)}")
            
        except Exception as e:
            logger.error(f"Error al actualizar metadatos: {e}")
            logger.error(traceback.format_exc())
            raise
    
    def close(self):
        """Cierra la conexión del hilo actual"""
        logger.debug(f"Cerrando conexión para hilo: {threading.current_thread().name}")
        
        try:
            if hasattr(self._local, 'conn'):
                self._local.conn.close()
                delattr(self._local, 'conn')
                logger.debug("Conexión cerrada exitosamente")
            
        except Exception as e:
            logger.error(f"Error al cerrar conexión: {e}")
            logger.error(traceback.format_exc())

    # Añadir estos métodos a la clase Database en database.py

    def get_all_document_paths(self) -> List[Tuple[int, str]]:
        """Devuelve IDs y rutas de todos los documentos para verificar existencia."""
        self.logger.debug("Obteniendo todas las rutas de documentos")
        try:
            conn = self._get_conn()
            cursor = conn.execute("SELECT id, ruta FROM documentos ORDER BY id")
            results = cursor.fetchall()
            self.logger.debug(f"Obtenidas {len(results)} rutas de documentos")
            return [(row['id'], row['ruta']) for row in results]
        except Exception as e:
            self.logger.error(f"Error al obtener rutas: {e}")
            self.logger.error(traceback.format_exc())
            return []

    def delete_document(self, doc_id: int) -> bool:
        """Elimina permanentemente un documento de la base de datos."""
        self.logger.info(f"Eliminando documento ID {doc_id} de la BD")
        try:
            conn = self._get_conn()
            conn.execute("DELETE FROM documentos WHERE id = ?", (doc_id,))
            conn.commit()
            self.logger.info(f"Documento ID {doc_id} eliminado correctamente")
            return True
        except Exception as e:
            self.logger.error(f"Error al eliminar documento {doc_id}: {e}")
            self.logger.error(traceback.format_exc())
            return False

    def delete_documents_batch(self, doc_ids: List[int]) -> int:
        """Elimina múltiples documentos de la base de datos."""
        if not doc_ids:
            return 0
        
        self.logger.info(f"Eliminando lote de {len(doc_ids)} documentos")
        deleted = 0
        try:
            conn = self._get_conn()
            for doc_id in doc_ids:
                conn.execute("DELETE FROM documentos WHERE id = ?", (doc_id,))
                deleted += 1
            conn.commit()
            self.logger.info(f"Lote eliminado: {deleted} documentos")
            return deleted
        except Exception as e:
            self.logger.error(f"Error eliminando lote: {e}")
            self.logger.error(traceback.format_exc())
            return deleted

    def update_document_path(self, doc_id: int, new_path: str) -> bool:
        """Actualiza la ruta de un documento (para recuperación)."""
        self.logger.info(f"Actualizando ruta del documento {doc_id}: {new_path}")
        try:
            conn = self._get_conn()
            conn.execute("""
                UPDATE documentos 
                SET ruta = ?, nombre = ?
                WHERE id = ?
            """, (new_path, Path(new_path).name, doc_id))
            conn.commit()
            self.logger.info(f"Ruta actualizada para documento {doc_id}")
            return True
        except Exception as e:
            self.logger.error(f"Error actualizando ruta: {e}")
            self.logger.error(traceback.format_exc())
            return False

   

    def get_document_by_id(self, doc_id: int) -> Optional[Dict]:
        """Obtiene un documento por ID"""
        self.logger.debug(f"Obteniendo documento por ID: {doc_id}")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("SELECT * FROM documentos WHERE id = ?", (doc_id,))
            row = cursor.fetchone()
            
            if row:
                doc = dict(row)
                self.logger.debug(f"Documento encontrado: {doc.get('nombre', 'sin_nombre')}")
                
                if doc.get('sugerencias'):
                    try:
                        doc['sugerencias'] = json.loads(doc['sugerencias'])
                    except Exception as e:
                        self.logger.warning(f"Error al parsear sugerencias JSON: {e}")
                
                if doc.get('palabras_clave'):
                    try:
                        doc['palabras_clave'] = json.loads(doc['palabras_clave'])
                    except Exception as e:
                        self.logger.warning(f"Error al parsear palabras_clave JSON: {e}")
                
                return doc
            else:
                self.logger.debug(f"No se encontró documento con ID: {doc_id}")
                return None
                
        except Exception as e:
            self.logger.error(f"Error al obtener documento {doc_id}: {e}")
            self.logger.error(traceback.format_exc())
            return None
        
    # Añadir este método a la clase Database en database.py

    def get_keywords_statistics(self, limit: int = 100, min_occurrence: int = 1) -> List[Tuple[str, int]]:
        """
        Obtiene el conteo de todas las palabras clave en la base de datos.
        
        Args:
            limit: Número máximo de palabras a retornar
            min_occurrence: Frecuencia mínima para incluir una palabra
        
        Returns:
            Lista de tuplas (palabra, frecuencia) ordenada por frecuencia descendente
        """
        self.logger.debug(f"Obteniendo estadísticas de palabras clave (limit={limit}, min_occurrence={min_occurrence})")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT id, palabras_clave, categoria, prioridad_score 
                FROM documentos 
                WHERE palabras_clave IS NOT NULL AND palabras_clave != ''
            """)
            rows = cursor.fetchall()
            
            stats = {}
            keyword_docs = {}  # Para rastrear qué documentos contienen cada palabra
            
            for row in rows:
                doc_id = row['id']
                categoria = row['categoria']
                prioridad = row['prioridad_score']
                
                try:
                    keywords = json.loads(row['palabras_clave'])
                    if not isinstance(keywords, list):
                        keywords = []
                    
                    for kw in keywords:
                        if not kw or not isinstance(kw, str):
                            continue
                        
                        kw_normalized = kw.lower().strip()
                        if len(kw_normalized) < 3:  # Ignorar palabras muy cortas
                            continue
                        
                        # Contar ocurrencias
                        stats[kw_normalized] = stats.get(kw_normalized, 0) + 1
                        
                        # Guardar metadatos de documentos que contienen esta palabra
                        if kw_normalized not in keyword_docs:
                            keyword_docs[kw_normalized] = []
                        keyword_docs[kw_normalized].append({
                            'doc_id': doc_id,
                            'categoria': categoria,
                            'prioridad': prioridad
                        })
                        
                except json.JSONDecodeError as e:
                    self.logger.warning(f"Error decodificando JSON para documento {doc_id}: {e}")
                    continue
                except Exception as e:
                    self.logger.warning(f"Error procesando palabras clave para documento {doc_id}: {e}")
                    continue
            
            # Filtrar por frecuencia mínima y ordenar
            filtered = [(kw, count) for kw, count in stats.items() if count >= min_occurrence]
            sorted_stats = sorted(filtered, key=lambda x: x[1], reverse=True)
            
            # Limitar resultados
            result = sorted_stats[:limit]
            
            # Almacenar en caché para uso posterior (opcional)
            self._keyword_cache = {
                'stats': result,
                'keyword_docs': keyword_docs,
                'timestamp': datetime.now()
            }
            
            self.logger.debug(f"Estadísticas obtenidas: {len(result)} palabras clave únicas")
            return result
            
        except Exception as e:
            self.logger.error(f"Error al obtener estadísticas de palabras clave: {e}")
            self.logger.error(traceback.format_exc())
            return []

    def get_documents_by_keyword(self, keyword: str, limit: int = 50) -> List[Dict]:
        """
        Obtiene documentos que contienen una palabra clave específica.
        
        Args:
            keyword: Palabra clave a buscar
            limit: Número máximo de documentos a retornar
        
        Returns:
            Lista de documentos que contienen la palabra clave
        """
        self.logger.debug(f"Buscando documentos con palabra clave: '{keyword}'")
        
        try:
            conn = self._get_conn()
            keyword_lower = keyword.lower().strip()
            
            # Buscar documentos que contengan la palabra clave en su lista JSON
            cursor = conn.execute("""
                SELECT id, nombre, ruta, categoria, resumen, prioridad_score, 
                    potencial_ingresos, fecha_importante
                FROM documentos 
                WHERE palabras_clave IS NOT NULL AND palabras_clave != ''
                ORDER BY prioridad_score DESC
                LIMIT ?
            """, (limit * 2,))  # Traer más para filtrar
            
            results = []
            for row in cursor.fetchall():
                try:
                    keywords = json.loads(row['palabras_clave'])
                    if keyword_lower in [kw.lower().strip() for kw in keywords]:
                        results.append(dict(row))
                        if len(results) >= limit:
                            break
                except:
                    continue
            
            self.logger.debug(f"Encontrados {len(results)} documentos con palabra clave '{keyword}'")
            return results
            
        except Exception as e:
            self.logger.error(f"Error buscando documentos por palabra clave: {e}")
            return []

    def get_keyword_categories_summary(self) -> Dict:
        """
        Obtiene un resumen de palabras clave agrupadas por categoría.
        
        Returns:
            Diccionario con categorías y sus palabras clave más frecuentes
        """
        self.logger.debug("Obteniendo resumen de palabras clave por categoría")
        
        try:
            conn = self._get_conn()
            cursor = conn.execute("""
                SELECT categoria, palabras_clave 
                FROM documentos 
                WHERE palabras_clave IS NOT NULL AND palabras_clave != ''
            """)
            
            category_keywords = {}
            
            for row in cursor.fetchall():
                categoria = row['categoria'] or 'sin_clasificar'
                
                try:
                    keywords = json.loads(row['palabras_clave'])
                    if categoria not in category_keywords:
                        category_keywords[categoria] = {}
                    
                    for kw in keywords:
                        kw_norm = kw.lower().strip()
                        if len(kw_norm) >= 3:
                            category_keywords[categoria][kw_norm] = \
                                category_keywords[categoria].get(kw_norm, 0) + 1
                except:
                    continue
            
            # Ordenar y limitar palabras por categoría
            result = {}
            for categoria, keywords in category_keywords.items():
                sorted_kw = sorted(keywords.items(), key=lambda x: x[1], reverse=True)
                result[categoria] = sorted_kw[:10]  # Top 10 por categoría
            
            return result
            
        except Exception as e:
            self.logger.error(f"Error obteniendo resumen por categoría: {e}")
            return {}
        
    # Añadir a la clase Database

    def mark_date_as_reviewed(self, doc_id: int):
        """Marca una fecha como revisada"""
        conn = self._get_conn()
        conn.execute("""
            UPDATE documentos 
            SET fecha_revisado = CURRENT_TIMESTAMP,
                veces_accedido = veces_accedido + 1
            WHERE id = ?
        """, (doc_id,))
        conn.commit()

    def update_important_date(self, doc_id: int, new_date: str):
        """Actualiza la fecha importante de un documento"""
        conn = self._get_conn()
        conn.execute("""
            UPDATE documentos 
            SET fecha_importante = ?
            WHERE id = ?
        """, (new_date, doc_id))
        conn.commit()

    def clear_important_date(self, doc_id: int):
        """Limpia la fecha importante de un documento"""
        conn = self._get_conn()
        conn.execute("""
            UPDATE documentos 
            SET fecha_importante = NULL
            WHERE id = ?
        """, (doc_id,))
        conn.commit()

    def get_documents_with_dates(self) -> List[Dict]:
        """Retorna todos los documentos que tienen una fecha importante asignada"""
        query = """
            SELECT id, nombre, ruta, categoria, fecha_importante, resumen 
            FROM documentos 
            WHERE fecha_importante IS NOT NULL 
            ORDER BY fecha_importante ASC
        """
        try:
            conn = self._get_conn()
            cursor = conn.cursor()
            cursor.execute(query)
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
        except Exception as e:
            self.logger.error(f"Error consultando fechas: {e}")
            return []
        
    def _create_relations_table(self, conn):
        """Crea la tabla de relaciones entre documentos (grafo semántico)"""
        logger.debug("Creando tabla de relaciones documento_relaciones")
        
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS documento_relaciones (
                    doc_id_a INTEGER,
                    doc_id_b INTEGER,
                    similitud REAL,
                    fecha_conexion TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (doc_id_a, doc_id_b),
                    FOREIGN KEY (doc_id_a) REFERENCES documentos(id) ON DELETE CASCADE,
                    FOREIGN KEY (doc_id_b) REFERENCES documentos(id) ON DELETE CASCADE
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_relaciones_a ON documento_relaciones(doc_id_a)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_relaciones_b ON documento_relaciones(doc_id_b)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_relaciones_similitud ON documento_relaciones(similitud DESC)")
            conn.commit()
            logger.info("✅ Tabla documento_relaciones creada/verificada")
        except Exception as e:
            logger.error(f"Error creando tabla documento_relaciones: {e}")

    # NUEVO MÉTODO: Guardar relaciones
    def save_document_relations(self, doc_id, related_docs: List[Dict], similitud_minima: float = 0.55) -> int:
        """
        Guarda las relaciones semánticas de un documento con otros existentes.
        
        Args:
            doc_id: ID del documento nuevo/actualizado (puede ser int o str)
            related_docs: Lista de {'id': int, 'similarity': float} de ChromaDB
            similitud_minima: Umbral para considerar una conexión relevante
        
        Returns:
            Número de relaciones guardadas
        """
        logger.debug(f"Guardando relaciones para documento {doc_id} - {len(related_docs)} candidatos")
        
        if not related_docs:
            return 0
        
        # Asegurar que doc_id es entero
        try:
            doc_id_int = int(doc_id)
        except (ValueError, TypeError):
            logger.error(f"doc_id inválido: {doc_id}, no se pueden guardar relaciones")
            return 0
        
        # Verificar que el documento existe en la BD
        conn = self._get_conn()
        cursor = conn.execute("SELECT id FROM documentos WHERE id = ?", (doc_id_int,))
        if not cursor.fetchone():
            logger.error(f"Documento {doc_id_int} no existe en la BD, no se pueden guardar relaciones")
            return 0
        
        relaciones_guardadas = 0
        
        try:
            for rel in related_docs:
                other_id = rel.get('id')
                if not other_id:
                    continue
                
                # Asegurar que other_id es entero
                try:
                    other_id_int = int(other_id)
                except (ValueError, TypeError):
                    logger.debug(f"ID inválido ignorado: {other_id}")
                    continue
                
                # No relacionar consigo mismo
                if other_id_int == doc_id_int:
                    continue
                
                # Verificar que el otro documento existe
                cursor = conn.execute("SELECT id FROM documentos WHERE id = ?", (other_id_int,))
                if not cursor.fetchone():
                    logger.debug(f"Documento {other_id_int} no existe, relación ignorada")
                    continue
                
                # Obtener similitud
                similitud = rel.get('similarity', rel.get('similarity_percent', 0))
                if isinstance(similitud, str):
                    similitud = float(similitud.rstrip('%')) / 100
                
                # Filtrar por umbral
                if similitud < similitud_minima:
                    logger.debug(f"Similitud {similitud:.2f} por debajo del umbral {similitud_minima}, ignorando")
                    continue
                
                # Ordenar IDs para evitar duplicados (A,B) y (B,A)
                id_a, id_b = sorted([doc_id_int, other_id_int])
                
                conn.execute("""
                    INSERT OR REPLACE INTO documento_relaciones 
                    (doc_id_a, doc_id_b, similitud, fecha_conexion)
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                """, (id_a, id_b, similitud))
                relaciones_guardadas += 1
                logger.debug(f"Relación guardada: {id_a} <-> {id_b} (sim: {similitud:.3f})")
            
            conn.commit()
            logger.info(f"✅ Guardadas {relaciones_guardadas} relaciones semánticas para documento {doc_id_int}")
            return relaciones_guardadas
            
        except Exception as e:
            logger.error(f"Error guardando relaciones: {e}")
            conn.rollback()
            return 0

    # NUEVO MÉTODO: Obtener ideas relacionadas
    def get_related_ideas(self, doc_id: int, limit: int = 5, min_similarity: float = 0.0) -> List[Dict]:
        """
        Obtiene documentos relacionados semánticamente con el ID dado.
        
        Args:
            doc_id: ID del documento principal
            limit: Máximo número de relaciones a retornar
            min_similarity: Filtro mínimo de similitud
        
        Returns:
            Lista de documentos con sus metadatos y similitud
        """
        logger.debug(f"Buscando ideas relacionadas para documento {doc_id}")
        
        try:
            conn = self._get_conn()
            
            # Buscar en ambas direcciones (A->B y B->A) gracias al PRIMARY KEY ordenado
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
                    d.fecha_importante,
                    d.ruta
                FROM documento_relaciones r
                JOIN documentos d ON d.id = CASE 
                    WHEN r.doc_id_a = ? THEN r.doc_id_b
                    ELSE r.doc_id_a
                END
                WHERE (r.doc_id_a = ? OR r.doc_id_b = ?)
                AND r.similitud >= ?
                ORDER BY r.similitud DESC
                LIMIT ?
            """, (doc_id, doc_id, doc_id, doc_id, min_similarity, limit))
            
            results = [dict(row) for row in cursor.fetchall()]
            logger.debug(f"Encontradas {len(results)} ideas relacionadas")
            return results
            
        except Exception as e:
            logger.error(f"Error obteniendo ideas relacionadas: {e}")
            return []

    # NUEVO MÉTODO: Obtener grafo completo de un documento (para visualización)
    def get_document_network(self, doc_id: int, depth: int = 2, limit_per_node: int = 5) -> Dict:
        """
        Obtiene la red de conexiones de un documento (BFS limitado).
        
        Returns:
            Dict con nodos y conexiones para visualización en grafo
        """
        logger.debug(f"Construyendo red para documento {doc_id} con profundidad {depth}")
        
        try:
            visited = set()
            nodes = []
            edges = []
            queue = [(doc_id, 0)]  # (node_id, current_depth)
            
            while queue:
                current_id, current_depth = queue.pop(0)
                
                if current_id in visited or current_depth > depth:
                    continue
                
                visited.add(current_id)
                
                # Obtener info del nodo
                doc = self.get_document_by_id(current_id)
                if doc:
                    nodes.append({
                        'id': current_id,
                        'nombre': doc.get('nombre', 'Sin nombre'),
                        'categoria': doc.get('categoria', ''),
                        'prioridad': doc.get('prioridad_score', 0)
                    })
                
                # Si no es la máxima profundidad, explorar conexiones
                if current_depth < depth:
                    relations = self.get_related_ideas(current_id, limit=limit_per_node)
                    for rel in relations:
                        rel_id = rel['id_relacionado']
                        edges.append({
                            'source': current_id,
                            'target': rel_id,
                            'similitud': rel['similitud']
                        })
                        queue.append((rel_id, current_depth + 1))
            
            return {
                'nodes': nodes,
                'edges': edges,
                'center': doc_id,
                'total_nodes': len(nodes),
                'total_edges': len(edges)
            }
            
        except Exception as e:
            logger.error(f"Error construyendo red: {e}")
            return {'nodes': [], 'edges': [], 'total_nodes': 0, 'total_edges': 0}

    # NUEVO MÉTODO: Reconstruir todas las relaciones (para migración)
    def rebuild_all_relations(self, embedding_engine, similitud_minima: float = 0.55, batch_size: int = 50) -> int:
        """
        Reconstruye la tabla de relaciones para TODOS los documentos existentes.
        """
        logger.info("🔄 Reconstruyendo todas las relaciones semánticas...")
        
        try:
            conn = self._get_conn()
            
            # Primero verificar que la tabla documentos tiene datos
            cursor = conn.execute("SELECT COUNT(*) as count FROM documentos WHERE texto_extraido IS NOT NULL")
            total_docs = cursor.fetchone()['count']
            
            if total_docs == 0:
                logger.info("No hay documentos con texto para procesar")
                return 0
            
            # Limpiar tabla existente
            conn.execute("DELETE FROM documento_relaciones")
            conn.commit()
            
            # Obtener documentos en lotes para no sobrecargar memoria
            offset = 0
            total_relaciones = 0
            processed = 0
            
            while True:
                cursor = conn.execute("""
                    SELECT id, texto_extraido FROM documentos 
                    WHERE texto_extraido IS NOT NULL AND texto_extraido != ''
                    LIMIT ? OFFSET ?
                """, (batch_size, offset))
                
                batch = cursor.fetchall()
                if not batch:
                    break
                
                for doc in batch:
                    doc_id = doc['id']
                    texto = doc['texto_extraido']
                    
                    if not texto or len(texto.strip()) < 50:
                        processed += 1
                        continue
                    
                    try:
                        # Buscar documentos similares
                        results = embedding_engine.search_semantic(texto, limit=11)
                        
                        # Filtrar y guardar
                        relations = []
                        for r in results:
                            try:
                                other_id = int(r['id'])
                                if other_id != doc_id:
                                    sim = r.get('similarity', r.get('similarity_percent', 0))
                                    if isinstance(sim, str):
                                        sim = float(sim.rstrip('%')) / 100
                                    relations.append({'id': other_id, 'similarity': sim})
                            except (ValueError, TypeError):
                                continue
                        
                        saved = self.save_document_relations(doc_id, relations, similitud_minima)
                        total_relaciones += saved
                        
                    except Exception as e:
                        logger.warning(f"Error procesando documento {doc_id}: {e}")
                    
                    processed += 1
                    if processed % batch_size == 0:
                        logger.info(f"Progreso: {processed}/{total_docs} docs, {total_relaciones} relaciones")
                
                offset += batch_size
            
            logger.info(f"✅ Reconstrucción completada: {total_relaciones} relaciones en {total_docs} documentos")
            return total_relaciones
            
        except Exception as e:
            logger.error(f"Error reconstruyendo relaciones: {e}")
            return 0
        
    # database.py - Nuevos métodos para segundo cerebro

    def create_knowledge_tables(self):
        """Crea tablas específicas para gestión de conocimiento"""
        conn = self._get_conn()
        
        # Tabla para notas nativas (creadas dentro de la app)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notas_nativas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                contenido TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                es_borrador INTEGER DEFAULT 1,
                favorito INTEGER DEFAULT 0,
                archivado INTEGER DEFAULT 0
            )
        """)
        
        # Tabla para etiquetas (tags) jerárquicas
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT UNIQUE NOT NULL,
                padre_id INTEGER,
                color TEXT,
                FOREIGN KEY (padre_id) REFERENCES tags(id) ON DELETE CASCADE
            )
        """)
        
        # Relación documentos - tags (muchos a muchos)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS documento_tags (
                doc_id INTEGER,
                tag_id INTEGER,
                FOREIGN KEY (doc_id) REFERENCES documentos(id) ON DELETE CASCADE,
                FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE,
                PRIMARY KEY (doc_id, tag_id)
            )
        """)
        
        # Tabla para enlaces explícitos entre documentos/notas
        conn.execute("""
            CREATE TABLE IF NOT EXISTS enlaces_explicitos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_id INTEGER,
                to_id INTEGER,
                tipo TEXT DEFAULT 'referencia',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (from_id) REFERENCES documentos(id) ON DELETE CASCADE,
                FOREIGN KEY (to_id) REFERENCES documentos(id) ON DELETE CASCADE
            )
        """)
        
        # Tabla para tareas extraídas (todos, checklist)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tareas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_id INTEGER,
                texto TEXT,
                completada INTEGER DEFAULT 0,
                prioridad INTEGER DEFAULT 0,
                fecha_limite TEXT,
                fecha_creacion TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (doc_id) REFERENCES documentos(id) ON DELETE CASCADE
            )
        """)
        
        conn.commit()
        logger.info("✅ Tablas de conocimiento creadas/verificadas")

    def add_tag(self, nombre: str, padre_id: int = None, color: str = "#808080") -> int:
        """Añade una etiqueta jerárquica"""
        conn = self._get_conn()
        cursor = conn.execute("""
            INSERT OR IGNORE INTO tags (nombre, padre_id, color)
            VALUES (?, ?, ?)
        """, (nombre, padre_id, color))
        conn.commit()
        
        cursor = conn.execute("SELECT id FROM tags WHERE nombre = ?", (nombre,))
        return cursor.fetchone()['id']

    def tag_document(self, doc_id: int, tag_id: int):
        """Asigna una etiqueta a un documento"""
        conn = self._get_conn()
        conn.execute("INSERT OR IGNORE INTO documento_tags (doc_id, tag_id) VALUES (?, ?)", 
                    (doc_id, tag_id))
        conn.commit()

    def add_explicit_link(self, from_id: int, to_id: int, tipo: str = "referencia"):
        """Crea un enlace explícito entre documentos (backlink manual)"""
        if from_id == to_id:
            return
        
        conn = self._get_conn()
        # Asegurar orden para evitar duplicados
        doc_a, doc_b = sorted([from_id, to_id])
        conn.execute("""
            INSERT OR IGNORE INTO enlaces_explicitos (from_id, to_id, tipo)
            VALUES (?, ?, ?)
        """, (doc_a, doc_b, tipo))
        conn.commit()

    def extract_tasks_from_document(self, doc_id: int, texto: str):
        """Extrae tareas en formato checklist de Markdown"""
        import re
        
        # Patrones para checklist Markdown: - [ ] tarea, - [x] tarea (completada)
        task_pattern = r'^[\s]*[-*+][\s]+\[([ xX])\]\s+(.+)$'
        
        tasks = []
        for line in texto.split('\n'):
            match = re.match(task_pattern, line.strip())
            if match:
                completada = match.group(1).lower() == 'x'
                tarea_texto = match.group(2)
                tasks.append((completada, tarea_texto))
        
        # Guardar tareas en la BD
        conn = self._get_conn()
        # Limpiar tareas existentes del documento
        conn.execute("DELETE FROM tareas WHERE doc_id = ?", (doc_id,))
        
        for completada, tarea_texto in tasks:
            conn.execute("""
                INSERT INTO tareas (doc_id, texto, completada)
                VALUES (?, ?, ?)
            """, (doc_id, tarea_texto, 1 if completada else 0))
        
        conn.commit()
        return len(tasks)

    def get_backlinks(self, doc_id: int) -> List[Dict]:
        """Obtiene documentos que enlazan a este (backlinks)"""
        conn = self._get_conn()
        cursor = conn.execute("""
            SELECT d.id, d.nombre, d.categoria, e.tipo, e.created_at
            FROM enlaces_explicitos e
            JOIN documentos d ON d.id = e.from_id
            WHERE e.to_id = ?
            UNION
            SELECT d.id, d.nombre, d.categoria, e.tipo, e.created_at
            FROM enlaces_explicitos e
            JOIN documentos d ON d.id = e.to_id
            WHERE e.from_id = ?
        """, (doc_id, doc_id))
        
        return [dict(row) for row in cursor.fetchall()]

    def get_pending_tasks(self, limit: int = 50) -> List[Dict]:
        """Obtiene todas las tareas pendientes"""
        conn = self._get_conn()
        cursor = conn.execute("""
            SELECT t.*, d.nombre as doc_nombre, d.ruta
            FROM tareas t
            JOIN documentos d ON d.id = t.doc_id
            WHERE t.completada = 0
            ORDER BY t.prioridad DESC, t.fecha_limite ASC
            LIMIT ?
        """, (limit,))
        
        return [dict(row) for row in cursor.fetchall()]
    
    def get_document_by_title(self, title: str) -> Optional[Dict]:
        """Busca documento por título (nombre sin extensión)"""
        conn = self._get_conn()
        # Buscar por nombre exacto o como parte del nombre
        cursor = conn.execute("""
            SELECT id, nombre, ruta, categoria 
            FROM documentos 
            WHERE nombre LIKE ? OR nombre LIKE ?
            LIMIT 1
        """, (f'{title}%', f'%{title}%'))
        
        row = cursor.fetchone()
        return dict(row) if row else None
    
    def get_global_network(self, limit: int = 50) -> Dict:
        """Obtiene el grafo global de documentos más conectados"""
        conn = self._get_conn()
        
        # Obtener documentos con más conexiones
        cursor = conn.execute("""
            SELECT 
                d.id, d.nombre, d.categoria, d.prioridad_score,
                d.potencial_ingresos,
                COUNT(r.doc_id_a) as conexiones
            FROM documentos d
            LEFT JOIN documento_relaciones r ON (r.doc_id_a = d.id OR r.doc_id_b = d.id)
            GROUP BY d.id
            ORDER BY conexiones DESC, d.prioridad_score DESC
            LIMIT ?
        """, (limit,))
        
        nodes = []
        for row in cursor.fetchall():
            nodes.append({
                'id': row['id'],
                'nombre': row['nombre'],
                'categoria': row['categoria'],
                'prioridad': row['prioridad_score'],
                'potencial_ingresos': row['potencial_ingresos'],
                'conexiones': row['conexiones']
            })
        
        # Obtener edges entre estos nodos
        node_ids = [n['id'] for n in nodes]
        if node_ids:
            placeholders = ','.join('?' * len(node_ids))
            cursor = conn.execute(f"""
                SELECT doc_id_a, doc_id_b, similitud
                FROM documento_relaciones
                WHERE doc_id_a IN ({placeholders}) AND doc_id_b IN ({placeholders})
            """, node_ids + node_ids)
            
            edges = [{'source': row[0], 'target': row[1], 'similitud': row[2]} 
                    for row in cursor.fetchall()]
        else:
            edges = []
        
        return {'nodes': nodes, 'edges': edges, 'total_nodes': len(nodes), 'total_edges': len(edges)}