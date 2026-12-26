"""Konum yönetimi sayfası: yeni konum ekleme, yeniden adlandırma ve onaylı silme."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from src.config import dil
from src.db import DatabaseManager
from src.ui.components import confirm_dialog
from src.ui.icons import get_icon
from src.ui.styles import get_surface_tokens


class RenameLocationDialog(QDialog):
    """Mevcut konumun yeni adını alan diyalog."""

    def __init__(
        self,
        parent: QWidget | None,
        current_name: str,
        toast_fn: Callable[[str, str], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self._toast_fn = toast_fn
        self._current_name = current_name
        self._new_name = ""
        self.setWindowTitle(dil("Konumu Yeniden Adlandır", "Rename Location"))
        self.setModal(True)
        self.setMinimumWidth(400)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)

        lbl = QLabel(
            dil(
                f"'{current_name}' konumu için yeni ad:",
                f"New name for location '{current_name}':",
            ),
            self,
        )
        lbl.setProperty("role", "section-title")
        lbl.setWordWrap(True)
        root.addWidget(lbl)

        self.name_input = QLineEdit(current_name, self)
        self.name_input.returnPressed.connect(self._on_accept)
        root.addWidget(self.name_input)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton(dil("İptal", "Cancel"), self)
        cancel_btn.setProperty("variant", "secondary")
        cancel_btn.clicked.connect(self.reject)

        save_btn = QPushButton(dil("Kaydet", "Save"), self)
        save_btn.setProperty("variant", "primary")
        save_btn.clicked.connect(self._on_accept)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

    def _on_accept(self) -> None:
        temiz = self.name_input.text().strip()
        if not temiz or temiz == "Yer Belirtilmiyor":
            if self._toast_fn is not None:
                self._toast_fn(
                    dil("Geçerli bir konum adı giriniz.", "Please enter a valid location name."),
                    "error",
                )
            return
        self._new_name = temiz
        self.accept()

    def get_new_name(self) -> str:
        return self._new_name


class LocationsPage(QWidget):
    """Konum Yönetimi ekranı."""

    locations_changed = Signal()

    def __init__(
        self,
        db: DatabaseManager,
        run_task: Callable[..., Any],
        notify_fn: Callable[[str, str], Any],
        parent: QWidget | None = None,
        *,
        confirm_fn: Callable[..., bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self.db = db
        self.run_task = run_task
        self.notify = notify_fn
        self._confirm_fn = confirm_fn or confirm_dialog
        self._locations: list[dict[str, Any]] = []

        outer = QHBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(0)

        self.content_container = QWidget(self)
        self.content_container.setMaximumWidth(760)
        inner = QVBoxLayout(self.content_container)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(14)

        # Yeni konum ekleme kartı
        add_card = QFrame(self.content_container)
        add_card.setProperty("role", "card")
        add_layout = QVBoxLayout(add_card)
        add_layout.setContentsMargins(20, 18, 20, 18)
        add_layout.setSpacing(10)

        self.add_title_lbl = QLabel(add_card)
        self.add_title_lbl.setProperty("role", "section-title")
        add_layout.addWidget(self.add_title_lbl)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)

        self.new_location_input = QLineEdit(add_card)
        self.new_location_input.returnPressed.connect(self.add_location)

        self.add_btn = QPushButton(add_card)
        self.add_btn.setProperty("variant", "success")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.clicked.connect(self.add_location)

        input_row.addWidget(self.new_location_input, 1)
        input_row.addWidget(self.add_btn)
        add_layout.addLayout(input_row)
        inner.addWidget(add_card)

        # Mevcut konumlar kartı
        list_card = QFrame(self.content_container)
        list_card.setProperty("role", "card")
        list_card_layout = QVBoxLayout(list_card)
        list_card_layout.setContentsMargins(20, 18, 20, 18)
        list_card_layout.setSpacing(10)

        self.list_title_lbl = QLabel(list_card)
        self.list_title_lbl.setProperty("role", "section-title")
        list_card_layout.addWidget(self.list_title_lbl)

        self.scroll_area = QScrollArea(list_card)
        self.scroll_area.setWidgetResizable(True)
        self.list_container = QWidget(self.scroll_area)
        self.list_container.setObjectName("ScrollContent")
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        self.scroll_area.setWidget(self.list_container)

        list_card_layout.addWidget(self.scroll_area, 1)
        inner.addWidget(list_card, 1)

        outer.addStretch(1)
        outer.addWidget(self.content_container, 100)
        outer.addStretch(1)

        self.retranslate_ui()

    def _clear_list_widgets(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_list(self) -> None:
        self._clear_list_widgets()
        if not self._locations:
            empty_lbl = QLabel(
                dil(
                    "Henüz tanımlı konum yok. Yukarıdan yeni bir konum ekleyin.",
                    "No locations defined yet. Add a new location above.",
                ),
                self.list_container,
            )
            empty_lbl.setProperty("role", "muted")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.list_layout.addWidget(empty_lbl)
            self.list_layout.addStretch(1)
            return

        for loc in self._locations:
            ad = str(loc.get("ad", "")).strip()
            if not ad:
                continue

            row_frame = QFrame(self.list_container)
            row_frame.setProperty("role", "subcard")
            row_layout = QHBoxLayout(row_frame)
            row_layout.setContentsMargins(14, 10, 14, 10)
            row_layout.setSpacing(10)

            name_lbl = QLabel(ad, row_frame)
            name_lbl.setProperty("role", "section-title")
            row_layout.addWidget(name_lbl, 1)

            s = get_surface_tokens()
            rename_btn = QPushButton(dil("Yeniden Adlandır", "Rename"), row_frame)
            rename_btn.setProperty("variant", "secondary")
            rename_btn.setIcon(get_icon("edit", s["text_primary"], 15))
            rename_btn.setIconSize(QSize(15, 15))
            rename_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            rename_btn.clicked.connect(
                lambda _checked=False, name=ad: self.open_rename_dialog(name)
            )

            delete_btn = QPushButton(dil("Sil", "Delete"), row_frame)
            delete_btn.setProperty("variant", "danger")
            delete_btn.setIcon(get_icon("delete", "#FFFFFF", 15))
            delete_btn.setIconSize(QSize(15, 15))
            delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            delete_btn.clicked.connect(
                lambda _checked=False, name=ad: self.delete_location(name)
            )

            row_layout.addWidget(rename_btn)
            row_layout.addWidget(delete_btn)
            self.list_layout.addWidget(row_frame)

        self.list_layout.addStretch(1)

    def refresh_data(self, on_done: Callable[[], None] | None = None) -> None:
        """Konumları DbWorker ile arka planda yeniler."""

        def _on_ok(rows: Any) -> None:
            if not isValid(self):
                return
            self._locations = list(rows or [])
            self._rebuild_list()
            if on_done is not None:
                on_done()

        self.run_task(self.db.konum_listele, on_success=_on_ok)

    def add_location(self) -> None:
        """Yeni konumu doğrular ve DbWorker ile ekler."""
        ad = self.new_location_input.text().strip()
        if not ad or ad == "Yer Belirtilmiyor":
            self.notify(
                dil("Geçerli bir konum adı giriniz.", "Please enter a valid location name."),
                "error",
            )
            self.new_location_input.setFocus()
            return

        def _on_ok(_res: Any) -> None:
            if not isValid(self):
                return
            self.new_location_input.clear()
            self.notify(
                dil(f"'{ad}' konumu eklendi.", f"Location '{ad}' added."),
                "success",
            )
            self.refresh_data()
            self.locations_changed.emit()

        self.run_task(
            self.db.konum_ekle,
            ad,
            kullanici=self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def open_rename_dialog(self, old_name: str) -> None:
        dlg = RenameLocationDialog(self, old_name, toast_fn=self.notify)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_name = dlg.get_new_name()
        if new_name and new_name != old_name:
            self.rename_location(old_name, new_name)

    def rename_location(self, old_name: str, new_name: str) -> None:
        """Konumu ve bağlı malzemeleri DbWorker ile yeniden adlandırır."""

        def _on_ok(affected_count: Any) -> None:
            if not isValid(self):
                return
            count = int(affected_count or 0)
            self.notify(
                dil(
                    f"'{old_name}' -> '{new_name}' güncellendi ({count} malzeme taşındı).",
                    f"'{old_name}' -> '{new_name}' updated ({count} materials moved).",
                ),
                "success",
            )
            self.refresh_data()
            self.locations_changed.emit()

        self.run_task(
            self.db.konum_yeniden_adlandir,
            old_name,
            new_name,
            kullanici=self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def delete_location(self, name: str) -> None:
        """Bağlı malzemelerin 'Yer Belirtilmiyor' olacağını onaylatıp konumu siler."""
        confirmed = self._confirm_fn(
            self,
            dil("Konumu Sil", "Delete Location"),
            dil(
                f"'{name}' konumu silinecek.\n\n"
                "Bu konuma bağlı malzemeler silinmez; konumları otomatik olarak 'Yer Belirtilmiyor' yapılır.",
                f"Location '{name}' will be deleted.\n\n"
                "Materials in this location will not be deleted; their location will be set to 'Yer Belirtilmiyor'.",
            ),
            confirm_text=dil("Evet, Sil", "Yes, Delete"),
            cancel_text=dil("İptal", "Cancel"),
            danger=True,
        )
        if not confirmed:
            return

        def _on_ok(_deleted: Any) -> None:
            if not isValid(self):
                return
            self.notify(
                dil(f"'{name}' konumu silindi.", f"Location '{name}' deleted."),
                "info",
            )
            self.refresh_data()
            self.locations_changed.emit()

        self.run_task(
            self.db.konum_sil,
            name,
            kullanici=self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def refresh_icons(self) -> None:
        self.add_btn.setIcon(get_icon("locations", "#FFFFFF", 16))
        self.add_btn.setIconSize(QSize(16, 16))

    def on_theme_changed(self) -> None:
        self.refresh_icons()
        self._rebuild_list()

    def retranslate_ui(self) -> None:
        """Girdi metnini kaybetmeden başlık, buton ve listeyi günceller."""
        self.add_title_lbl.setText(dil("Yeni Konum Ekle", "Add New Location"))
        self.new_location_input.setPlaceholderText(
            dil("Örn. Dolap 1, Soğuk Oda, Raf A3...", "e.g. Cabinet 1, Cold Room, Shelf A3...")
        )
        self.add_btn.setText(dil("Konum Ekle", "Add Location"))
        self.list_title_lbl.setText(dil("Mevcut Konumlar", "Existing Locations"))
        self.refresh_icons()
        self._rebuild_list()
