#!/usr/bin/env python3
"""
Diagnóstico y reparación del motor de embeddings
"""
import sys
import os
from pathlib import Path

print("🔧 DIAGNÓSTICO Y REPARACIÓN DE EMBEDDINGS")
print("=" * 50)

# 1. Verificar dependencias
print("\n1. VERIFICANDO DEPENDENCIAS:")
try:
    import sentence_transformers
    print(f"   ✅ sentence-transformers: {sentence_transformers.__version__}")
except ImportError as e:
    print(f"   ❌ sentence-transformers no instalado: {e}")
    print("   💡 Ejecuta: pip install sentence-transformers")

try:
    import chromadb
    print(f"   ✅ chromadb: {chromadb.__version__}")
except ImportError as e:
    print(f"   ❌ chromadb no instalado: {e}")
    print("   💡 Ejecuta: pip install chromadb")

# 2. Verificar archivos del proyecto
print("\n2. VERIFICANDO ARCHIVOS:")
files_to_check = [
    "embeddings.py",
    "scanner_v2.py",
    "indexer.py"
]

for file in files_to_check:
    if Path(file).exists():
        print(f"   ✅ {file}")
    else:
        print(f"   ❌ {file} NO EXISTE")

# 3. Verificar configuración
print("\n3. VERIFICANDO CONFIGURACIÓN:")
try:
    from config import Config
    config = Config()
    embeddings_config = config.get("embeddings", {})
    print(f"   embeddings.enabled: {embeddings_config.get('enabled', False)}")
    print(f"   embeddings.model: {embeddings_config.get('model', 'N/A')}")
    print(f"   embeddings.chroma_path: {embeddings_config.get('chroma_path', 'N/A')}")
except Exception as e:
    print(f"   ❌ Error leyendo configuración: {e}")

# 4. Verificar ChromaDB
print("\n4. VERIFICANDO CHROMADB:")
chroma_path = Path("data/chromadb")
if chroma_path.exists():
    print(f"   ✅ Directorio existe: {chroma_path}")
    collection_file = chroma_path / "chroma.sqlite3"
    if collection_file.exists():
        size = collection_file.stat().st_size
        print(f"   📁 Tamaño: {size / 1024:.1f} KB")
    else:
        print(f"   ⚠️ No se encontró chroma.sqlite3")
else:
    print(f"   ❌ Directorio NO existe: {chroma_path}")
    print(f"   💡 Se creará automáticamente al reconstruir embeddings")

# 5. Intentar reconstrucción
print("\n5. RECONSTRUYENDO EMBEDDINGS:")
try:
    from indexer import DocumentIndexer
    indexer = DocumentIndexer()
    
    # Verificar scanner
    print(f"   Tipo de scanner: {type(indexer.scanner).__name__}")
    
    if hasattr(indexer, 'rebuild_embeddings'):
        print("   🚀 Iniciando reconstrucción...")
        count = indexer.rebuild_embeddings()
        print(f"   ✅ Documentos indexados: {count}")
    else:
        print("   ❌ rebuild_embeddings no disponible")
    
    # Verificar estadísticas finales
    stats = indexer.get_embedding_stats()
    print(f"\n6. ESTADO FINAL:")
    if stats.get('available'):
        print(f"   ✅ Motor de embeddings ACTIVO")
        print(f"   📊 Documentos: {stats.get('total_documents', 0)}")
        print(f"   🤖 Modelo: {stats.get('model', 'N/A')}")
        print(f"   📐 Dimensión: {stats.get('dimension', 0)}")
    else:
        print(f"   ❌ Motor NO disponible: {stats.get('error', 'Desconocido')}")
    
    indexer.close()
    
except Exception as e:
    print(f"   ❌ Error: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 50)
print("✅ Diagnóstico completado")