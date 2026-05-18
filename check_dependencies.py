# check_dependencies.py
"""
Verificador de dependencias para el Indexador de Documentos
Ejecutar: python check_dependencies.py
"""

import sys

def check_dependencies():
    print("🔍 Verificando dependencias del Indexador de Documentos...\n")
    
    dependencies = {
        'PyQt6': 'Interfaz gráfica',
        'openai': 'API de DeepSeek (IA)',
        'pdfplumber': 'Extracción de PDF',
        'docx': 'Extracción de DOCX (python-docx)',
        'easyocr': 'OCR para imágenes',
        'sqlite3': 'Base de datos (nativo)',
        'json': 'Manejo de JSON (nativo)',
        'hashlib': 'Cálculo de hash (nativo)',
        'pathlib': 'Manejo de rutas (nativo)'
    }
    
    missing = []
    installed = []
    
    for module, description in dependencies.items():
        try:
            if module == 'docx':
                __import__('docx')
            elif module == 'openai':
                __import__('openai')
            else:
                __import__(module)
            installed.append((module, description))
            print(f"✅ {module:15} - {description}")
        except ImportError:
            missing.append((module, description))
            print(f"❌ {module:15} - {description} (NO INSTALADO)")
    
    print("\n" + "="*50)
    
    if missing:
        print("\n⚠️  FALTAN LAS SIGUIENTES DEPENDENCIAS:")
        for module, description in missing:
            print(f"   - {module}: {description}")
        
        print("\n📦 Para instalar todas las dependencias, ejecuta:")
        print("   pip install PyQt6 openai pdfplumber python-docx easyocr")
        
        return False
    else:
        print("\n✅ TODAS LAS DEPENDENCIAS ESTÁN INSTALADAS")
        print("\n🚀 El sistema está listo para funcionar")
        return True

def check_deepseek_api():
    """Verifica si la API key de DeepSeek está configurada"""
    import os
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    
    print("\n" + "="*50)
    print("\n🔑 Verificando API Key de DeepSeek:")
    
    if api_key:
        print(f"   ✅ API Key encontrada: {api_key[:10]}...{api_key[-4:]}")
        print("   🌐 La clasificación con IA estará disponible")
    else:
        print("   ⚠️  No se encontró DEEPSEEK_API_KEY")
        print("   💡 La clasificación funcionará en modo básico")
        print("\n   Para configurar:")
        print("   export DEEPSEEK_API_KEY='tu-api-key-aqui'")
        print("   O configúrala en la GUI → Herramientas → Configuración")

def check_directories():
    """Verifica que los directorios de escaneo existan"""
    from pathlib import Path
    
    print("\n" + "="*50)
    print("\n📁 Verificando directorios de escaneo:")
    
    default_dirs = [
        Path.home() / "Documentos",
        Path.home() / "Downloads", 
        Path.home() / "Escritorio",
        Path.home() / "Proyectos"
    ]
    
    for directory in default_dirs:
        if directory.exists():
            print(f"   ✅ {directory}")
        else:
            print(f"   ⚠️  {directory} (no existe)")

if __name__ == "__main__":
    print("╔══════════════════════════════════════════════════════════════╗")
    print("║     🔧 VERIFICADOR DE DEPENDENCIAS - Indexador Inteligente   ║")
    print("╚══════════════════════════════════════════════════════════════╝\n")
    
    all_ok = check_dependencies()
    check_deepseek_api()
    check_directories()
    
    print("\n" + "="*50)
    if all_ok:
        print("\n🎉 ¡Sistema listo para usar!")
        print("\nComandos rápidos:")
        print("   python gui.py              # Iniciar interfaz gráfica")
        print("   python main.py scan        # Escanear documentos")
        print("   python main.py dashboard   # Ver dashboard")
    else:
        print("\n⚠️  Instala las dependencias faltantes antes de continuar")