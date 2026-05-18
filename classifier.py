# classifier.py
# Interfaz con DeepSeek - Versión MEJORADA con scoring numérico y extracción de fechas
import json
import re
import sys
import logging
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from pathlib import Path
from openai import OpenAI


def setup_logging():
    """Configura el sistema de logging para la aplicación"""
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    
    # Cambio: Nombre de archivo estático en lugar de usar datetime
    log_file = log_dir / "monitor.log"
    
    logging.basicConfig(
        level=logging.WARNING,
        format='%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(funcName)s() - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    
    # Logger específico para el clasificador
    logger = logging.getLogger('classifier')
    logger.info(f"=== INICIO DE CLASIFICADOR ===")
    logger.info(f"Archivo de log único: {log_file}")
    logger.info(f"Python version: {sys.version}")
    
    return logger

# Inicializar logger global
logger = setup_logging()


class DocumentClassifier:
    """Clasifica documentos y genera sugerencias inteligentes con DeepSeek"""
    
    def __init__(self, api_key: str, config=None):
        logger.info("Inicializando DocumentClassifier")
        logger.debug(f"Config recibida: {config is not None}")
        
        try:
            self.client = OpenAI(
                api_key=api_key,
                base_url="https://api.deepseek.com/v1"
            )
            logger.info("Cliente OpenAI inicializado correctamente")
        except Exception as e:
            logger.error(f"Error inicializando OpenAI client: {e}", exc_info=True)
            raise
        
        self.config = config
        logger.debug(f"Config: {config}")
        
        # Categorías personalizadas (sin fecha_importante como categoría)
        self.categories = {
            "ideas_pendientes": "💡 Ideas incompletas o que requieren más desarrollo",
            "ideas_ingresos": "💰 Ideas que tienen potencial de monetización",
            "documentos_importantes": "📄 Facturas, contratos, documentos legales, certificados",
            "referencias_tecnicas": "🔧 Documentación técnica, manuales, tutoriales, normas",
            "archivo_muerto": "🗑️ Contenido irrelevante, desactualizado o sin valor",
            "sin_clasificar": "❓ No se pudo determinar una categoría clara"
        }
        logger.debug(f"Categorías cargadas: {list(self.categories.keys())}")
        
        # Si hay configuración, sobreescribir categorías
        if config:
            config_cats = config.get("categories")
            if config_cats:
                logger.info("Sobreescribiendo categorías desde config")
                # Filtrar fecha_importante si existe
                self.categories = {k: v for k, v in config_cats.items() 
                                  if k != "fecha_importante"}
                logger.debug(f"Nuevas categorías: {list(self.categories.keys())}")
    
    def classify(self, filename: str, content: str, max_chars: int = 8000) -> Dict:
        """
        Clasifica documento y genera sugerencias con scoring numérico
        
        Returns:
            Dict con: categoria, confianza, palabras_clave, resumen, sugerencias
        """
        logger.info(f"Iniciando clasificación de documento: {filename}")
        logger.debug(f"Longitud del contenido: {len(content)} caracteres")
        logger.debug(f"Max chars permitido: {max_chars}")
        
        # Truncar si es muy largo
        if len(content) > max_chars:
            logger.warning(f"Documento muy largo ({len(content)} chars), truncando a {max_chars}")
            content = content[:max_chars] + "\n...[contenido truncado]..."
        
        prompt = f"""
Eres un asistente experto en organización de documentos y análisis de negocio.
Analiza el siguiente archivo y genera un análisis detallado y PRECISO.

NOMBRE DEL ARCHIVO: {filename}

CONTENIDO:
{content}

REALIZA LO SIGUIENTE:

1. **CLASIFICACIÓN**: Asigna UNA de estas categorías:
{json.dumps(self.categories, indent=2, ensure_ascii=False)}

2. **ANÁLISIS DE POTENCIAL DE INGRESOS** (IMPORTANTE):
   - Evalúa si el documento contiene una idea, proyecto o recurso que PODRÍA generar ingresos
   - Asigna un score_negocio del 1 al 10 (1=nada rentable, 10=oportunidad única)
   - Explica BREVEMENTE por qué tiene (o no) potencial

3. **FECHAS IMPORTANTES**:
   - ¿El documento menciona alguna fecha específica? (vencimiento, cita, reunión, entrega, límite)
   - Si hay fecha, extráela en formato ISO (YYYY-MM-DD)
   - Si hay una fecha relativa (ej: "en 15 días"), calcúlala aproximadamente

4. **PRÓXIMA ACCIÓN**:
   - ¿Qué debería hacer el usuario con este documento?
   - Ejemplos: "Leer completo", "Responder antes de la fecha indicada", "Implementar idea", "Archivar"

5. **PALABRAS CLAVE**: Extrae 5-8 palabras clave relevantes.

6. **RESUMEN**: Una línea de máximo 150 caracteres.

RESPONDE ÚNICAMENTE CON JSON (sin texto adicional fuera del JSON):

{{
    "categoria": "nombre_de_la_categoria",
    "confianza": 0.0-1.0,
    "palabras_clave": ["palabra1", "palabra2"],
    "resumen": "texto breve del documento",
    "sugerencias": {{
        "tiene_fecha_importante": false,
        "fecha_texto": null,
        "fecha_iso": null,
        "potencial_ingresos": false,
        "score_negocio": 0,
        "explicacion_ingresos": null,
        "requiere_accion": false,
        "accion_sugerida": null,
        "prioridad": "baja|media|alta",
        "proxima_accion": null,
        "tiempo_estimado_minutos": null
    }}
}}

REGLAS IMPORTANTES:
- El campo "fecha_iso" DEBE estar en formato YYYY-MM-DD si se detecta fecha
- "score_negocio" solo debe ser >0 si potencial_ingresos = true
- "prioridad" debe ser "alta" si hay fecha importante o requiere acción inmediata
- NO incluyas texto fuera del JSON
"""
        
        try:
            logger.debug("Enviando solicitud a DeepSeek API")
            response = self.client.chat.completions.create(
                model="deepseek-chat",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=1500
            )
            logger.info("Respuesta recibida de DeepSeek API")
            
            content_response = response.choices[0].message.content.strip()
            logger.debug(f"Respuesta cruda (primeros 200 chars): {content_response[:200]}")
            
            # Extraer JSON de la respuesta (por si hay texto alrededor)
            json_match = re.search(r'\{.*\}', content_response, re.DOTALL)
            if json_match:
                content_response = json_match.group()
                logger.debug("JSON extraído correctamente")
            else:
                logger.warning("No se encontró JSON en la respuesta")
            
            result = json.loads(content_response)
            logger.info(f"JSON parseado exitosamente para {filename}")
            
            # Validar y normalizar la respuesta
            result = self._validate_and_normalize(result)
            logger.debug(f"Categoría asignada: {result.get('categoria')}, Confianza: {result.get('confianza')}")
            
            return result
            
        except json.JSONDecodeError as e:
            logger.error(f"Error parseando JSON de DeepSeek: {e}", exc_info=True)
            logger.error(f"Respuesta recibida: {content_response[:500]}...")
            return self._fallback_classification(filename, content)
            
        except Exception as e:
            logger.error(f"Error en clasificación de {filename}: {e}", exc_info=True)
            return self._fallback_classification(filename, content)
    
    def _validate_and_normalize(self, result: Dict) -> Dict:
        """Valida y normaliza la respuesta de la IA"""
        logger.debug("Validando y normalizando resultado de clasificación")
        
        # Validar campos obligatorios
        if "categoria" not in result or result["categoria"] not in self.categories:
            logger.warning(f"Categoría inválida o no encontrada: {result.get('categoria')}")
            result["categoria"] = "sin_clasificar"
        
        if "confianza" not in result:
            logger.debug("Campo 'confianza' no encontrado, usando valor por defecto 0.5")
            result["confianza"] = 0.5
        else:
            result["confianza"] = min(1.0, max(0.0, float(result["confianza"])))
        
        if "palabras_clave" not in result or not isinstance(result["palabras_clave"], list):
            logger.debug("Campo 'palabras_clave' inválido, usando lista vacía")
            result["palabras_clave"] = []
        else:
            result["palabras_clave"] = result["palabras_clave"][:10]
        
        if "resumen" not in result:
            logger.debug("Campo 'resumen' no encontrado, usando valor por defecto")
            result["resumen"] = "Documento sin resumen disponible"
        else:
            result["resumen"] = result["resumen"][:200]
        
        # Validar sugerencias
        if "sugerencias" not in result or not isinstance(result["sugerencias"], dict):
            logger.warning("Campo 'sugerencias' inválido o no encontrado, usando estructura vacía")
            result["sugerencias"] = self._empty_suggestions()
        
        sugerencias = result["sugerencias"]
        
        # Normalizar fecha
        if sugerencias.get("tiene_fecha_importante"):
            logger.debug("Procesando fecha importante detectada")
            fecha_iso = sugerencias.get("fecha_iso")
            fecha_texto = sugerencias.get("fecha_texto")
            
            # Si hay fecha_iso pero no fecha_texto, usar la ISO
            if fecha_iso and not fecha_texto:
                logger.debug(f"Usando fecha_iso como fecha_texto: {fecha_iso}")
                sugerencias["fecha_texto"] = fecha_iso
            
            # Si hay fecha_texto pero no fecha_iso, intentar normalizar
            if fecha_texto and not fecha_iso:
                logger.debug(f"Normalizando fecha_texto: {fecha_texto}")
                fecha_iso = self._normalize_date(fecha_texto)
                sugerencias["fecha_iso"] = fecha_iso
                if fecha_iso:
                    sugerencias["fecha_texto"] = fecha_iso
                    logger.debug(f"Fecha normalizada a ISO: {fecha_iso}")
        
        # Normalizar score_negocio
        score = sugerencias.get("score_negocio", 0)
        if isinstance(score, (int, float)):
            sugerencias["score_negocio"] = min(10, max(0, int(score)))
        else:
            logger.warning(f"score_negocio inválido: {score}, usando 0")
            sugerencias["score_negocio"] = 0
        
        # Actualizar potencial_ingresos basado en score
        if sugerencias["score_negocio"] >= 5:
            sugerencias["potencial_ingresos"] = True
            logger.debug(f"Potencial de ingresos detectado con score: {sugerencias['score_negocio']}")
        
        # Normalizar prioridad
        prioridad = sugerencias.get("prioridad", "baja")
        if prioridad not in ["baja", "media", "alta"]:
            logger.warning(f"Prioridad inválida: {prioridad}, usando 'baja'")
            prioridad = "baja"
        sugerencias["prioridad"] = prioridad
        
        # Calcular prioridad automática si no coincide
        if sugerencias.get("tiene_fecha_importante") or sugerencias.get("requiere_accion"):
            if sugerencias["prioridad"] == "baja":
                logger.debug("Ajustando prioridad de baja a media por fecha/acción")
                sugerencias["prioridad"] = "media"
        
        result["sugerencias"] = sugerencias
        
        return result
    
    def _normalize_date(self, date_str: str) -> Optional[str]:
        """Convierte fechas en diversos formatos a ISO format (YYYY-MM-DD)"""
        if not date_str:
            logger.debug("Fecha vacía recibida para normalizar")
            return None
        
        logger.debug(f"Intentando normalizar fecha: {date_str}")
        date_str = date_str.lower().strip()
        
        # Mapeo de meses en español
        meses = {
            'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6,
            'julio': 7, 'agosto': 8, 'septiembre': 9, 'octubre': 10, 'noviembre': 11, 'diciembre': 12,
            'ene': 1, 'feb': 2, 'mar': 3, 'abr': 4, 'may': 5, 'jun': 6,
            'jul': 7, 'ago': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dic': 12
        }
        
        # Formato: "15 de enero de 2024" o "15 de enero 2024"
        match = re.search(r'(\d{1,2})\s+de\s+([a-z]+)\s+de?\s*(\d{4})', date_str)
        if match:
            dia, mes_str, año = match.groups()
            mes = meses.get(mes_str, 1)
            try:
                fecha_iso = f"{año}-{int(mes):02d}-{int(dia):02d}"
                logger.debug(f"Fecha convertida (formato español): {fecha_iso}")
                return fecha_iso
            except Exception as e:
                logger.warning(f"Error convirtiendo fecha española: {e}")
                pass
        
        # Formato: "2024-12-31"
        match = re.search(r'(\d{4})-(\d{1,2})-(\d{1,2})', date_str)
        if match:
            año, mes, dia = match.groups()
            try:
                fecha_iso = f"{año}-{int(mes):02d}-{int(dia):02d}"
                logger.debug(f"Fecha convertida (formato ISO): {fecha_iso}")
                return fecha_iso
            except Exception as e:
                logger.warning(f"Error convirtiendo fecha ISO: {e}")
                pass
        
        # Formato: "31/12/2024" o "31-12-2024"
        match = re.search(r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})', date_str)
        if match:
            dia, mes, año = match.groups()
            try:
                fecha_iso = f"{año}-{int(mes):02d}-{int(dia):02d}"
                logger.debug(f"Fecha convertida (formato DD/MM): {fecha_iso}")
                return fecha_iso
            except Exception as e:
                logger.warning(f"Error convirtiendo fecha DD/MM: {e}")
                pass
        
        # Fechas relativas: "mañana", "pasado mañana", "en 15 días"
        hoy = datetime.now().date()
        
        if "mañana" in date_str:
            fecha_calc = hoy + timedelta(days=1)
            fecha_iso = fecha_calc.isoformat()
            logger.debug(f"Fecha relativa 'mañana' convertida: {fecha_iso}")
            return fecha_iso
        if "pasado mañana" in date_str:
            fecha_calc = hoy + timedelta(days=2)
            fecha_iso = fecha_calc.isoformat()
            logger.debug(f"Fecha relativa 'pasado mañana' convertida: {fecha_iso}")
            return fecha_iso
        
        match = re.search(r'en\s+(\d+)\s+días?', date_str)
        if match:
            dias = int(match.group(1))
            fecha_calc = hoy + timedelta(days=dias)
            fecha_iso = fecha_calc.isoformat()
            logger.debug(f"Fecha relativa 'en {dias} días' convertida: {fecha_iso}")
            return fecha_iso
        
        match = re.search(r'en\s+(\d+)\s+semanas?', date_str)
        if match:
            semanas = int(match.group(1))
            fecha_calc = hoy + timedelta(weeks=semanas)
            fecha_iso = fecha_calc.isoformat()
            logger.debug(f"Fecha relativa 'en {semanas} semanas' convertida: {fecha_iso}")
            return fecha_iso
        
        logger.warning(f"No se pudo normalizar la fecha: {date_str}")
        return None

    def _empty_suggestions(self) -> Dict:
        """Estructura vacía de sugerencias con todos los campos"""
        return {
            "tiene_fecha_importante": False,
            "fecha_texto": None,
            "fecha_iso": None,
            "potencial_ingresos": False,
            "score_negocio": 0,
            "explicacion_ingresos": None,
            "requiere_accion": False,
            "accion_sugerida": None,
            "prioridad": "baja",
            "proxima_accion": None,
            "tiempo_estimado_minutos": None
        }
    
    def _fallback_classification(self, filename: str, content: str) -> Dict:
        """Clasificación de respaldo sin IA"""
        logger.warning(f"Usando clasificación de respaldo para: {filename}")
        
        import re
        from collections import Counter
        
        content_lower = content.lower()[:2000] if content else ""
        logger.debug(f"Contenido para análisis de respaldo (primeros 500 chars): {content_lower[:500]}")
        
        # Detectar palabras clave para clasificación básica
        if any(word in content_lower for word in ["factura", "contrato", "legal", "pago", "invoice"]):
            categoria = "documentos_importantes"
            confianza = 0.6
            score_negocio = 2
            explicacion = "Documento legal o financiero"
            logger.debug("Clasificación respaldo: documentos_importantes")
        elif any(word in content_lower for word in ["idea", "proyecto", "crear", "desarrollar"]):
            categoria = "ideas_pendientes"
            confianza = 0.5
            score_negocio = 4
            explicacion = "Idea pendiente de desarrollo"
            logger.debug("Clasificación respaldo: ideas_pendientes")
        elif any(word in content_lower for word in ["ganar", "dinero", "ingresos", "vender", "monetizar", "negocio"]):
            categoria = "ideas_ingresos"
            confianza = 0.6
            score_negocio = 7
            explicacion = "Contenido relacionado con generación de ingresos"
            logger.debug("Clasificación respaldo: ideas_ingresos")
        elif any(word in content_lower for word in ["manual", "documentación", "guía", "tutorial"]):
            categoria = "referencias_tecnicas"
            confianza = 0.6
            score_negocio = 3
            explicacion = "Documentación técnica de referencia"
            logger.debug("Clasificación respaldo: referencias_tecnicas")
        else:
            categoria = "sin_clasificar"
            confianza = 0.3
            score_negocio = 1
            explicacion = "No se pudo determinar el contenido"
            logger.debug("Clasificación respaldo: sin_clasificar")
        
        # Detectar fechas
        fecha_iso = self._normalize_date(content_lower)
        tiene_fecha = fecha_iso is not None
        if tiene_fecha:
            logger.debug(f"Fecha detectada en respaldo: {fecha_iso}")
        
        # Extraer palabras clave simples
        palabras = re.findall(r'\b\w{4,}\b', content_lower)
        stopwords = {'para', 'como', 'por', 'que', 'una', 'las', 'los', 'con', 
                     'sin', 'sobre', 'este', 'esta', 'esto', 'puede', 'debe', 'ser'}
        filtered = [w for w in palabras if w not in stopwords]
        common = Counter(filtered).most_common(8)
        palabras_clave = [word for word, _ in common if len(word) > 2]
        logger.debug(f"Palabras clave extraídas en respaldo: {palabras_clave}")
        
        result = {
            "categoria": categoria,
            "confianza": confianza,
            "palabras_clave": palabras_clave,
            "resumen": f"Archivo: {filename[:100]}"[:150],
            "sugerencias": {
                "tiene_fecha_importante": tiene_fecha,
                "fecha_texto": fecha_iso if tiene_fecha else None,
                "fecha_iso": fecha_iso if tiene_fecha else None,
                "potencial_ingresos": score_negocio >= 5,
                "score_negocio": score_negocio,
                "explicacion_ingresos": explicacion,
                "requiere_accion": categoria == "ideas_pendientes",
                "accion_sugerida": "Revisar y evaluar" if categoria == "ideas_pendientes" else None,
                "prioridad": "media" if tiene_fecha else "baja",
                "proxima_accion": "Revisar este documento",
                "tiempo_estimado_minutos": 5
            }
        }
        
        logger.info(f"Clasificación respaldo completada para {filename}: {categoria} (confianza: {confianza})")
        return result
    
    def generate_priorities(self, documents: List[Dict]) -> List[Dict]:
        """
        Genera priorización de documentos para revisión
        
        Args:
            documents: Lista de documentos con sus metadatos
            
        Returns:
            Lista ordenada por prioridad (alta a baja)
        """
        logger.info(f"Generando prioridades para {len(documents)} documentos")
        
        for i, doc in enumerate(documents):
            sugerencias = doc.get('sugerencias', {})
            
            prioridad = sugerencias.get('prioridad', 'baja')
            tiene_fecha = sugerencias.get('tiene_fecha_importante', False)
            score_negocio = sugerencias.get('score_negocio', 0)
            
            # Calcular score de prioridad (0-10)
            score = 0
            
            if prioridad == 'alta':
                score += 4
            elif prioridad == 'media':
                score += 2
            else:
                score += 1
            
            if tiene_fecha:
                score += 3
            
            if score_negocio >= 7:
                score += 3
            elif score_negocio >= 4:
                score += 1
            
            doc['prioridad_score'] = min(10, score)
            logger.debug(f"Documento {i}: prioridad={prioridad}, score_negocio={score_negocio}, "
                        f"tiene_fecha={tiene_fecha}, score_final={doc['prioridad_score']}")
        
        # Ordenar por score descendente
        sorted_docs = sorted(documents, key=lambda x: x.get('prioridad_score', 0), reverse=True)
        logger.info("Priorización completada")
        
        return sorted_docs
    
    def batch_classify(self, documents: List[Tuple[str, str]]) -> List[Dict]:
        """
        Clasifica múltiples documentos (útil para lotes)
        
        Args:
            documents: Lista de tuplas (filename, content)
            
        Returns:
            Lista de resultados de clasificación
        """
        logger.info(f"Iniciando clasificación por lotes de {len(documents)} documentos")
        
        results = []
        for i, (filename, content) in enumerate(documents):
            logger.info(f"Procesando documento {i+1}/{len(documents)}: {filename}")
            try:
                result = self.classify(filename, content)
                results.append(result)
                logger.info(f"Documento {i+1}/{len(documents)} clasificado exitosamente")
            except Exception as e:
                logger.error(f"Error clasificando {filename}: {e}", exc_info=True)
                logger.warning(f"Usando clasificación de respaldo para {filename}")
                results.append(self._fallback_classification(filename, content))
        
        logger.info(f"Clasificación por lotes completada. Éxitos: {len([r for r in results if r.get('categoria') != 'sin_clasificar'])}")
        return results
    
    # En el prompt del clasificador, añade:

    def _build_classification_prompt(self, filename: str, content: str) -> str:
        prompt = f"""
        Analiza el siguiente documento y extrae:
        
        1. Categoría: {self._get_categories_prompt()}
        2. Resumen: 2-3 líneas
        3. Palabras clave: 5-8 palabras
        4. Prioridad: 1-10
        5. Potencial de ingresos: sí/no
        6. **FECHA IMPORTANTE**: Si el documento menciona fechas importantes como:
        - Fechas de vencimiento
        - Fechas de reuniones/citas
        - Fechas de entrega
        - Fechas de eventos
        - Plazos límite
        
        IMPORTANTE: Extrae la fecha en formato YYYY-MM-DD
        
        Documento: {filename}
        
        Contenido:
        {content[:4000]}
        
        Responde en formato JSON con: categoria, resumen, palabras_clave, prioridad, potencial_ingresos, fecha_importante
        """
        return prompt