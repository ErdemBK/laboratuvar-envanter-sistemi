"""QThreadPool ve QRunnable tabanlı bloklamasız arka plan veritabanı işleyicisi."""

from __future__ import annotations

import os
import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot

from src.backup import BackupError
from src.config import ConfigError, dil, get_logger
from src.db import DatabaseError

_DEFAULT_DB_LOCK = threading.RLock()
_ACTIVE_WORKERS_LOCK = threading.Lock()
_ACTIVE_WORKERS: set[DbWorker] = set()


class WorkerSignals(QObject):
    """Arka plan worker'larından UI iş parçacığına iletilen Qt sinyalleri."""

    started = Signal()
    finished = Signal(object)
    error = Signal(str)


def format_worker_error(exc: BaseException) -> str:
    """İstisnayı Toast'ta gösterilecek tek satırlık, anlaşılır hata metnine dönüştürür."""
    if isinstance(exc, (DatabaseError, ConfigError, BackupError)):
        mesaj = str(exc).strip()
        if mesaj and "\n" not in mesaj and "LINE 1:" not in mesaj and "HINT:" not in mesaj:
            return mesaj
        if mesaj:
            ilk_satir = " ".join(mesaj.splitlines()[0].split())
            if ilk_satir and "LINE 1:" not in ilk_satir and "HINT:" not in ilk_satir:
                return ilk_satir
        return dil(
            "İşlem tamamlanamadı. Ayrıntılar app.log dosyasına kaydedildi.",
            "Operation could not be completed. Details were saved to app.log.",
        )

    if exc.__class__.__module__.startswith("psycopg2"):
        return dil(
            "Veritabanı işlemi tamamlanamadı. Ayrıntılar app.log dosyasına kaydedildi.",
            "Database operation could not be completed. Details were saved to app.log.",
        )

    detay = " ".join((str(exc).strip() or exc.__class__.__name__).splitlines())
    if len(detay) > 160:
        detay = f"{detay[:157]}..."
    return dil(
        f"İşlem sırasında beklenmeyen bir hata oluştu: {detay}",
        f"An unexpected error occurred during the operation: {detay}",
    )


class DbWorker(QRunnable):
    """Veritabanı ve G/Ç işlemlerini arka plan iş parçacığında çalıştıran worker."""

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        app_data_dir: str | os.PathLike[str] | None = None,
        lock: threading.RLock | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self._app_data_dir = app_data_dir
        self._lock = lock if lock is not None else _DEFAULT_DB_LOCK
        self.signals = WorkerSignals()

    def _safe_emit(self, signal: Any, *args: Any) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:
            # Pencere veya alıcı QObject kapatılmışsa sinyal gönderimini sessizce yoksay.
            pass

    @Slot()
    def run(self) -> None:
        """Görev fonksiyonunu kilit altında çalıştırır ve sonucu/hatayı sinyal ile bildirir."""
        self._safe_emit(self.signals.started)
        try:
            with self._lock:
                result = self.fn(*self.args, **self.kwargs)
        except Exception as exc:
            try:
                logger = get_logger("workers", app_data_dir=self._app_data_dir)
                logger.exception(
                    "Arka plan worker görevi başarısız oldu (%s): %s",
                    getattr(self.fn, "__name__", repr(self.fn)),
                    exc,
                )
            except ConfigError:
                pass
            self._safe_emit(self.signals.error, format_worker_error(exc))
        else:
            self._safe_emit(self.signals.finished, result)


def _release_worker(worker: DbWorker) -> None:
    with _ACTIVE_WORKERS_LOCK:
        _ACTIVE_WORKERS.discard(worker)


def start_db_worker(
    worker: DbWorker,
    pool: QThreadPool | None = None,
) -> DbWorker:
    """Worker referansını sinyaller ana thread'de işlenene kadar canlı tutarak başlatır."""
    with _ACTIVE_WORKERS_LOCK:
        _ACTIVE_WORKERS.add(worker)
    worker.signals.finished.connect(
        lambda *_args, w=worker: _release_worker(w),
        Qt.ConnectionType.QueuedConnection,
    )
    worker.signals.error.connect(
        lambda *_args, w=worker: _release_worker(w),
        Qt.ConnectionType.QueuedConnection,
    )
    target_pool = pool if pool is not None else QThreadPool.globalInstance()
    target_pool.start(worker)
    return worker
