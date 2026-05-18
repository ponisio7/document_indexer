# integrity.py - Módulo de verificación de integridad con restauración completa
import os
import shutil
import logging
import traceback
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from datetime import datetime

logger = logging.getLogger('integrity')

class IntegrityChecker:
    """Verificador de integridad de documentos con restauración desde papelera"""
    
    # Carpeta especial para documentos recuperados (cuando la original no existe)
    RECOVERED_FOLDER_NAME = "Documentos_Recuperados"
    
    def __init__(self, db, config=None):
        self.db = db
        self.config = config
        self.logger = logging.getLogger(f'{__name__}.IntegrityChecker')
        self.recovered_folder = None
        self._setup_recovered_folder()
    
    def _setup_recovered_folder(self):
        """Configura la carpeta para documentos recuperados"""
        try:
            # Usar el directorio de documentos del usuario o el directorio actual
            documents_dir = Path.home() / "Documents" / self.RECOVERED_FOLDER_NAME
            if not documents_dir.exists():
                documents_dir.mkdir(parents=True, exist_ok=True)
                self.logger.info(f"Carpeta de recuperados creada: {documents_dir}")
            self.recovered_folder = documents_dir
        except Exception as e:
            self.logger.warning(f"No se pudo crear carpeta de recuperados, usando directorio actual: {e}")
            self.recovered_folder = Path.cwd() / self.RECOVERED_FOLDER_NAME
            self.recovered_folder.mkdir(exist_ok=True)
    
    def check_all_documents(self) -> List[Dict]:
        """Verifica todos los documentos y retorna los faltantes"""
        self.logger.info("Iniciando verificación de integridad de documentos")
        
        documents = self.db.get_all_document_paths()
        self.logger.debug(f"Total documentos a verificar: {len(documents)}")
        
        missing = []
        for doc_id, path in documents:
            if not os.path.exists(path):
                self.logger.warning(f"Documento faltante: ID={doc_id}, Ruta={path}")
                missing.append({
                    'id': doc_id,
                    'path': path,
                    'filename': Path(path).name,
                    'parent_dir': str(Path(path).parent)
                })
        
        self.logger.info(f"Verificación completada: {len(missing)} documentos faltantes")
        return missing
    
    def search_in_trash(self, filename: str) -> List[Dict]:
        """
        Busca un archivo en la papelera del sistema.
        Retorna lista de diccionarios con ruta y metadatos.
        """
        self.logger.debug(f"Buscando '{filename}' en la papelera")
        found_files = []
        
        try:
            import platform
            system = platform.system()
            
            if system == "Linux":
                # Buscar en ~/.local/share/Trash
                trash_dirs = [
                    Path.home() / ".local/share/Trash/files",
                    Path.home() / ".local/share/Trash/expunged",
                    Path.home() / ".Trash"
                ]
                
                for trash_dir in trash_dirs:
                    if trash_dir.exists():
                        for file_path in trash_dir.glob(f"**/{filename}"):
                            # Obtener metadatos de la papelera (info trashed file)
                            info_path = file_path.parent.parent / "info" / f"{file_path.name}.trashinfo"
                            original_path = None
                            deletion_date = None
                            
                            if info_path.exists():
                                try:
                                    with open(info_path, 'r') as f:
                                        for line in f:
                                            if line.startswith("Path="):
                                                original_path = line[5:].strip()
                                            elif line.startswith("DeletionDate="):
                                                deletion_date = line[13:].strip()
                                except Exception as e:
                                    self.logger.debug(f"Error leyendo metadatos de {info_path}: {e}")
                            
                            found_files.append({
                                'path': str(file_path),
                                'original_path': original_path,
                                'deletion_date': deletion_date,
                                'size': file_path.stat().st_size if file_path.exists() else 0
                            })
                            self.logger.debug(f"Encontrado en papelera Linux: {file_path}")
            
            elif system == "Windows":
                import ctypes
                from ctypes import wintypes
                
                # Usar shell32 para obtener la papelera
                drives = [f"{chr(d)}:\\" for d in range(65, 91) if os.path.exists(f"{chr(d)}:\\")]
                for drive in drives:
                    recycle_bin = Path(drive) / "$Recycle.Bin"
                    if recycle_bin.exists():
                        for item in recycle_bin.rglob(filename):
                            # Intentar obtener ruta original desde el nombre (formato $R... o $I...)
                            original_path = None
                            # Los archivos en papelera de Windows tienen nombres como $R[CODE].ext
                            # La info original está en archivos $I[CODE].ext
                            info_file = item.parent / f"$I{item.name[2:]}"
                            if info_file.exists():
                                try:
                                    # Leer binario para obtener ruta original (formato complejo)
                                    # Por simplicidad, usamos el nombre original si podemos extraerlo
                                    pass
                                except:
                                    pass
                            
                            found_files.append({
                                'path': str(item),
                                'original_path': original_path,
                                'deletion_date': None,
                                'size': item.stat().st_size if item.exists() else 0
                            })
                            self.logger.debug(f"Encontrado en papelera Windows: {item}")
            
            elif system == "Darwin":  # macOS
                trash_dir = Path.home() / ".Trash"
                if trash_dir.exists():
                    for file_path in trash_dir.glob(f"**/{filename}"):
                        found_files.append({
                            'path': str(file_path),
                            'original_path': None,
                            'deletion_date': None,
                            'size': file_path.stat().st_size if file_path.exists() else 0
                        })
                        self.logger.debug(f"Encontrado en papelera macOS: {file_path}")
            
            return found_files
            
        except Exception as e:
            self.logger.error(f"Error buscando en papelera: {e}")
            self.logger.error(traceback.format_exc())
            return []
    
    def restore_from_trash(self, doc_id: int, trash_path: str, original_path: str = None) -> Tuple[bool, str]:
        """
        Restaura un archivo desde la papelera a su ubicación original.
        Si la ubicación original no existe, usa la carpeta de recuperados.
        
        Retorna: (success, new_path)
        """
        self.logger.info(f"Restaurando documento {doc_id} desde papelera: {trash_path}")
        
        try:
            trash_file = Path(trash_path)
            if not trash_file.exists():
                self.logger.error(f"Archivo en papelera no existe: {trash_path}")
                return False, None
            
            # Determinar destino final
            if original_path and Path(original_path).parent.exists():
                # La carpeta original existe, restaurar allí
                dest_path = Path(original_path)
                self.logger.info(f"Restaurando a ubicación original: {dest_path}")
            elif original_path:
                # La carpeta original no existe, intentar recrearla
                original_dir = Path(original_path).parent
                try:
                    original_dir.mkdir(parents=True, exist_ok=True)
                    dest_path = Path(original_path)
                    self.logger.info(f"Directorio original recreado, restaurando a: {dest_path}")
                except Exception as e:
                    self.logger.warning(f"No se pudo recrear directorio original: {e}")
                    # Usar carpeta de recuperados
                    dest_path = self.recovered_folder / trash_file.name
                    self.logger.info(f"Usando carpeta de recuperados: {dest_path}")
            else:
                # No hay información de ruta original, usar carpeta de recuperados
                dest_path = self.recovered_folder / trash_file.name
                self.logger.info(f"Sin ruta original, usando carpeta de recuperados: {dest_path}")
            
            # Verificar si ya existe un archivo en el destino
            if dest_path.exists():
                # Generar nombre único
                counter = 1
                while dest_path.exists():
                    stem = dest_path.stem
                    suffix = dest_path.suffix
                    new_name = f"{stem}_recuperado_{counter}{suffix}"
                    dest_path = dest_path.parent / new_name
                    counter += 1
                self.logger.info(f"Nombre modificado por conflicto: {dest_path.name}")
            
            # Mover archivo desde papelera al destino
            shutil.move(str(trash_file), str(dest_path))
            self.logger.info(f"Archivo restaurado exitosamente a: {dest_path}")
            
            # Verificar que el movimiento fue exitoso
            if dest_path.exists():
                return True, str(dest_path)
            else:
                self.logger.error(f"Fallo al restaurar archivo: {dest_path} no existe después del movimiento")
                return False, None
                
        except PermissionError as e:
            self.logger.error(f"Error de permiso al restaurar: {e}")
            return False, None
        except Exception as e:
            self.logger.error(f"Error restaurando archivo: {e}")
            self.logger.error(traceback.format_exc())
            return False, None
    
    def attempt_recovery(self, doc_id: int, original_path: str, new_path: str = None) -> bool:
        """
        Intenta recuperar un documento faltante.
        Prioridades:
        1. Si se proporciona new_path, usar esa ruta
        2. Buscar en papelera y restaurar a ubicación original
        3. Si no se encuentra en papelera, fallar
        """
        self.logger.info(f"Intentando recuperar documento {doc_id}: {original_path}")
        
        # Caso 1: Nueva ruta proporcionada manualmente
        if new_path and os.path.exists(new_path):
            self.logger.info(f"Usando nueva ruta proporcionada: {new_path}")
            success = self.db.update_document_path(doc_id, new_path)
            if success:
                self.logger.info(f"Documento {doc_id} actualizado a nueva ruta")
            return success
        
        # Caso 2: Buscar en papelera y restaurar
        filename = Path(original_path).name
        trash_files = self.search_in_trash(filename)
        
        if not trash_files:
            self.logger.warning(f"No se encontró '{filename}' en la papelera")
            return False
        
        # Intentar restaurar con cada archivo encontrado
        for trash_file in trash_files:
            # Usar la ruta original del metadato si está disponible
            orig_path_from_meta = trash_file.get('original_path')
            success, restored_path = self.restore_from_trash(doc_id, trash_file['path'], orig_path_from_meta)
            
            if success and restored_path:
                # Actualizar la base de datos con la nueva ruta
                update_success = self.db.update_document_path(doc_id, restored_path)
                if update_success:
                    self.logger.info(f"✅ Documento {doc_id} recuperado exitosamente a: {restored_path}")
                    return True
                else:
                    self.logger.error(f"Documento {doc_id} restaurado pero falló actualización de BD")
                    return False
        
        self.logger.warning(f"No se pudo restaurar el documento {doc_id} desde la papelera")
        return False
    
    def delete_missing(self, missing_docs: List[Dict]) -> int:
        """Elimina documentos faltantes de la BD"""
        if not missing_docs:
            return 0
        
        self.logger.info(f"Eliminando {len(missing_docs)} documentos faltantes")
        doc_ids = [doc['id'] for doc in missing_docs]
        return self.db.delete_documents_batch(doc_ids)
    
    def get_integrity_report(self) -> Dict:
        """Genera un reporte completo de integridad"""
        self.logger.info("Generando reporte de integridad")
        
        missing = self.check_all_documents()
        
        # Clasificar por tipo de problema
        directory_not_found = []
        file_missing = []
        
        # Verificar si los archivos están en la papelera
        recoverable = []
        
        for doc in missing:
            path = Path(doc['path'])
            if not path.parent.exists():
                directory_not_found.append(doc)
            else:
                file_missing.append(doc)
            
            # Verificar si es recuperable (está en papelera)
            filename = Path(doc['filename']).name
            if self.search_in_trash(filename):
                recoverable.append(doc)
        
        report = {
            'total_missing': len(missing),
            'directory_missing': len(directory_not_found),
            'file_missing': len(file_missing),
            'recoverable': len(recoverable),
            'missing_documents': missing,
            'directory_not_found': directory_not_found,
            'file_missing': file_missing,
            'recoverable_documents': recoverable,
            'timestamp': datetime.now().isoformat()
        }
        
        self.logger.debug(f"Reporte generado: {report['total_missing']} documentos faltantes, {report['recoverable']} recuperables")
        return report
    
    def batch_restore_all_recoverable(self) -> Dict:
        """
        Intenta restaurar todos los documentos recuperables encontrados en la papelera.
        Retorna estadísticas de la operación.
        """
        self.logger.info("Iniciando restauración masiva desde papelera")
        
        report = self.get_integrity_report()
        recoverable = report.get('recoverable_documents', [])
        
        result = {
            'total_found': len(recoverable),
            'restored': 0,
            'failed': 0,
            'details': []
        }
        
        for doc in recoverable:
            success = self.attempt_recovery(doc['id'], doc['path'])
            if success:
                result['restored'] += 1
                result['details'].append({
                    'id': doc['id'],
                    'path': doc['path'],
                    'status': 'restored'
                })
                self.logger.info(f"Documento {doc['id']} restaurado exitosamente")
            else:
                result['failed'] += 1
                result['details'].append({
                    'id': doc['id'],
                    'path': doc['path'],
                    'status': 'failed'
                })
                self.logger.warning(f"Documento {doc['id']} no se pudo restaurar")
        
        self.logger.info(f"Restauración masiva completada: {result['restored']} restaurados, {result['failed']} fallidos")
        return result
    
    def get_recovered_folder_path(self) -> str:
        """Retorna la ruta de la carpeta de documentos recuperados"""
        return str(self.recovered_folder)