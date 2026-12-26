"""Envanter listesi sayfası: QTableView, QSortFilterProxyModel, ghost aksiyonlar ve boş durumlar."""

from __future__ import annotations

import datetime
from typing import Any, Callable

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QModelIndex,
    QRect,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QEnterEvent, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from src.config import dil, get_theme_colors, t
from src.db import DatabaseManager
from src.ui.components import (
    OptionalSktWidget,
    QuantityRowsEditor,
    choose_save_file,
    confirm_dialog,
)
from src.ui.icons import get_icon, render_svg_pixmap
from src.ui.styles import get_surface_tokens

RAW_MATERIAL_ROLE = Qt.ItemDataRole.UserRole + 1
SORT_ROLE = Qt.ItemDataRole.UserRole + 2
IS_DEFAULT_LOCATION_ROLE = Qt.ItemDataRole.UserRole + 4

_TR_FOLD_TABLE = str.maketrans({"İ": "i", "I": "ı"})


def _fold_tr(text: Any) -> str:
    return str(text or "").translate(_TR_FOLD_TABLE).casefold()


def _format_location_display(konum: str) -> str:
    temiz = str(konum or "Yer Belirtilmiyor").strip() or "Yer Belirtilmiyor"
    if temiz == "Yer Belirtilmiyor":
        return t("yer_belirtilmiyor")
    return temiz


def _format_quantities(miktarlar: Any) -> str:
    if not isinstance(miktarlar, list):
        return ""
    parcalar: list[str] = []
    for item in miktarlar:
        if isinstance(item, dict):
            deger = str(item.get("deger", "")).strip()
            birim = str(item.get("birim", "")).strip()
            birlesik = f"{deger} {birim}".strip()
            if birlesik:
                parcalar.append(birlesik)
    return ", ".join(parcalar)


def classify_skt_status(
    skt_raw: Any,
    today: datetime.date | None = None,
) -> str:
    """SKT metnini 'none', 'expired', 'warning' (<=30 gün) veya 'normal' olarak sınıflandırır."""
    temiz = str(skt_raw or "").strip()
    if not temiz:
        return "none"
    parsed: datetime.date | None = None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            parsed = datetime.datetime.strptime(temiz, fmt).date()
            break
        except ValueError:
            continue
    if parsed is None:
        return "normal"
    ref_day = today or datetime.date.today()
    delta = (parsed - ref_day).days
    if delta < 0:
        return "expired"
    if delta <= 30:
        return "warning"
    return "normal"


