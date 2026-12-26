"""Kullanıcı seçimi, yeni kullanıcı ekleme ve onaylı silme ekranı."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.config import AKTIF_TEMA, dil
from src.ui.components import confirm_dialog
from src.ui.icons import get_icon
from src.ui.styles import get_surface_tokens


class UserPage(QWidget):
    """Aktif kullanıcı seçimi ve kullanıcı yönetimi ekranı."""

    user_selected = Signal(str)
    add_user_requested = Signal(str)
    delete_user_requested = Signal(str)
    disconnect_requested = Signal()
    toast_requested = Signal(str, str)
    language_toggle_requested = Signal()
    theme_toggle_requested = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        confirm_fn: Callable[..., bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self._confirm_fn = confirm_fn or confirm_dialog
        self._users: list[dict[str, Any]] = []
        self._busy = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 28)
        outer.setSpacing(16)

        # Sağ üst hızlı dil ve tema butonları
        top_bar = QHBoxLayout()
        top_bar.addStretch(1)

        self.lang_btn = QPushButton(self)
        self.lang_btn.setProperty("variant", "secondary")
        self.lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_btn.clicked.connect(self.language_toggle_requested.emit)

        self.theme_btn = QPushButton(self)
        self.theme_btn.setProperty("variant", "secondary")
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.clicked.connect(self.theme_toggle_requested.emit)

        top_bar.addWidget(self.lang_btn)
        top_bar.addWidget(self.theme_btn)
        outer.addLayout(top_bar)

        outer.addStretch(1)

        card_row = QHBoxLayout()
        card_row.addStretch(1)

        self.card = QFrame(self)
        self.card.setProperty("role", "card")
        self.card.setMinimumWidth(440)
        self.card.setMaximumWidth(540)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(30, 28, 30, 28)
        card_layout.setSpacing(14)

        self.title_lbl = QLabel(self.card)
        self.title_lbl.setProperty("role", "title")
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.title_lbl)

        self.subtitle_lbl = QLabel(self.card)
        self.subtitle_lbl.setProperty("role", "subtitle")
        self.subtitle_lbl.setWordWrap(True)
        self.subtitle_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.subtitle_lbl)

        # Yeni kullanıcı ekleme satırı
        add_row = QHBoxLayout()
        add_row.setSpacing(8)

        self.new_user_input = QLineEdit(self.card)
        self.new_user_input.returnPressed.connect(self._handle_add_user)

        self.add_user_btn = QPushButton(self.card)
        self.add_user_btn.setProperty("variant", "success")
        self.add_user_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_user_btn.clicked.connect(self._handle_add_user)

        add_row.addWidget(self.new_user_input, 1)
        add_row.addWidget(self.add_user_btn)
        card_layout.addLayout(add_row)

        divider_top = QFrame(self.card)
        divider_top.setObjectName("Divider")
        card_layout.addWidget(divider_top)

        # Kaydırılabilir kullanıcı listesi
        self.scroll_area = QScrollArea(self.card)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setMinimumHeight(210)
        self.scroll_area.setMaximumHeight(280)

        self.list_container = QWidget()
        self.list_container.setObjectName("ScrollContent")
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(2, 4, 2, 4)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)

        self.scroll_area.setWidget(self.list_container)
        card_layout.addWidget(self.scroll_area)

        divider_bottom = QFrame(self.card)
        divider_bottom.setObjectName("Divider")
        card_layout.addWidget(divider_bottom)

        self.disconnect_btn = QPushButton(self.card)
        self.disconnect_btn.setProperty("variant", "danger")
        self.disconnect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.disconnect_btn.clicked.connect(self._handle_disconnect)
        card_layout.addWidget(self.disconnect_btn)

        card_row.addWidget(self.card, 100)
        card_row.addStretch(1)
        outer.addLayout(card_row)

        outer.addStretch(1)
        self.retranslate_ui()

    def set_users(self, users: list[dict[str, Any]]) -> None:
        """Kullanıcı kart/buton listesini günceller."""
        self._users = list(users or [])
        self._rebuild_list()

    def set_busy(self, busy: bool) -> None:
        """Arka plan kullanıcı işlemi sırasında kontrolleri kilitler/açar."""
        self._busy = bool(busy)
        self.new_user_input.setEnabled(not self._busy)
        self.add_user_btn.setEnabled(not self._busy)
        self.disconnect_btn.setEnabled(not self._busy)
        for btn in self.list_container.findChildren(QPushButton):
            btn.setEnabled(not self._busy)

    def clear_new_user_input(self) -> None:
        """Yeni kullanıcı giriş kutusunu temizler."""
        self.new_user_input.clear()

    def _clear_list_widgets(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _rebuild_list(self) -> None:
        self._clear_list_widgets()
        if not self._users:
            empty_lbl = QLabel(
                dil(
                    "Henüz kayıtlı kullanıcı yok. Yukarıdan yeni bir kullanıcı ekleyin.",
                    "No users registered yet. Add a new user above.",
                ),
                self.list_container,
            )
            empty_lbl.setProperty("role", "muted")
            empty_lbl.setWordWrap(True)
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.list_layout.addWidget(empty_lbl)
            self.list_layout.addStretch(1)
            return

        for user in self._users:
            ad = str(user.get("ad", "")).strip()
            if not ad:
                continue

            row_frame = QFrame(self.list_container)
            row_frame.setProperty("role", "subcard")
            row_layout = QHBoxLayout(row_frame)
            row_layout.setContentsMargins(10, 8, 10, 8)
            row_layout.setSpacing(8)

            select_btn = QPushButton(ad, row_frame)
            select_btn.setProperty("variant", "primary")
            select_btn.setIcon(get_icon("user", "#FFFFFF", 16))
            select_btn.setIconSize(QSize(16, 16))
            select_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            select_btn.setEnabled(not self._busy)
            select_btn.clicked.connect(
                lambda _checked=False, name=ad: self.user_selected.emit(name)
            )

            delete_btn = QPushButton(dil("Sil", "Delete"), row_frame)
            delete_btn.setProperty("variant", "danger")
            delete_btn.setIcon(get_icon("delete", "#FFFFFF", 15))
            delete_btn.setIconSize(QSize(15, 15))
            delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            delete_btn.setEnabled(not self._busy)
            delete_btn.clicked.connect(
                lambda _checked=False, name=ad: self._handle_delete_user(name)
            )

            row_layout.addWidget(select_btn, 1)
            row_layout.addWidget(delete_btn)
            self.list_layout.addWidget(row_frame)

        self.list_layout.addStretch(1)

    def _handle_add_user(self) -> None:
        if self._busy:
            return
        temiz_ad = self.new_user_input.text().strip()
        if not temiz_ad:
            self.toast_requested.emit(
                dil("Kullanıcı adı boş olamaz.", "User name cannot be empty."),
                "error",
            )
            return
        self.add_user_requested.emit(temiz_ad)

    def _handle_delete_user(self, ad: str) -> None:
        if self._busy:
            return
        confirmed = self._confirm_fn(
            self,
            dil("Kullanıcıyı Sil", "Delete User"),
            dil(
                f"'{ad}' kullanıcısı silinecek. Onaylıyor musunuz?",
                f"User '{ad}' will be deleted. Do you confirm?",
            ),
            confirm_text=dil("Evet, Sil", "Yes, Delete"),
            cancel_text=dil("İptal", "Cancel"),
            danger=True,
        )
        if confirmed:
            self.delete_user_requested.emit(ad)

    def _handle_disconnect(self) -> None:
        if self._busy:
            return
        confirmed = self._confirm_fn(
            self,
            dil("Bulut Bağlantısını Kes", "Disconnect Cloud"),
            dil(
                "Bulut veritabanı bağlantısını kesmek üzeresiniz.\n\n"
                "DİKKAT: Bağlantı linkinizi kaybetmeniz durumunda verilerinize tekrar ulaşamazsınız. "
                "Çıkış yapmadan önce linkinizi güvenli bir yere kaydettiğinizden emin olun.\n\n"
                "Onaylıyor musunuz?",
                "You are about to disconnect from the cloud database.\n\n"
                "WARNING: If you lose your connection link, you cannot access your data again. "
                "Make sure your link is saved in a safe place before disconnecting.\n\n"
                "Do you confirm?",
            ),
            confirm_text=dil("Evet, Bağlantıyı Kes", "Yes, Disconnect"),
            cancel_text=dil("İptal", "Cancel"),
            danger=True,
        )
        if confirmed:
            self.disconnect_requested.emit()

    def refresh_icons(self) -> None:
        """Sayfa buton ikonlarını aktif temaya göre günceller."""
        s = get_surface_tokens()
        self.lang_btn.setIcon(get_icon("language", s["text_primary"], 16))
        self.lang_btn.setIconSize(QSize(16, 16))
        theme_icon = "moon" if AKTIF_TEMA == "dark" else "sun"
        self.theme_btn.setIcon(get_icon(theme_icon, s["text_primary"], 16))
        self.theme_btn.setIconSize(QSize(16, 16))
        self.disconnect_btn.setIcon(get_icon("disconnect", "#FFFFFF", 16))
        self.disconnect_btn.setIconSize(QSize(16, 16))

    def on_theme_changed(self) -> None:
        self.refresh_icons()

    def retranslate_ui(self) -> None:
        """Tüm metinleri aktif TR/EN diline göre günceller."""
        self.lang_btn.setText(dil("TR / EN", "EN / TR"))
        self.theme_btn.setText(dil("Tema", "Theme"))
        self.title_lbl.setText(dil("Kim Giriş Yapıyor?", "Who is Logging In?"))
        self.subtitle_lbl.setText(
            dil(
                "İşlem geçmişinin kimin tarafından yapıldığını izlemek için kullanıcı seçin veya ekleyin.",
                "Select or add a user to track who performs inventory actions.",
            )
        )
        self.new_user_input.setPlaceholderText(
            dil("Yeni kullanıcı adı...", "New user name...")
        )
        self.add_user_btn.setText(dil("Ekle", "Add"))
        self.disconnect_btn.setText(
            dil("Bulut Bağlantısını Kes", "Disconnect Cloud")
        )
        self.refresh_icons()
        self._rebuild_list()
