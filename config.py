# Configuración (categorías, rutas)
# config.py
import os
import json
from pathlib import Path

class Config:
    """Configuración central de la aplicación"""
    
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = Path.home() / ".document_indexer" / "config.json"
        
        self.config_path = Path(config_path)
        self.config_dir = self.config_path.parent
        self.config_dir.mkdir(parents=True, exist_ok=True)
        
        # Cargar o crear configuración por defecto
        if self.config_path.exists():
            self.load()
        else:
            self._create_default()
            self.save()
    
    def _create_default(self):
        """Configuración por defecto"""
        self.data = {
            # DeepSeek API
            "deepseek": {
                "api_key": os.getenv("DEEPSEEK_API_KEY", ""),
                "base_url": "https://api.deepseek.com",
                "model": "deepseek-v4-flash",
                "max_chars": 8000,
                "temperature": 0.1
            },
            
            # Categorías personalizadas
            "categories": {
                "ideas_pendientes": {
                    "nombre": "💡 Ideas Pendientes",
                    "descripcion": "Ideas incompletas o que requieren más desarrollo",
                    "color": "#f39c12"
                },
                "ideas_ingresos": {
                    "nombre": "💰 Ideas con Potencial de Ingreso",
                    "descripcion": "Ideas que pueden monetizarse",
                    "color": "#27ae60"
                },
                "documentos_importantes": {
                    "nombre": "📄 Documentos Importantes",
                    "descripcion": "Facturas, contratos, documentos legales",
                    "color": "#e74c3c"
                },
                "referencias_tecnicas": {
                    "nombre": "🔧 Referencias Técnicas",
                    "descripcion": "Documentación técnica, manuales, normas",
                    "color": "#3498db"
                },
                "archivo_muerto": {
                    "nombre": "🗑️ Archivo Muerto",
                    "descripcion": "Contenido irrelevante o desactualizado",
                    "color": "#95a5a6"
                },
                "sin_clasificar": {
                    "nombre": "❓ Sin Clasificar",
                    "descripcion": "No se pudo determinar categoría",
                    "color": "#7f8c8d"
                }
            },

                    # ✅ NUEVA SECCIÓN: Embeddings y búsqueda semántica
            "embeddings": {
                "enabled": True,
                "model": "all-MiniLM-L6-v2",      # Modelo de embeddings
                "chroma_path": "data/chromadb",   # Ruta para ChromaDB
                "chunk_size": 500,                # Tamaño de chunks para documentos largos
                "chunk_overlap": 50,              # Solapamiento entre chunks
                "semantic_weight": 0.7            # Peso para búsqueda semántica (0-1)
            },
            
            # Extensiones a indexar
            "extensions": {
                "texto": [".txt", ".md", ".csv", ".json", ".xml", ".log"],
                "documento": [".pdf", ".docx", ".odt", ".rtf"],
                "imagen": [".jpg", ".jpeg", ".png", ".bmp", ".tiff"],
                "codigo": [".py", ".js", ".html", ".css", ".cpp", ".java",".sh",".json",".c",".h",".cs",".go",".rs",".php",".rb"]
            },
            
            # Directorios a escanear
            "scan_directories": [
                str(Path.home() / "Documentos"),
                str(Path.home() / "Downloads"),
                str(Path.home() / "Escritorio"),
                str(Path.home() / "Proyectos")
            ],
            
            # Directorios a excluir
            "exclude_directories": [
                str(Path.home() / ".cache"),
                str(Path.home() / ".local"),
                str(Path.home() / ".config"),
                "/tmp",
                "/proc"
            ],
            
            # Tamaño máximo de archivo (bytes)
            "max_file_size": 50 * 1024 * 1024,  # 50 MB
            
            # Base de datos
            "database": {
                "path": str(Path(__file__).parent / "index.db"),
                "fts_enabled": True
            },

            "watcher": {
                "debounce_seconds": 3.0,
                "worker_threads": 2,
                "poll_interval": 1.0
            },

                    # NUEVA SECCIÓN: Scanner y procesamiento paralelo
            "scanner": {
                "max_workers": 4,                    # Hilos paralelos (recomendado: 4-6)
                "batch_size": 50,                    # Tamaño de lote para procesamiento
                "timeout_per_file": 300,             # Timeout por archivo (segundos)
                "ignore_dirs": [],                   # Directorios adicionales a ignorar
                "api_calls_per_minute": 45,          # Rate limit para DeepSeek API
                "retry_on_rate_limit": True,         # Reintentar si hay rate limit
                "retry_delay_seconds": 60,           # Espera antes de reintentar
                "max_retries_per_file": 2            # Máximo de reintentos por archivo
            },
            
            # UI
            "ui": {
                "window_width": 1200,
                "window_height": 800,
                "theme": "dark",  # dark o light
                "results_per_page": 50
            }
        }
    
    def load(self):
        """Carga configuración desde archivo"""
        with open(self.config_path, 'r', encoding='utf-8') as f:
            self.data = json.load(f)
    
    def save(self):
        """Guarda configuración a archivo"""
        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
    
    def get(self, key, default=None):
        """Obtiene un valor de configuración"""
        keys = key.split('.')
        value = self.data
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
                if value is None:
                    return default
            else:
                return default
        return value
    
    def set(self, key, value):
        """Establece un valor de configuración"""
        keys = key.split('.')
        target = self.data
        for k in keys[:-1]:
            if k not in target:
                target[k] = {}
            target = target[k]
        target[keys[-1]] = value
        self.save()
    
    def add_category(self, category_id, nombre, descripcion, color):
        """Añade una categoría personalizada"""
        self.data["categories"][category_id] = {
            "nombre": nombre,
            "descripcion": descripcion,
            "color": color
        }
        self.save()
    
    def remove_category(self, category_id):
        """Elimina una categoría"""
        if category_id in self.data["categories"]:
            del self.data["categories"][category_id]
            self.save()
    
    def add_scan_directory(self, directory):
        """Añade un directorio para escanear"""
        if directory not in self.data["scan_directories"]:
            self.data["scan_directories"].append(directory)
            self.save()
    
    def remove_scan_directory(self, directory):
        """Elimina un directorio del escaneo"""
        if directory in self.data["scan_directories"]:
            self.data["scan_directories"].remove(directory)
            self.save()