"""Modern QSS stil üretimi, 3 katmanlı yüzey hiyerarşisi ve işletim sistemi uyumlu tema yöneticisi."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtGui import QGuiApplication

from src.config import (
    THEMES,
    aktif_tema_degistir,
    get_theme_colors,
    load_settings,
    update_settings,
)

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication, QWidget

SURFACE_TOKENS: dict[str, dict[str, str]] = {
    "dark": {
        "sidebar_bg": "#121212",
        "canvas_bg": "#18181B",
        "card_bg": "#202024",
        "subcard_bg": "#27272A",
        "input_bg": "#151518",
        "border": "#2E3038",
        "row_divider": "#272830",
        "row_hover": "rgba(255, 255, 255, 0.035)",
        "text_primary": "#F4F4F5",
        "text_secondary": "#A1A1AA",
        "text_muted": "#71717A",
        "pill_bg": "#27272C",
        "pill_border": "#383A44",
        "pill_text": "#D4D4D8",
        "skt_expired": "#F87171",
        "skt_warning": "#FBBF24",
        "ghost_hover_bg": "rgba(255, 255, 255, 0.07)",
        "ghost_danger_hover_bg": "rgba(239, 68, 68, 0.14)",
        "ghost_danger_hover_text": "#F87171",
    },
    "light": {
        "sidebar_bg": "#EAECEF",
        "canvas_bg": "#F3F4F6",
        "card_bg": "#FAFAFC",
        "subcard_bg": "#F1F3F7",
        "input_bg": "#F5F6F9",
        "border": "#E1E4EC",
        "row_divider": "#ECEEF3",
        "row_hover": "rgba(15, 23, 42, 0.035)",
        "text_primary": "#18181B",
        "text_secondary": "#52525B",
        "text_muted": "#8A909E",
        "pill_bg": "#F0F2F6",
        "pill_border": "#D7DCE6",
        "pill_text": "#3F3F46",
        "skt_expired": "#DC2626",
        "skt_warning": "#B45309",
        "ghost_hover_bg": "rgba(15, 23, 42, 0.06)",
        "ghost_danger_hover_bg": "rgba(220, 38, 38, 0.10)",
        "ghost_danger_hover_text": "#DC2626",
    },
}


def detect_system_theme() -> str:
    """İşletim sisteminin mevcut renk şemasını ('light' veya 'dark') algılar."""
    app = QGuiApplication.instance()
    if app is not None:
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Light:
                return "light"
            if scheme == Qt.ColorScheme.Dark:
                return "dark"
        except (AttributeError, RuntimeError):
            pass
    return "dark"


def resolve_theme(theme_name: str | None = None) -> str:
    """'system', 'dark' veya 'light' tercihini somut tema adına ('dark'/'light') çözer."""
    normalized = str(theme_name or "system").strip().lower()
    if normalized in ("dark", "light"):
        return normalized
    return detect_system_theme()


def get_surface_tokens(theme_name: str | None = None) -> dict[str, str]:
    """Aktif veya belirtilen tema için 3 katmanlı yüzey token'larını döndürür."""
    if theme_name is None:
        from src.config import AKTIF_TEMA

        resolved = resolve_theme(AKTIF_TEMA)
    else:
        resolved = resolve_theme(theme_name)
    return dict(SURFACE_TOKENS.get(resolved, SURFACE_TOKENS["dark"]))


def _ensure_chevron_svg(direction: str, color: str) -> str:
    """QSS image: url(...) için önbellekli Lucide tarzı chevron SVG dosyası üretir."""
    poly = (
        '<polyline points="18 15 12 9 6 15"/>'
        if direction == "up"
        else '<polyline points="6 9 12 15 18 9"/>'
    )
    hex_slug = color.strip().lstrip("#").lower() or "a1a1aa"
    cache_root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
    base_dir = Path(cache_root) if cache_root else Path(tempfile.gettempdir()) / "BulutEnvanterSistemi"
    icon_dir = base_dir / "icons"
    svg_path = icon_dir / f"chevron_{direction}_{hex_slug}.svg"
    if not svg_path.exists():
        svg_content = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
            f'viewBox="0 0 24 24" fill="none" stroke="{color}" '
            'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
            f"{poly}</svg>"
        )
        try:
            icon_dir.mkdir(parents=True, exist_ok=True)
            svg_path.write_text(svg_content, encoding="utf-8")
        except OSError:
            return ""
    return svg_path.as_posix()


