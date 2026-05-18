#!/usr/bin/env python3
# test_classifier.py - Script de prueba para clasificador

import os
import sys
from pathlib import Path
from classifier import DocumentClassifier

# Configurar API key
API_KEY = "sk-326def54854d4fafb0456a01e94f3ac8"

# Documentos de prueba
test_documents = [
    ("contrato_servicios.txt", "Contrato de servicios de ingeniería petrolera para perforación en el Golfo de México. Vigencia: 12 meses. Fecha de firma: 15 de marzo de 2024. Renovación automática."),
    ("idea_negocio.txt", "Idea para una aplicación que conecta ingenieros petroleros con contratistas. Monetización: 15% de comisión por proyecto. Costo estimado de desarrollo: $50,000. ROI proyectado: 300% en 2 años."),
    ("factura_123.pdf", "Factura No. INV-2024-001 por servicios de consultoría. Cliente: PEMEX. Monto: $150,000 MXN. Fecha de pago: 30 de abril de 2024."),
    ("manual_tecnico.pdf", "Manual de operación del separador trifásico API 12J. Normativa: NOM-001-STPS-2023. Mantenimiento preventivo cada 90 días."),
]

def main():
    print("=== INICIANDO CLASIFICADOR DE PRUEBA ===")
    print(f"API Key configurada: {API_KEY[:10]}...")
    
    # Inicializar clasificador
    try:
        classifier = DocumentClassifier(api_key=API_KEY)
        print("✅ Clasificador inicializado correctamente")
    except Exception as e:
        print(f"❌ Error inicializando clasificador: {e}")
        sys.exit(1)
    
    # Clasificar documentos
    print(f"\n📄 Procesando {len(test_documents)} documentos...\n")
    
    for filename, content in test_documents:
        print(f"\n{'='*60}")
        print(f"📄 Archivo: {filename}")
        print(f"📝 Contenido: {content[:100]}...")
        
        try:
            result = classifier.classify(filename, content)
            
            print(f"\n📊 RESULTADO:")
            print(f"  Categoría: {result.get('categoria')}")
            print(f"  Confianza: {result.get('confianza')}")
            print(f"  Resumen: {result.get('resumen')}")
            print(f"  Palabras clave: {', '.join(result.get('palabras_clave', []))}")
            
            sugerencias = result.get('sugerencias', {})
            print(f"\n💡 SUGERENCIAS:")
            print(f"  Fecha importante: {sugerencias.get('fecha_iso', 'No')}")
            print(f"  Score negocio: {sugerencias.get('score_negocio')}/10")
            print(f"  Explicación: {sugerencias.get('explicacion_ingresos')}")
            print(f"  Prioridad: {sugerencias.get('prioridad')}")
            print(f"  Próxima acción: {sugerencias.get('proxima_accion')}")
            
        except Exception as e:
            print(f"❌ Error clasificando: {e}")
    
    print(f"\n{'='*60}")
    print("✅ Prueba completada")

if __name__ == "__main__":
    main()