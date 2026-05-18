# extractor_markdown.py
import re
from typing import Dict, List, Optional
from dataclasses import dataclass
from pathlib import Path
import logging


@dataclass
class MarkdownMetadata:
    """Metadatos extraídos de un archivo Markdown"""
    frontmatter: Dict
    tasks: List[Dict]
    tags: List[str]
    links: List[str]
    headings: List[str]


class MarkdownExtractor:
    """Extractor especializado para archivos Markdown con features avanzados"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def extract_markdown_features(self, filepath: str) -> MarkdownMetadata:
        """Extrae todas las características avanzadas de un archivo MD"""
        
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
        
        frontmatter = self._extract_frontmatter(content)
        content_clean = self._remove_frontmatter(content)
        
        return MarkdownMetadata(
            frontmatter=frontmatter,
            tasks=self._extract_tasks(content_clean),
            tags=self._extract_tags(content_clean),
            links=self._extract_wikilinks(content_clean),
            headings=self._extract_headings(content_clean)
        )
    
    def _extract_frontmatter(self, content: str) -> Dict:
        """Extrae bloque YAML frontmatter entre --- ... ---"""
        frontmatter_pattern = r'^---\s*\n(.*?)\n---\s*\n'
        match = re.match(frontmatter_pattern, content, re.DOTALL)
        
        if not match:
            return {}
        
        import yaml
        try:
            return yaml.safe_load(match.group(1))
        except:
            return {}
    
    def _remove_frontmatter(self, content: str) -> str:
        """Remueve el frontmatter para procesar el contenido limpio"""
        pattern = r'^---\s*\n.*?\n---\s*\n'
        return re.sub(pattern, '', content, flags=re.DOTALL)
    
    def _extract_tasks(self, content: str) -> List[Dict]:
        """Extrae tareas en formato - [ ] Tarea"""
        tasks = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines):
            # Patrón para checklist
            match = re.match(r'^\s*[-*+]\s+\[([ xX])\]\s+(.+)$', line)
            if match:
                tasks.append({
                    'line': i,
                    'completed': match.group(1).lower() == 'x',
                    'text': match.group(2),
                    'priority': self._detect_task_priority(match.group(2))
                })
        
        return tasks
    
    def _detect_task_priority(self, text: str) -> int:
        """Detecta prioridad en el texto de la tarea"""
        text_lower = text.lower()
        if any(w in text_lower for w in ['urgente', '⚠️', '🔥', 'critical']):
            return 3
        elif any(w in text_lower for w in ['importante', '⭐', 'high']):
            return 2
        elif any(w in text_lower for w in ['low', 'pendiente']):
            return 0
        return 1
    
    def _extract_tags(self, content: str) -> List[str]:
        """Extrae etiquetas inline como #proyecto #idea"""
        # Tags al final de línea o con espacios
        tag_pattern = r'(?<!\w)#([\w\-/]+)'
        tags = re.findall(tag_pattern, content)
        return list(set(tags))
    
    def _extract_wikilinks(self, content: str) -> List[str]:
        """Extrae enlaces estilo wiki: [[Nombre del enlace]] o [[target|alias]]"""
        link_pattern = r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]'
        links = re.findall(link_pattern, content)
        return [link.strip() for link in links]
    
    def _extract_headings(self, content: str) -> List[str]:
        """Extrae títulos (heading) del documento"""
        heading_pattern = r'^(#{1,6})\s+(.+)$'
        headings = []
        
        for line in content.split('\n'):
            match = re.match(heading_pattern, line.strip())
            if match:
                level = len(match.group(1))
                title = match.group(2)
                headings.append(f"{'#' * level} {title}")
        
        return headings