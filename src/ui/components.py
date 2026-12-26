"""Ortak native Qt arayüz bileşenleri: ToastNotification, ConfirmDialog, pano ve dosya yardımcıları."""

from __future__ import annotations

from PySide6.QtCore import (
    QDate,
    QEasingCurve,
    QPropertyAnimation,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.config import BIRIMLER, dil, t


class ToastNotification(QFrame):
    """Pencere içinde sağ altta beliren, tıklamayı engellemeyen native Qt bildirim bileşeni."""

    _LEVEL_ICONS = {
        "success": "✓",
        "error": "!",
        "info": "i",
    }

    def __init__(
        self,
        parent: QWidget,
        message: str,
        level: str = "info",
        duration_ms: int = 3200,
    ) -> None:
        super().__init__(parent)
        normalized_level = level if level in ("success", "error", "info") else "info"
        self.message = message
        self.level = normalized_level
        self.duration_ms = max(600, int(duration_ms))

        self.setObjectName("ToastNotification")
        self.setProperty("level", normalized_level)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 16, 12)
        layout.setSpacing(10)

        self.icon_label = QLabel(self._LEVEL_ICONS[normalized_level], self)
        self.icon_label.setObjectName("ToastIcon")
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setFixedSize(22, 22)
        icon_bg = {
            "success": "#10B981",
            "error": "#EF4444",
            "info": "#3B82F6",
        }[normalized_level]
        self.icon_label.setStyleSheet(
            f"background-color: {icon_bg}; color: #FFFFFF; "
            "border-radius: 11px; font-weight: 700; font-size: 12px;"
        )

        self.label = QLabel(message, self)
        self.label.setObjectName("ToastMessage")
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(380)

        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.label, 1)

        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity_effect)

        self._fade_in = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        self._fade_in.setDuration(180)
        self._fade_in.setStartValue(0.0)
        self._fade_in.setEndValue(1.0)
        self._fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._fade_out = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        self._fade_out.setDuration(240)
        self._fade_out.setStartValue(1.0)
        self._fade_out.setEndValue(0.0)
        self._fade_out.setEasingCurve(QEasingCurve.Type.InCubic)
        self._fade_out.finished.connect(self.close)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.start_fade_out)

        self.style().unpolish(self)
        self.style().polish(self)

    def reposition(self) -> None:
        """Bildirimi üst pencerenin sağ alt köşesine hizalar."""
        parent = self.parentWidget()
        if parent is None:
            return
        self.adjustSize()
        margin = 24
        max_w = max(240, parent.width() - margin * 2)
        if self.width() > max_w:
            self.setFixedWidth(max_w)
            self.adjustSize()
        x = max(margin, parent.width() - self.width() - margin)
        y = max(margin, parent.height() - self.height() - margin)
        self.move(x, y)

    def show_toast(self) -> None:
        """Bildirimi görünür kılar ve otomatik kapanma sayacını başlatır."""
        self.reposition()
        self.show()
        self.raise_()
        self._fade_out.stop()
        self._fade_in.stop()
        self._fade_in.start()
        self._hide_timer.start(self.duration_ms)

    def start_fade_out(self) -> None:
        """Bildirimi yumuşakça gizleyip kapatır."""
        self._hide_timer.stop()
        self._fade_in.stop()
        if not self.isVisible():
            self.close()
            return
        self._fade_out.start()


def show_toast(
    parent: QWidget,
    message: str,
    level: str = "info",
    duration_ms: int = 3200,
) -> ToastNotification:
    """Hedef pencere üzerinde önceki toast'ı temizleyerek yeni bildirim gösterir."""
    existing = getattr(parent, "_active_toast", None)
    if isinstance(existing, ToastNotification):
        try:
            existing._hide_timer.stop()
            existing.close()
        except RuntimeError:
            pass

    toast = ToastNotification(parent, message=message, level=level, duration_ms=duration_ms)
    setattr(parent, "_active_toast", toast)
    setattr(parent, "last_toast", toast)
    toast.show_toast()
    return toast


