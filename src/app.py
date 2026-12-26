"""Laboratuvar Envanter Sistemi v3.0 masaüstü uygulaması giriş noktası."""

from __future__ import annotations

import os
import sys
from types import TracebackType
from typing import Callable

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from src.config import APP_NAME, APP_VERSION, ConfigError, get_logger, setup_logging
from src.ui.main_window import MainWindow


def install_excepthook(
    app_data_dir: str | os.PathLike[str] | None = None,
    previous_hook: Callable[
        [type[BaseException], BaseException, TracebackType | None], None
    ]
    | None = None,
) -> None:
    """Yakalanmayan Python istisnalarını app.log dosyasına kaydeden sys.excepthook kurar."""
    fallback_hook = previous_hook if previous_hook is not None else sys.__excepthook__

    def _excepthook(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            fallback_hook(exc_type, exc_value, exc_tb)
            return
        try:
            logger = get_logger("uncaught", app_data_dir=app_data_dir)
            logger.critical(
                "Yakalanmayan uygulama hatası: %s",
                exc_value,
                exc_info=(exc_type, exc_value, exc_tb),
            )
        except ConfigError:
            pass
        fallback_hook(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook


def main(argv: list[str] | None = None) -> int:
    """PySide6 QApplication ve ana pencereyi başlatır."""
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setApplicationVersion(APP_VERSION)

    setup_logging()
    install_excepthook()

    app = QApplication.instance()
    if app is None:
        app = QApplication(argv if argv is not None else sys.argv)
    app.setStyle("Fusion")

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
