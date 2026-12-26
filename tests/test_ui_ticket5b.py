"""Ticket 5B görsel kalite, SVG ikon, yüzey hiyerarşisi ve envanter UX testleri."""

from __future__ import annotations

import datetime
import os
import time
from pathlib import Path
from typing import Any, Callable

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView, QApplication, QPushButton, QWidget

from src.config import aktif_tema_degistir
from src.db import DatabaseManager
from src.ui.icons import available_icons, get_icon, render_svg_pixmap
from src.ui.main_window import MainWindow
from src.ui.page_inventory import InventoryTableModel, MaterialEditDialog, classify_skt_status
from src.ui.styles import get_surface_tokens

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
) -> tuple[DatabaseManager, MainWindow]:
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    db.baglanti_kur(VALID_DSN, save_to_settings=False)
    db.kullanici_ekle("Erdem")
    db.aktif_kullanici = "Erdem"
    win = MainWindow(
        db_manager=db,
        app_data_dir=tmp_path,
        auto_connect=False,
        confirm_fn=lambda *_args, **_kwargs: True,
    )
    win.show()
    win.show_workspace_view()
    win.refresh_active_page()
    wait_until(lambda: win._active_workers_count == 0)
    return db, win


def _live_action_cells(inv) -> list[Any]:
    QApplication.sendPostedEvents(None, 0)
    QApplication.processEvents()
    return [
        w
        for w in inv.table_view.viewport().children()
        if getattr(w, "objectName", lambda: "")() == "ActionCellWidget" and w.isVisible()
    ]