class GhostActionButton(QPushButton):
    """Hover durumunda ikon rengini de güncelleyen sade ghost aksiyon butonu."""

    def __init__(
        self,
        icon_name: str,
        text: str,
        normal_color: str,
        hover_color: str,
        parent: QWidget | None = None,
        icon_size: int = 14,
    ) -> None:
        super().__init__(text, parent)
        self._icon_name = icon_name
        self._normal_color = normal_color
        self._hover_color = hover_color
        self._icon_size = icon_size
        self.setIcon(get_icon(self._icon_name, self._normal_color, self._icon_size))
        self.setIconSize(QSize(self._icon_size, self._icon_size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event: QEnterEvent) -> None:
        self.setIcon(get_icon(self._icon_name, self._hover_color, self._icon_size))
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.setIcon(get_icon(self._icon_name, self._normal_color, self._icon_size))
        super().leaveEvent(event)


class LocationPillDelegate(QStyledItemDelegate):
    """Konum hücresini ince çerçeveli sade bir etiket (pill) görünümünde çizer."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = str(opt.text or "")
        opt.text = ""

        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        if not text:
            return

        s = get_surface_tokens()
        is_default = bool(index.data(IS_DEFAULT_LOCATION_ROLE))

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        fm = QFontMetrics(opt.font)
        h_pad = 10
        pill_height = min(24, max(20, opt.rect.height() - 16))
        max_pill_w = max(44, opt.rect.width() - 16)
        text_w = fm.horizontalAdvance(text)
        pill_w = min(max_pill_w, text_w + h_pad * 2)

        pill_x = opt.rect.x() + 8
        pill_y = opt.rect.y() + (opt.rect.height() - pill_height) // 2
        pill_rect = QRect(pill_x, pill_y, pill_w, pill_height)

        painter.setPen(QPen(QColor(s["pill_border"]), 1))
        painter.setBrush(QColor(s["pill_bg"]))
        painter.drawRoundedRect(pill_rect, 11, 11)

        text_rect = pill_rect.adjusted(h_pad, 0, -h_pad, 0)
        elided = fm.elidedText(text, Qt.TextElideMode.ElideRight, max(12, text_rect.width()))
        painter.setFont(opt.font)
        painter.setPen(QPen(QColor(s["text_muted"] if is_default else s["pill_text"])))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, elided)
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        base = super().sizeHint(option, index)
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        fm = QFontMetrics(option.font)
        return QSize(max(base.width(), 124, fm.horizontalAdvance(text) + 46), max(base.height(), 36))


class InventoryTableModel(QAbstractTableModel):
    """Malzeme listesi için 7 sütunlu Qt tablo modeli."""

    COL_ID = 0
    COL_NAME = 1
    COL_LOCATION = 2
    COL_QUANTITIES = 3
    COL_SKT = 4
    COL_NOTES = 5
    COL_ACTIONS = 6

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._materials: list[dict[str, Any]] = []

    def set_materials(self, materials: list[dict[str, Any]]) -> None:
        """Tablo verisini sıfırlar ve yeni malzeme listesini yükler."""
        self.beginResetModel()
        self._materials = [dict(m) for m in (materials or [])]
        self.endResetModel()

    def materials(self) -> list[dict[str, Any]]:
        return list(self._materials)

    def notify_language_changed(self) -> None:
        """Veriyi koruyarak sütun başlıklarını ve yerelleştirilmiş hücreleri tazeler."""
        self.headerDataChanged.emit(
            Qt.Orientation.Horizontal,
            0,
            self.columnCount() - 1,
        )
        if self._materials:
            top_left = self.index(0, 0)
            bottom_right = self.index(len(self._materials) - 1, self.columnCount() - 1)
            self.dataChanged.emit(top_left, bottom_right)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._materials)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return 7

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if section in (self.COL_ID, self.COL_SKT):
                return int(Qt.AlignmentFlag.AlignCenter)
            return int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        headers = (
            "ID",
            dil("Malzeme Adı", "Material Name"),
            dil("Konum", "Location"),
            dil("Miktarlar", "Quantities"),
            t("skt"),
            dil("Notlar", "Notes"),
            dil("İşlemler", "Actions"),
        )
        if 0 <= section < len(headers):
            return headers[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        col = index.column()
        if row < 0 or row >= len(self._materials):
            return None

        m = self._materials[row]

        if role == RAW_MATERIAL_ROLE:
            return m

        if role == IS_DEFAULT_LOCATION_ROLE and col == self.COL_LOCATION:
            konum_raw = str(m.get("konum") or "Yer Belirtilmiyor").strip() or "Yer Belirtilmiyor"
            return konum_raw == "Yer Belirtilmiyor"

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (self.COL_ID, self.COL_SKT):
                return int(Qt.AlignmentFlag.AlignCenter)
            return int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        if role == Qt.ItemDataRole.FontRole:
            if col == self.COL_NAME:
                font = QFont()
                font.setWeight(QFont.Weight.DemiBold)
                return font
            if col == self.COL_SKT:
                status = classify_skt_status(m.get("son_kullanma_tarihi"))
                if status in ("expired", "warning"):
                    font = QFont()
                    font.setWeight(QFont.Weight.Medium)
                    return font

        if role == Qt.ItemDataRole.ForegroundRole:
            s = get_surface_tokens()
            if col == self.COL_NAME:
                return QColor(s["text_primary"])
            if col == self.COL_ID:
                return QColor(s["text_muted"])
            if col == self.COL_QUANTITIES:
                miktar_text = _format_quantities(m.get("miktarlar", []))
                return QColor(s["text_primary"] if miktar_text else s["text_muted"])
            if col == self.COL_SKT:
                status = classify_skt_status(m.get("son_kullanma_tarihi"))
                if status == "expired":
                    return QColor(s["skt_expired"])
                if status == "warning":
                    return QColor(s["skt_warning"])
                if status == "none":
                    return QColor(s["text_muted"])
                return QColor(s["text_secondary"])
            if col == self.COL_NOTES:
                return QColor(s["text_muted"])

        if role == Qt.ItemDataRole.ToolTipRole and col == self.COL_NOTES:
            notlar = str(m.get("notlar") or "").strip()
            return notlar if notlar else None

        if role == SORT_ROLE:
            if col == self.COL_ID:
                return int(m.get("id", 0))
            if col == self.COL_NAME:
                return _fold_tr(m.get("isim", ""))
            if col == self.COL_LOCATION:
                return _fold_tr(_format_location_display(str(m.get("konum", ""))))
            if col == self.COL_QUANTITIES:
                return _fold_tr(_format_quantities(m.get("miktarlar", [])))
            if col == self.COL_SKT:
                return str(m.get("son_kullanma_tarihi") or "")
            if col == self.COL_NOTES:
                return _fold_tr(m.get("notlar", ""))
            return 0

        if role == Qt.ItemDataRole.DisplayRole:
            if col == self.COL_ID:
                return str(m.get("id", ""))
            if col == self.COL_NAME:
                return str(m.get("isim", ""))
            if col == self.COL_LOCATION:
                return _format_location_display(str(m.get("konum", "")))
            if col == self.COL_QUANTITIES:
                return _format_quantities(m.get("miktarlar", [])) or "—"
            if col == self.COL_SKT:
                skt = str(m.get("son_kullanma_tarihi") or "").strip()
                return skt if skt else "—"
            if col == self.COL_NOTES:
                notlar = str(m.get("notlar") or "").replace("\r\n", " ").replace("\n", " ").strip()
                if not notlar:
                    return "—"
                return f"{notlar[:42]}…" if len(notlar) > 42 else notlar
            if col == self.COL_ACTIONS:
                return ""

        return None


class InventoryFilterProxyModel(QSortFilterProxyModel):
    """Arama metni (isim, konum, notlar) ve konum dropdown filtresi uygulayan proxy model."""

    ALL_LOCATIONS = "__ALL__"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._search_text = ""
        self._location_filter = self.ALL_LOCATIONS
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)

    def _refresh_filter(self) -> None:
        if hasattr(self, "beginFilterChange") and hasattr(self, "endFilterChange"):
            self.beginFilterChange()
            self.endFilterChange()
        else:
            self.invalidateFilter()

    def set_search_text(self, text: str) -> None:
        folded = _fold_tr(text.strip())
        if folded == self._search_text:
            return
        self._search_text = folded
        self._refresh_filter()

    def set_location_filter(self, location_key: str) -> None:
        key = str(location_key or self.ALL_LOCATIONS)
        if key == self._location_filter:
            return
        self._location_filter = key
        self._refresh_filter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return True
        idx = model.index(source_row, 0, source_parent)
        m = model.data(idx, RAW_MATERIAL_ROLE)
        if not isinstance(m, dict):
            return True

        konum_raw = str(m.get("konum") or "Yer Belirtilmiyor").strip() or "Yer Belirtilmiyor"
        if self._location_filter != self.ALL_LOCATIONS and konum_raw != self._location_filter:
            return False

        if self._search_text:
            haystack = " ".join(
                (
                    _fold_tr(m.get("isim", "")),
                    _fold_tr(konum_raw),
                    _fold_tr(_format_location_display(konum_raw)),
                    _fold_tr(m.get("notlar", "")),
                )
            )
            if self._search_text not in haystack:
                return False

        return True


class NotesViewDialog(QDialog):
    """Malzemeye ait notların tamamını gösteren salt-okunur diyalog."""

    def __init__(
        self,
        parent: QWidget | None,
        material_name: str,
        notes: str,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{dil('Notlar', 'Notes')} — {material_name}")
        self.setModal(True)
        self.setMinimumSize(440, 280)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)

        title_lbl = QLabel(material_name, self)
        title_lbl.setProperty("role", "section-title")
        root.addWidget(title_lbl)

        self.notes_view = QPlainTextEdit(self)
        self.notes_view.setReadOnly(True)
        self.notes_view.setPlainText(notes)
        root.addWidget(self.notes_view, 1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = QPushButton(dil("Kapat", "Close"), self)
        close_btn.setProperty("variant", "secondary")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        root.addLayout(close_row)


class MaterialEditDialog(QDialog):
    """Malzeme adını, konumunu, opsiyonel SKT'sini, miktarlarını ve notlarını düzenleyen diyalog."""

    def __init__(
        self,
        parent: QWidget | None,
        material: dict[str, Any],
        locations: list[str],
        toast_fn: Callable[[str, str], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self._toast_fn = toast_fn
        self._material = dict(material)
        self._result_data: dict[str, Any] | None = None

        self.setWindowTitle(f"{dil('Malzemeyi Düzenle', 'Edit Material')} — {self._material.get('isim', '')}")
        self.setModal(True)
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(12)

        name_lbl = QLabel(dil("Malzeme Adı *", "Material Name *"), self)
        name_lbl.setProperty("role", "section-title")
        self.name_input = QLineEdit(str(self._material.get("isim", "")), self)
        root.addWidget(name_lbl)
        root.addWidget(self.name_input)

        loc_lbl = QLabel(dil("Konum", "Location"), self)
        loc_lbl.setProperty("role", "section-title")
        self.location_combo = QComboBox(self)
        self.location_combo.addItem(t("yer_belirtilmiyor"), "Yer Belirtilmiyor")
        seen: set[str] = {"Yer Belirtilmiyor"}
        for loc in locations:
            temiz = str(loc or "").strip()
            if temiz and temiz not in seen:
                seen.add(temiz)
                self.location_combo.addItem(temiz, temiz)
        mevcut_konum = str(self._material.get("konum") or "Yer Belirtilmiyor").strip() or "Yer Belirtilmiyor"
        if mevcut_konum not in seen:
            self.location_combo.addItem(mevcut_konum, mevcut_konum)
        idx = self.location_combo.findData(mevcut_konum)
        if idx >= 0:
            self.location_combo.setCurrentIndex(idx)
        root.addWidget(loc_lbl)
        root.addWidget(self.location_combo)

        self.skt_widget = OptionalSktWidget(self)
        self.skt_widget.set_skt(self._material.get("son_kullanma_tarihi"))
        root.addWidget(self.skt_widget)

        self.quantities_editor = QuantityRowsEditor(self)
        self.quantities_editor.set_quantities(self._material.get("miktarlar", []))
        root.addWidget(self.quantities_editor)

        notes_lbl = QLabel(dil("Notlar", "Notes"), self)
        notes_lbl.setProperty("role", "section-title")
        self.notes_input = QPlainTextEdit(self)
        self.notes_input.setPlainText(str(self._material.get("notlar") or ""))
        self.notes_input.setMaximumHeight(110)
        root.addWidget(notes_lbl)
        root.addWidget(self.notes_input)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton(dil("İptal", "Cancel"), self)
        self.cancel_btn.setProperty("variant", "secondary")
        self.cancel_btn.clicked.connect(self.reject)

        self.save_btn = QPushButton(dil("Kaydet", "Save"), self)
        self.save_btn.setProperty("variant", "success")
        self.save_btn.clicked.connect(self._on_save)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.save_btn)
        root.addLayout(btn_row)

    def _on_save(self) -> None:
        isim = self.name_input.text().strip()
        if not isim:
            if self._toast_fn is not None:
                self._toast_fn(
                    dil("Malzeme adı boş olamaz.", "Material name cannot be empty."),
                    "error",
                )
            self.name_input.setFocus()
            return

        miktarlar = self.quantities_editor.get_quantities()
        if not miktarlar:
            if self._toast_fn is not None:
                self._toast_fn(
                    dil("En az bir miktar bilgisi girilmelidir.", "At least one quantity is required."),
                    "error",
                )
            return

        konum = str(self.location_combo.currentData() or "Yer Belirtilmiyor")
        self._result_data = {
            "id": int(self._material["id"]),
            "isim": isim,
            "konum": konum,
            "miktarlar": miktarlar,
            "notlar": self.notes_input.toPlainText().strip(),
            "son_kullanma_tarihi": self.skt_widget.get_skt(),
        }
        self.accept()

    def get_updated_data(self) -> dict[str, Any] | None:
        return self._result_data


class InventoryPage(QWidget):
    """Envanter Listesi ekranı: 3'lü özet şeridi, QTableView, ghost aksiyonlar ve boş durum."""

    inventory_changed = Signal()
    add_material_requested = Signal()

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
        self._locations: list[str] = []
        self._action_widgets: list[QWidget] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 18, 24, 18)
        outer.setSpacing(12)

        # Üst 3'lü yalın özet şeridi
        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)

        self.stat_total_card, self.stat_total_label, self.stat_total_value = self._create_stat_card()
        self.stat_locations_card, self.stat_locations_label, self.stat_locations_value = self._create_stat_card()
        self.stat_shown_card, self.stat_shown_label, self.stat_shown_value = self._create_stat_card()

        stats_row.addWidget(self.stat_total_card, 1)
        stats_row.addWidget(self.stat_locations_card, 1)
        stats_row.addWidget(self.stat_shown_card, 1)
        outer.addLayout(stats_row)

        # Arama, konum filtresi, temizleme ve dışa aktarma çubuğu
        toolbar = QFrame(self)
        toolbar.setProperty("role", "card")
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(14, 10, 14, 10)
        tb_layout.setSpacing(10)

        self.search_input = QLineEdit(toolbar)
        self.search_input.setClearButtonEnabled(True)
        self._search_action = QAction(self.search_input)
        self.search_input.addAction(self._search_action, QLineEdit.ActionPosition.LeadingPosition)
        self.search_input.textChanged.connect(self._on_search_changed)

        self.location_combo = QComboBox(toolbar)
        self.location_combo.setMinimumWidth(190)
        self.location_combo.currentIndexChanged.connect(self._on_location_changed)

        self.clear_filter_btn = QPushButton(toolbar)
        self.clear_filter_btn.setProperty("variant", "secondary")
        self.clear_filter_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_filter_btn.setVisible(False)
        self.clear_filter_btn.clicked.connect(self.clear_filters)

        self.export_csv_btn = QPushButton(toolbar)
        self.export_csv_btn.setProperty("variant", "success")
        self.export_csv_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_csv_btn.clicked.connect(self.export_csv)

        tb_layout.addWidget(self.search_input, 2)
        tb_layout.addWidget(self.location_combo, 1)
        tb_layout.addWidget(self.clear_filter_btn)
        tb_layout.addWidget(self.export_csv_btn)
        outer.addWidget(toolbar)

        # Tablo + Tasarlanmış Boş Durum yığını
        table_card = QFrame(self)
        table_card.setProperty("role", "card")
        tc_layout = QVBoxLayout(table_card)
        tc_layout.setContentsMargins(12, 12, 12, 12)
        tc_layout.setSpacing(0)

        self.table_model = InventoryTableModel(self)
        self.proxy_model = InventoryFilterProxyModel(self)
        self.proxy_model.setSourceModel(self.table_model)

        self.table_view = QTableView(table_card)
        self.table_view.setModel(self.proxy_model)
        self.table_view.setSortingEnabled(True)
        self.table_view.setShowGrid(False)
        self.table_view.setAlternatingRowColors(False)
        self.table_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_view.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table_view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_view.verticalHeader().setVisible(False)
        self.table_view.verticalHeader().setDefaultSectionSize(46)
        self.table_view.setWordWrap(False)
        self.table_view.setItemDelegateForColumn(
            InventoryTableModel.COL_LOCATION,
            LocationPillDelegate(self.table_view),
        )
        self.table_view.doubleClicked.connect(self._on_row_double_clicked)
        self.table_view.viewport().installEventFilter(self)

        header = self.table_view.horizontalHeader()
        header.setMinimumSectionSize(52)
        header.setSectionResizeMode(InventoryTableModel.COL_ID, QHeaderView.ResizeMode.Fixed)
        self.table_view.setColumnWidth(InventoryTableModel.COL_ID, 52)
        header.setSectionResizeMode(InventoryTableModel.COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(InventoryTableModel.COL_LOCATION, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(InventoryTableModel.COL_QUANTITIES, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(InventoryTableModel.COL_SKT, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(InventoryTableModel.COL_NOTES, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(InventoryTableModel.COL_ACTIONS, QHeaderView.ResizeMode.Fixed)
        self.table_view.setColumnWidth(InventoryTableModel.COL_ACTIONS, 228)
        self.table_view.sortByColumn(InventoryTableModel.COL_NAME, Qt.SortOrder.AscendingOrder)

        # Tasarlanmış Boş Durum (Empty State) ekranı
        self.empty_state_widget = QWidget(table_card)
        empty_layout = QVBoxLayout(self.empty_state_widget)
        empty_layout.setContentsMargins(24, 36, 24, 36)
        empty_layout.setSpacing(10)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_icon_lbl = QLabel(self.empty_state_widget)
        self.empty_icon_lbl.setFixedSize(44, 44)
        self.empty_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_label = QLabel(self.empty_state_widget)
        self.empty_label.setProperty("role", "section-title")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_hint_lbl = QLabel(self.empty_state_widget)
        self.empty_hint_lbl.setProperty("role", "subtitle")
        self.empty_hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint_lbl.setWordWrap(True)
        self.empty_hint_lbl.setMaximumWidth(420)

        empty_btn_row = QHBoxLayout()
        empty_btn_row.setSpacing(10)
        empty_btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_add_btn = QPushButton(self.empty_state_widget)
        self.empty_add_btn.setProperty("variant", "primary")
        self.empty_add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_add_btn.clicked.connect(self.add_material_requested.emit)

        self.empty_clear_filter_btn = QPushButton(self.empty_state_widget)
        self.empty_clear_filter_btn.setProperty("variant", "secondary")
        self.empty_clear_filter_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_clear_filter_btn.clicked.connect(self.clear_filters)

        empty_btn_row.addWidget(self.empty_add_btn)
        empty_btn_row.addWidget(self.empty_clear_filter_btn)

        empty_layout.addWidget(self.empty_icon_lbl, 0, Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_label, 0, Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_hint_lbl, 0, Qt.AlignmentFlag.AlignCenter)
        empty_layout.addSpacing(4)
        empty_layout.addLayout(empty_btn_row)

        self.content_stack = QStackedWidget(table_card)
        self.content_stack.addWidget(self.table_view)
        self.content_stack.addWidget(self.empty_state_widget)
        tc_layout.addWidget(self.content_stack, 1)

        outer.addWidget(table_card, 1)

        self.proxy_model.modelReset.connect(self._rebuild_action_widgets)
        self.proxy_model.layoutChanged.connect(self._rebuild_action_widgets)
        self.proxy_model.rowsInserted.connect(self._rebuild_action_widgets)
        self.proxy_model.rowsRemoved.connect(self._rebuild_action_widgets)

        self._populate_location_filter([])
        self.retranslate_ui()

    def _create_stat_card(self) -> tuple[QFrame, QLabel, QLabel]:
        card = QFrame(self)
        card.setProperty("role", "stat-card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 11, 16, 11)
        layout.setSpacing(2)

        title_lbl = QLabel(card)
        title_lbl.setProperty("role", "stat-label")

        value_lbl = QLabel("0", card)
        value_lbl.setProperty("role", "stat-value")

        layout.addWidget(title_lbl)
        layout.addWidget(value_lbl)
        return card, title_lbl, value_lbl

    def focus_search(self) -> None:
        """Arama kutusuna odaklanır ve mevcut metni seçer."""
        self.search_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search_input.selectAll()

    def is_filter_active(self) -> bool:
        """Arama kutusu veya konum filtresinin aktif olup olmadığını döndürür."""
        has_search = bool(self.search_input.text().strip())
        loc_key = str(self.location_combo.currentData() or InventoryFilterProxyModel.ALL_LOCATIONS)
        has_loc = loc_key != InventoryFilterProxyModel.ALL_LOCATIONS
        return has_search or has_loc

    def clear_filters(self) -> None:
        """Arama metnini ve konum filtresini tek adımda sıfırlar."""
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)

        self.location_combo.blockSignals(True)
        self.location_combo.setCurrentIndex(0)
        self.location_combo.blockSignals(False)

        self.proxy_model.set_search_text("")
        self.proxy_model.set_location_filter(InventoryFilterProxyModel.ALL_LOCATIONS)
        self._rebuild_action_widgets()

    def _on_search_changed(self, text: str) -> None:
        self.proxy_model.set_search_text(text)
        self._rebuild_action_widgets()

    def _on_location_changed(self) -> None:
        key = str(self.location_combo.currentData() or InventoryFilterProxyModel.ALL_LOCATIONS)
        self.proxy_model.set_location_filter(key)
        self._rebuild_action_widgets()

    def eventFilter(self, watched: Any, event: QEvent) -> bool:
        if watched is self.table_view.viewport() and event.type() == QEvent.Type.MouseButtonDblClick:
            if event.button() == Qt.MouseButton.LeftButton:
                idx = self.table_view.indexAt(event.position().toPoint())
                if idx.isValid() and idx.column() != InventoryTableModel.COL_ACTIONS:
                    self._on_row_double_clicked(idx)
                    return True
        return super().eventFilter(watched, event)

    def _on_row_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        material = self.proxy_model.data(
            self.proxy_model.index(index.row(), 0),
            RAW_MATERIAL_ROLE,
        )
        if isinstance(material, dict):
            self.open_edit_dialog(dict(material))

    def _populate_location_filter(self, locations: list[str]) -> None:
        current_key = str(
            self.location_combo.currentData() or InventoryFilterProxyModel.ALL_LOCATIONS
        )
        self._locations = list(locations)
        self.location_combo.blockSignals(True)
        self.location_combo.clear()
        self.location_combo.addItem(
            dil("Tümü", "All"),
            InventoryFilterProxyModel.ALL_LOCATIONS,
        )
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

        selected_key = str(
            self.location_combo.currentData() or InventoryFilterProxyModel.ALL_LOCATIONS
        )
        self.proxy_model.set_location_filter(selected_key)

    def _clear_action_widgets(self) -> None:
        """Tablodaki tüm mevcut setIndexWidget referanslarını ve alt widget'ları tamamen temizler."""
        row_count = self.proxy_model.rowCount()
        for row in range(row_count):
            idx = self.proxy_model.index(row, InventoryTableModel.COL_ACTIONS)
            existing = self.table_view.indexWidget(idx)
            if existing is not None:
                self.table_view.setIndexWidget(idx, None)
                existing.hide()
                existing.setParent(None)
                existing.deleteLater()

        for widget in self._action_widgets:
            if isValid(widget):
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._action_widgets.clear()

    def _update_summary_and_empty_state(self) -> None:
        total_count = self.table_model.rowCount()
        shown_count = self.proxy_model.rowCount()
        loc_count = len({str(loc).strip() for loc in self._locations if str(loc).strip()})

        self.stat_total_value.setText(str(total_count))
        self.stat_locations_value.setText(str(loc_count))
        self.stat_shown_value.setText(str(shown_count))

        filter_active = self.is_filter_active()
        self.clear_filter_btn.setVisible(filter_active)

        s = get_surface_tokens()
        if shown_count > 0:
            self.content_stack.setCurrentWidget(self.table_view)
            self.empty_label.setVisible(False)
            return

        self.content_stack.setCurrentWidget(self.empty_state_widget)
        self.empty_label.setVisible(True)
        if total_count == 0:
            self.empty_icon_lbl.setPixmap(render_svg_pixmap("inventory", s["text_muted"], 40))
            self.empty_label.setText(dil("Henüz malzeme eklenmedi", "No materials added yet"))
            self.empty_hint_lbl.setText(
                dil(
                    "Laboratuvar stoklarınızı takip etmek için ilk malzemeyi ekleyerek başlayın.",
                    "Start tracking your lab stock by adding your first material.",
                )
            )
            self.empty_add_btn.setVisible(True)
            self.empty_clear_filter_btn.setVisible(False)
        else:
            self.empty_icon_lbl.setPixmap(render_svg_pixmap("search", s["text_muted"], 40))
            self.empty_label.setText(dil("Eşleşen kayıt bulunamadı", "No matching records found"))
            self.empty_hint_lbl.setText(
                dil(
                    "Arama terimini veya konum filtresini değiştirip tekrar deneyin.",
                    "Try adjusting your search query or location filter.",
                )
            )
            self.empty_add_btn.setVisible(False)
            self.empty_clear_filter_btn.setVisible(True)

    def _rebuild_action_widgets(self, *_args: Any) -> None:
        self._clear_action_widgets()
        self._update_summary_and_empty_state()

        row_count = self.proxy_model.rowCount()
        if row_count == 0:
            return

        s = get_surface_tokens()
        viewport = self.table_view.viewport()

        for row in range(row_count):
            proxy_idx = self.proxy_model.index(row, InventoryTableModel.COL_ACTIONS)
            material = self.proxy_model.data(
                self.proxy_model.index(row, 0),
                RAW_MATERIAL_ROLE,
            )
            if not isinstance(material, dict):
                continue

            cell = QWidget(viewport)
            cell.setObjectName("ActionCellWidget")
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(4, 4, 4, 4)
            cell_layout.setSpacing(4)

            notlar = str(material.get("notlar") or "").strip()
            if notlar:
                notes_btn = GhostActionButton(
                    "note",
                    dil("Not", "Note"),
                    s["text_secondary"],
                    s["text_primary"],
                    cell,
                )
                notes_btn.setProperty("variant", "ghost")
                notes_btn.setProperty("compact", "true")
                notes_btn.setToolTip(dil("Notları Görüntüle", "View Notes"))
                notes_btn.clicked.connect(
                    lambda _checked=False, mat=dict(material): self.open_notes_dialog(mat)
                )
                cell_layout.addWidget(notes_btn)

            edit_btn = GhostActionButton(
                "edit",
                dil("Düzenle", "Edit"),
                s["text_secondary"],
                s["text_primary"],
                cell,
            )
            edit_btn.setProperty("variant", "ghost")
            edit_btn.setProperty("compact", "true")
            edit_btn.clicked.connect(
                lambda _checked=False, mat=dict(material): self.open_edit_dialog(mat)
            )

            delete_btn = GhostActionButton(
                "delete",
                dil("Sil", "Delete"),
                s["text_secondary"],
                s["ghost_danger_hover_text"],
                cell,
            )
            delete_btn.setProperty("variant", "ghost-danger")
            delete_btn.setProperty("compact", "true")
            delete_btn.clicked.connect(
                lambda _checked=False, mat=dict(material): self.delete_material(mat)
            )

            cell_layout.addWidget(edit_btn)
            cell_layout.addWidget(delete_btn)
            cell_layout.addStretch(1)
            self._action_widgets.append(cell)
            self.table_view.setIndexWidget(proxy_idx, cell)

    def refresh_data(self, on_done: Callable[[], None] | None = None) -> None:
        """Malzeme ve konum listesini arka planda yeniler."""

        def _fetch() -> dict[str, Any]:
            return {
                "materials": self.db.malzeme_listele(),
                "locations": [k["ad"] for k in self.db.konum_listele()],
            }

        def _on_ok(res: Any) -> None:
            if not isValid(self):
                return
            data = res if isinstance(res, dict) else {}
            self._populate_location_filter(data.get("locations", []))
            self.table_model.set_materials(data.get("materials", []))
            self._rebuild_action_widgets()
            if on_done is not None:
                on_done()

        self.run_task(_fetch, on_success=_on_ok)

    def open_notes_dialog(self, material: dict[str, Any]) -> None:
        dlg = NotesViewDialog(
            self,
            material_name=str(material.get("isim", "")),
            notes=str(material.get("notlar") or ""),
        )
        dlg.exec()

    def open_edit_dialog(self, material: dict[str, Any]) -> None:
        dlg = MaterialEditDialog(
            self,
            material=material,
            locations=self._locations,
            toast_fn=self.notify,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        updated = dlg.get_updated_data()
        if updated is not None:
            self.save_material_update(updated)

    def save_material_update(self, updated: dict[str, Any]) -> None:
        """Düzenlenen malzeme verisini DbWorker ile veritabanına kaydeder."""

        def _on_ok(_res: Any) -> None:
            if not isValid(self):
                return
            self.notify(
                dil("Malzeme güncellendi.", "Material updated."),
                "success",
            )
            self.refresh_data()
            self.inventory_changed.emit()

        self.run_task(
            self.db.malzeme_guncelle,
            int(updated["id"]),
            updated["isim"],
            updated["miktarlar"],
            konum=updated.get("konum", "Yer Belirtilmiyor"),
            notlar=updated.get("notlar", ""),
            son_kullanma_tarihi=updated.get("son_kullanma_tarihi"),
            kullanici=self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def delete_material(self, material: dict[str, Any]) -> None:
        """Onay aldıktan sonra malzemeyi DbWorker ile siler."""
        isim = str(material.get("isim", ""))
        confirmed = self._confirm_fn(
            self,
            dil("Malzemeyi Sil", "Delete Material"),
            dil(
                f"'{isim}' kalıcı olarak silinecek. Onaylıyor musunuz?",
                f"'{isim}' will be deleted. Do you confirm?",
            ),
            confirm_text=dil("Evet, Sil", "Yes, Delete"),
            cancel_text=dil("İptal", "Cancel"),
            danger=True,
        )
        if not confirmed:
            return

        def _on_ok(_res: Any) -> None:
            if not isValid(self):
                return
            self.notify(
                dil(f"'{isim}' silindi.", f"'{isim}' deleted."),
                "info",
            )
            self.refresh_data()
            self.inventory_changed.emit()

        self.run_task(
            self.db.malzeme_sil,
            int(material["id"]),
            kullanici=self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def export_csv(self) -> None:
        """Envanteri seçilen CSV dosyasına DbWorker ile aktarır."""
        bugun = datetime.datetime.now().strftime("%Y_%m_%d")
        path = self._save_file_fn(
            self,
            dil("Excel (CSV) Kaydet", "Save Excel (CSV)"),
            f"lab_envanter_{bugun}.csv",
            "CSV Files (*.csv)",
        )
        if not path:
            return

        def _on_ok(_saved_path: Any) -> None:
            if not isValid(self):
                return
            self.notify(
                dil("Excel (CSV) dosyası kaydedildi.", "Excel (CSV) file saved."),
                "success",
            )

        self.run_task(self.db.csv_disa_aktar, path, on_success=_on_ok)

    def refresh_icons(self) -> None:
        """Arama, dışa aktarma, filtre temizleme ve boş durum ikonlarını temaya göre günceller."""
        s = get_surface_tokens()
        self._search_action.setIcon(get_icon("search", s["text_muted"], 15))
        self.clear_filter_btn.setIcon(get_icon("filter_clear", s["text_primary"], 15))
        self.clear_filter_btn.setIconSize(QSize(15, 15))
        self.export_csv_btn.setIcon(get_icon("export", "#FFFFFF", 16))
        self.export_csv_btn.setIconSize(QSize(16, 16))
        self.empty_add_btn.setIcon(get_icon("add_material", "#FFFFFF", 16))
        self.empty_add_btn.setIconSize(QSize(16, 16))
        self.empty_clear_filter_btn.setIcon(get_icon("filter_clear", s["text_primary"], 16))
        self.empty_clear_filter_btn.setIconSize(QSize(16, 16))

    def on_theme_changed(self) -> None:
        """Tema değişiminde ikonları, model renklerini ve tablo hücre widget'larını yeniler."""
        self.refresh_icons()
        self.table_model.notify_language_changed()
        self._rebuild_action_widgets()
        self.table_view.viewport().update()

    def retranslate_ui(self) -> None:
        """Arama metni ve filtre seçimini koruyarak metinleri günceller."""
        self.stat_total_label.setText(dil("Toplam Malzeme", "Total Materials"))
        self.stat_locations_label.setText(dil("Konum Sayısı", "Locations"))
        self.stat_shown_label.setText(dil("Gösterilen Kayıt", "Shown Records"))

        self.search_input.setPlaceholderText(t("arama_label"))
        self.clear_filter_btn.setText(dil("Filtreyi Temizle", "Clear Filter"))
        self.export_csv_btn.setText(dil("Excel (CSV) İndir", "Export Excel (CSV)"))
        self.empty_add_btn.setText(dil("İlk Malzemeyi Ekle", "Add First Material"))
        self.empty_clear_filter_btn.setText(dil("Filtreyi Temizle", "Clear Filter"))

        self._populate_location_filter(self._locations)
        self.table_model.notify_language_changed()
        self.refresh_icons()
        self._rebuild_action_widgets()
