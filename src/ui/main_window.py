"""Ana pencere kabuğu: connection / user / workspace katmanları ve worker koordinasyonu."""

from __future__ import annotations

import os
from typing import Any, Callable

from PySide6.QtCore import QSize, QTimer, Qt
from PySide6.QtGui import QKeySequence, QResizeEvent, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.config import (
    APP_NAME,
    APP_VERSION,
    aktif_dil_degistir,
    dil,
    get_active_language,
    get_theme_colors,
    load_settings,
    t,
    update_settings,
)
from src.db import DatabaseManager, InvalidConnectionLinkError, clean_and_validate_link
from src.ui.components import ToastNotification, confirm_dialog, copy_to_clipboard, show_toast
from src.ui.icons import get_icon, render_svg_pixmap
from src.ui.page_add import AddMaterialPage
from src.ui.page_backup import BackupPage
from src.ui.page_connection import ConnectionPage
from src.ui.page_history import HistoryPage
from src.ui.page_inventory import InventoryPage
from src.ui.page_locations import LocationsPage
from src.ui.page_user import UserPage
from src.ui.styles import ThemeManager, get_surface_tokens
from src.workers import DbWorker, start_db_worker

TAB_KEYS: tuple[str, ...] = (
    "envanter",
    "ekle",
    "konumlar",
    "gecmis",
    "yedekleme",
)


class ConnectionInfoDialog(QDialog):
    """Aktif PostgreSQL bağlantı linkini ve veritabanı depolama boyutunu gösteren diyalog."""

    def __init__(
        self,
        parent: QWidget | None,
        link: str,
        db_size_mb: float,
    ) -> None:
        super().__init__(parent)
        self._secret_visible = False
        self.setWindowTitle(t("baglanti_bilgi"))
        self.setModal(True)
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(14)

        link_title = QLabel(dil("Mevcut Bağlantı Linki", "Current Connection Link"), self)
        link_title.setProperty("role", "section-title")
        root.addWidget(link_title)

        link_row = QHBoxLayout()
        link_row.setSpacing(8)

        self.link_field = QLineEdit(link, self)
        self.link_field.setReadOnly(True)
        self.link_field.setEchoMode(QLineEdit.EchoMode.Password)

        self.toggle_btn = QPushButton(dil("Göster", "Show"), self)
        self.toggle_btn.setProperty("variant", "secondary")
        self.toggle_btn.clicked.connect(self._toggle_visibility)

        self.copy_btn = QPushButton(dil("Kopyala", "Copy"), self)
        self.copy_btn.setProperty("variant", "primary")
        self.copy_btn.clicked.connect(lambda: self._copy_link(link))

        link_row.addWidget(self.link_field, 1)
        link_row.addWidget(self.toggle_btn)
        link_row.addWidget(self.copy_btn)
        root.addLayout(link_row)

        divider = QFrame(self)
        divider.setObjectName("Divider")
        root.addWidget(divider)

        storage_title = QLabel(
            dil("Veritabanı Boyutu (Neon Free Tier: 500 MB)", "Database Size (Neon Free Tier: 500 MB)"),
            self,
        )
        storage_title.setProperty("role", "section-title")
        root.addWidget(storage_title)

        ratio = min(100, max(1 if db_size_mb > 0 else 0, int((db_size_mb / 500.0) * 100)))
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(ratio)
        self.progress_bar.setFormat(f"{db_size_mb:.2f} MB / 500 MB")
        root.addWidget(self.progress_bar)

        self.note_label = QLabel(
            dil(
                "PostgreSQL sistem tabloları nedeniyle boş veritabanı yaklaşık 7.5 MB yer kaplar.",
                "PostgreSQL system files occupy ~7.5 MB by default even on an empty database.",
            ),
            self,
        )
        self.note_label.setProperty("role", "muted")
        self.note_label.setWordWrap(True)
        root.addWidget(self.note_label)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = QPushButton(dil("Kapat", "Close"), self)
        close_btn.setProperty("variant", "secondary")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        root.addLayout(close_row)

    def _toggle_visibility(self) -> None:
        self._secret_visible = not self._secret_visible
        self.link_field.setEchoMode(
            QLineEdit.EchoMode.Normal if self._secret_visible else QLineEdit.EchoMode.Password
        )
        self.toggle_btn.setText(dil("Gizle", "Hide") if self._secret_visible else dil("Göster", "Show"))

    def _copy_link(self, link: str) -> None:
        if copy_to_clipboard(link) and self.parentWidget() is not None:
            show_toast(
                self.parentWidget(),
                dil("Bağlantı linki panoya kopyalandı.", "Connection link copied to clipboard."),
                "success",
            )


