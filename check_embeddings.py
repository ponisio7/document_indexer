#!/usr/bin/env python3
"""Verifica el estado del motor de embeddings"""

from indexer import DocumentIndexer

def main():
    print("🔍 Verificando estado de embeddings...\n")
    
    indexer = DocumentIndexer()
    
    # Verificar método de búsqueda semántica
    print("📊 Métodos disponibles:")
    print(f"  semantic_search: {'✅' if hasattr(indexer, 'semantic_search') else '❌'}")
    print(f"  hybrid_search: {'✅' if hasattr(indexer, 'hybrid_search') else '❌'}")
    print(f"  rebuild_embeddings: {'✅' if hasattr(indexer, 'rebuild_embeddings') else '❌'}")
    
    # Verificar estadísticas
    stats = indexer.get_embedding_stats()
    print(f"\n📈 Estadísticas de embeddings:")
    if stats.get('available'):
        print(f"  Documentos indexados: {stats.get('total_documents', 0)}")
        print(f"  Modelo: {stats.get('model', 'N/A')}")
        print(f"  Dimensión: {stats.get('dimension', 0)}")
    else:
        print(f"  ❌ No disponible: {stats.get('error', 'No se pudo inicializar')}")
    
    indexer.close()

if __name__ == "__main__":
    main()