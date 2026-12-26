"""Bulut PostgreSQL veritabanı bağlantı ekranı."""

from __future__ import annotations

from PySide6.QtCore import QSize, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.config import AKTIF_TEMA, dil
from src.db import InvalidConnectionLinkError, clean_and_validate_link
from src.ui.icons import get_icon
from src.ui.styles import get_surface_tokens


class ConnectionPage(QWidget):
    """PostgreSQL bağlantı linki girişi ve Neon.tech hızlı başlangıç rehberi ekranı."""

    connect_requested = Signal(str)
    toast_requested = Signal(str, str)
    language_toggle_requested = Signal()
    theme_toggle_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self._is_connecting = False
        self._secret_visible = False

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

        # Ortalanmış ana kart
        card_row = QHBoxLayout()
        card_row.addStretch(1)

        self.card = QFrame(self)
        self.card.setProperty("role", "card")
        self.card.setMinimumWidth(440)
        self.card.setMaximumWidth(560)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(32, 30, 32, 30)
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

        # Neon.tech hızlı başlangıç rehberi
        self.guide_card = QFrame(self.card)
        self.guide_card.setProperty("role", "subcard")
        guide_layout = QVBoxLayout(self.guide_card)
        guide_layout.setContentsMargins(16, 14, 16, 14)
        guide_layout.setSpacing(10)

        self.guide_title_lbl = QLabel(self.guide_card)
        self.guide_title_lbl.setProperty("role", "section-title")
        guide_layout.addWidget(self.guide_title_lbl)

        self.neon_btn = QPushButton(self.guide_card)
        self.neon_btn.setProperty("variant", "secondary")
        self.neon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.neon_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://neon.tech/"))
        )
        guide_layout.addWidget(self.neon_btn)

        self.guide_steps_lbl = QLabel(self.guide_card)
        self.guide_steps_lbl.setProperty("role", "muted")
        self.guide_steps_lbl.setWordWrap(True)
        guide_layout.addWidget(self.guide_steps_lbl)

        card_layout.addWidget(self.guide_card)

        # Bağlantı linki girişi + gizle/göster butonu
        self.link_field_lbl = QLabel(self.card)
        self.link_field_lbl.setProperty("role", "section-title")
        card_layout.addWidget(self.link_field_lbl)

        link_row = QHBoxLayout()
        link_row.setSpacing(8)

        self.link_input = QLineEdit(self.card)
        self.link_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.link_input.returnPressed.connect(self.submit_connection)

        self.toggle_secret_btn = QPushButton(self.card)
        self.toggle_secret_btn.setProperty("variant", "secondary")
        self.toggle_secret_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_secret_btn.clicked.connect(self._toggle_secret_visibility)

        link_row.addWidget(self.link_input, 1)
        link_row.addWidget(self.toggle_secret_btn)
        card_layout.addLayout(link_row)

        self.warning_lbl = QLabel(self.card)
        self.warning_lbl.setProperty("role", "warning")
        self.warning_lbl.setWordWrap(True)
        card_layout.addWidget(self.warning_lbl)

        self.connect_btn = QPushButton(self.card)
        self.connect_btn.setProperty("variant", "primary")
        self.connect_btn.setMinimumHeight(44)
        self.connect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_btn.clicked.connect(self.submit_connection)
        card_layout.addWidget(self.connect_btn)

        card_row.addWidget(self.card, 100)
        card_row.addStretch(1)
        outer.addLayout(card_row)

        outer.addStretch(1)
        self.retranslate_ui()

    def _toggle_secret_visibility(self) -> None:
        self._secret_visible = not self._secret_visible
        mode = (
            QLineEdit.EchoMode.Normal
            if self._secret_visible
            else QLineEdit.EchoMode.Password
        )
        self.link_input.setEchoMode(mode)
        self._update_secret_button_text()

    def _update_secret_button_text(self) -> None:
        if self._secret_visible:
            self.toggle_secret_btn.setText(dil("Gizle", "Hide"))
        else:
            self.toggle_secret_btn.setText(dil("Göster", "Show"))

    def set_link(self, link: str) -> None:
        """Link alanına değer yazar."""
        self.link_input.setText(link or "")

    def set_connecting(self, connecting: bool) -> None:
        """Bağlantı denemesi sırasında giriş alanını ve butonu kilitler/açar."""
        self._is_connecting = bool(connecting)
        self.link_input.setEnabled(not self._is_connecting)
        self.connect_btn.setEnabled(not self._is_connecting)
        if self._is_connecting:
            self.connect_btn.setText(dil("Bağlanılıyor...", "Connecting..."))
        else:
            self.connect_btn.setText(dil("Bağlan", "Connect"))

    def submit_connection(self) -> None:
        """Linki doğrular; boş veya geçersizse toast uyarısı verir, geçerliyse sinyali tetikler."""
        if self._is_connecting:
            return
        raw = self.link_input.text().strip()
        if not raw:
            self.toast_requested.emit(
                dil(
                    "Lütfen PostgreSQL bağlantı linkini giriniz.",
                    "Please enter a PostgreSQL connection link.",
                ),
                "error",
            )
            return

        try:
            cleaned = clean_and_validate_link(raw)
        except InvalidConnectionLinkError as exc:
            self.toast_requested.emit(str(exc), "error")
            return

        self.link_input.setText(cleaned)
        self.set_connecting(True)
        self.connect_requested.emit(cleaned)

    def refresh_icons(self) -> None:
        """Üst çubuk buton ikonlarını aktif temaya göre günceller."""
        s = get_surface_tokens()
        self.lang_btn.setIcon(get_icon("language", s["text_primary"], 16))
        self.lang_btn.setIconSize(QSize(16, 16))
        theme_icon = "moon" if AKTIF_TEMA == "dark" else "sun"
        self.theme_btn.setIcon(get_icon(theme_icon, s["text_primary"], 16))
        self.theme_btn.setIconSize(QSize(16, 16))

    def on_theme_changed(self) -> None:
        self.refresh_icons()

    def retranslate_ui(self) -> None:
        """Tüm metinleri aktif TR/EN diline göre günceller."""
        self.lang_btn.setText(dil("TR / EN", "EN / TR"))
        self.theme_btn.setText(dil("Tema", "Theme"))
        self.refresh_icons()
        self.title_lbl.setText(
            dil("Bulut Veritabanına Bağlan", "Connect to Cloud Database")
        )
        self.subtitle_lbl.setText(
            dil(
                "Neon.tech veya standart bir PostgreSQL sunucu adresi (postgresql://) ile bağlanın.",
                "Connect using Neon.tech or any standard PostgreSQL server URL (postgresql://).",
            )
        )
        self.guide_title_lbl.setText(
            dil("Neon.tech Hızlı Başlangıç Rehberi", "Neon.tech Quick Start Guide")
        )
        self.neon_btn.setText(
            dil("Neon.tech Sayfasını Tarayıcıda Aç", "Open Neon.tech in Browser")
        )
        self.guide_steps_lbl.setText(
            dil(
                "1. Neon.tech hesabınızla giriş yapın.\n"
                "2. 'Create Project' ile yeni proje oluşturun (Region: Frankfurt önerilir).\n"
                "3. Neon panelinde sol üstteki 'Connect' butonuna tıklayıp 'postgresql://...' bağlantı adresini kopyalayın ve aşağıya yapıştırın.",
                "1. Sign in to your Neon.tech account.\n"
                "2. Create a project via 'Create Project' (Region: Frankfurt recommended).\n"
                "3. Click the 'Connect' button at the top-left of the Neon dashboard, copy the 'postgresql://...' connection string, and paste it below.",
            )
        )
        self.link_field_lbl.setText(
            dil("PostgreSQL Bağlantı Linki", "PostgreSQL Connection Link")
        )
        self.link_input.setPlaceholderText(
            "postgresql://user:password@host:5432/dbname?sslmode=require"
        )
        self._update_secret_button_text()
        self.warning_lbl.setText(
            dil(
                "Not: Bağlantı linkinizi güvenli bir yere yedekleyin; link olmadan veritabanına erişemezsiniz.",
                "Note: Back up your connection link safely; you cannot access your database without it.",
            )
        )
        self.connect_btn.setText(
            dil("Bağlanılıyor...", "Connecting...")
            if self._is_connecting
            else dil("Bağlan", "Connect")
        )
