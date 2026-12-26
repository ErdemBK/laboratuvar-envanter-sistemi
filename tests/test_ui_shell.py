"""PySide6 ana pencere kabuğu, worker, tema/dil ve toast doğrulama testleri."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Callable

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import psycopg2
import pytest
from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from src.app import install_excepthook
from src.config import LOCALIZED, get_active_language, load_settings, save_settings
from src.db import DatabaseManager
from src.ui.main_window import MainWindow, TAB_KEYS
from src.ui.styles import ThemeManager, detect_system_theme
from src.workers import DbWorker, start_db_worker

VALID_DSN = "postgresql://user:secret@ep-lab-123.eu-central-1.aws.neon.tech/neondb?sslmode=require"


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def wait_until(predicate: Callable[[], bool], timeout_ms: int = 3000) -> None:
    deadline = time.monotonic() + (timeout_ms / 1000.0)
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    QApplication.processEvents()
    assert predicate(), "Beklenen UI/worker koşulu zaman aşımına uğradı."


def test_db_worker_emits_started_and_finished_on_success(qapp: QApplication, tmp_path: Path):
    events: list[tuple[str, object]] = []

    def _task(a: int, b: int) -> int:
        return a + b

    worker = DbWorker(_task, 4, 6, app_data_dir=tmp_path)
    worker.signals.started.connect(lambda: events.append(("started", None)))
    worker.signals.finished.connect(lambda res: events.append(("finished", res)))
    worker.signals.error.connect(lambda err: events.append(("error", err)))

    start_db_worker(worker)
    assert QThreadPool.globalInstance().waitForDone(3000)
    wait_until(lambda: len(events) >= 2)

    assert events == [("started", None), ("finished", 10)]


def test_db_worker_logs_and_emits_error_on_failure(qapp: QApplication, tmp_path: Path):
    errors: list[str] = []

    def _broken() -> None:
        raise RuntimeError("beklenmeyen test hatası")

    worker = DbWorker(_broken, app_data_dir=tmp_path)
    worker.signals.error.connect(errors.append)

    start_db_worker(worker)
    assert QThreadPool.globalInstance().waitForDone(3000)
    wait_until(lambda: len(errors) == 1)

    assert "beklenmeyen test hatası" in errors[0]
    log_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "beklenmeyen test hatası" in log_text


def test_system_theme_detection_and_manual_toggle_persists_settings(
    qapp: QApplication, tmp_path: Path, fake_server, monkeypatch
):
    hints = QGuiApplication.styleHints()
    monkeypatch.setattr(hints, "colorScheme", lambda: Qt.ColorScheme.Light)
    assert detect_system_theme() == "light"

    save_settings({"son_link": "", "tema": "system", "dil": "TR"}, app_data_dir=tmp_path)
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    win = MainWindow(db_manager=db, app_data_dir=tmp_path, auto_connect=False)
    try:
        assert win.theme_manager.resolved_theme == "light"
        assert "#F3F4F6" in win.styleSheet()

        win.toggle_theme()
        assert win.theme_manager.resolved_theme == "dark"
        assert "#121212" in win.styleSheet()
        assert load_settings(app_data_dir=tmp_path)["tema"] == "dark"

        win.toggle_theme()
        assert win.theme_manager.resolved_theme == "light"
        assert load_settings(app_data_dir=tmp_path)["tema"] == "light"
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_language_toggle_updates_ui_and_persists_settings(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    win = MainWindow(db_manager=db, app_data_dir=tmp_path, auto_connect=False)
    try:
        assert get_active_language() == "TR"
        assert win.windowTitle() == LOCALIZED["TR"]["uygulama_baslik"]

        win.connection_page.lang_btn.click()
        assert get_active_language() == "EN"
        assert win.windowTitle() == LOCALIZED["EN"]["uygulama_baslik"]
        assert "Connect to Cloud Database" in win.connection_page.title_lbl.text()
        assert load_settings(app_data_dir=tmp_path)["dil"] == "EN"
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_connection_page_empty_and_invalid_link_shows_visible_toast(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    win = MainWindow(db_manager=db, app_data_dir=tmp_path, auto_connect=False)
    win.show()
    try:
        # Boş link
        win.connection_page.link_input.setText("   ")
        win.connection_page.connect_btn.click()
        QApplication.processEvents()
        assert win.last_toast is not None
        assert win.last_toast.isVisible()
        assert win.last_toast.level == "error"
        assert win.root_stack.currentWidget() is win.connection_page

        # Geçersiz şema
        win.connection_page.link_input.setText("mysql://user:pass@localhost/db")
        win.connection_page.connect_btn.click()
        QApplication.processEvents()
        assert win.last_toast is not None
        assert win.last_toast.isVisible()
        assert win.last_toast.level == "error"
        assert "postgresql://" in win.last_toast.message
        assert win.root_stack.currentWidget() is win.connection_page
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_connection_flow_locks_button_and_transitions_to_user_page(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    win = MainWindow(db_manager=db, app_data_dir=tmp_path, auto_connect=False)
    win.show()
    try:
        win.connection_page.link_input.setText(f"  {VALID_DSN}  ")
        win.connection_page.submit_connection()
        assert not win.connection_page.connect_btn.isEnabled()
        assert "Bağlanılıyor" in win.connection_page.connect_btn.text()

        wait_until(lambda: win.root_stack.currentWidget() is win.user_page)
        assert win.connection_page.connect_btn.isEnabled()
        assert load_settings(app_data_dir=tmp_path)["son_link"] == VALID_DSN
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_auto_connect_on_startup_success_and_failure(
    qapp: QApplication, tmp_path: Path, fake_server
):
    # Başarılı otomatik bağlantı
    save_settings({"son_link": VALID_DSN, "tema": "dark", "dil": "TR"}, app_data_dir=tmp_path)
    db_ok = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    win_ok = MainWindow(db_manager=db_ok, app_data_dir=tmp_path, auto_connect=True)
    win_ok.show()
    try:
        wait_until(lambda: win_ok.root_stack.currentWidget() is win_ok.user_page)
    finally:
        win_ok.close()
        QThreadPool.globalInstance().waitForDone(3000)

    # Hatalı otomatik bağlantı: Bağlantı ekranında kalmalı ve hata toast'ı göstermeli
    fake_server.queued_connect_errors.append(psycopg2.OperationalError("sunucu erişilemiyor"))
    db_err = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    win_err = MainWindow(db_manager=db_err, app_data_dir=tmp_path, auto_connect=True)
    win_err.show()
    try:
        wait_until(
            lambda: win_err.last_toast is not None
            and win_err.last_toast.level == "error"
            and win_err.connection_page.connect_btn.isEnabled()
        )
        assert win_err.root_stack.currentWidget() is win_err.connection_page
        assert win_err.last_toast.isVisible()
    finally:
        win_err.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_user_management_workspace_tabs_undo_redo_and_disconnect(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    win = MainWindow(
        db_manager=db,
        app_data_dir=tmp_path,
        auto_connect=False,
        confirm_fn=lambda *_args, **_kwargs: True,
    )
    win.show()
    try:
        win.connection_page.set_link(VALID_DSN)
        win.connection_page.submit_connection()
        wait_until(
            lambda: win.root_stack.currentWidget() is win.user_page
            and not win.user_page._busy
        )

        # Kullanıcı ekle
        win.user_page.new_user_input.setText("Erdem")
        win.user_page.add_user_btn.click()
        wait_until(
            lambda: any(u["ad"] == "Erdem" for u in win.user_page._users)
            and not win.user_page._busy
        )

        # Kullanıcı seç -> workspace'e geç
        win.user_page.user_selected.emit("Erdem")
        QApplication.processEvents()
        assert win.root_stack.currentWidget() is win.workspace_widget
        assert "Erdem" in win.active_user_label.text()

        # Tüm 5 sekme arasında geçiş
        for key in TAB_KEYS:
            win.nav_buttons[key].click()
            QApplication.processEvents()
            assert win.workspace_stack.currentWidget() is win.placeholder_pages[key]
            assert win.page_title_label.text() == LOCALIZED["TR"][key]

        # Bir işlem yapıp Undo / Redo / Refresh çalıştır
        db.malzeme_ekle("Etanol", [{"deger": "500", "birim": "ml"}])
        win.undo_btn.click()
        wait_until(lambda: len(db.malzeme_listele()) == 0)

        win.redo_btn.click()
        wait_until(lambda: len(db.malzeme_listele()) == 1)

        win.refresh_btn.click()
        wait_until(lambda: win._active_workers_count == 0)

        # Bağlantıyı kes -> ConnectionPage'e dön ve son_link temizlensin
        win.sidebar_disconnect_btn.click()
        QApplication.processEvents()
        assert win.root_stack.currentWidget() is win.connection_page
        assert load_settings(app_data_dir=tmp_path)["son_link"] == ""
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_install_excepthook_logs_uncaught_exception_to_app_log(tmp_path: Path):
    prev = sys.excepthook
    seen_fallback: list[str] = []
    try:
        install_excepthook(
            app_data_dir=tmp_path,
            previous_hook=lambda exc_t, exc_v, _tb: seen_fallback.append(
                f"{exc_t.__name__}:{exc_v}"
            ),
        )
        try:
            raise ValueError("kritik test istisnası")
        except ValueError as exc:
            sys.excepthook(type(exc), exc, exc.__traceback__)
    finally:
        sys.excepthook = prev

    assert seen_fallback == ["ValueError:kritik test istisnası"]
    log_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "kritik test istisnası" in log_text
