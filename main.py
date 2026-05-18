#!/usr/bin/env python3
"""
CLI para Indexador Inteligente de Documentos
Punto de entrada alternativo (sin GUI)
"""

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

from indexer import DocumentIndexer


def print_banner():
    print("""
╔══════════════════════════════════════════════════════════════╗
║     📚 INDEXADOR INTELIGENTE DE DOCUMENTOS con IA v2.0      ║
║                          CLI Mode                           ║
╚══════════════════════════════════════════════════════════════╝
    """)


def main():
    print_banner()
    
    parser = argparse.ArgumentParser(description='Indexador Inteligente de Documentos')
    parser.add_argument('--config', help='Ruta al archivo de configuración')
    
    subparsers = parser.add_subparsers(dest='command', help='Comandos')
    
    # Escanear
    scan_parser = subparsers.add_parser('scan', help='Escanea documentos')
    scan_parser.add_argument('path', nargs='?', help='Directorio a escanear (opcional)')
    scan_parser.add_argument('--recursive', action='store_true', default=True, help='Escanea subdirectorios')
    scan_parser.add_argument('--force', action='store_true', help='Forzar re-indexado')
    
    # Buscar
    search_parser = subparsers.add_parser('search', help='Busca documentos')
    search_parser.add_argument('query', help='Término de búsqueda')
    search_parser.add_argument('--limit', type=int, default=20, help='Límite de resultados')
    
    # Categorías
    cat_parser = subparsers.add_parser('categories', help='Lista categorías')
    
    # Prioridades
    priority_parser = subparsers.add_parser('priority', help='Muestra documentos prioritarios')
    priority_parser.add_argument('--min-score', type=int, default=5, help='Puntuación mínima (0-10)')
    
    # Ideas con ingresos
    subparsers.add_parser('income', help='Muestra ideas con potencial de ingresos')
    
    # Fechas importantes
    dates_parser = subparsers.add_parser('dates', help='Muestra fechas importantes')
    dates_parser.add_argument('--days', type=int, default=30, help='Días a futuro')
    
    # Estadísticas
    subparsers.add_parser('stats', help='Muestra estadísticas detalladas')
    
    # Dashboard
    subparsers.add_parser('dashboard', help='Muestra dashboard de prioridades')
    
    # Reclasificar
    reclass_parser = subparsers.add_parser('reclass', help='Reclasifica un documento')
    reclass_parser.add_argument('doc_id', type=int, help='ID del documento')
    
    # Exportar
    export_parser = subparsers.add_parser('export', help='Exporta a JSON')
    export_parser.add_argument('output', help='Archivo de salida')
    export_parser.add_argument('--category', help='Categoría específica')
    
    # Limpiar
    subparsers.add_parser('cleanup', help='Limpia referencias huérfanas')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        print("\n💡 Ejemplos:")
        print("  python main.py scan ~/Documentos")
        print("  python main.py search 'idea proyecto'")
        print("  python main.py priority")
        print("  python main.py income")
        print("  python main.py dashboard")
        return
    
    try:
        indexer = DocumentIndexer(args.config if hasattr(args, 'config') else None)
        
        if args.command == 'scan':
            if args.path:
                result = indexer.scan_directory(args.path, recursive=args.recursive, force_reindex=args.force)
            else:
                result = indexer.scan_all_directories()
            
            if result:
                print(json.dumps(result, indent=2, default=str))
        
        elif args.command == 'search':
            results = indexer.search(args.query, args.limit)
            if results:
                print(f"\n🔍 Resultados para '{args.query}': ({len(results)} documentos)\n")
                for r in results:
                    prioridad = "⭐" * (r.get('prioridad_score', 0) // 3)
                    print(f"{prioridad} 📄 {r['nombre']}")
                    print(f"   Categoría: {r.get('categoria', 'sin_clasificar')}")
                    if r.get('potencial_ingresos'):
                        print(f"   💰 Potencial de ingresos")
                    if r.get('fecha_importante'):
                        print(f"   📅 Fecha: {r['fecha_importante']}")
                    snippet = r.get('snippet', '')[:150]
                    if snippet:
                        print(f"   {snippet}")
                    print()
            else:
                print(f"\n❌ No se encontraron resultados para '{args.query}'")
        
        elif args.command == 'categories':
            stats = indexer.get_stats()
            categories = indexer.config.get("categories", {})
            
            print("\n📂 CATEGORÍAS\n")
            for cat_id, data in stats.get('por_categoria', {}).items():
                cat_name = categories.get(cat_id, {}).get('nombre', cat_id)
                print(f"  {cat_name}: {data.get('total', 0)} documentos")
        
        elif args.command == 'priority':
            docs = indexer.get_priority_documents(min_score=args.min_score)
            if docs:
                print(f"\n⭐ DOCUMENTOS PRIORITARIOS (score ≥ {args.min_score})\n")
                for doc in docs:
                    score = doc.get('prioridad_score', 0)
                    stars = "🔴" if score >= 7 else "🟡" if score >= 4 else "⚪"
                    print(f"{stars} [{score}] {doc['nombre']}")
                    print(f"   Categoría: {doc['categoria']}")
                    if doc.get('potencial_ingresos'):
                        print(f"   💰 Potencial de ingresos")
                    if doc.get('fecha_importante'):
                        print(f"   📅 Fecha: {doc['fecha_importante']}")
                    print()
            else:
                print(f"\n✅ No hay documentos con prioridad ≥ {args.min_score}")
        
        elif args.command == 'income':
            docs = indexer.get_pending_income_ideas()
            if docs:
                print(f"\n💰 IDEAS CON POTENCIAL DE INGRESOS ({len(docs)})\n")
                for doc in docs:
                    print(f"📄 {doc['nombre']}")
                    if doc.get('fecha_importante'):
                        print(f"   📅 Fecha: {doc['fecha_importante']}")
                    print()
            else:
                print("\n💡 No se encontraron ideas con potencial de ingresos")
        
        elif args.command == 'dates':
            docs = indexer.get_upcoming_dates(args.days)
            if docs:
                print(f"\n📅 FECHAS IMPORTANTES (próximos {args.days} días)\n")
                for doc in docs:
                    print(f"📅 {doc.get('fecha_importante', 'Fecha no especificada')}")
                    print(f"   📄 {doc['nombre']}")
                    print()
            else:
                print(f"\n📅 No hay fechas importantes en los próximos {args.days} días")
        
        elif args.command == 'stats':
            stats = indexer.get_stats()
            general = stats.get('general', {})
            
            print("\n📊 ESTADÍSTICAS DEL ÍNDICE\n")
            print(f"📄 Total documentos: {general.get('total_documentos', 0)}")
            print(f"💾 Espacio total: {general.get('bytes_totales', 0) / (1024**2):.1f} MB")
            print(f"🏷️  Categorías: {general.get('total_categorias', 0)}")
            print(f"💰 Ideas con ingresos: {general.get('total_ideas_ingresos', 0)}")
            print(f"⭐ Documentos prioritarios: {general.get('documentos_prioritarios', 0)}")
            print(f"📅 Recientes (7d): {stats.get('recientes', 0)}")
            print(f"🆕 No accedidos: {stats.get('no_accedidos', 0)}")
            
            print("\n📂 Por categoría:")
            for cat, data in stats.get('por_categoria', {}).items():
                print(f"   {cat}: {data.get('total', 0)} documentos")
        
        elif args.command == 'dashboard':
            data = indexer.get_dashboard_data()
            
            print("\n📊 DASHBOARD DE PRIORIDADES\n")
            print(f"📄 Total documentos: {data['total_documentos']}")
            print(f"⭐ Documentos prioritarios: {data['documentos_prioritarios']}")
            print(f"💰 Ideas con ingresos: {data['ideas_con_ingresos']}")
            print(f"📅 Documentos con fechas: {data['documentos_con_fecha']}")
            print(f"🔴 Alta prioridad IA: {data['alta_prioridad']}")
            
            if data.get('proximas_fechas'):
                print(f"\n📅 PRÓXIMAS FECHAS IMPORTANTES:")
                for doc in data['proximas_fechas'][:5]:
                    print(f"   • {doc['fecha_importante']}: {doc['nombre'][:50]}")
            
            if data.get('pendientes_ingresos'):
                print(f"\n💰 IDEAS PENDIENTES DE REVISAR:")
                for doc in data['pendientes_ingresos'][:5]:
                    print(f"   • {doc['nombre'][:60]}")
        
        elif args.command == 'reclass':
            result = indexer.reclassify_document(args.doc_id)
            if result:
                print(f"✅ Documento reclasificado: {result['categoria']} (confianza: {result['confianza']:.2f})")
            else:
                print("❌ Error al reclasificar")
        
        elif args.command == 'export':
            count = indexer.export_to_json(args.output, args.category)
            print(f"✅ Exportados {count} documentos a {args.output}")
        
        elif args.command == 'cleanup':
            count = indexer.cleanup_orphaned()
            print(f"🧹 Eliminadas {count} referencias huérfanas")
        
        indexer.close()
        
    except KeyboardInterrupt:
        print("\n\n👋 Interrumpido por el usuario")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()