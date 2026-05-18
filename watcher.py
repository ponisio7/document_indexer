# watcher.py - Monitorización en tiempo real con watchdog
import logging
import threading
import time
from pathlib import Path
from queue import Queue, Empty
from typing import Set, Optional, Callable

from watchdog.observers import Observer  # ✅ watchdog instalado
from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileModifiedEvent  # ✅ watchdog

logger = logging.getLogger(__name__)


class DocumentEventHandler(FileSystemEventHandler):
    """
    Manejador de eventos del sistema de archivos.
    Filtra por extensiones soportadas y encola archivos para procesar.
    """

    def __init__(self, queue: Queue, supported_extensions: Set[str],
                 ignore_dirs: Set[str], debounce_seconds: float = 3.0):
        super().__init__()
        self.queue = queue
        self.supported_extensions = supported_extensions
        self.ignore_dirs = ignore_dirs
        self.debounce_seconds = debounce_seconds

        # Debounce: evitar procesar el mismo archivo varias veces seguidas
        self._pending: dict = {}   # filepath -> scheduled_time
        self._pending_lock = threading.Lock()

        self.logger = logging.getLogger(__name__ + '.DocumentEventHandler')

    def _should_process(self, filepath: str) -> bool:
        """Decide si el archivo debe encolarse."""
        path = Path(filepath)

        # Extensión soportada
        if path.suffix.lower() not in self.supported_extensions:
            return False

        # No está dentro de un directorio ignorado
        for part in path.parts:
            if part.lower() in self.ignore_dirs:
                return False

        # Solo archivos reales (no temporales tipo .~lock o ~$)
        name = path.name
        if name.startswith('.~') or name.startswith('~$') or name.endswith('.tmp'):
            return False

        return True

    def _schedule(self, filepath: str):
        """Registra el archivo con debounce: solo encola tras N segundos de calma."""
        with self._pending_lock:
            # Actualizar o crear la entrada — el timer se reinicia
            self._pending[filepath] = time.monotonic() + self.debounce_seconds

    def _flush_pending(self):
        """Llamado periódicamente para encolar archivos cuyo debounce expiró."""
        now = time.monotonic()
        with self._pending_lock:
            ready = [fp for fp, t in self._pending.items() if now >= t]
            for fp in ready:
                del self._pending[fp]

        for fp in ready:
            if Path(fp).exists():
                self.logger.info(f"📥 Encolando (watchdog): {fp}")
                self.queue.put(fp)

    def on_created(self, event):
        if not event.is_directory and self._should_process(event.src_path):
            self._schedule(event.src_path)

    def on_modified(self, event):
        if not event.is_directory and self._should_process(event.src_path):
            self._schedule(event.src_path)

    def on_moved(self, event):
        # Archivo renombrado/movido al directorio vigilado
        if not event.is_directory and self._should_process(event.dest_path):
            self._schedule(event.dest_path)