def test_no_ghost_index_widgets_on_sort_filter_lang_and_theme_changes(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        db.konum_ekle("Dolap 1", record_undo=False)
        db.malzeme_ekle("Aseton", [{"deger": "1", "birim": "Litre"}], konum="Dolap 1", notlar="Yanıcı")
        db.malzeme_ekle("Etanol", [{"deger": "2", "birim": "Litre"}], konum="Dolap 1")
        db.malzeme_ekle("Metanol", [{"deger": "500", "birim": "ml"}], notlar="Toksik")

        win.select_workspace_tab("envanter")
        inv = win.inventory_page
        wait_until(lambda: inv.proxy_model.rowCount() == 3 and win._active_workers_count == 0)
        assert len(_live_action_cells(inv)) == 3

        # Sıralama değiştir
        inv.table_view.sortByColumn(InventoryTableModel.COL_ID, Qt.SortOrder.DescendingOrder)
        assert len(_live_action_cells(inv)) == 3

        # Arama ile 1 satıra indir
        inv.search_input.setText("Aseton")
        assert inv.proxy_model.rowCount() == 1
        assert len(_live_action_cells(inv)) == 1

        # Eşleşmeyen arama -> 0 satır, 0 hayalet widget
        inv.search_input.setText("olmayan_kimyasal")
        assert inv.proxy_model.rowCount() == 0
        assert len(_live_action_cells(inv)) == 0

        # Filtreyi temizle -> tekrar 3 satır
        inv.clear_filters()
        assert inv.proxy_model.rowCount() == 3
        assert len(_live_action_cells(inv)) == 3

        # Dil ve tema değiştir -> hayalet widget birikmemeli
        win.toggle_language()
        assert len(_live_action_cells(inv)) == 3
        win.toggle_theme()
        assert len(_live_action_cells(inv)) == 3
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_double_click_row_opens_edit_dialog(
    qapp: QApplication, tmp_path: Path, fake_server, monkeypatch
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        db.malzeme_ekle("Aseton", [{"deger": "1", "birim": "Litre"}])
        db.malzeme_ekle("Zeytinyağı", [{"deger": "500", "birim": "ml"}])

        win.select_workspace_tab("envanter")
        inv = win.inventory_page
        wait_until(lambda: inv.proxy_model.rowCount() == 2 and win._active_workers_count == 0)

        assert inv.table_view.selectionMode() == QAbstractItemView.SelectionMode.NoSelection
        assert inv.table_view.focusPolicy() == Qt.FocusPolicy.NoFocus

        opened_materials: list[dict[str, Any]] = []
        monkeypatch.setattr(inv, "open_edit_dialog", lambda mat: opened_materials.append(mat))

        # ID azalan sıralamada 0. satır "Zeytinyağı" olmalı; gerçek mouseDClick ile açılmalı
        inv.table_view.sortByColumn(InventoryTableModel.COL_ID, Qt.SortOrder.DescendingOrder)
        QApplication.processEvents()
        cell_rect = inv.table_view.visualRect(inv.proxy_model.index(0, InventoryTableModel.COL_NAME))
        QTest.mouseDClick(
            inv.table_view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            cell_rect.center(),
        )

        assert len(opened_materials) == 1
        assert opened_materials[0]["isim"] == "Zeytinyağı"

        # MaterialEditDialog açılışında QuantityRowsEditor içinde yetim QWidget kalmamalı
        edit_dlg = MaterialEditDialog(
            inv,
            {"id": 1, "isim": "Zeytinyağı", "konum": "Yer Belirtilmiyor", "miktarlar": [{"deger": "500", "birim": "ml"}], "notlar": "", "son_kullanma_tarihi": None},
            [],
        )
        qe = edit_dlg.quantities_editor
        direct_row_widgets = [
            ch
            for ch in qe.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
            if type(ch) is QWidget
        ]
        assert len(direct_row_widgets) == 1
        edit_dlg.close()
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_summary_strip_and_clear_filter_button(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        db.konum_ekle("Dolap 1", record_undo=False)
        db.konum_ekle("Soğuk Oda", record_undo=False)
        db.malzeme_ekle("Aseton", [{"deger": "1", "birim": "Litre"}], konum="Dolap 1")
        db.malzeme_ekle("İnsülin", [{"deger": "5", "birim": "Şişe"}], konum="Soğuk Oda")

        win.select_workspace_tab("envanter")
        inv = win.inventory_page
        wait_until(lambda: inv.proxy_model.rowCount() == 2 and win._active_workers_count == 0)

        assert inv.stat_total_value.text() == "2"
        assert inv.stat_locations_value.text() == "2"
        assert inv.stat_shown_value.text() == "2"
        assert inv.clear_filter_btn.isVisible() is False

        # Arama filtresi aktifken clear_filter_btn görünür olmalı
        inv.search_input.setText("Aseton")
        QApplication.processEvents()
        assert inv.stat_total_value.text() == "2"
        assert inv.stat_shown_value.text() == "1"
        assert inv.clear_filter_btn.isVisible() is True

        # Tek tıkla filtre temizleme
        inv.clear_filter_btn.click()
        QApplication.processEvents()
        assert inv.search_input.text() == ""
        assert inv.location_combo.currentIndex() == 0
        assert inv.stat_shown_value.text() == "2"
        assert inv.clear_filter_btn.isVisible() is False

        # Konum filtresi aktifken de clear_filter_btn görünür olmalı
        idx = inv.location_combo.findData("Soğuk Oda")
        inv.location_combo.setCurrentIndex(idx)
        QApplication.processEvents()
        assert inv.stat_shown_value.text() == "1"
        assert inv.clear_filter_btn.isVisible() is True
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_empty_state_transitions_and_actions(
    qapp: QApplication, tmp_path: Path, fake_server
):
    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        win.select_workspace_tab("envanter")
        inv = win.inventory_page
        wait_until(lambda: win._active_workers_count == 0)

        # 1) Tamamen boş envanter durumu
        assert inv.content_stack.currentWidget() is inv.empty_state_widget
        assert "Henüz malzeme eklenmedi" in inv.empty_label.text()
        assert inv.empty_add_btn.isVisible() is True
        assert inv.empty_clear_filter_btn.isVisible() is False

        # "İlk Malzemeyi Ekle" -> Malzeme Ekle sekmesine geçmeli
        inv.empty_add_btn.click()
        QApplication.processEvents()
        assert win.workspace_stack.currentWidget() is win.add_page

        # 2) Kayıt eklendikten sonra eşleşmeyen filtre durumu
        db.malzeme_ekle("Aseton", [{"deger": "1", "birim": "Litre"}])
        win.select_workspace_tab("envanter")
        wait_until(lambda: inv.proxy_model.rowCount() == 1 and win._active_workers_count == 0)
        assert inv.content_stack.currentWidget() is inv.table_view

        inv.search_input.setText("yok_boyle_bir_sey")
        QApplication.processEvents()
        assert inv.content_stack.currentWidget() is inv.empty_state_widget
        assert "Eşleşen kayıt bulunamadı" in inv.empty_label.text()
        assert inv.empty_add_btn.isVisible() is False
        assert inv.empty_clear_filter_btn.isVisible() is True

        # Boş durumdaki "Filtreyi Temizle" butonu tabloyu geri getirmeli
        inv.empty_clear_filter_btn.click()
        QApplication.processEvents()
        assert inv.content_stack.currentWidget() is inv.table_view
        assert inv.proxy_model.rowCount() == 1
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)


def test_svg_icons_no_emojis_skt_tones_surfaces_and_max_widths(
    qapp: QApplication, tmp_path: Path, fake_server
):
    # 1) Tüm SVG ikonlar geçerli pixmap ve QIcon üretmeli
    for icon_name in available_icons():
        pm = render_svg_pixmap(icon_name, "#3B82F6", 18)
        assert not pm.isNull()
        icon = get_icon(icon_name, "#3B82F6", 18, disabled_color="#71717A")
        assert not icon.isNull()

    # 2) 3 katmanlı yüzey hiyerarşisi: saf siyah (#000000) ve bembeyaz (#FFFFFF) olmamalı
    for theme in ("dark", "light"):
        s = get_surface_tokens(theme)
        layers = {s["sidebar_bg"].lower(), s["canvas_bg"].lower(), s["card_bg"].lower()}
        assert len(layers) == 3
        assert "#000000" not in layers
        assert "#ffffff" not in layers

    # 3) SKT sınıflandırma ve renk tonları
    today = datetime.date.today()
    past_skt = (today - datetime.timedelta(days=5)).strftime("%Y-%m-%d")
    soon_skt = (today + datetime.timedelta(days=12)).strftime("%Y-%m-%d")
    far_skt = (today + datetime.timedelta(days=90)).strftime("%Y-%m-%d")

    assert classify_skt_status(None, today=today) == "none"
    assert classify_skt_status(past_skt, today=today) == "expired"
    assert classify_skt_status(soon_skt, today=today) == "warning"
    assert classify_skt_status(far_skt, today=today) == "normal"

    db, win = _create_connected_window(tmp_path, fake_server)
    try:
        db.malzeme_ekle("Eski", [{"deger": "1", "birim": "Adet"}], son_kullanma_tarihi=past_skt)
        db.malzeme_ekle("Yaklaşan", [{"deger": "1", "birim": "Adet"}], son_kullanma_tarihi=soon_skt)
        db.malzeme_ekle("Uzak", [{"deger": "1", "birim": "Adet"}], son_kullanma_tarihi=far_skt)
        db.malzeme_ekle("Süresiz", [{"deger": "1", "birim": "Adet"}], son_kullanma_tarihi=None)

        win.select_workspace_tab("envanter")
        inv = win.inventory_page
        wait_until(lambda: inv.table_model.rowCount() == 4 and win._active_workers_count == 0)

        aktif_tema_degistir("dark")
        s_dark = get_surface_tokens("dark")
        skt_colors = {
            inv.table_model.data(inv.table_model.index(r, InventoryTableModel.COL_NAME)): inv.table_model.data(
                inv.table_model.index(r, InventoryTableModel.COL_SKT),
                Qt.ItemDataRole.ForegroundRole,
            )
            for r in range(inv.table_model.rowCount())
        }
        assert skt_colors["Eski"] == QColor(s_dark["skt_expired"])
        assert skt_colors["Yaklaşan"] == QColor(s_dark["skt_warning"])
        assert skt_colors["Uzak"] == QColor(s_dark["text_secondary"])
        assert skt_colors["Süresiz"] == QColor(s_dark["text_muted"])

        # 4) Emoji kontrolü (kenar çubuğu, üst çubuk, kullanıcı sayfası)
        assert "👤" not in win.active_user_label.text()
        for btn in win.sidebar.findChildren(QPushButton):
            assert "👤" not in btn.text()
            assert not btn.icon().isNull()

        win.user_page.set_users([{"id": 1, "ad": "Erdem"}])
        for btn in win.user_page.list_container.findChildren(QPushButton):
            assert "👤" not in btn.text()

        # 5) Form / kart maksimum genişlik dengesi (<= 820 px)
        assert win.connection_page.card.maximumWidth() <= 820
        assert win.user_page.card.maximumWidth() <= 820
        assert win.add_page.form_card.maximumWidth() <= 820
        assert win.locations_page.content_container.maximumWidth() <= 820
        assert win.backup_page.content_container.maximumWidth() <= 820
    finally:
        win.close()
        QThreadPool.globalInstance().waitForDone(3000)
