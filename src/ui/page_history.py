"""İşlem geçmişi sayfası: renkli işlem etiketleri, CSV dışa aktarma ve onaylı temizleme."""

from __future__ import annotations

import datetime
from typing import Any, Callable

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from src.config import dil, get_theme_colors
from src.db import DatabaseManager
from src.ui.components import choose_save_file, confirm_dialog
from src.ui.icons import get_icon

BADGE_COLOR_ROLE = Qt.ItemDataRole.UserRole + 3


def resolve_action_badge_color(action_text: str) -> str:
    """İşlem türüne göre tema renk token'ından rozet arka plan rengi döndürür."""
    c = get_theme_colors()
    lower = str(action_text or "").strip().lower()
    if lower in ("eklendi", "added"):
        return c["basari_yesil"]
    if lower in ("silindi", "deleted"):
        return c["tehlike_kirmizi"]
    if lower in ("güncellendi", "updated"):
        return c["vurgu_mavi"]
    return c["uyari_sari"]


class HistoryTableModel(QAbstractTableModel):
    """İşlem geçmişi kayıtları için 4 sütunlu tablo modeli."""

    COL_ACTION = 0
    COL_DATE = 1
    COL_USER = 2
    COL_DETAIL = 3

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._logs: list[dict[str, Any]] = []

    def set_logs(self, logs: list[dict[str, Any]]) -> None:
        self.beginResetModel()
        self._logs = [dict(item) for item in (logs or [])]
        self.endResetModel()

    def notify_language_or_theme_changed(self) -> None:
        self.headerDataChanged.emit(
            Qt.Orientation.Horizontal,
            0,
            self.columnCount() - 1,
        )
        if self._logs:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._logs) - 1, self.columnCount() - 1),
            )

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._logs)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return 4

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation != Qt.Orientation.Horizontal or role != Qt.ItemDataRole.DisplayRole:
            return None
        headers = (
            dil("İşlem", "Action"),
            dil("Tarih", "Date"),
            dil("Kullanıcı", "User"),
            dil("Detay", "Details"),
        )
        if 0 <= section < len(headers):
            return headers[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        col = index.column()
        if row < 0 or row >= len(self._logs):
            return None
        item = self._logs[row]

        if role == BADGE_COLOR_ROLE and col == self.COL_ACTION:
            return resolve_action_badge_color(str(item.get("islem", "")))

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col == self.COL_ACTION:
                return int(Qt.AlignmentFlag.AlignCenter)
            return int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        if role == Qt.ItemDataRole.ToolTipRole and col == self.COL_DETAIL:
            return str(item.get("detay", ""))

        if role == Qt.ItemDataRole.DisplayRole:
            if col == self.COL_ACTION:
                return str(item.get("islem", ""))
            if col == self.COL_DATE:
                return str(item.get("tarih", ""))
            if col == self.COL_USER:
                return str(item.get("kullanici", ""))
            if col == self.COL_DETAIL:
                return str(item.get("detay", ""))

        return None


class HistoryBadgeDelegate(QStyledItemDelegate):
    """İşlem sütununda renkli rozet (pill) çizen delege."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        color_hex = str(index.data(BADGE_COLOR_ROLE) or "#3B82F6")

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pill_rect = QRect(
            option.rect.x() + 10,
            option.rect.y() + 8,
            max(40, option.rect.width() - 20),
            max(20, option.rect.height() - 16),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color_hex))
        painter.drawRoundedRect(pill_rect, 7, 7)

        font = option.font
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(QColor("#FFFFFF")))
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()


class HistoryPage(QWidget):
    """İşlem Geçmişi ekranı."""

    def __init__(
        self,
        db: DatabaseManager,
        run_task: Callable[..., Any],
        notify_fn: Callable[[str, str], Any],
        parent: QWidget | None = None,
        *,
        confirm_fn: Callable[..., bool] | None = None,
        save_file_fn: Callable[..., str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self.db = db
        self.run_task = run_task
        self.notify = notify_fn
        self._confirm_fn = confirm_fn or confirm_dialog
        self._save_file_fn = save_file_fn or choose_save_file

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(14)

        # Üst öneri ve aksiyon şeridi
        banner = QFrame(self)
        banner.setProperty("role", "card")
        b_layout = QHBoxLayout(banner)
        b_layout.setContentsMargins(16, 12, 16, 12)
        b_layout.setSpacing(12)

        self.banner_lbl = QLabel(banner)
        self.banner_lbl.setProperty("role", "warning")
        self.banner_lbl.setWordWrap(True)

        self.export_csv_btn = QPushButton(banner)
        self.export_csv_btn.setProperty("variant", "primary")
        self.export_csv_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_csv_btn.clicked.connect(self.export_csv)

        self.clear_btn = QPushButton(banner)
        self.clear_btn.setProperty("variant", "danger")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_history)

        b_layout.addWidget(self.banner_lbl, 1)
        b_layout.addWidget(self.export_csv_btn)
        b_layout.addWidget(self.clear_btn)
        outer.addWidget(banner)

        # Geçmiş tablosu kartı
        table_card = QFrame(self)
        table_card.setProperty("role", "card")
        tc_layout = QVBoxLayout(table_card)
        tc_layout.setContentsMargins(14, 14, 14, 14)
        tc_layout.setSpacing(8)

        self.table_model = HistoryTableModel(self)
        self.table_view = QTableView(table_card)
        self.table_view.setModel(self.table_model)
        self.table_view.setShowGrid(False)
        self.table_view.setAlternatingRowColors(False)
        self.table_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_view.verticalHeader().setVisible(False)
        self.table_view.verticalHeader().setDefaultSectionSize(40)
        self.table_view.setItemDelegateForColumn(
            HistoryTableModel.COL_ACTION,
            HistoryBadgeDelegate(self.table_view),
        )

        header = self.table_view.horizontalHeader()
        header.setSectionResizeMode(HistoryTableModel.COL_ACTION, QHeaderView.ResizeMode.Fixed)
        self.table_view.setColumnWidth(HistoryTableModel.COL_ACTION, 130)
        header.setSectionResizeMode(HistoryTableModel.COL_DATE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(HistoryTableModel.COL_USER, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(HistoryTableModel.COL_DETAIL, QHeaderView.ResizeMode.Stretch)

        self.empty_label = QLabel(table_card)
        self.empty_label.setProperty("role", "subtitle")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setVisible(False)

        tc_layout.addWidget(self.table_view, 1)
        tc_layout.addWidget(self.empty_label)
        outer.addWidget(table_card, 1)

        self.retranslate_ui()

    def refresh_data(self, on_done: Callable[[], None] | None = None) -> None:
        """İşlem geçmişini DbWorker ile arka planda yeniler."""

        def _on_ok(rows: Any) -> None:
            if not isValid(self):
                return
            logs = list(rows or [])
            self.table_model.set_logs(logs)
            self.empty_label.setVisible(len(logs) == 0)
            if on_done is not None:
                on_done()

        self.run_task(self.db.gecmis_listele, on_success=_on_ok)

    def export_csv(self) -> None:
        """İşlem geçmişini CSV olarak dışa aktarır."""
        bugun = datetime.datetime.now().strftime("%Y_%m_%d")
        path = self._save_file_fn(
            self,
            dil("Geçmişi CSV Olarak Kaydet", "Save History as CSV"),
            f"lab_gecmis_{bugun}.csv",
            "CSV Files (*.csv)",
        )
        if not path:
            return

        def _on_ok(_saved_path: Any) -> None:
            if not isValid(self):
                return
            self.notify(
                dil("İşlem geçmişi CSV olarak kaydedildi.", "Transaction history saved as CSV."),
                "success",
            )

        self.run_task(self.db.gecmis_csv_disa_aktar, path, on_success=_on_ok)

    def clear_history(self) -> None:
        """Onay aldıktan sonra işlem geçmişini DbWorker ile temizler."""
        confirmed = self._confirm_fn(
            self,
            dil("Geçmişi Temizle", "Clear History"),
            dil(
                "Tüm işlem geçmişi kayıtları kalıcı olarak silinecek. Devam etmek istiyor musunuz?",
                "All transaction history logs will be permanently deleted. Do you want to continue?",
            ),
            confirm_text=dil("Evet, Temizle", "Yes, Clear"),
            cancel_text=dil("İptal", "Cancel"),
            danger=True,
        )
        if not confirmed:
            return

        def _on_ok(_deleted_count: Any) -> None:
            if not isValid(self):
                return
            self.notify(
                dil("İşlem geçmişi temizlendi.", "Transaction history cleared."),
                "info",
            )
            self.refresh_data()

        self.run_task(self.db.gecmis_temizle, on_success=_on_ok)

    def refresh_icons(self) -> None:
        self.export_csv_btn.setIcon(get_icon("export", "#FFFFFF", 16))
        self.export_csv_btn.setIconSize(QSize(16, 16))
        self.clear_btn.setIcon(get_icon("delete", "#FFFFFF", 16))
        self.clear_btn.setIconSize(QSize(16, 16))

    def on_theme_changed(self) -> None:
        """Tema değişiminde işlem rozet renklerini ve ikonları yeniler."""
        self.refresh_icons()
        self.table_model.notify_language_or_theme_changed()
        self.table_view.viewport().update()

    def retranslate_ui(self) -> None:
        self.banner_lbl.setText(
            dil(
                "Bulut veritabanında yer açmak ve performansı korumak için geçmişinizi düzenli olarak indirip temizlemeniz önerilir.",
                "To free up cloud database storage and maintain performance, download and clear logs regularly.",
            )
        )
        self.export_csv_btn.setText(dil("CSV İndir", "Download CSV"))
        self.clear_btn.setText(dil("Geçmişi Temizle", "Clear History"))
        self.empty_label.setText(
            dil("Henüz işlem geçmişi kaydı yok.", "No transaction history records yet.")
        )
        self.refresh_icons()
        self.table_model.notify_language_or_theme_changed()