class MainWindow(QMainWindow):
    """Uygulamanın çok katmanlı PySide6 ana pencere kabuğu."""

    def __init__(
        self,
        db_manager: DatabaseManager | None = None,
        app_data_dir: str | os.PathLike[str] | None = None,
        auto_connect: bool = True,
        confirm_fn: Callable[..., bool] | None = None,
    ) -> None:
        super().__init__()
        self.app_data_dir = app_data_dir
        self._confirm_fn = confirm_fn or confirm_dialog
        self.db = db_manager or DatabaseManager(app_data_dir=app_data_dir)
        self.theme_manager = ThemeManager(app_data_dir=app_data_dir)
        self._active_workers_count = 0
        self._active_tab_key = "envanter"
        self.last_toast: ToastNotification | None = None
        self.last_connection_dialog: ConnectionInfoDialog | None = None

        self.resize(1360, 860)
        self.setMinimumSize(980, 660)

        # Kayıtlı ayarları (tema ve dil) yükle
        settings = load_settings(app_data_dir=self.app_data_dir)
        aktif_dil_degistir(settings.get("dil", "TR"))
        self.theme_manager.apply_initial_theme(target=self)

        # Kök katmanlı yığın: connection / user / workspace
        self.root_stack = QStackedWidget(self)
        self.setCentralWidget(self.root_stack)

        self.connection_page = ConnectionPage(self)
        self.user_page = UserPage(self, confirm_fn=self._confirm_fn)
        self.workspace_widget = self._build_workspace_widget()

        self.root_stack.addWidget(self.connection_page)
        self.root_stack.addWidget(self.user_page)
        self.root_stack.addWidget(self.workspace_widget)

        self._wire_signals()
        self._setup_shortcuts()
        self.retranslate_ui()
        self.show_connection_view()

        saved_link = settings.get("son_link", "").strip()
        if saved_link:
            self.connection_page.set_link(saved_link)
            if auto_connect:
                QTimer.singleShot(0, lambda: self._attempt_auto_connect(saved_link))

    def _build_workspace_widget(self) -> QWidget:
        container = QWidget(self)
        root_layout = QHBoxLayout(container)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Sol sabit kenar çubuğu
        self.sidebar = QFrame(container)
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(260)

        sb_layout = QVBoxLayout(self.sidebar)
        sb_layout.setContentsMargins(16, 20, 16, 18)
        sb_layout.setSpacing(8)

        self.brand_label = QLabel(self.sidebar)
        self.brand_label.setObjectName("BrandTitle")
        sb_layout.addWidget(self.brand_label)

        sb_divider_top = QFrame(self.sidebar)
        sb_divider_top.setObjectName("Divider")
        sb_layout.addWidget(sb_divider_top)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key in TAB_KEYS:
            btn = QPushButton(self.sidebar)
            btn.setProperty("role", "nav")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self.select_workspace_tab(k))
            self.nav_group.addButton(btn)
            self.nav_buttons[key] = btn
            sb_layout.addWidget(btn)

        sb_layout.addStretch(1)

        # Geri Al / İleri Al satırı
        undo_redo_row = QHBoxLayout()
        undo_redo_row.setSpacing(8)

        self.undo_btn = QPushButton(self.sidebar)
        self.undo_btn.setProperty("variant", "secondary")
        self.undo_btn.setProperty("compact", "true")
        self.undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_btn.clicked.connect(self.trigger_undo)

        self.redo_btn = QPushButton(self.sidebar)
        self.redo_btn.setProperty("variant", "secondary")
        self.redo_btn.setProperty("compact", "true")
        self.redo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.redo_btn.clicked.connect(self.trigger_redo)

        undo_redo_row.addWidget(self.undo_btn, 1)
        undo_redo_row.addWidget(self.redo_btn, 1)
        sb_layout.addLayout(undo_redo_row)

        sb_divider_bottom = QFrame(self.sidebar)
        sb_divider_bottom.setObjectName("Divider")
        sb_layout.addWidget(sb_divider_bottom)

        self.sidebar_lang_btn = QPushButton(self.sidebar)
        self.sidebar_lang_btn.setProperty("role", "nav")
        self.sidebar_lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_lang_btn.clicked.connect(self.toggle_language)
        sb_layout.addWidget(self.sidebar_lang_btn)

        self.sidebar_theme_btn = QPushButton(self.sidebar)
        self.sidebar_theme_btn.setProperty("role", "nav")
        self.sidebar_theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_theme_btn.clicked.connect(self.toggle_theme)
        sb_layout.addWidget(self.sidebar_theme_btn)

        self.conn_info_btn = QPushButton(self.sidebar)
        self.conn_info_btn.setProperty("role", "nav")
        self.conn_info_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.conn_info_btn.clicked.connect(
            lambda _checked=False: self.open_connection_info(exec_dialog=True)
        )
        sb_layout.addWidget(self.conn_info_btn)

        self.switch_user_btn = QPushButton(self.sidebar)
        self.switch_user_btn.setProperty("role", "nav")
        self.switch_user_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch_user_btn.clicked.connect(self.switch_user_view)
        sb_layout.addWidget(self.switch_user_btn)

        self.sidebar_disconnect_btn = QPushButton(self.sidebar)
        self.sidebar_disconnect_btn.setProperty("role", "nav-danger")
        self.sidebar_disconnect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_disconnect_btn.clicked.connect(self.confirm_and_disconnect)
        sb_layout.addWidget(self.sidebar_disconnect_btn)

        root_layout.addWidget(self.sidebar)

        # Sağ çalışma alanı: üst durum çubuğu + yığın
        right_panel = QWidget(container)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.top_bar = QFrame(right_panel)
        self.top_bar.setObjectName("TopStatusBar")
        top_layout = QHBoxLayout(self.top_bar)
        top_layout.setContentsMargins(24, 12, 24, 12)
        top_layout.setSpacing(12)

        self.page_title_label = QLabel(self.top_bar)
        self.page_title_label.setObjectName("PageHeaderTitle")
        top_layout.addWidget(self.page_title_label)

        top_layout.addStretch(1)

        self.active_user_chip = QFrame(self.top_bar)
        self.active_user_chip.setObjectName("ActiveUserChip")
        chip_layout = QHBoxLayout(self.active_user_chip)
        chip_layout.setContentsMargins(10, 4, 12, 4)
        chip_layout.setSpacing(6)

        self.active_user_icon = QLabel(self.active_user_chip)
        self.active_user_icon.setFixedSize(14, 14)

        self.active_user_label = QLabel(self.active_user_chip)
        self.active_user_label.setObjectName("ActiveUserBadge")

        chip_layout.addWidget(self.active_user_icon)
        chip_layout.addWidget(self.active_user_label)
        top_layout.addWidget(self.active_user_chip)

        self.refresh_btn = QPushButton(self.top_bar)
        self.refresh_btn.setProperty("variant", "secondary")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refresh_active_view)
        top_layout.addWidget(self.refresh_btn)

        right_layout.addWidget(self.top_bar)

        self.loading_bar = QProgressBar(right_panel)
        self.loading_bar.setObjectName("TopLoadingBar")
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setVisible(False)
        right_layout.addWidget(self.loading_bar)

        self.workspace_stack = QStackedWidget(right_panel)
        self.inventory_page = InventoryPage(
            self.db,
            self.run_db_task,
            self.notify,
            self.workspace_stack,
            confirm_fn=self._confirm_fn,
        )
        self.add_page = AddMaterialPage(
            self.db,
            self.run_db_task,
            self.notify,
            self.workspace_stack,
        )
        self.locations_page = LocationsPage(
            self.db,
            self.run_db_task,
            self.notify,
            self.workspace_stack,
            confirm_fn=self._confirm_fn,
        )
        self.history_page = HistoryPage(
            self.db,
            self.run_db_task,
            self.notify,
            self.workspace_stack,
            confirm_fn=self._confirm_fn,
        )
        self.backup_page = BackupPage(
            self.db,
            self.run_db_task,
            self.notify,
            self.workspace_stack,
            app_data_dir=self.app_data_dir,
            confirm_fn=self._confirm_fn,
        )

        self.workspace_pages: dict[str, QWidget] = {
            "envanter": self.inventory_page,
            "ekle": self.add_page,
            "konumlar": self.locations_page,
            "gecmis": self.history_page,
            "yedekleme": self.backup_page,
        }
        self.placeholder_pages = self.workspace_pages
        for key in TAB_KEYS:
            self.workspace_stack.addWidget(self.workspace_pages[key])

        right_layout.addWidget(self.workspace_stack, 1)
        root_layout.addWidget(right_panel, 1)

        self.select_workspace_tab("envanter")
        return container

    def _wire_signals(self) -> None:
        self.connection_page.connect_requested.connect(self._connect_with_link)
        self.connection_page.toast_requested.connect(self.notify)
        self.connection_page.language_toggle_requested.connect(self.toggle_language)
        self.connection_page.theme_toggle_requested.connect(self.toggle_theme)

        self.user_page.user_selected.connect(self._on_user_selected)
        self.user_page.add_user_requested.connect(self._on_add_user)
        self.user_page.delete_user_requested.connect(self._on_delete_user)
        self.user_page.disconnect_requested.connect(self.disconnect_from_cloud)
        self.user_page.toast_requested.connect(self.notify)
        self.user_page.language_toggle_requested.connect(self.toggle_language)
        self.user_page.theme_toggle_requested.connect(self.toggle_theme)

        self.inventory_page.add_material_requested.connect(self._on_add_material_from_empty_state)

    def _setup_shortcuts(self) -> None:
        self._shortcut_undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        self._shortcut_undo.activated.connect(self._shortcut_trigger_undo)

        self._shortcut_redo = QShortcut(QKeySequence("Ctrl+Y"), self)
        self._shortcut_redo.activated.connect(self._shortcut_trigger_redo)

        self._shortcut_refresh = QShortcut(QKeySequence("F5"), self)
        self._shortcut_refresh.activated.connect(self._shortcut_trigger_refresh)

        self._shortcut_search = QShortcut(QKeySequence("Ctrl+F"), self)
        self._shortcut_search.activated.connect(self._shortcut_trigger_search)

    def _shortcut_trigger_undo(self) -> None:
        if self.root_stack.currentWidget() is self.workspace_widget:
            self.trigger_undo()

    def _shortcut_trigger_redo(self) -> None:
        if self.root_stack.currentWidget() is self.workspace_widget:
            self.trigger_redo()

    def _shortcut_trigger_refresh(self) -> None:
        if self.root_stack.currentWidget() is self.workspace_widget:
            self.refresh_active_view()

    def _shortcut_trigger_search(self) -> None:
        if self.root_stack.currentWidget() is self.workspace_widget:
            self.select_workspace_tab("envanter")
            self.inventory_page.focus_search()

    def notify(self, message: str, level: str = "info") -> ToastNotification:
        """Pencere üzerinde tıklamayı engellemeyen toast bildirimi gösterir."""
        return show_toast(self, message=message, level=level)

    def run_db_task(
        self,
        fn: Callable[..., Any],
        *args: Any,
        on_success: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_finished: Callable[[], None] | None = None,
        **kwargs: Any,
    ) -> DbWorker:
        """Veritabanı görevini DbWorker ile arka planda çalıştırır ve yükleme göstergesini yönetir."""
        worker = DbWorker(fn, *args, app_data_dir=self.app_data_dir, **kwargs)

        def _inc_loading() -> None:
            self._active_workers_count += 1
            self.loading_bar.setVisible(True)

        def _dec_loading() -> None:
            self._active_workers_count = max(0, self._active_workers_count - 1)
            if self._active_workers_count == 0:
                self.loading_bar.setVisible(False)
            if on_finished is not None:
                on_finished()

        def _handle_ok(res: Any) -> None:
            _dec_loading()
            if on_success is not None:
                on_success(res)

        def _handle_err(msg: str) -> None:
            _dec_loading()
            if on_error is not None:
                on_error(msg)
            else:
                self.notify(msg, "error")

        worker.signals.started.connect(_inc_loading)
        worker.signals.finished.connect(_handle_ok)
        worker.signals.error.connect(_handle_err)
        return start_db_worker(worker)

    # --- Katman ve Sekme Geçişleri ---

    def show_connection_view(self) -> None:
        self.root_stack.setCurrentWidget(self.connection_page)

    def show_user_view(self) -> None:
        self.root_stack.setCurrentWidget(self.user_page)

    def show_workspace_view(self) -> None:
        self.root_stack.setCurrentWidget(self.workspace_widget)

    def _is_db_connected(self) -> bool:
        return bool(self.db.aktif_link or self.db.conn is not None)

    def refresh_active_page(self, on_done: Callable[[], None] | None = None) -> None:
        """Aktif çalışma alanı sekmesinin verisini arka planda tazeler."""
        if not self._is_db_connected():
            if on_done is not None:
                on_done()
            return
        page = self.workspace_pages.get(self._active_tab_key)
        refresh_fn = getattr(page, "refresh_data", None)
        if callable(refresh_fn):
            refresh_fn(on_done=on_done)
        elif on_done is not None:
            on_done()

    def select_workspace_tab(self, tab_key: str) -> None:
        """Çalışma alanı içindeki aktif sekmeyi değiştirir ve veriyi tazeler."""
        if tab_key not in self.workspace_pages:
            return
        self._active_tab_key = tab_key
        btn = self.nav_buttons[tab_key]
        btn.setChecked(True)
        self.workspace_stack.setCurrentWidget(self.workspace_pages[tab_key])
        self.page_title_label.setText(t(tab_key))
        self.refresh_icons()
        self.refresh_active_page()

    def _on_add_material_from_empty_state(self) -> None:
        self.select_workspace_tab("ekle")
        self.add_page.name_input.setFocus()

    # --- Bağlantı Akışı ---

    def _attempt_auto_connect(self, saved_link: str) -> None:
        try:
            cleaned = clean_and_validate_link(saved_link)
        except InvalidConnectionLinkError as exc:
            self.notify(str(exc), "error")
            return
        self.connection_page.set_connecting(True)
        self._connect_with_link(cleaned, is_auto=True)

    def _connect_with_link(self, cleaned_link: str, is_auto: bool = False) -> None:
        def _on_ok(_res: Any) -> None:
            self.connection_page.set_connecting(False)
            if not is_auto:
                self.notify(
                    dil("Veritabanına bağlanıldı.", "Connected to database."),
                    "success",
                )
            self.show_user_view()
            self.load_users()

        def _on_err(err_msg: str) -> None:
            self.connection_page.set_connecting(False)
            self.show_connection_view()
            self.notify(err_msg, "error")

        self.run_db_task(
            self.db.baglanti_kur,
            cleaned_link,
            on_success=_on_ok,
            on_error=_on_err,
        )

    # --- Kullanıcı Yönetimi Akışı ---

    def load_users(self) -> None:
        self.user_page.set_busy(True)

        def _on_ok(users: Any) -> None:
            self.user_page.set_busy(False)
            self.user_page.set_users(users or [])

        def _on_err(err_msg: str) -> None:
            self.user_page.set_busy(False)
            self.notify(err_msg, "error")

        self.run_db_task(
            self.db.kullanici_listele,
            on_success=_on_ok,
            on_error=_on_err,
        )

    def _on_user_selected(self, username: str) -> None:
        self.db.aktif_kullanici = username
        self._update_user_badge()
        self.show_workspace_view()
        self.refresh_active_page()
        self.notify(
            dil(f"Hoş geldin, {username}!", f"Welcome, {username}!"),
            "success",
        )

    def _on_add_user(self, username: str) -> None:
        self.user_page.set_busy(True)

        def _on_ok(_created: Any) -> None:
            self.user_page.clear_new_user_input()
            self.notify(
                dil(f"'{username}' eklendi.", f"'{username}' added."),
                "success",
            )
            self.load_users()

        def _on_err(err_msg: str) -> None:
            self.user_page.set_busy(False)
            self.notify(err_msg, "error")

        self.run_db_task(
            self.db.kullanici_ekle,
            username,
            on_success=_on_ok,
            on_error=_on_err,
        )

    def _on_delete_user(self, username: str) -> None:
        self.user_page.set_busy(True)

        def _on_ok(_deleted: Any) -> None:
            self.notify(
                dil(f"'{username}' silindi.", f"'{username}' deleted."),
                "info",
            )
            self.load_users()

        def _on_err(err_msg: str) -> None:
            self.user_page.set_busy(False)
            self.notify(err_msg, "error")

        self.run_db_task(
            self.db.kullanici_sil,
            username,
            on_success=_on_ok,
            on_error=_on_err,
        )

    def switch_user_view(self) -> None:
        self.show_user_view()
        self.load_users()

    def confirm_and_disconnect(self) -> None:
        confirmed = self._confirm_fn(
            self,
            t("baglanti_kes"),
            dil(
                "Bulut veritabanı bağlantısını kesmek üzeresiniz.\n\n"
                "DİKKAT: Bağlantı linkinizi kaybetmeniz durumunda verilerinize tekrar ulaşamazsınız. "
                "Çıkış yapmadan önce linkinizi güvenli bir yere kaydettiğinizden emin olun.",
                "You are about to disconnect from the cloud database.\n\n"
                "WARNING: If you lose your connection link, you cannot access your data again. "
                "Make sure your link is saved safely before disconnecting.",
            ),
            confirm_text=dil("Evet, Bağlantıyı Kes", "Yes, Disconnect"),
            cancel_text=dil("İptal", "Cancel"),
            danger=True,
        )
        if confirmed:
            self.disconnect_from_cloud()

    def disconnect_from_cloud(self) -> None:
        self.db.baglantiyi_kes(clear_saved_link=True)
        self.db.aktif_kullanici = "Bilinmiyor"
        self.connection_page.set_connecting(False)
        self.connection_page.set_link("")
        self.show_connection_view()
        self.notify(
            dil("Bulut bağlantısı kesildi.", "Disconnected from cloud."),
            "info",
        )

    # --- Çalışma Alanı Aksiyonları ---

    def trigger_undo(self) -> None:
        def _on_ok(done: Any) -> None:
            if done:
                self.refresh_active_page()
                self.notify(t("geri_alindi"), "success")
            else:
                self.notify(
                    dil("Geri alınacak işlem yok.", "Nothing to undo."),
                    "info",
                )

        self.run_db_task(
            self.db.geri_al,
            self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def trigger_redo(self) -> None:
        def _on_ok(done: Any) -> None:
            if done:
                self.refresh_active_page()
                self.notify(t("ileri_alindi"), "success")
            else:
                self.notify(
                    dil("İleri alınacak işlem yok.", "Nothing to redo."),
                    "info",
                )

        self.run_db_task(
            self.db.ileri_al,
            self.db.aktif_kullanici,
            on_success=_on_ok,
        )

    def refresh_active_view(self) -> None:
        if self.root_stack.currentWidget() is self.user_page:
            self.load_users()
            return

        self.refresh_active_page(
            on_done=lambda: self.notify(
                dil("Veriler güncellendi.", "Data refreshed."),
                "info",
            )
        )

    def open_connection_info(self, exec_dialog: bool = True) -> None:
        def _on_ok(size_mb: Any) -> None:
            dlg = ConnectionInfoDialog(
                self,
                link=self.db.aktif_link,
                db_size_mb=float(size_mb or 0.0),
            )
            self.last_connection_dialog = dlg
            if exec_dialog:
                dlg.exec()

        self.run_db_task(self.db.bulut_boyutunu_getir, on_success=_on_ok)

    # --- Tema ve Dil ---

    def toggle_language(self) -> None:
        yeni_dil = "EN" if get_active_language() == "TR" else "TR"
        aktif_dil_degistir(yeni_dil)
        update_settings(app_data_dir=self.app_data_dir, dil=yeni_dil)
        self.retranslate_ui()

    def toggle_theme(self) -> None:
        self.theme_manager.toggle_theme(target=self, persist=True)
        self.retranslate_ui()
        self.connection_page.on_theme_changed()
        self.user_page.on_theme_changed()
        for page in self.workspace_pages.values():
            theme_fn = getattr(page, "on_theme_changed", None)
            if callable(theme_fn):
                theme_fn()

    def refresh_icons(self) -> None:
        """Tüm gezinme ve aksiyon butonlarının SVG ikonlarını aktif temaya göre yeniler."""
        c = get_theme_colors(self.theme_manager.resolved_theme)
        s = get_surface_tokens(self.theme_manager.resolved_theme)

        for key, btn in self.nav_buttons.items():
            icon_color = c["vurgu_mavi"] if key == self._active_tab_key else s["text_secondary"]
            btn.setIcon(get_icon(key, icon_color, 18))
            btn.setIconSize(QSize(18, 18))

        self.undo_btn.setIcon(get_icon("undo", s["text_primary"], 16, disabled_color=s["text_muted"]))
        self.undo_btn.setIconSize(QSize(16, 16))
        self.redo_btn.setIcon(get_icon("redo", s["text_primary"], 16, disabled_color=s["text_muted"]))
        self.redo_btn.setIconSize(QSize(16, 16))
        self.refresh_btn.setIcon(get_icon("refresh", s["text_primary"], 16))
        self.refresh_btn.setIconSize(QSize(16, 16))

        self.sidebar_lang_btn.setIcon(get_icon("language", s["text_secondary"], 18))
        self.sidebar_lang_btn.setIconSize(QSize(18, 18))

        theme_icon_name = "moon" if self.theme_manager.resolved_theme == "dark" else "sun"
        self.sidebar_theme_btn.setIcon(get_icon(theme_icon_name, s["text_secondary"], 18))
        self.sidebar_theme_btn.setIconSize(QSize(18, 18))

        self.conn_info_btn.setIcon(get_icon("connection_info", s["text_secondary"], 18))
        self.conn_info_btn.setIconSize(QSize(18, 18))

        self.switch_user_btn.setIcon(get_icon("switch_user", s["text_secondary"], 18))
        self.switch_user_btn.setIconSize(QSize(18, 18))

        self.sidebar_disconnect_btn.setIcon(get_icon("disconnect", c["tehlike_kirmizi"], 18))
        self.sidebar_disconnect_btn.setIconSize(QSize(18, 18))

        self.active_user_icon.setPixmap(render_svg_pixmap("user", c["vurgu_mavi"], 14))

    def _update_user_badge(self) -> None:
        ad = self.db.aktif_kullanici or dil("Bilinmiyor", "Unknown")
        self.active_user_label.setText(ad)

    def retranslate_ui(self) -> None:
        """Tüm katmanlardaki arayüz metinlerini aktif dile göre günceller."""
        self.setWindowTitle(t("uygulama_baslik"))
        self.brand_label.setText(f"{APP_NAME} v{APP_VERSION}")

        for key, btn in self.nav_buttons.items():
            btn.setText(t(key))

        self.undo_btn.setText(t("geri_al"))
        self.undo_btn.setToolTip(f"{t('geri_al')} (Ctrl+Z)")
        self.redo_btn.setText(t("ileri_al"))
        self.redo_btn.setToolTip(f"{t('ileri_al')} (Ctrl+Y)")
        self.sidebar_lang_btn.setText(dil("Dil: TR / EN", "Language: EN / TR"))
        tema_etiket = (
            dil("Tema: Koyu", "Theme: Dark")
            if self.theme_manager.resolved_theme == "dark"
            else dil("Tema: Açık", "Theme: Light")
        )
        self.sidebar_theme_btn.setText(tema_etiket)
        self.conn_info_btn.setText(t("baglanti_bilgi"))
        self.switch_user_btn.setText(t("kullanici_degis"))
        self.sidebar_disconnect_btn.setText(t("baglanti_kes"))

        self.page_title_label.setText(t(self._active_tab_key))
        self.refresh_btn.setText(dil("Yenile (F5)", "Refresh (F5)"))
        self._update_user_badge()
        self.refresh_icons()

        self.connection_page.retranslate_ui()
        self.user_page.retranslate_ui()
        for page in self.workspace_pages.values():
            retranslate_fn = getattr(page, "retranslate_ui", None)
            if callable(retranslate_fn):
                retranslate_fn()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        toast = getattr(self, "_active_toast", None)
        if isinstance(toast, ToastNotification) and toast.isVisible():
            toast.reposition()
