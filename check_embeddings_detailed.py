#!/usr/bin/env python3
"""
Migra documentos existentes al nuevo índice de embeddings.
"""
import sys
from pathlib import Path
from indexer import DocumentIndexer

def main():
    print("🔄 Migrando documentos existentes a embeddings...")
    print("=" * 50)
    
    try:
        indexer = DocumentIndexer()
        
        # Verificar si hay documentos en la BD
        stats = indexer.get_stats()
        total_docs = stats.get('general', {}).get('total_documentos', 0)
        print(f"📊 Documentos en base de datos: {total_docs}")
        
        if total_docs == 0:
            print("⚠️ No hay documentos en la base de datos.")
            print("   Escanea algunos documentos primero:")
            print("   python main.py scan ~/Documentos")
            return
        
        # Reconstruir embeddings
        print("\n🔄 Generando embeddings para todos los documentos...")
        print("   Esto puede tomar varios minutos...")
        
        count = indexer.rebuild_embeddings()
        
        print(f"\n✅ Migración completada: {count} documentos indexados en ChromaDB")
        
        # Mostrar estadísticas
        embed_stats = indexer.get_embedding_stats()
        print(f"\n📊 Estado del índice de embeddings:")
        print(f"   Disponible: {'✅' if embed_stats.get('available') else '❌'}")
        if embed_stats.get('available'):
            print(f"   Documentos: {embed_stats.get('total_documents', 0)}")
            print(f"   Modelo: {embed_stats.get('model', 'N/A')}")
            print(f"   Dimensión: {embed_stats.get('dimension', 0)}")
        
        indexer.close()
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()