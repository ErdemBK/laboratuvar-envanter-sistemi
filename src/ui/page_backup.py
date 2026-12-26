"""Yedekleme ve geri yükleme sayfası: CSV/JSON dışa aktar, geri yükle ve Yedekler/ klasörünü aç."""

from __future__ import annotations

import datetime
import os
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from src.config import dil, get_app_data_dir, get_theme_colors
from src.db import DatabaseManager
from src.ui.components import choose_open_file, choose_save_file, confirm_dialog
from src.ui.icons import get_icon, render_svg_pixmap
from src.ui.styles import get_surface_tokens


class BackupPage(QWidget):
    """Dışa aktarma, geri yükleme ve yerel otomatik yedekler klasörü ekranı."""

    data_restored = Signal()

    def __init__(
        self,
        db: DatabaseManager,
        run_task: Callable[..., Any],
        notify_fn: Callable[[str, str], Any],
        parent: QWidget | None = None,
        *,
        app_data_dir: str | os.PathLike[str] | None = None,
        confirm_fn: Callable[..., bool] | None = None,
        save_file_fn: Callable[..., str] | None = None,
        open_file_fn: Callable[..., str] | None = None,
        open_url_fn: Callable[[QUrl], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self.db = db
        self.run_task = run_task
        self.notify = notify_fn
        self.app_data_dir = app_data_dir
        self._confirm_fn = confirm_fn or confirm_dialog
        self._save_file_fn = save_file_fn or choose_save_file
        self._open_file_fn = open_file_fn or choose_open_file
        self._open_url_fn = open_url_fn or QDesktopServices.openUrl

        outer = QHBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(0)

        self.content_container = QWidget(self)
        self.content_container.setMaximumWidth(820)
        inner = QVBoxLayout(self.content_container)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(18)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(18)

        # Kart 1: Dışa Aktar
        self.export_card = QFrame(self.content_container)
        self.export_card.setProperty("role", "card")
        exp_layout = QVBoxLayout(self.export_card)
        exp_layout.setContentsMargins(24, 22, 24, 22)
        exp_layout.setSpacing(12)

        self.export_title_lbl = QLabel(self.export_card)
        self.export_title_lbl.setProperty("role", "title")
        exp_layout.addWidget(self.export_title_lbl)

        self.export_desc_lbl = QLabel(self.export_card)
        self.export_desc_lbl.setProperty("role", "subtitle")
        self.export_desc_lbl.setWordWrap(True)
        exp_layout.addWidget(self.export_desc_lbl)

        self.export_csv_btn = QPushButton(self.export_card)
        self.export_csv_btn.setProperty("variant", "success")
        self.export_csv_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_csv_btn.clicked.connect(self.export_csv)
        exp_layout.addWidget(self.export_csv_btn)

        self.export_json_btn = QPushButton(self.export_card)
        self.export_json_btn.setProperty("variant", "primary")
        self.export_json_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_json_btn.clicked.connect(self.export_json)
        exp_layout.addWidget(self.export_json_btn)
        exp_layout.addStretch(1)

        # Kart 2: Geri Yükle
        self.import_card = QFrame(self.content_container)
        self.import_card.setProperty("role", "card")
        imp_layout = QVBoxLayout(self.import_card)
        imp_layout.setContentsMargins(24, 22, 24, 22)
        imp_layout.setSpacing(12)

        self.import_title_lbl = QLabel(self.import_card)
        self.import_title_lbl.setProperty("role", "title")
        imp_layout.addWidget(self.import_title_lbl)

        self.import_desc_lbl = QLabel(self.import_card)
        self.import_desc_lbl.setProperty("role", "subtitle")
        self.import_desc_lbl.setWordWrap(True)
        imp_layout.addWidget(self.import_desc_lbl)

        self.import_warning_lbl = QLabel(self.import_card)
        self.import_warning_lbl.setProperty("role", "warning")
        self.import_warning_lbl.setWordWrap(True)
        imp_layout.addWidget(self.import_warning_lbl)

        self.import_csv_btn = QPushButton(self.import_card)
        self.import_csv_btn.setProperty("variant", "secondary")
        self.import_csv_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_csv_btn.clicked.connect(self.import_csv)
        imp_layout.addWidget(self.import_csv_btn)

        self.import_json_btn = QPushButton(self.import_card)
        self.import_json_btn.setProperty("variant", "danger")
        self.import_json_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_json_btn.clicked.connect(self.import_json)
        imp_layout.addWidget(self.import_json_btn)
        imp_layout.addStretch(1)

        cards_row.addWidget(self.export_card, 1)
        cards_row.addWidget(self.import_card, 1)
        inner.addLayout(cards_row)

        # Kart 3: Otomatik Yerel Yedekleme Aktif bilgi kartı
        self.auto_backup_card = QFrame(self.content_container)
        self.auto_backup_card.setProperty("role", "card")
        auto_layout = QVBoxLayout(self.auto_backup_card)
        auto_layout.setContentsMargins(24, 20, 24, 20)
        auto_layout.setSpacing(10)

        auto_header = QHBoxLayout()
        auto_header.setSpacing(10)

        self.auto_backup_icon = QLabel(self.auto_backup_card)
        self.auto_backup_icon.setFixedSize(20, 20)
        self.auto_backup_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.auto_backup_title_lbl = QLabel(self.auto_backup_card)
        self.auto_backup_title_lbl.setProperty("role", "section-title")

        self.auto_backup_count_lbl = QLabel(self.auto_backup_card)
        self.auto_backup_count_lbl.setProperty("role", "muted")

        auto_header.addWidget(self.auto_backup_icon)
        auto_header.addWidget(self.auto_backup_title_lbl, 1)
        auto_header.addWidget(self.auto_backup_count_lbl)
        auto_layout.addLayout(auto_header)

        self.auto_backup_desc_lbl = QLabel(self.auto_backup_card)
        self.auto_backup_desc_lbl.setProperty("role", "subtitle")
        self.auto_backup_desc_lbl.setWordWrap(True)
        auto_layout.addWidget(self.auto_backup_desc_lbl)

        path_row = QHBoxLayout()
        path_row.setSpacing(12)

        path_box = QFrame(self.auto_backup_card)
        path_box.setProperty("role", "subcard")
        path_box_layout = QHBoxLayout(path_box)
        path_box_layout.setContentsMargins(12, 8, 12, 8)
        path_box_layout.setSpacing(8)

        self.backup_path_lbl = QLabel(path_box)
        self.backup_path_lbl.setProperty("role", "muted")
        self.backup_path_lbl.setWordWrap(False)
        self.backup_path_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path_box_layout.addWidget(self.backup_path_lbl, 1)

        self.open_backups_btn = QPushButton(self.auto_backup_card)
        self.open_backups_btn.setProperty("variant", "secondary")
        self.open_backups_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_backups_btn.clicked.connect(self.open_local_backups_folder)

        path_row.addWidget(path_box, 1)
        path_row.addWidget(self.open_backups_btn)
        auto_layout.addLayout(path_row)

        inner.addWidget(self.auto_backup_card)
        inner.addStretch(1)

        outer.addStretch(1)
        outer.addWidget(self.content_container, 100)
        outer.addStretch(1)

        self.refresh_data()
        self.retranslate_ui()

    def _get_backups_dir(self) -> Path:
        yedek_dir = get_app_data_dir(self.app_data_dir) / "Yedekler"
        yedek_dir.mkdir(parents=True, exist_ok=True)
        return yedek_dir

    def refresh_data(self, on_done: Callable[[], None] | None = None) -> None:
        """Yerel yedek klasörü bilgisini ve aktif yedek sayacını günceller."""
        yedek_dir = self._get_backups_dir()
        count = len(list(yedek_dir.glob("oto_yedek_*.json")))
        self.auto_backup_count_lbl.setText(
            dil(f"{count} / 5 yedek", f"{count} / 5 backups")
        )
        self.backup_path_lbl.setText(str(yedek_dir))
        self.backup_path_lbl.setToolTip(str(yedek_dir))
        if on_done is not None:
            on_done()

    def export_csv(self) -> None:
        bugun = datetime.datetime.now().strftime("%Y_%m_%d")
        path = self._save_file_fn(
            self,
            dil("Excel (CSV) Dışa Aktar", "Export Excel (CSV)"),
            f"lab_envanter_{bugun}.csv",
            "CSV Files (*.csv)",
        )
        if not path:
            return

        def _on_ok(_res: Any) -> None:
            if not isValid(self):
                return
            self.notify(
                dil("Excel (CSV) yedeği oluşturuldu.", "Excel (CSV) backup created."),
                "success",
            )

        self.run_task(self.db.csv_disa_aktar, path, on_success=_on_ok)

    def export_json(self) -> None:
        bugun = datetime.datetime.now().strftime("%Y_%m_%d")
        path = self._save_file_fn(
            self,
            dil("Veritabanı (JSON) Dışa Aktar", "Export Database (JSON)"),
            f"lab_yedek_{bugun}.json",
            "JSON Files (*.json)",
        )
        if not path:
            return

        def _on_ok(_res: Any) -> None:
            if not isValid(self):
                return
            self.notify(
                dil("Tam veritabanı (JSON) yedeği oluşturuldu.", "Full database (JSON) backup created."),
                "success",
            )

        self.run_task(self.db.json_disa_aktar, path, on_success=_on_ok)

    def open_local_backups_folder(self) -> None:
        yedek_dir = self._get_backups_dir()
        opened = self._open_url_fn(QUrl.fromLocalFile(str(yedek_dir)))
        if not opened:
            self.notify(
                dil("Yedekler klasörü açılamadı.", "Could not open backups folder."),
                "error",
            )

    def import_csv(self) -> None:
        path = self._open_file_fn(
            self,
            dil("Excel (CSV) Dosyası Seç", "Select Excel (CSV) File"),
            "CSV Files (*.csv)",
        )
        if not path:
            return

        confirmed = self._confirm_fn(
            self,
            dil("CSV İle Geri Yükle", "Restore from CSV"),
            dil(
                "Seçilen CSV dosyası mevcut malzeme listesinin ÜZERİNE YAZACAKTIR.\n\n"
                "Devam etmek istediğinize emin misiniz?",
                "The selected CSV file will OVERWRITE the current material list.\n\n"
                "Are you sure you want to continue?",
            ),
            confirm_text=dil("Evet, Üzerine Yaz", "Yes, Overwrite"),
            cancel_text=dil("İptal", "Cancel"),
            danger=True,
        )
        if not confirmed:
            return

        def _on_ok(count: Any) -> None:
            if not isValid(self):
                return
            self.refresh_data()
            self.notify(
                dil(
                    f"CSV dosyasından {int(count or 0)} malzeme geri yüklendi.",
                    f"Restored {int(count or 0)} materials from CSV.",
                ),
                "success",
            )
            self.data_restored.emit()

        self.run_task(
            self.db.csv_ice_aktar,
            path,
            kullanici=self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def import_json(self) -> None:
        path = self._open_file_fn(
            self,
            dil("Veritabanı (JSON) Dosyası Seç", "Select Database (JSON) File"),
            "JSON Files (*.json)",
        )
        if not path:
            return

        confirmed = self._confirm_fn(
            self,
            dil("JSON İle Tam Geri Yükle", "Full Restore from JSON"),
            dil(
                "Seçilen JSON yedeği tüm kullanıcıların, konumların, malzemelerin ve geçmişin ÜZERİNE YAZACAKTIR.\n\n"
                "Devam etmek istediğinize emin misiniz?",
                "The selected JSON backup will OVERWRITE all users, locations, materials, and history.\n\n"
                "Are you sure you want to continue?",
            ),
            confirm_text=dil("Evet, Üzerine Yaz", "Yes, Overwrite"),
            cancel_text=dil("İptal", "Cancel"),
            danger=True,
        )
        if not confirmed:
            return

        def _on_ok(summary: Any) -> None:
            if not isValid(self):
                return
            self.refresh_data()
            count = int((summary or {}).get("malzemeler", 0)) if isinstance(summary, dict) else 0
            self.notify(
                dil(
                    f"JSON yedeği geri yüklendi ({count} malzeme).",
                    f"JSON backup restored ({count} materials).",
                ),
                "success",
            )
            self.data_restored.emit()

        self.run_task(
            self.db.json_ice_aktar,
            path,
            kullanici=self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def refresh_icons(self) -> None:
        s = get_surface_tokens()
        c = get_theme_colors()
        self.export_csv_btn.setIcon(get_icon("export", "#FFFFFF", 16))
        self.export_csv_btn.setIconSize(QSize(16, 16))
        self.export_json_btn.setIcon(get_icon("export", "#FFFFFF", 16))
        self.export_json_btn.setIconSize(QSize(16, 16))
        self.open_backups_btn.setIcon(get_icon("folder_open", s["text_primary"], 16))
        self.open_backups_btn.setIconSize(QSize(16, 16))
        self.import_csv_btn.setIcon(get_icon("import", s["text_primary"], 16))
        self.import_csv_btn.setIconSize(QSize(16, 16))
        self.import_json_btn.setIcon(get_icon("import", "#FFFFFF", 16))
        self.import_json_btn.setIconSize(QSize(16, 16))
        self.auto_backup_icon.setPixmap(render_svg_pixmap("shield_check", c["basari_yesil"], 20))

    def on_theme_changed(self) -> None:
        self.refresh_icons()

    def retranslate_ui(self) -> None:
        self.export_title_lbl.setText(dil("Dışa Aktar", "Export"))
        self.export_desc_lbl.setText(
            dil(
                "Envanterinizi Excel uyumlu CSV veya tam veritabanı JSON formatında dışa aktarın.",
                "Export your inventory as Excel-compatible CSV or full database JSON.",
            )
        )
        self.export_csv_btn.setText(dil("Excel (CSV) İndir", "Download Excel (CSV)"))
        self.export_json_btn.setText(dil("Veritabanı (JSON) İndir", "Download Database (JSON)"))
        self.open_backups_btn.setText(
            dil("Yerel Yedekler Klasörünü Aç", "Open Local Backups Folder")
        )

        self.import_title_lbl.setText(dil("Geri Yükle", "Restore"))
        self.import_desc_lbl.setText(
            dil(
                "Daha önce alınmış bir CSV malzeme listesi veya tam JSON yedeğinden verilerinizi geri yükleyin.",
                "Restore your data from a previously exported CSV material list or full JSON backup.",
            )
        )
        self.import_warning_lbl.setText(
            dil(
                "Dikkat: Geri yükleme işlemi mevcut verilerin üzerine yazar.",
                "Warning: Restoring overwrites existing data.",
            )
        )
        self.import_csv_btn.setText(dil("Excel (CSV) Yükle", "Import Excel (CSV)"))
        self.import_json_btn.setText(dil("Veritabanı (JSON) Yükle", "Import Database (JSON)"))
        self.auto_backup_title_lbl.setText(
            dil("Otomatik Yerel Yedekleme Aktif", "Automatic Local Backup Active")
        )
        self.auto_backup_desc_lbl.setText(
            dil(
                "Her malzeme ekleme, düzenleme ve silme işleminde veritabanının tam bir .json yedeği "
                "otomatik olarak bilgisayarınıza kaydedilir. Disk doluluğunu önlemek için en güncel 5 yedek "
                "saklanır; olası veri kaybında yukarıdaki 'Veritabanı (JSON) Yükle' butonuyla anında geri dönebilirsiniz.",
                "A full .json database backup is automatically saved to your computer on every material "
                "add, edit, or delete action. To prevent disk bloat, only the latest 5 backups are kept; "
                "in case of data loss, you can restore immediately using 'Import Database (JSON)' above.",
            )
        )
        self.refresh_icons()
        self.refresh_data()