class ConfirmDialog(QDialog):
    """Kritik işlemler (silme, bağlantıyı kesme) için temiz Qt onay diyaloğu."""

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        confirm_text: str | None = None,
        cancel_text: str | None = None,
        danger: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setMaximumWidth(540)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(14)

        title_lbl = QLabel(title, self)
        title_lbl.setProperty("role", "section-title")
        if danger:
            title_lbl.setStyleSheet("color: #EF4444; font-size: 16px; font-weight: 700;")
        root.addWidget(title_lbl)

        msg_lbl = QLabel(message, self)
        msg_lbl.setWordWrap(True)
        msg_lbl.setProperty("role", "subtitle")
        root.addWidget(msg_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        self.cancel_btn = QPushButton(
            cancel_text or dil("İptal", "Cancel"),
            self,
        )
        self.cancel_btn.setProperty("variant", "secondary")
        self.cancel_btn.clicked.connect(self.reject)

        self.confirm_btn = QPushButton(
            confirm_text or dil("Onayla", "Confirm"),
            self,
        )
        self.confirm_btn.setProperty("variant", "danger" if danger else "primary")
        self.confirm_btn.clicked.connect(self.accept)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.confirm_btn)
        root.addLayout(btn_row)


def confirm_dialog(
    parent: QWidget | None,
    title: str,
    message: str,
    *,
    confirm_text: str | None = None,
    cancel_text: str | None = None,
    danger: bool = False,
) -> bool:
    """Kullanıcıdan onay alır; onaylanırsa True, iptal edilirse False döndürür."""
    dlg = ConfirmDialog(
        parent=parent,
        title=title,
        message=message,
        confirm_text=confirm_text,
        cancel_text=cancel_text,
        danger=danger,
    )
    return dlg.exec() == QDialog.DialogCode.Accepted


def copy_to_clipboard(text: str) -> bool:
    """Metni QApplication.clipboard() aracılığıyla sistem panosuna kopyalar."""
    clipboard = QApplication.clipboard()
    if clipboard is None:
        return False
    clipboard.setText(str(text))
    return True


def choose_save_file(
    parent: QWidget | None,
    title: str,
    default_name: str = "",
    file_filter: str = "All Files (*)",
) -> str:
    """Kaydedilecek dosya yolunu QFileDialog ile seçer."""
    path, _ = QFileDialog.getSaveFileName(parent, title, default_name, file_filter)
    return path or ""


def choose_open_file(
    parent: QWidget | None,
    title: str,
    file_filter: str = "All Files (*)",
) -> str:
    """Açılacak dosya yolunu QFileDialog ile seçer."""
    path, _ = QFileDialog.getOpenFileName(parent, title, "", file_filter)
    return path or ""


