# extractor.py
import os
import hashlib
import logging
import sys
from pathlib import Path
from typing import Dict, Optional
import json

# Configurar logger para este módulo
logger = logging.getLogger(__name__)

class TextExtractor:
    """Extrae texto de múltiples formatos"""
    
    def __init__(self):
            
        self.logger = logging.getLogger(__name__)
        self.logger.debug("Inicializando TextExtractor")
        
        # TODOS los extractores, incluyendo código
        self.extractors = {}
        
        # Texto plano (incluye código)
        text_extensions = ['.txt', '.md', '.csv', '.json', '.log', '.xml',
                          '.py', '.js', '.html', '.css', '.cpp', '.c', '.h',
                          '.java', '.sh', '.cs', '.go', '.rs', '.php', '.rb',
                          '.swift', '.kt', '.ts', '.vue', '.sql', '.yaml', '.yml']
        
        for ext in text_extensions:
            self.extractors[ext] = self._extract_txt
        
        # Documentos
        self.extractors['.pdf'] = self._extract_pdf
        self.extractors['.docx'] = self._extract_docx
        
        self.extractors['.rtf'] = self._extract_txt

        # Documentos .odt
        self.extractors['.odt'] = self._extract_odt
        
        # Imágenes
        image_extensions = ['.jpg', '.jpeg', '.png', '.bmp', '.tiff']
        for ext in image_extensions:
            self.extractors[ext] = self._extract_image
        
        self.logger.info(f"TextExtractor inicializado con {len(self.extractors)} formatos soportados")
    
    def extract(self, filepath: str) -> Dict[str, Optional[str]]:
        """
        Extrae texto de un archivo
        
        Returns:
            dict: {'texto': str, 'hash': str}
        """
        self.logger.info(f"Iniciando extracción de archivo: {filepath}")
        
        if not os.path.exists(filepath):
            self.logger.error(f"Archivo no encontrado: {filepath}")
            return {'texto': None, 'hash': None}
        
        ext = Path(filepath).suffix.lower()
        self.logger.debug(f"Extensión detectada: {ext}")
        
        if ext not in self.extractors:
            self.logger.warning(f"Formato no soportado: {ext} para archivo {filepath}")
            return {'texto': None, 'hash': None}
        
        try:
            self.logger.debug(f"Usando extractor: {self.extractors[ext].__name__}")
            texto = self.extractors[ext](filepath)
            
            if texto:
                self.logger.info(f"Texto extraído exitosamente. Longitud: {len(texto)} caracteres")
                self.logger.debug(f"Primeros 200 caracteres: {texto[:200]}...")
            else:
                self.logger.warning(f"No se pudo extraer texto de {filepath}")
            
            self.logger.debug("Calculando hash SHA256 del archivo")
            hash_content = self._compute_hash(filepath)
            self.logger.debug(f"Hash calculado: {hash_content[:16]}...")
            
            return {'texto': texto, 'hash': hash_content}
            
        except Exception as e:
            self.logger.error(f"Error extrayendo {filepath}: {e}", exc_info=True)
            return {'texto': None, 'hash': None}
    
    def _extract_pdf(self, filepath: str) -> Optional[str]:
        """Extrae texto de PDF"""
        self.logger.debug(f"Extrayendo PDF: {filepath}")
        
        try:
            import pdfplumber
            self.logger.debug("pdfplumber importado correctamente")
            
            text_parts = []
            with pdfplumber.open(filepath) as pdf:
                num_pages = len(pdf.pages)
                self.logger.info(f"PDF tiene {num_pages} páginas")
                
                for i, page in enumerate(pdf.pages, 1):
                    self.logger.debug(f"Procesando página {i}/{num_pages}")
                    page_text = page.extract_text()
                    if page_text:
                        text_parts.append(page_text)
                        self.logger.debug(f"Página {i}: {len(page_text)} caracteres")
                    else:
                        self.logger.warning(f"Página {i} no contiene texto extraíble")
            
            result = '\n'.join(text_parts) if text_parts else None
            
            if result:
                self.logger.info(f"PDF procesado: {len(text_parts)} páginas con texto")
            else:
                self.logger.warning("No se encontró texto en el PDF")
                
            return result
            
        except ImportError as e:
            self.logger.error(f"pdfplumber no instalado: {e}")
            self.logger.info("Instala con: pip install pdfplumber")
            return None
        except Exception as e:
            self.logger.error(f"Error en extracción de PDF: {e}", exc_info=True)
            return None
    
    def _extract_docx(self, filepath: str) -> Optional[str]:
        """Extrae texto de DOCX"""
        self.logger.debug(f"Extrayendo DOCX: {filepath}")
        
        try:
            from docx import Document
            self.logger.debug("python-docx importado correctamente")
            
            doc = Document(filepath)
            num_paragraphs = len(doc.paragraphs)
            self.logger.debug(f"Documento tiene {num_paragraphs} párrafos")
            
            paragraphs = []
            for i, para in enumerate(doc.paragraphs):
                if para.text.strip():
                    paragraphs.append(para.text)
                    if i < 5:  # Log solo primeros 5 párrafos
                        self.logger.debug(f"Párrafo {i}: {para.text[:100]}...")
            
            result = '\n'.join(paragraphs) if paragraphs else None
            
            if result:
                self.logger.info(f"DOCX procesado: {len(paragraphs)} párrafos no vacíos")
            else:
                self.logger.warning("No se encontró texto en el DOCX")
                
            return result
            
        except ImportError as e:
            self.logger.error(f"python-docx no instalado: {e}")
            self.logger.info("Instala con: pip install python-docx")
            return None
        except Exception as e:
            self.logger.error(f"Error en extracción de DOCX: {e}", exc_info=True)
            return None
    def _extract_odt(self, filepath: str) -> Optional[str]:
        """Extrae texto de archivos ODT (OpenDocument)"""
        self.logger.debug(f"Extrayendo ODT: {filepath}")
        
        try:
            # Método 1: usar odt2txt (más simple)
            import subprocess
            result = subprocess.run(['odt2txt', filepath], capture_output=True, text=True, timeout=30)
            if result.returncode == 0 and result.stdout:
                return result.stdout
        except (ImportError, subprocess.SubprocessError, FileNotFoundError):
            pass
        
        # Método 2: usar zipfile + xml directamente
        try:
            import zipfile
            import xml.etree.ElementTree as ET
            
            text_parts = []
            with zipfile.ZipFile(filepath, 'r') as odt_file:
                # El contenido está en content.xml
                if 'content.xml' in odt_file.namelist():
                    with odt_file.open('content.xml') as content:
                        tree = ET.parse(content)
                        root = tree.getroot()
                        
                        # Namespace de ODT
                        namespaces = {
                            'text': 'urn:oasis:names:tc:opendocument:xmlns:text:1.0'
                        }
                        
                        # Extraer todos los párrafos
                        for paragraph in root.findall('.//text:p', namespaces):
                            if paragraph.text:
                                text_parts.append(paragraph.text)
                            # También extraer texto de hijos
                            for child in paragraph:
                                if child.text:
                                    text_parts.append(child.text)
            
            result = '\n'.join(text_parts) if text_parts else None
            if result:
                self.logger.info(f"ODT procesado: {len(text_parts)} párrafos")
                return result
                
        except Exception as e:
            self.logger.debug(f"Error con método zip+xml: {e}")
        
        # Método 3: intentar leer como texto plano (fallback)
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                if len(content) > 100:
                    return content
        except Exception:
            pass
        
        self.logger.warning(f"No se pudo extraer texto del ODT: {filepath}")
        return None

    def _extract_txt(self, filepath: str) -> Optional[str]:
        """Extrae texto de archivos de texto plano (incluye JSON)"""
        self.logger.debug(f"Extrayendo archivo de texto: {filepath}")
        
        encodings = ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']
        
        for encoding in encodings:
            try:
                with open(filepath, 'r', encoding=encoding, errors='ignore') as f:
                    content = f.read()
                    # Para JSON, intentar formatear bonito
                    if filepath.endswith('.json'):
                        try:
                            data = json.loads(content)
                            content = json.dumps(data, indent=2, ensure_ascii=False)
                        except:
                            pass
                    return content
            except UnicodeDecodeError:
                continue
            except Exception as e:
                self.logger.debug(f"Error con encoding {encoding}: {e}")
                continue
        
        # Fallback
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read()

    def _extract_image(self, filepath: str) -> Optional[str]:
        """Extrae texto de imágenes usando OCR (si está disponible)"""
        self.logger.debug(f"Extrayendo texto de imagen: {filepath}")
        
        # Probar diferentes métodos OCR
        text = None
        
        # Método 1: EasyOCR (requiere instalación)
        try:
            import easyocr
            self.logger.debug("Inicializando EasyOCR...")
            reader = easyocr.Reader(['es', 'en'], gpu=False, verbose=False)
            result = reader.readtext(filepath, detail=0, paragraph=True)
            if result:
                text = ' '.join(result)
                self.logger.info(f"EasyOCR extrajo {len(text)} caracteres")
                return text
        except ImportError:
            self.logger.debug("EasyOCR no disponible - instalarlo con: pip install easyocr")
        except Exception as e:
            self.logger.debug(f"Error con EasyOCR: {e}")
        
        # Método 2: pytesseract (requiere Tesseract instalado)
        try:
            import pytesseract
            from PIL import Image
            self.logger.debug("Inicializando Tesseract...")
            img = Image.open(filepath)
            text = pytesseract.image_to_string(img, lang='spa+eng')
            if text and len(text.strip()) > 10:
                self.logger.info(f"Tesseract extrajo {len(text)} caracteres")
                return text
        except ImportError:
            self.logger.debug("pytesseract no disponible - instalarlo con: pip install pytesseract pillow")
        except Exception as e:
            self.logger.debug(f"Error con Tesseract: {e}")
        
        # Método 3: Extraer metadatos de la imagen (EXIF)
        try:
            from PIL import Image
            from PIL.ExifTags import TAGS
            self.logger.debug("Extrayendo metadatos EXIF...")
            
            img = Image.open(filepath)
            exifdata = img.getexif()
            
            text_parts = []
            for tag_id, value in exifdata.items():
                tag_name = TAGS.get(tag_id, tag_id)
                if isinstance(value, str) and len(value) > 5:
                    text_parts.append(f"{tag_name}: {value}")
            
            if text_parts:
                text = '\n'.join(text_parts)
                self.logger.info(f"Extraídos metadatos EXIF: {len(text)} caracteres")
                return text
        except Exception as e:
            self.logger.debug(f"Error extrayendo EXIF: {e}")
        
        # No se pudo extraer texto
        self.logger.info(f"No se pudo extraer texto de la imagen: {filepath}")
        return None
    
    def _compute_hash(self, filepath: str) -> str:
        """Calcula hash SHA256 del archivo"""
        self.logger.debug(f"Calculando hash SHA256 de: {filepath}")
        
        hasher = hashlib.sha256()
        try:
            file_size = os.path.getsize(filepath)
            self.logger.debug(f"Tamaño del archivo: {file_size} bytes")
            
            with open(filepath, 'rb') as f:
                chunks = 0
                for chunk in iter(lambda: f.read(65536), b''):
                    hasher.update(chunk)
                    chunks += 1
                    if chunks % 100 == 0:  # Log cada 100 chunks
                        self.logger.debug(f"Procesado chunk {chunks}")
            
            hash_value = hasher.hexdigest()
            self.logger.debug(f"Hash calculado: {hash_value[:16]}...")
            return hash_value
            
        except Exception as e:
            self.logger.error(f"Error calculando hash: {e}", exc_info=True)
            return ""
        
    def prepare_for_ai(self, text: str, max_chars: int = 8000) -> str:
        """Prepara texto para enviar a IA (trunca inteligentemente)"""
        self.logger.debug(f"Preparando texto para IA. Máximo: {max_chars} caracteres")
        
        if not text:
            self.logger.warning("Texto vacío recibido")
            return ""
        
        # Limpiar espacios excesivos
        original_len = len(text)
        cleaned = " ".join(text.split())
        cleaned_len = len(cleaned)
        
        self.logger.debug(f"Limpieza de espacios: {original_len} -> {cleaned_len} caracteres")
        
        if len(cleaned) <= max_chars:
            self.logger.info(f"Texto completo enviado ({len(cleaned)} caracteres)")
            return cleaned
        
        # Tomar 80% del inicio y 20% del final (donde suelen estar conclusiones/fechas)
        inicio_len = int(max_chars * 0.8)
        fin_len = int(max_chars * 0.2)
        
        inicio = cleaned[:inicio_len]
        fin = cleaned[-fin_len:]
        
        truncated = f"{inicio}\n\n[... CONTENIDO TRUNCADO ...]\n\n{fin}"
        
        self.logger.info(f"Texto truncado: {original_len} -> {len(truncated)} caracteres")
        self.logger.debug(f"Inicio: {inicio_len} chars, Fin: {fin_len} chars")
        
        return truncated