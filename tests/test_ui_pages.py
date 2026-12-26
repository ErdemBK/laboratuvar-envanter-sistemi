"""Ticket 4: 5 çalışma alanı sayfası, tam MainWindow entegrasyonu, TR/EN & tema testleri."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QDate, QThreadPool, Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from src.config import LOCALIZED, get_active_language
from src.db import DatabaseManager
from src.ui.main_window import MainWindow
from src.ui.page_add import AddMaterialPage
from src.ui.page_backup import BackupPage
from src.ui.page_history import BADGE_COLOR_ROLE, HistoryPage, HistoryTableModel
from src.ui.page_inventory import InventoryPage, InventoryTableModel, MaterialEditDialog, NotesViewDialog
from src.ui.page_locations import LocationsPage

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


def _create_connected_window(
    tmp_path: Path,
    fake_server: Any,
    confirm_fn: Callable[..., bool] | None = None,
) -> tuple[DatabaseManager, MainWindow]:
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    db.baglanti_kur(VALID_DSN, save_to_settings=False)
    db.kullanici_ekle("Erdem")
    db.aktif_kullanici = "Erdem"
    win = MainWindow(
        db_manager=db,
        app_data_dir=tmp_path,
        auto_connect=False,
        confirm_fn=confirm_fn or (lambda *_args, **_kwargs: True),
    )
    win.show()
    win.show_workspace_view()
    win.refresh_active_page()
    wait_until(lambda: win._active_workers_count == 0)
    return db, win


def test_workspace_loads_5_real_pages_tabs_f5_and_ctrl_f(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        assert isinstance(win.workspace_pages["envanter"], InventoryPage)
        assert isinstance(win.workspace_pages["ekle"], AddMaterialPage)
        assert isinstance(win.workspace_pages["konumlar"], LocationsPage)
        assert isinstance(win.workspace_pages["gecmis"], HistoryPage)
        assert isinstance(win.workspace_pages["yedekleme"], BackupPage)

        # Sekme geçişi ve F5 yenileme
        win.select_workspace_tab("konumlar")
        wait_until(lambda: win._active_workers_count == 0)
        assert win.workspace_stack.currentWidget() is win.locations_page

        win._shortcut_trigger_refresh()
        wait_until(
            lambda: win.last_toast is not None and win._active_workers_count == 0
        )
        assert win.last_toast is not None
        assert win.last_toast.level == "info"

        # Ctrl+F tetiklendiğinde Envanter sekmesine geçip arama kutusuna odaklanmalı
        win._shortcut_trigger_search()
        wait_until(lambda: win._active_workers_count == 0)
        assert win.workspace_stack.currentWidget() is win.inventory_page
        assert win.inventory_page.search_input.hasFocus()
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_add_material_page_optional_skt_and_max_5_quantities(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        db.konum_ekle("Dolap A", record_undo=False)
        win.select_workspace_tab("ekle")
        wait_until(lambda: win._active_workers_count == 0)

        page = win.add_page
        assert page.skt_widget.checkbox.isChecked() is False
        assert page.skt_widget.date_edit.isEnabled() is False
        assert page.skt_widget.get_skt() is None

        # En fazla 5 satır sınırı ve satır silme
        assert page.quantities_editor.row_count() == 1
        for _ in range(6):
            page.quantities_editor.add_row("10", "ml")
        assert page.quantities_editor.row_count() == 5
        assert page.quantities_editor.add_btn.isEnabled() is False

        first_row_widget = page.quantities_editor._rows[0][0]
        assert page.quantities_editor.remove_row(first_row_widget) is True
        assert page.quantities_editor.row_count() == 4
        assert page.quantities_editor.add_btn.isEnabled() is True

        # 1) Opsiyonel SKT kapalıyken malzeme ekle
        page.clear_form()
        page.name_input.setText("Saf Su")
        page.quantities_editor.set_quantities([{"deger": "2", "birim": "Litre"}])
        page.notes_input.setPlainText("Deiyonize")
        page.submit_form()
        wait_until(
            lambda: len(db.malzeme_listele()) == 1
            and page.name_input.text() == ""
            and win._active_workers_count == 0
        )

        m1 = db.malzeme_listele()[0]
        assert m1["isim"] == "Saf Su"
        assert m1["konum"] == "Yer Belirtilmiyor"
        assert m1["son_kullanma_tarihi"] is None
        assert page.name_input.text() == ""
        assert page.skt_widget.checkbox.isChecked() is False
        assert win.last_toast is not None and win.last_toast.level == "success"

        # 2) Opsiyonel SKT açıkken malzeme ekle
        page.name_input.setText("Hidrojen Peroksit")
        idx = page.location_combo.findData("Dolap A")
        assert idx >= 0
        page.location_combo.setCurrentIndex(idx)
        page.skt_widget.checkbox.setChecked(True)
        page.skt_widget.date_edit.setDate(QDate(2027, 5, 20))
        page.quantities_editor.set_quantities(
            [{"deger": "500", "birim": "ml"}, {"deger": "2", "birim": "Şişe"}]
        )
        page.submit_form()
        wait_until(lambda: len(db.malzeme_listele()) == 2 and win._active_workers_count == 0)

        m2 = [m for m in db.malzeme_listele() if m["isim"] == "Hidrojen Peroksit"][0]
        assert m2["konum"] == "Dolap A"
        assert m2["son_kullanma_tarihi"] == "2027-05-20"
        assert len(m2["miktarlar"]) == 2
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_inventory_page_filter_sort_edit_delete_undo_redo_and_csv(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        db.konum_ekle("Dolap 1", record_undo=False)
        db.konum_ekle("Soğuk Oda", record_undo=False)
        m_aseton = db.malzeme_ekle(
            "Aseton",
            [{"deger": "1", "birim": "Litre"}],
            konum="Dolap 1",
            notlar="Yanıcı çözücü",
            son_kullanma_tarihi=None,
            record_undo=False,
        )
        db.malzeme_ekle(
            "İnsülin",
            [{"deger": "5", "birim": "Şişe"}],
            konum="Soğuk Oda",
            notlar="2-8 C saklayın",
            son_kullanma_tarihi="2026-12-31",
            record_undo=False,
        )

        win.select_workspace_tab("envanter")
        inv = win.inventory_page
        wait_until(lambda: inv.proxy_model.rowCount() == 2 and win._active_workers_count == 0)

        # Boş SKT '—' olarak görünmeli
        skt_values = {
            inv.table_model.data(inv.table_model.index(r, InventoryTableModel.COL_NAME)): inv.table_model.data(
                inv.table_model.index(r, InventoryTableModel.COL_SKT)
            )
            for r in range(inv.table_model.rowCount())
        }
        assert skt_values["Aseton"] == "—"
        assert skt_values["İnsülin"] == "2026-12-31"

        # Türkçe büyük/küçük harf duyarsız arama (notlar dahil)
        inv.search_input.setText("ÇÖZÜCÜ")
        QApplication.processEvents()
        assert inv.proxy_model.rowCount() == 1
        assert inv.proxy_model.data(inv.proxy_model.index(0, InventoryTableModel.COL_NAME)) == "Aseton"

        inv.search_input.setText("insülin")
        QApplication.processEvents()
        assert inv.proxy_model.rowCount() == 1
        assert inv.proxy_model.data(inv.proxy_model.index(0, InventoryTableModel.COL_NAME)) == "İnsülin"

        # Arama temizle + Konum filtresi
        inv.search_input.clear()
        idx_dolap = inv.location_combo.findData("Dolap 1")
        inv.location_combo.setCurrentIndex(idx_dolap)
        QApplication.processEvents()
        assert inv.proxy_model.rowCount() == 1
        assert inv.proxy_model.data(inv.proxy_model.index(0, InventoryTableModel.COL_NAME)) == "Aseton"

        # Tümü + Sıralama (ID azalan)
        inv.location_combo.setCurrentIndex(0)
        inv.table_view.sortByColumn(InventoryTableModel.COL_ID, Qt.SortOrder.DescendingOrder)
        QApplication.processEvents()
        assert inv.proxy_model.rowCount() == 2
        assert inv.proxy_model.data(inv.proxy_model.index(0, InventoryTableModel.COL_NAME)) == "İnsülin"

        # Notlar ve Düzenle diyalog doğrulaması + DbWorker güncelleme
        notes_dlg = NotesViewDialog(inv, m_aseton["isim"], m_aseton["notlar"])
        assert notes_dlg.notes_view.toPlainText() == "Yanıcı çözücü"
        notes_dlg.close()

        edit_dlg = MaterialEditDialog(inv, m_aseton, ["Dolap 1", "Soğuk Oda"])
        edit_dlg.name_input.setText("Aseton HPLC")
        edit_dlg.skt_widget.checkbox.setChecked(True)
        edit_dlg.skt_widget.date_edit.setDate(QDate(2028, 1, 15))
        edit_dlg.quantities_editor.add_row("2", "Şişe")
        edit_dlg._on_save()
        updated_payload = edit_dlg.get_updated_data()
        assert updated_payload is not None
        inv.save_material_update(updated_payload)
        wait_until(
            lambda: any(m["isim"] == "Aseton HPLC" for m in db.malzeme_listele())
            and win._active_workers_count == 0
        )

        # Ctrl+Z (Undo) / Ctrl+Y (Redo) sonrası tablonun güncellenmesi
        win.trigger_undo()
        wait_until(
            lambda: any(m["isim"] == "Aseton" for m in inv.table_model.materials())
            and win._active_workers_count == 0
        )

        win.trigger_redo()
        wait_until(
            lambda: any(m["isim"] == "Aseton HPLC" for m in inv.table_model.materials())
            and win._active_workers_count == 0
        )

        # Onaylı silme
        guncel_aseton = [m for m in db.malzeme_listele() if m["isim"] == "Aseton HPLC"][0]
        inv.delete_material(guncel_aseton)
        wait_until(lambda: inv.proxy_model.rowCount() == 1 and win._active_workers_count == 0)

        # CSV dışa aktarma
        csv_path = tmp_path / "envanter_export.csv"
        inv._save_file_fn = lambda *_args: str(csv_path)
        inv.export_csv()
        wait_until(lambda: csv_path.exists() and win._active_workers_count == 0)
        assert "İnsülin" in csv_path.read_text(encoding="utf-8-sig")
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_locations_page_add_rename_and_delete_resets_materials(
    qapp: QApplication, tmp_path: Path, fake_server
):
    seen_confirm_messages: list[str] = []

    def _confirm(_parent, _title, msg, **_kwargs) -> bool:
        seen_confirm_messages.append(msg)
        return True

    db, win = _create_connected_window(tmp_path, fake_server, confirm_fn=_confirm)
    try:
        win.select_workspace_tab("konumlar")
        loc_page = win.locations_page
        wait_until(lambda: win._active_workers_count == 0)

        # Konum ekle
        loc_page.new_location_input.setText("Dolap X")
        loc_page.add_location()
        wait_until(
            lambda: any(k["ad"] == "Dolap X" for k in db.konum_listele())
            and win._active_workers_count == 0
        )

        # Bağlı malzeme ekle
        db.malzeme_ekle("Metanol", [{"deger": "1", "birim": "Litre"}], konum="Dolap X")

        # Yeniden adlandır -> malzeme de güncellenmeli
        loc_page.rename_location("Dolap X", "Dolap Y")
        wait_until(
            lambda: any(k["ad"] == "Dolap Y" for k in db.konum_listele())
            and db.malzeme_listele()[0]["konum"] == "Dolap Y"
            and win._active_workers_count == 0
        )

        # Onaylı sil -> onay mesajında 'Yer Belirtilmiyor' uyarısı olmalı ve malzeme taşınmalı
        loc_page.delete_location("Dolap Y")
        wait_until(
            lambda: len(db.konum_listele()) == 0
            and db.malzeme_listele()[0]["konum"] == "Yer Belirtilmiyor"
            and win._active_workers_count == 0
        )
        assert any("Yer Belirtilmiyor" in m for m in seen_confirm_messages)
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_history_page_badges_export_csv_and_clear(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        m = db.malzeme_ekle("Etanol", [{"deger": "500", "birim": "ml"}])
        db.malzeme_guncelle(m["id"], "Etanol %96", [{"deger": "500", "birim": "ml"}])
        db.malzeme_sil(m["id"])

        win.select_workspace_tab("gecmis")
        hist = win.history_page
        wait_until(lambda: hist.table_model.rowCount() == 3 and win._active_workers_count == 0)

        # İşlem türlerine göre farklı rozet renkleri
        badges = {
            hist.table_model.data(hist.table_model.index(r, HistoryTableModel.COL_ACTION)): hist.table_model.data(
                hist.table_model.index(r, HistoryTableModel.COL_ACTION),
                BADGE_COLOR_ROLE,
            )
            for r in range(hist.table_model.rowCount())
        }
        assert len(set(badges.values())) == 3

        # CSV indir
        csv_path = tmp_path / "gecmis.csv"
        hist._save_file_fn = lambda *_args: str(csv_path)
        hist.export_csv()
        wait_until(lambda: csv_path.exists() and win._active_workers_count == 0)
        assert "Etanol" in csv_path.read_text(encoding="utf-8-sig")

        # Onaylı temizle
        hist.clear_history()
        wait_until(lambda: hist.table_model.rowCount() == 0 and win._active_workers_count == 0)
        assert hist.empty_label.isVisible() is True
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_backup_page_export_restore_open_folder_and_connection_info(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        db.konum_ekle("Raf 1", record_undo=False)
        db.malzeme_ekle("Kloroform", [{"deger": "250", "birim": "ml"}], konum="Raf 1")

        win.select_workspace_tab("yedekleme")
        bkp = win.backup_page
        wait_until(lambda: win._active_workers_count == 0)

        opened_urls: list[QUrl] = []
        bkp._open_url_fn = lambda url: opened_urls.append(url) or True
        bkp.open_local_backups_folder()
        assert len(opened_urls) == 1
        assert opened_urls[0].toLocalFile().endswith("Yedekler")

        # CSV ve JSON dışa aktar
        csv_file = tmp_path / "yedek.csv"
        json_file = tmp_path / "yedek.json"
        bkp._save_file_fn = lambda *_args: str(csv_file)
        bkp.export_csv()
        wait_until(lambda: csv_file.exists() and win._active_workers_count == 0)

        bkp._save_file_fn = lambda *_args: str(json_file)
        bkp.export_json()
        wait_until(lambda: json_file.exists() and win._active_workers_count == 0)

        # DB'yi değiştir, sonra CSV ile geri yükle
        db.malzeme_ekle("Fazla", [{"deger": "1", "birim": "Adet"}])
        assert len(db.malzeme_listele()) == 2
        bkp._open_file_fn = lambda *_args: str(csv_file)
        bkp.import_csv()
        wait_until(lambda: len(db.malzeme_listele()) == 1 and win._active_workers_count == 0)

        # JSON ile tam geri yükle
        bkp._open_file_fn = lambda *_args: str(json_file)
        bkp.import_json()
        wait_until(lambda: len(db.malzeme_listele()) == 1 and win._active_workers_count == 0)

        # Bağlantı Bilgim diyaloğu: DbWorker ile canlı bulut_boyutunu_getir, 500 MB bar ve ~7.5 MB notu
        win.open_connection_info(exec_dialog=False)
        wait_until(lambda: win.last_connection_dialog is not None and win._active_workers_count == 0)
        dlg = win.last_connection_dialog
        assert dlg is not None
        assert "500 MB" in dlg.progress_bar.format()
        assert "7.5 MB" in dlg.note_label.text()
        dlg.close()

        # Gerçek conn_info_btn tıklaması exec() tetiklemeli (clicked(bool) exec_dialog'u ezmemeli)
        from src.ui.main_window import ConnectionInfoDialog

        exec_calls: list[bool] = []
        win.last_connection_dialog = None
        monkeypatch_orig_exec = ConnectionInfoDialog.exec
        ConnectionInfoDialog.exec = lambda self_dlg: (exec_calls.append(True), QDialog.DialogCode.Accepted)[1]  # type: ignore[method-assign]
        try:
            QTest.mouseClick(win.conn_info_btn, Qt.MouseButton.LeftButton)
            wait_until(lambda: len(exec_calls) == 1 and win._active_workers_count == 0)
            assert win.last_connection_dialog is not None
        finally:
            ConnectionInfoDialog.exec = monkeypatch_orig_exec  # type: ignore[method-assign]

        # Otomatik Yerel Yedekleme Aktif bilgi kartı (TR & EN)
        assert bkp.auto_backup_card.isVisibleTo(bkp)
        assert "Otomatik Yerel Yedekleme" in bkp.auto_backup_title_lbl.text()
        assert "5" in bkp.auto_backup_desc_lbl.text()
        assert bkp.open_backups_btn.parentWidget() is bkp.auto_backup_card
        win.toggle_language()
        assert "Automatic Local Backup Active" in bkp.auto_backup_title_lbl.text()
        win.toggle_language()
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_live_language_and_theme_switch_preserves_data_and_inputs(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        db.malzeme_ekle("Gliserin", [{"deger": "100", "birim": "ml"}])
        win.select_workspace_tab("envanter")
        wait_until(lambda: win.inventory_page.proxy_model.rowCount() == 1 and win._active_workers_count == 0)

        win.inventory_page.search_input.setText("glis")
        win.add_page.name_input.setText("Taslak Malzeme")
        win.locations_page.new_location_input.setText("Taslak Konum")

        # TR -> EN dil değişimi
        assert get_active_language() == "TR"
        win.toggle_language()
        assert get_active_language() == "EN"
        assert win.page_title_label.text() == LOCALIZED["EN"]["envanter"]
        assert win.inventory_page.search_input.text() == "glis"
        assert win.inventory_page.proxy_model.rowCount() == 1
        assert win.inventory_page.table_model.headerData(1, Qt.Orientation.Horizontal) == "Material Name"
        assert win.add_page.name_input.text() == "Taslak Malzeme"
        assert win.locations_page.new_location_input.text() == "Taslak Konum"

        # Tema değişimi
        prev_theme = win.theme_manager.resolved_theme
        win.toggle_theme()
        assert win.theme_manager.resolved_theme != prev_theme
        assert win.inventory_page.search_input.text() == "glis"
        assert win.inventory_page.proxy_model.rowCount() == 1
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)