class OptionalSktWidget(QWidget):
    """Checkbox ile açılıp kapanabilen opsiyonel Son Kullanma Tarihi (YYYY-MM-DD) seçici."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.checkbox = QCheckBox(self)
        self.checkbox.setChecked(False)
        self.checkbox.toggled.connect(self._on_toggled)

        self.date_edit = QDateEdit(self)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setEnabled(False)

        layout.addWidget(self.checkbox)
        layout.addWidget(self.date_edit, 1)
        self.retranslate_ui()

    def _on_toggled(self, checked: bool) -> None:
        self.date_edit.setEnabled(bool(checked))

    def get_skt(self) -> str | None:
        """Seçiliyse 'YYYY-MM-DD', kapalıysa None döndürür."""
        if not self.checkbox.isChecked():
            return None
        return self.date_edit.date().toString("yyyy-MM-dd")

    def set_skt(self, skt: str | None) -> None:
        """SKT değerini (YYYY-MM-DD veya None) bileşene yükler."""
        temiz = str(skt or "").strip()
        if not temiz:
            self.reset()
            return
        parsed = QDate.fromString(temiz, "yyyy-MM-dd")
        if not parsed.isValid():
            parsed = QDate.fromString(temiz, "dd.MM.yyyy")
        if parsed.isValid():
            self.checkbox.setChecked(True)
            self.date_edit.setDate(parsed)
            self.date_edit.setEnabled(True)
        else:
            self.reset()

    def reset(self) -> None:
        """Seçimi varsayılan boş/kapalı duruma döndürür."""
        self.checkbox.setChecked(False)
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setEnabled(False)

    def retranslate_ui(self) -> None:
        """Etiketi aktif dile göre günceller."""
        self.checkbox.setText(t("skt_opsiyonel"))


class QuantityRowsEditor(QWidget):
    """En fazla 5 adet dinamik miktar + birim satırı yöneten ortak editör."""

    MAX_ROWS = 5
    rows_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[QWidget, QLineEdit, QComboBox, QPushButton]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(8)

        self.title_lbl = QLabel(self)
        self.title_lbl.setProperty("role", "section-title")
        header.addWidget(self.title_lbl)
        header.addStretch(1)

        self.add_btn = QPushButton(self)
        self.add_btn.setProperty("variant", "secondary")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.clicked.connect(lambda: self.add_row())
        header.addWidget(self.add_btn)
        root.addLayout(header)

        self.rows_layout = QVBoxLayout()
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(8)
        root.addLayout(self.rows_layout)

        self.reset()
        self.retranslate_ui()

    def row_count(self) -> int:
        """Mevcut satır sayısını döndürür."""
        return len(self._rows)

    def add_row(self, deger: str = "", birim: str = "Adet") -> bool:
        """Yeni miktar+birim satırı ekler (en fazla MAX_ROWS)."""
        if len(self._rows) >= self.MAX_ROWS:
            return False

        row_widget = QWidget(self)
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)

        qty_input = QLineEdit(deger, row_widget)
        qty_input.setPlaceholderText(dil("Miktar", "Quantity"))

        unit_combo = QComboBox(row_widget)
        for item in BIRIMLER:
            unit_combo.addItem(item, item)
        idx = unit_combo.findData(birim)
        if idx >= 0:
            unit_combo.setCurrentIndex(idx)

        remove_btn = QPushButton("×", row_widget)
        remove_btn.setProperty("variant", "danger")
        remove_btn.setProperty("compact", "icon")
        remove_btn.setFixedSize(36, 36)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.clicked.connect(
            lambda _checked=False, w=row_widget: self.remove_row(w)
        )

        row_layout.addWidget(qty_input, 2)
        row_layout.addWidget(unit_combo, 1)
        row_layout.addWidget(remove_btn)

        self._rows.append((row_widget, qty_input, unit_combo, remove_btn))
        self.rows_layout.addWidget(row_widget)
        self._sync_controls()
        self.rows_changed.emit()
        return True

    def remove_row(self, row_widget: QWidget) -> bool:
        """En az 1 satır kalacak şekilde belirtilen satırı kaldırır."""
        if len(self._rows) <= 1:
            return False
        for idx, (w, _q, _u, _b) in enumerate(self._rows):
            if w is row_widget:
                self._rows.pop(idx)
                self.rows_layout.removeWidget(w)
                w.hide()
                w.setParent(None)
                w.deleteLater()
                self._sync_controls()
                self.rows_changed.emit()
                return True
        return False

    def _sync_controls(self) -> None:
        can_add = len(self._rows) < self.MAX_ROWS
        self.add_btn.setEnabled(can_add)
        show_remove = len(self._rows) > 1
        for _w, _q, _u, btn in self._rows:
            btn.setVisible(show_remove)
            btn.setEnabled(show_remove)

    def get_quantities(self) -> list[dict[str, str]]:
        """Dolu olan miktar+birim satırlarını sözlük listesi olarak döndürür."""
        sonuc: list[dict[str, str]] = []
        for _w, qty_input, unit_combo, _b in self._rows:
            deger = qty_input.text().strip()
            if deger:
                birim = str(unit_combo.currentData() or unit_combo.currentText() or "Adet")
                sonuc.append({"deger": deger, "birim": birim})
        return sonuc

    def set_quantities(self, miktarlar: list[dict[str, str]] | None) -> None:
        """Verilen miktar listesini editöre yükler."""
        for w, _q, _u, _b in list(self._rows):
            self.rows_layout.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._rows.clear()

        items = list(miktarlar or [])[: self.MAX_ROWS]
        if not items:
            self.add_row()
            return
        for item in items:
            self.add_row(
                str(item.get("deger", "")),
                str(item.get("birim", "Adet")),
            )

    def reset(self) -> None:
        """Editörü tek boş satıra sıfırlar."""
        self.set_quantities([])

    def retranslate_ui(self) -> None:
        """Başlık, buton ve yer tutucuları aktif dile göre günceller."""
        self.title_lbl.setText(dil("Miktar ve Birimler", "Quantities & Units"))
        self.add_btn.setText(dil("+ Miktar Ekle", "+ Add Quantity"))
        for _w, qty_input, _u, btn in self._rows:
            qty_input.setPlaceholderText(dil("Miktar", "Quantity"))
            btn.setToolTip(dil("Satırı Sil", "Remove Row"))
