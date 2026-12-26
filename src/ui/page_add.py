"""Malzeme ekleme formu: dinamik miktar satırları ve opsiyonel SKT seçici."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from src.config import dil, t
from src.db import DatabaseManager
from src.ui.components import OptionalSktWidget, QuantityRowsEditor
from src.ui.icons import get_icon


class AddMaterialPage(QWidget):
    """Yeni malzeme ekleme formu ekranı."""

    material_added = Signal()

    def __init__(
        self,
        db: DatabaseManager,
        run_task: Callable[..., Any],
        notify_fn: Callable[[str, str], Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self.db = db
        self.run_task = run_task
        self.notify = notify_fn
        self._locations: list[str] = []
        self._saving = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(12)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        content = QWidget(scroll)
        content.setObjectName("ScrollContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(16)

        card = QFrame(content)
        card.setProperty("role", "card")
        card.setMaximumWidth(760)
        self.form_card = card
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 24, 28, 24)
        card_layout.setSpacing(16)

        self.form_title_lbl = QLabel(card)
        self.form_title_lbl.setProperty("role", "title")
        card_layout.addWidget(self.form_title_lbl)

        # Malzeme Adı + Konum satırı
        top_fields = QHBoxLayout()
        top_fields.setSpacing(16)

        name_col = QVBoxLayout()
        name_col.setSpacing(6)
        self.name_lbl = QLabel(card)
        self.name_lbl.setProperty("role", "section-title")
        self.name_input = QLineEdit(card)
        name_col.addWidget(self.name_lbl)
        name_col.addWidget(self.name_input)

        loc_col = QVBoxLayout()
        loc_col.setSpacing(6)
        self.location_lbl = QLabel(card)
        self.location_lbl.setProperty("role", "section-title")
        self.location_combo = QComboBox(card)
        loc_col.addWidget(self.location_lbl)
        loc_col.addWidget(self.location_combo)

        top_fields.addLayout(name_col, 2)
        top_fields.addLayout(loc_col, 1)
        card_layout.addLayout(top_fields)

        # Opsiyonel SKT
        self.skt_widget = OptionalSktWidget(card)
        card_layout.addWidget(self.skt_widget)

        divider_1 = QFrame(card)
        divider_1.setObjectName("Divider")
        card_layout.addWidget(divider_1)

        # Dinamik miktar ve birim satırları
        self.quantities_editor = QuantityRowsEditor(card)
        card_layout.addWidget(self.quantities_editor)

        divider_2 = QFrame(card)
        divider_2.setObjectName("Divider")
        card_layout.addWidget(divider_2)

        # Notlar
        self.notes_lbl = QLabel(card)
        self.notes_lbl.setProperty("role", "section-title")
        self.notes_input = QPlainTextEdit(card)
        self.notes_input.setMinimumHeight(96)
        self.notes_input.setMaximumHeight(140)
        card_layout.addWidget(self.notes_lbl)
        card_layout.addWidget(self.notes_input)

        # Alt butonlar
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)

        self.clear_btn = QPushButton(card)
        self.clear_btn.setProperty("variant", "secondary")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(lambda: self.clear_form(show_feedback=True))

        self.save_btn = QPushButton(card)
        self.save_btn.setProperty("variant", "success")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self.submit_form)

        btn_row.addWidget(self.clear_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.save_btn)
        card_layout.addLayout(btn_row)

        center_row = QHBoxLayout()
        center_row.setContentsMargins(0, 0, 0, 0)
        center_row.addStretch(1)
        center_row.addWidget(self.form_card, 100)
        center_row.addStretch(1)

        content_layout.addLayout(center_row)
        content_layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        self._populate_locations([])
        self.retranslate_ui()

    def _populate_locations(self, locations: list[str]) -> None:
        current_key = str(self.location_combo.currentData() or "Yer Belirtilmiyor")
        self._locations = list(locations)
        self.location_combo.blockSignals(True)
        self.location_combo.clear()
        self.location_combo.addItem(t("yer_belirtilmiyor"), "Yer Belirtilmiyor")
        seen: set[str] = {"Yer Belirtilmiyor"}
        for loc in self._locations:
            temiz = str(loc or "").strip()
            if temiz and temiz not in seen:
                seen.add(temiz)
                self.location_combo.addItem(temiz, temiz)
        idx = self.location_combo.findData(current_key)
        self.location_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.location_combo.blockSignals(False)

    def refresh_data(self, on_done: Callable[[], None] | None = None) -> None:
        """Konum listesini DbWorker ile arka planda günceller."""

        def _fetch() -> list[str]:
            return [k["ad"] for k in self.db.konum_listele()]

        def _on_ok(locs: Any) -> None:
            if not isValid(self):
                return
            self._populate_locations(list(locs or []))
            if on_done is not None:
                on_done()

        self.run_task(_fetch, on_success=_on_ok)

    def clear_form(self, show_feedback: bool = False) -> None:
        """Formdaki tüm alanları varsayılan temiz durumuna döndürür."""
        self.name_input.clear()
        idx = self.location_combo.findData("Yer Belirtilmiyor")
        self.location_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.skt_widget.reset()
        self.quantities_editor.reset()
        self.notes_input.clear()
        if show_feedback:
            self.notify(dil("Form temizlendi.", "Form cleared."), "info")

    def _set_saving(self, saving: bool) -> None:
        self._saving = bool(saving)
        self.save_btn.setEnabled(not self._saving)
        self.clear_btn.setEnabled(not self._saving)

    def submit_form(self) -> None:
        """Form girdilerini doğrular ve malzemeyi DbWorker ile veritabanına kaydeder."""
        if self._saving:
            return
        isim = self.name_input.text().strip()
        if not isim:
            self.notify(
                dil("Lütfen malzeme adı giriniz.", "Please enter a material name."),
                "error",
            )
            self.name_input.setFocus()
            return

        miktarlar = self.quantities_editor.get_quantities()
        if not miktarlar:
            self.notify(
                dil("Lütfen en az 1 miktar bilgisi giriniz.", "Please enter at least 1 quantity."),
                "error",
            )
            return

        konum = str(self.location_combo.currentData() or "Yer Belirtilmiyor")
        notlar = self.notes_input.toPlainText().strip()
        skt = self.skt_widget.get_skt()

        self._set_saving(True)

        def _on_ok(_created: Any) -> None:
            if not isValid(self):
                return
            self._set_saving(False)
            self.clear_form(show_feedback=False)
            self.notify(
                dil(f"'{isim}' buluta kaydedildi.", f"'{isim}' saved to cloud."),
                "success",
            )
            self.material_added.emit()

        def _on_err(msg: str) -> None:
            if not isValid(self):
                return
            self._set_saving(False)
            self.notify(msg, "error")

        self.run_task(
            self.db.malzeme_ekle,
            isim,
            miktarlar,
            konum=konum,
            notlar=notlar,
            son_kullanma_tarihi=skt,
            kullanici=self.db.aktif_kullanici,
            on_success=_on_ok,
            on_error=_on_err,
        )

    def refresh_icons(self) -> None:
        self.save_btn.setIcon(get_icon("add_material", "#FFFFFF", 16))
        self.save_btn.setIconSize(QSize(16, 16))

    def on_theme_changed(self) -> None:
        self.refresh_icons()

    def retranslate_ui(self) -> None:
        """Mevcut girdileri kaybetmeden tüm form metinlerini günceller."""
        self.form_title_lbl.setText(dil("Yeni Malzeme Ekle", "Add New Material"))
        self.name_lbl.setText(dil("Malzeme Adı *", "Material Name *"))
        self.name_input.setPlaceholderText(
            dil("Örn. Aseton, Sodyum Klorür...", "e.g. Acetone, Sodium Chloride...")
        )
        self.location_lbl.setText(dil("Konum (İsteğe Bağlı)", "Location (Optional)"))
        self._populate_locations(self._locations)
        self.skt_widget.retranslate_ui()
        self.quantities_editor.retranslate_ui()
        self.notes_lbl.setText(dil("Notlar (İsteğe Bağlı)", "Notes (Optional)"))
        self.notes_input.setPlaceholderText(
            dil("Saklama koşulları, tehlike notu vb...", "Storage conditions, hazard notes, etc...")
        )
        self.clear_btn.setText(t("temizle"))
        self.save_btn.setText(dil("Buluta Kaydet", "Save to Cloud"))
        self.refresh_icons()