def build_stylesheet(theme_name: str = "system") -> str:
    """Belirtilen tema için 3 katmanlı yüzey hiyerarşisine sahip modern Qt Style Sheet üretir."""
    resolved = resolve_theme(theme_name)
    c = get_theme_colors(resolved)
    s = get_surface_tokens(resolved)
    is_dark = resolved == "dark"

    nav_hover_bg = "rgba(59, 130, 246, 0.12)" if is_dark else "rgba(37, 99, 235, 0.08)"
    nav_active_bg = "rgba(59, 130, 246, 0.16)" if is_dark else "rgba(37, 99, 235, 0.12)"
    selection_bg = "rgba(59, 130, 246, 0.14)" if is_dark else "rgba(37, 99, 235, 0.10)"
    secondary_hover_bg = "#32323A" if is_dark else "#E6E9F0"
    secondary_pressed_bg = "#3B3B45" if is_dark else "#DCE0EA"
    disabled_bg = "#27272A" if is_dark else "#E5E7EB"
    disabled_text = "#71717A" if is_dark else "#9CA3AF"
    toast_bg = "#232329" if is_dark else "#FAFAFC"
    badge_bg = "rgba(59, 130, 246, 0.14)" if is_dark else "rgba(37, 99, 235, 0.09)"
    success_hover = "#059669" if is_dark else "#047857"
    danger_hover = "#DC2626" if is_dark else "#B91C1C"
    scrollbar_handle = "#3F3F46" if is_dark else "#CBD5E1"
    scrollbar_hover = "#52525B" if is_dark else "#94A3B8"
    up_svg = _ensure_chevron_svg("up", s["text_secondary"])
    down_svg = _ensure_chevron_svg("down", s["text_secondary"])
    down_disabled_svg = _ensure_chevron_svg("down", disabled_text)
    font_family = (
        '"Segoe UI", "SF Pro Text", "-apple-system", "Inter", '
        '"Ubuntu", "Noto Sans", sans-serif'
    )

    return f"""
QMainWindow, QDialog {{
    background-color: {s['canvas_bg']};
    color: {s['text_primary']};
    font-family: {font_family};
    font-size: 13px;
}}

QWidget {{
    color: {s['text_primary']};
    font-family: {font_family};
}}

QWidget#PageCanvas, QWidget#ScrollContent {{
    background-color: transparent;
}}

QLabel {{
    background-color: transparent;
    color: {s['text_primary']};
}}

QLabel[role="title"] {{
    font-size: 21px;
    font-weight: 700;
    color: {s['text_primary']};
}}

QLabel[role="subtitle"] {{
    font-size: 13px;
    color: {s['text_secondary']};
}}

QLabel[role="section-title"] {{
    font-size: 14px;
    font-weight: 600;
    color: {s['text_primary']};
}}

QLabel[role="muted"] {{
    font-size: 12px;
    color: {s['text_muted']};
}}

QLabel[role="warning"] {{
    font-size: 12px;
    color: {c['uyari_sari']};
    font-style: italic;
}}

QFrame[role="card"] {{
    background-color: {s['card_bg']};
    border: 1px solid {s['border']};
    border-radius: 12px;
}}

QFrame[role="subcard"] {{
    background-color: {s['subcard_bg']};
    border: 1px solid {s['border']};
    border-radius: 10px;
}}

QFrame[role="stat-card"] {{
    background-color: {s['card_bg']};
    border: 1px solid {s['border']};
    border-radius: 10px;
}}

QLabel[role="stat-value"] {{
    font-size: 20px;
    font-weight: 700;
    color: {s['text_primary']};
}}

QLabel[role="stat-label"] {{
    font-size: 12px;
    font-weight: 500;
    color: {s['text_secondary']};
}}

QFrame#Sidebar {{
    background-color: {s['sidebar_bg']};
    border-right: 1px solid {s['border']};
}}

QFrame#TopStatusBar {{
    background-color: {s['card_bg']};
    border-bottom: 1px solid {s['border']};
}}

QFrame#Divider {{
    background-color: {s['border']};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

QLabel#BrandTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {c['vurgu_mavi']};
}}

QLabel#PageHeaderTitle {{
    font-size: 16px;
    font-weight: 700;
    color: {s['text_primary']};
}}

QFrame#ActiveUserChip {{
    background-color: {badge_bg};
    border: 1px solid {c['vurgu_mavi']};
    border-radius: 12px;
}}

QLabel#ActiveUserBadge {{
    background-color: transparent;
    color: {c['vurgu_mavi']};
    border: none;
    padding: 0px;
    font-size: 12px;
    font-weight: 600;
}}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateEdit {{
    background-color: {s['input_bg']};
    color: {s['text_primary']};
    border: 1px solid {s['border']};
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 13px;
    selection-background-color: {c['vurgu_mavi']};
    selection-color: #FFFFFF;
}}

QComboBox, QDateEdit {{
    padding-right: 28px;
}}

QComboBox::drop-down, QDateEdit::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 24px;
    border: none;
    background: transparent;
}}

QComboBox::down-arrow, QDateEdit::down-arrow {{
    image: url("{down_svg}");
    width: 12px;
    height: 12px;
}}

QComboBox::down-arrow:disabled, QDateEdit::down-arrow:disabled {{
    image: url("{down_disabled_svg}");
}}

QComboBox QAbstractItemView {{
    background-color: {s['card_bg']};
    color: {s['text_primary']};
    border: 1px solid {s['border']};
    border-radius: 6px;
    selection-background-color: {selection_bg};
    selection-color: {s['text_primary']};
    outline: 0;
    padding: 4px;
}}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus {{
    border: 2px solid {c['vurgu_mavi']};
    padding: 7px 11px;
}}

QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled, QDateEdit:disabled {{
    background-color: {disabled_bg};
    color: {disabled_text};
}}

QCheckBox {{
    color: {s['text_primary']};
    spacing: 8px;
    font-size: 13px;
    font-weight: 500;
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid {s['border']};
    background-color: {s['input_bg']};
}}

QCheckBox::indicator:checked {{
    background-color: {c['vurgu_mavi']};
    border-color: {c['vurgu_mavi']};
}}

QTableView {{
    background-color: {s['card_bg']};
    color: {s['text_primary']};
    border: 1px solid {s['border']};
    border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: {selection_bg};
    selection-color: {s['text_primary']};
    outline: 0;
}}

QTableView::item {{
    padding: 6px 10px;
    border: none;
    border-bottom: 1px solid {s['row_divider']};
}}

QTableView::item:hover {{
    background-color: {s['row_hover']};
}}

QTableView::item:selected {{
    background-color: {selection_bg};
    color: {s['text_primary']};
}}

QHeaderView::section {{
    background-color: {s['subcard_bg']};
    color: {s['text_secondary']};
    border: none;
    border-bottom: 1px solid {s['border']};
    padding: 9px 24px 9px 10px;
    font-weight: 700;
    font-size: 12px;
}}

QHeaderView::up-arrow {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    right: 8px;
    image: url("{up_svg}");
    width: 12px;
    height: 12px;
}}

QHeaderView::down-arrow {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    right: 8px;
    image: url("{down_svg}");
    width: 12px;
    height: 12px;
}}

QPushButton {{
    border-radius: 8px;
    padding: 8px 15px;
    font-size: 13px;
    font-weight: 600;
    border: 1px solid transparent;
}}

QPushButton[compact="true"] {{
    padding: 4px 10px;
    font-size: 12px;
    border-radius: 6px;
    min-height: 26px;
}}

QPushButton[compact="icon"] {{
    padding: 0px;
    font-size: 15px;
    font-weight: 700;
    border-radius: 7px;
}}

QPushButton:focus {{
    border: 2px solid {c['vurgu_mavi']};
}}

QPushButton:disabled {{
    background-color: {disabled_bg};
    color: {disabled_text};
    border-color: {s['border']};
}}

QPushButton[variant="primary"] {{
    background-color: {c['vurgu_mavi']};
    color: #FFFFFF;
}}
QPushButton[variant="primary"]:hover {{
    background-color: {c['vurgu_mavi_hover']};
}}
QPushButton[variant="primary"]:pressed {{
    background-color: {c['vurgu_mavi_hover']};
}}

QPushButton[variant="success"] {{
    background-color: {c['basari_yesil']};
    color: #FFFFFF;
}}
QPushButton[variant="success"]:hover {{
    background-color: {success_hover};
}}

QPushButton[variant="secondary"] {{
    background-color: {s['subcard_bg']};
    color: {s['text_primary']};
    border: 1px solid {s['border']};
}}
QPushButton[variant="secondary"]:hover {{
    background-color: {secondary_hover_bg};
}}
QPushButton[variant="secondary"]:pressed {{
    background-color: {secondary_pressed_bg};
}}

QPushButton[variant="danger"] {{
    background-color: {c['tehlike_kirmizi']};
    color: #FFFFFF;
}}
QPushButton[variant="danger"]:hover {{
    background-color: {danger_hover};
}}

QPushButton[variant="ghost"] {{
    background-color: transparent;
    color: {s['text_secondary']};
    border: 1px solid transparent;
}}
QPushButton[variant="ghost"]:hover {{
    background-color: {s['ghost_hover_bg']};
    color: {s['text_primary']};
}}

QPushButton[variant="ghost-danger"] {{
    background-color: transparent;
    color: {s['text_secondary']};
    border: 1px solid transparent;
}}
QPushButton[variant="ghost-danger"]:hover {{
    background-color: {s['ghost_danger_hover_bg']};
    color: {s['ghost_danger_hover_text']};
}}

QPushButton[role="nav"] {{
    background-color: transparent;
    color: {s['text_secondary']};
    text-align: left;
    padding: 9px 12px;
    border-radius: 8px;
    border: none;
    border-left: 3px solid transparent;
    font-weight: 500;
}}
QPushButton[role="nav"]:hover {{
    background-color: {nav_hover_bg};
    color: {s['text_primary']};
}}
QPushButton[role="nav"]:checked, QPushButton[role="nav"][active="true"] {{
    background-color: {nav_active_bg};
    color: {c['vurgu_mavi']};
    border-left: 3px solid {c['vurgu_mavi']};
    font-weight: 700;
}}

QPushButton[role="nav-danger"] {{
    background-color: transparent;
    color: {c['tehlike_kirmizi']};
    text-align: left;
    padding: 9px 12px;
    border-radius: 8px;
    border: none;
    font-weight: 600;
}}
QPushButton[role="nav-danger"]:hover {{
    background-color: {s['ghost_danger_hover_bg']};
}}

QProgressBar {{
    background-color: {s['subcard_bg']};
    border: 1px solid {s['border']};
    border-radius: 5px;
    text-align: center;
    color: {s['text_primary']};
}}
QProgressBar::chunk {{
    background-color: {c['basari_yesil']};
    border-radius: 4px;
}}

QProgressBar#TopLoadingBar {{
    background-color: transparent;
    border: none;
    border-radius: 0px;
    max-height: 3px;
    min-height: 3px;
}}
QProgressBar#TopLoadingBar::chunk {{
    background-color: {c['vurgu_mavi']};
    border-radius: 0px;
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {scrollbar_handle};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {scrollbar_hover};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {scrollbar_handle};
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {scrollbar_hover};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
    width: 0px;
}}

QFrame#ToastNotification {{
    background-color: {toast_bg};
    border: 1px solid {s['border']};
    border-left: 5px solid {c['vurgu_mavi']};
    border-radius: 10px;
}}
QFrame#ToastNotification[level="success"] {{
    border-left: 5px solid {c['basari_yesil']};
}}
QFrame#ToastNotification[level="error"] {{
    border-left: 5px solid {c['tehlike_kirmizi']};
}}
QFrame#ToastNotification[level="info"] {{
    border-left: 5px solid {c['vurgu_mavi']};
}}
QLabel#ToastMessage {{
    color: {s['text_primary']};
    font-size: 13px;
    font-weight: 500;
}}
"""


