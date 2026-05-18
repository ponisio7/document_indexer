#!/usr/bin/env python3
"""Habilitar y reconstruir embeddings correctamente"""

import sys
import shutil
from pathlib import Path
from config import Config

def main():
    print("🔧 HABILITANDO EMBEDDINGS")
    print("=" * 50)
    
    # 1. Actualizar configuración
    print("\n1. Actualizando configuración...")
    config = Config()
    config.set('embeddings.enabled', True)
    config.set('embeddings.model', 'all-MiniLM-L6-v2')
    config.set('embeddings.chroma_path', 'data/chromadb')
    config.set('embeddings.chunk_size', 500)
    config.set('embeddings.chunk_overlap', 50)
    config.set('embeddings.semantic_weight', 0.7)
    print("   ✅ Embeddings habilitados")
    
    # 2. Limpiar ChromaDB existente
    print("\n2. Limpiando índice existente...")
    chroma_path = Path('data/chromadb')
    if chroma_path.exists():
        shutil.rmtree(chroma_path)
        print("   ✅ Índice anterior eliminado")
    else:
        print("   ℹ️ No existía índice previo")
    
    # 3. Reconstruir embeddings
    print("\n3. Reconstruyendo embeddings...")
    from indexer import DocumentIndexer
    indexer = DocumentIndexer()
    
    # Mostrar estadísticas antes
    stats = indexer.get_stats()
    total_docs = stats.get('general', {}).get('total_documentos', 0)
    print(f"   📄 Documentos en BD: {total_docs}")
    
    if total_docs == 0:
        print("   ⚠️ No hay documentos. Escanea algunos primero:")
        print("      python main.py scan ~/Documentos")
        return
    
    # Reconstruir
    count = indexer.rebuild_embeddings()
    print(f"   ✅ {count} documentos indexados")
    
    # 4. Verificar resultado
    print("\n4. Verificando resultado...")
    embed_stats = indexer.get_embedding_stats()
    
    if embed_stats.get('available'):
        print("   ✅ MOTOR DE EMBEDDINGS ACTIVO")
        print(f"   📊 Documentos indexados: {embed_stats.get('total_documents', 0)}")
        print(f"   🤖 Modelo: {embed_stats.get('model', 'N/A')}")
        print(f"   📐 Dimensión: {embed_stats.get('dimension', 0)}")
    else:
        print("   ❌ Error: El motor no se activó")
        print(f"   Detalle: {embed_stats.get('error', 'Desconocido')}")
    
    indexer.close()
    
    print("\n" + "=" * 50)
    print("✅ Proceso completado")
    print("\n💡 Ahora puedes usar búsqueda semántica en la GUI")

if __name__ == "__main__":
    main()