class FileWatcher:
    """
    Daemon que observa los directorios configurados y procesa
    automáticamente los archivos nuevos o modificados.

    Uso básico:
        watcher = FileWatcher(scanner, config)
        watcher.start()
        ...
        watcher.stop()

    Se integra con DocumentIndexer:
        indexer.start_watcher()
        indexer.stop_watcher()
    """

    def __init__(self, scanner, config, on_file_processed: Optional[Callable] = None):
        """
        Args:
            scanner:             Instancia de DocumentScanner.
            config:              Instancia de Config (o dict equivalente).
            on_file_processed:   Callback opcional llamado con (filepath, success)
                                 después de cada archivo procesado.
        """
        self.scanner = scanner
        self.on_file_processed = on_file_processed
        self.logger = logging.getLogger(__name__ + '.FileWatcher')

        # Extraer configuración
        if hasattr(config, 'data'):
            cfg = config.data
        elif isinstance(config, dict):
            cfg = config
        else:
            cfg = {}

        self.watch_dirs: list = cfg.get('scan_directories', [])
        self.supported_extensions: Set[str] = self._get_extensions(cfg)
        self.ignore_dirs: Set[str] = set(
            cfg.get('scanner', {}).get('ignore_dirs', [])
        ) or scanner.ignore_dirs

        watcher_cfg = cfg.get('watcher', {})
        self.debounce_seconds: float = watcher_cfg.get('debounce_seconds', 3.0)
        self.worker_threads: int = watcher_cfg.get('worker_threads', 2)
        self.poll_interval: float = watcher_cfg.get('poll_interval', 1.0)

        # Cola de archivos a procesar
        self._queue: Queue = Queue()

        # Componentes internos
        self._observer: Optional['Observer'] = None
        self._handler: Optional['DocumentEventHandler'] = None
        self._workers: list = []
        self._flush_thread: Optional[threading.Thread] = None
        self._running = False

        self.logger.info(
            f"FileWatcher inicializado — dirs: {self.watch_dirs}, "
            f"workers: {self.worker_threads}, debounce: {self.debounce_seconds}s"
        )

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------

    def start(self):
        """Arranca el watcher y los workers en segundo plano."""
        if self._running:
            self.logger.warning("FileWatcher ya está en ejecución")
            return

        if not self.watch_dirs:
            self.logger.warning("No hay directorios configurados para vigilar")
            return

        self._running = True

        # Crear manejador de eventos compartido
        self._handler = DocumentEventHandler(
            queue=self._queue,
            supported_extensions=self.supported_extensions,
            ignore_dirs=self.ignore_dirs,
            debounce_seconds=self.debounce_seconds,
        )

        # Iniciar Observer de watchdog
        self._observer = Observer()
        for directory in self.watch_dirs:
            path = Path(directory)
            if path.exists():
                self._observer.schedule(self._handler, str(path), recursive=True)
                self.logger.info(f"👁️  Vigilando: {directory}")
            else:
                self.logger.warning(f"Directorio no existe, ignorado: {directory}")

        self._observer.start()

        # Hilo que hace flush del debounce cada segundo
        self._flush_thread = threading.Thread(
            target=self._flush_loop,
            name="WatcherFlush",
            daemon=True,
        )
        self._flush_thread.start()

        # Workers que consumen la cola y procesan archivos
        for i in range(self.worker_threads):
            t = threading.Thread(
                target=self._worker_loop,
                name=f"WatcherWorker-{i}",
                daemon=True,
            )
            t.start()
            self._workers.append(t)

        self.logger.info("✅ FileWatcher arrancado")

    def stop(self):
        """Detiene el watcher limpiamente."""
        if not self._running:
            return

        self.logger.info("Deteniendo FileWatcher...")
        self._running = False

        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=5)

        # Despertar workers bloqueados en queue.get()
        for _ in self._workers:
            self._queue.put(None)

        for t in self._workers:
            t.join(timeout=5)

        self._workers.clear()
        self.logger.info("FileWatcher detenido")

    def is_running(self) -> bool:
        return self._running

    def queue_size(self) -> int:
        return self._queue.qsize()

    # ------------------------------------------------------------------
    # Bucles internos
    # ------------------------------------------------------------------

    def _flush_loop(self):
        """Vacía periódicamente los archivos en debounce pendiente."""
        while self._running:
            try:
                self._handler._flush_pending()
            except Exception as e:
                self.logger.error(f"Error en flush_loop: {e}")
            time.sleep(self.poll_interval)

    def _worker_loop(self):
        """Consume la cola y procesa cada archivo."""
        thread_name = threading.current_thread().name
        self.logger.debug(f"[{thread_name}] Worker iniciado")

        while self._running:
            try:
                filepath = self._queue.get(timeout=2)

                if filepath is None:          # Señal de parada
                    break

                self.logger.info(f"[{thread_name}] Procesando: {filepath}")
                success = False

                try:
                    result = self.scanner._process_file_isolated(filepath, force_reindex=False)
                    success = result.get('success', False)

                    if success:
                        self.logger.info(f"[{thread_name}] ✅ {Path(filepath).name}")
                    else:
                        self.logger.warning(
                            f"[{thread_name}] ❌ {Path(filepath).name} "
                            f"— {result.get('error', 'unknown')}"
                        )
                except Exception as e:
                    self.logger.error(f"[{thread_name}] Error procesando {filepath}: {e}")

                finally:
                    if self.on_file_processed:
                        try:
                            self.on_file_processed(filepath, success)
                        except Exception as e:
                            self.logger.error(f"Error en callback on_file_processed: {e}")

                    self._queue.task_done()

            except Empty:
                continue
            except Exception as e:
                self.logger.error(f"[{thread_name}] Error inesperado en worker: {e}")

        self.logger.debug(f"[{thread_name}] Worker detenido")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _get_extensions(cfg: dict) -> Set[str]:
        extensions = set()
        for ext_list in cfg.get('extensions', {}).values():
            extensions.update(ext_list)
        return extensions