class ThemeManager:
    """Uygulama genelinde tema algılama, QSS uygulama ve settings.json kalıcılığı."""

    def __init__(self, app_data_dir: str | os.PathLike[str] | None = None) -> None:
        self.app_data_dir = app_data_dir
        self.theme_preference: str = "system"
        self.resolved_theme: str = resolve_theme("system")

    def apply_initial_theme(
        self,
        target: QApplication | QWidget | None = None,
    ) -> str:
        """settings.json içindeki tema tercihini yükler ve uygular."""
        settings = load_settings(app_data_dir=self.app_data_dir)
        pref = settings.get("tema", "system")
        return self.apply_theme(pref, target=target, persist=False)

    def apply_theme(
        self,
        theme_name: str,
        target: QApplication | QWidget | None = None,
        persist: bool = True,
    ) -> str:
        """Belirtilen temayı ('system', 'dark', 'light') uygular ve gerekirse kaydeder."""
        pref = str(theme_name or "system").strip().lower()
        if pref not in ("system", *THEMES.keys()):
            pref = "system"
        self.theme_preference = pref
        self.resolved_theme = resolve_theme(pref)

        aktif_tema_degistir(self.resolved_theme)
        qss = build_stylesheet(self.resolved_theme)

        qt_target = target if target is not None else QGuiApplication.instance()
        if qt_target is not None and hasattr(qt_target, "setStyleSheet"):
            qt_target.setStyleSheet(qss)

        if persist:
            update_settings(app_data_dir=self.app_data_dir, tema=pref)

        return self.resolved_theme

    def toggle_theme(
        self,
        target: QApplication | QWidget | None = None,
        persist: bool = True,
    ) -> str:
        """Aktif çözümlenmiş temayı ('dark' <-> 'light') tersine çevirip kaydeder."""
        next_theme = "light" if self.resolved_theme == "dark" else "dark"
        return self.apply_theme(next_theme, target=target, persist=persist)
