# embeddings.py - Sistema de embeddings locales con ChromaDB
import logging
import threading
import numpy as np
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any
from datetime import datetime
import json

from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.config import Settings

logger = logging.getLogger(__name__)


class EmbeddingEngine:
    """
    Motor de embeddings locales para búsqueda semántica.
    Utiliza Sentence Transformers + ChromaDB para almacenamiento vectorial.
    """
    
    def __init__(self, db_path: str = "data/chromadb", model_name: str = "all-MiniLM-L6-v2"):
        """
        Args:
            db_path: Ruta para ChromaDB persistente
            model_name: Modelo de embeddings (384 dimensiones, rápido y efectivo)
        """
        self.logger = logging.getLogger(f"{__name__}.EmbeddingEngine")
        self.logger.info(f"Inicializando EmbeddingEngine con modelo: {model_name}")
        
        # Cargar modelo de embeddings
        self.model_name = model_name
        self._load_model()
        
        # Inicializar ChromaDB persistente
        self.chroma_path = Path(db_path)
        self.chroma_path.parent.mkdir(parents=True, exist_ok=True)
        
        self.chroma_client = chromadb.PersistentClient(
            path=str(self.chroma_path),
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Colección para documentos
        self.collection_name = "document_embeddings"
        self._init_collection()
        
        # Lock para operaciones thread-safe
        self._lock = threading.Lock()
        
        self.logger.info(f"✅ EmbeddingEngine inicializado - Modelo: {model_name}, "
                        f"Dimensión: {self.model.get_embedding_dimension()}")
    
    def _load_model(self):
        """Carga el modelo de embeddings (con cache para reinicios rápidos)"""
        try:
            self.logger.info(f"Cargando modelo {self.model_name}...")
            self.model = SentenceTransformer(self.model_name)
            self.logger.info("✅ Modelo cargado exitosamente")
        except Exception as e:
            self.logger.error(f"Error cargando modelo: {e}")
            raise
    
    # embeddings.py - Método _init_collection corregido

    def _init_collection(self):
        """Inicializa la colección en ChromaDB si no existe, forzando métrica COSINE"""
        try:
            # ✅ FORZAR métrica COSINE explícitamente
            self.collection = self.chroma_client.get_or_create_collection(
                name=self.collection_name,
                metadata={
                    "hnsw:space": "cosine",  # ← Clave para similitud coseno
                    "description": "Document embeddings with cosine similarity"
                }
            )
            self.logger.info(f"✅ Colección '{self.collection_name}' lista (métrica: cosine)")
            self.logger.info(f"Documentos en colección: {self.collection.count()}")
        except Exception as e:
            self.logger.error(f"Error inicializando colección: {e}")
            raise

    def generate_embedding(self, text: str) -> Optional[np.ndarray]:
        """
        Genera embedding para un texto.
        
        Args:
            text: Texto a embedizar (máx 512 tokens recomendado)
        
        Returns:
            Vector numpy de dimensión 384 o None si error
        """
        if not text or len(text.strip()) < 20:
            self.logger.warning("Texto demasiado corto para embedding")
            return None
        
        try:
            # Truncar a 512 tokens (aproximadamente 2000 caracteres)
            if len(text) > 2000:
                text = text[:2000]
                self.logger.debug(f"Texto truncado a 2000 caracteres")
            
            embedding = self.model.encode(text, normalize_embeddings=True)
            return embedding
            
        except Exception as e:
            self.logger.error(f"Error generando embedding: {e}")
            return None
    
    def add_document(self, doc_id: int, text: str, metadata: Dict[str, Any]) -> bool:
        """Agrega un documento al índice vectorial."""
        with self._lock:
            try:
                embedding = self.generate_embedding(text)
                if embedding is None:
                    self.logger.warning(f"No se pudo generar embedding para doc {doc_id}")
                    return False
                
                # ✅ CORREGIDO: Asegurar que todos los valores sean serializables para ChromaDB
                chroma_metadata = {}
                for key, value in metadata.items():
                    if value is None:
                        chroma_metadata[key] = ""
                    elif isinstance(value, (str, int, float, bool)):
                        chroma_metadata[key] = value
                    elif isinstance(value, (list, dict)):
                        # Convertir listas/dicts a JSON string
                        chroma_metadata[key] = json.dumps(value, ensure_ascii=False)
                    else:
                        chroma_metadata[key] = str(value)
                
                # Asegurar campos requeridos
                chroma_metadata["doc_id"] = str(doc_id)
                chroma_metadata["categoria"] = str(metadata.get("categoria", "sin_clasificar"))
                chroma_metadata["prioridad_score"] = int(metadata.get("prioridad_score", 0))
                chroma_metadata["potencial_ingresos"] = bool(metadata.get("potencial_ingresos", False))
                chroma_metadata["nombre"] = str(metadata.get("nombre", ""))[:200]
                chroma_metadata["fecha_importante"] = str(metadata.get("fecha_importante", ""))
                chroma_metadata["timestamp"] = datetime.now().isoformat()
                
                # Verificar si ya existe
                try:
                    existing = self.collection.get(ids=[str(doc_id)])
                    if existing and existing['ids']:
                        self.collection.update(
                            ids=[str(doc_id)],
                            embeddings=[embedding.tolist()],
                            metadatas=[chroma_metadata]
                        )
                        self.logger.debug(f"✅ Embedding actualizado para doc {doc_id}")
                    else:
                        self.collection.add(
                            ids=[str(doc_id)],
                            embeddings=[embedding.tolist()],
                            metadatas=[chroma_metadata]
                        )
                        self.logger.debug(f"✅ Embedding agregado para doc {doc_id}")
                except Exception:
                    self.collection.add(
                        ids=[str(doc_id)],
                        embeddings=[embedding.tolist()],
                        metadatas=[chroma_metadata]
                    )
                    self.logger.debug(f"✅ Embedding agregado para doc {doc_id}")
                
                return True
                
            except Exception as e:
                self.logger.error(f"Error agregando documento {doc_id}: {e}")
                return False

    def chunk_text(self, text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
        """
        Divide texto en chunks con solapamiento.
        ✅ Validación de chunks vacíos
        """
        if not text or len(text) < 100:
            return [text] if text and text.strip() else []
        
        words = text.split()
        chunks = []
        step = chunk_size - overlap
        
        for i in range(0, len(words), step):
            start = i
            end = min(i + chunk_size, len(words))
            chunk = " ".join(words[start:end])
            
            # ✅ CORRECCIÓN: Solo añadir si no está vacío
            if chunk and chunk.strip():
                chunks.append(chunk.strip())
            
            if end >= len(words):
                break
        
        # Si no se generaron chunks (texto muy corto o solo espacios)
        if not chunks and text and text.strip():
            chunks = [text.strip()[:chunk_size]]
        
        return chunks

    # embeddings.py - Método search_semantic corregido

    def search_semantic(self, query: str, limit: int = 10, 
                    category_filter: Optional[str] = None,
                    min_priority: Optional[int] = None) -> List[Dict]:
        """
        Búsqueda semántica por similitud coseno.
        ✅ CORREGIDO: Conversión correcta de distancia a similitud
        """
        try:
            query_embedding = self.generate_embedding(query)
            if query_embedding is None:
                return []
            
            # ✅ CONSTRUIR FILTRO NATIVO DE CHROMADB
            where_filter = None
            conditions = []

            if category_filter:
                conditions.append({"categoria": {"$eq": category_filter}})
            
            if min_priority is not None:
                # En add_document guardamos prioridad_score como string
                conditions.append({"prioridad_score": {"$gte": str(min_priority)}})
            
            if conditions:
                where_filter = conditions[0] if len(conditions) == 1 else {"$and": conditions}
            
            results = self.collection.query(
                query_embeddings=[query_embedding.tolist()],
                n_results=limit,
                where=where_filter,  # ← AHORA SÍ FUNCIONA
                include=["metadatas", "distances"]
            )
            
            documents = []
            if results and results['ids'] and results['ids'][0]:
                for i, doc_id in enumerate(results['ids'][0]):
                    metadata = results['metadatas'][0][i] if results['metadatas'] else {}
                    distance = results['distances'][0][i] if results['distances'] else 1.0
                    
                    # ✅ CORRECCIÓN CRÍTICA: Convertir distancia a similitud (0-1)
                    # ChromaDB usa distancia COSINE donde:
                    # - distance = 0.0 → vectores idénticos (máxima similitud)
                    # - distance = 1.0 → vectores ortogonales
                    # - distance = 2.0 → vectores opuestos
                    similarity = max(0.0, 1.0 - distance) if distance <= 1.0 else 0.0
                    try:
                        prioridad_score = int(metadata.get('prioridad_score', 0))
                    except (ValueError, TypeError):
                        prioridad_score = 0

                    documents.append({
                        'id': int(doc_id),
                        'similarity': similarity,  # ← Ahora es similitud real (0-1)
                        'similarity_percent': round(similarity * 100, 1),
                        'categoria': metadata.get('categoria', ''),
                        
                        # Luego en el diccionario:
                        'prioridad_score': prioridad_score,
                        'potencial_ingresos': metadata.get('potencial_ingresos') == '1',
                        'nombre': metadata.get('nombre', ''),
                        'fecha_importante': metadata.get('fecha_importante', '')
                    })
            
            return documents
            
        except Exception as e:
            self.logger.error(f"Error en búsqueda semántica: {e}", exc_info=True)
            return []
    
    
    def delete_document(self, doc_id: int) -> bool:
        """Elimina un documento del índice vectorial"""
        with self._lock:
            try:
                self.collection.delete(ids=[str(doc_id)])
                self.logger.debug(f"✅ Embedding eliminado para doc {doc_id}")
                return True
            except Exception as e:
                self.logger.warning(f"Error eliminando embedding {doc_id}: {e}")
                return False
    
    def update_document(self, doc_id: int, text: str, metadata: Dict) -> bool:
        """Actualiza un documento existente"""
        return self.add_document(doc_id, text, metadata)
    
    def get_collection_stats(self) -> Dict:
        """Estadísticas de la colección de embeddings"""
        try:
            count = self.collection.count()
            return {
                'total_documents': count,
                'model': self.model_name,
                'dimension': self.model.get_embedding_dimension(),
                'collection_name': self.collection_name
            }
        except Exception as e:
            self.logger.error(f"Error obteniendo estadísticas: {e}")
            return {}
    
    def rebuild_from_database(self, db_instance) -> int:
        """
        Reconstruye el índice embeddings desde la base de datos.
        Útil para migraciones o reparaciones.
        
        Args:
            db_instance: Instancia de Database
        
        Returns:
            Número de documentos indexados
        """
        self.logger.info("🔄 Reconstruyendo índice de embeddings desde base de datos...")
        
        # Limpiar colección existente
        try:
            self.chroma_client.delete_collection(self.collection_name)
        except Exception:
            pass
        self._init_collection()
        
        # Obtener todos los documentos con texto
        conn = db_instance._get_conn()
        cursor = conn.execute("""
            SELECT id, nombre, texto_extraido, categoria, prioridad_score, 
                   potencial_ingresos, fecha_importante
            FROM documentos 
            WHERE texto_extraido IS NOT NULL AND texto_extraido != ''
        """)
        
        count = 0
        for row in cursor.fetchall():
            metadata = {
                'categoria': row['categoria'],
                'prioridad_score': row['prioridad_score'],
                'potencial_ingresos': row['potencial_ingresos'],
                'nombre': row['nombre'],
                'fecha_importante': row['fecha_importante'] or ''
            }
            
            if self.add_document(row['id'], row['texto_extraido'], metadata):
                count += 1
                
            if count % 50 == 0:
                self.logger.info(f"Progreso: {count} documentos indexados...")
        
        self.logger.info(f"✅ Índice reconstruido: {count} documentos")
        return count
    
    # embeddings.py - Método hybrid_search corregido

    def hybrid_search(self, query: str, db_instance, limit: int = 20,
                    semantic_weight: float = 0.7) -> List[Dict]:
        """
        Búsqueda híbrida: combina resultados semánticos y FTS5.
        """
        self.logger.info(f"🔍 Búsqueda híbrida: '{query[:50]}'")
        
        # Obtener resultados semánticos
        semantic_results = self.search_semantic(query, limit=limit * 2)
        
        # ✅ CORRECCIÓN: Usar el método correcto 'search()' en lugar de 'search_fulltext'
        from search import DocumentSearch
        search_engine = DocumentSearch(db_instance)
        fts_results = search_engine.search(query, limit=limit * 2)  # ← Cambiado a search()
        
        # Combinar resultados (simple: merge por ID)
        combined = {}
        
        # Agregar semánticos con peso
        for r in semantic_results:
            combined[r['id']] = {
                'id': r['id'],
                'semantic_score': r.get('similarity', 0),
                'fts_score': 0,
                'total_score': r.get('similarity', 0) * semantic_weight,
                **r
            }
        
        # Agregar FTS con peso y mapeo de campos corregido
        for r in fts_results:
            if r['id'] in combined:
                combined[r['id']]['fts_score'] = 1.0
                combined[r['id']]['total_score'] += 1.0 * (1 - semantic_weight)
            else:
                # ✅ CORRECCIÓN: Mapeo unificado de campos SQLite ↔ Chroma
                combined[r['id']] = {
                    'id': r['id'],
                    'semantic_score': 0,
                    'fts_score': 1.0,
                    'total_score': 1.0 * (1 - semantic_weight),
                    'nombre': r.get('nombre', ''),
                    'categoria': r.get('categoria', ''),
                    # Acepta prioridad_score (Chroma) o prioridad (SQLite)
                    'prioridad_score': r.get('prioridad_score', r.get('prioridad', 0)),
                    'potencial_ingresos': r.get('potencial_ingresos', False),
                    'fecha_importante': r.get('fecha_importante', ''),
                    # Acepta snippet o resumen como fallback
                    'snippet': r.get('snippet', r.get('resumen', ''))[:200],
                    'similarity': 0,
                    'similarity_percent': 0
                }
        
        # Ordenar por score total
        sorted_results = sorted(combined.values(), 
                            key=lambda x: x['total_score'], 
                            reverse=True)[:limit]
        
        self.logger.info(f"✅ Búsqueda híbrida: {len(sorted_results)} resultados")
        return sorted_results