"""Gömülü tek çizgili (Lucide/Feather tarzı) dinamik renklendirilebilir SVG ikon üreticisi."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SVG_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
    'viewBox="0 0 24 24" fill="none" stroke="{color}" '
    'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
    "{body}</svg>"
)

_ICON_PATHS: dict[str, str] = {
    "inventory": (
        '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>'
        '<path d="m3.3 7 8.7 5 8.7-5"/>'
        '<path d="M12 22V12"/>'
    ),
    "add_material": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M12 8v8"/>'
        '<path d="M8 12h8"/>'
    ),
    "locations": (
        '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/>'
        '<circle cx="12" cy="10" r="3"/>'
    ),
    "history": (
        '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
        '<path d="M3 3v5h5"/>'
        '<path d="M12 7v5l4 2"/>'
    ),
    "backup": (
        '<ellipse cx="12" cy="5" rx="9" ry="3"/>'
        '<path d="M3 5v14a9 3 0 0 0 18 0V5"/>'
        '<path d="M3 12a9 3 0 0 0 18 0"/>'
    ),
    "undo": (
        '<path d="M9 14 4 9l5-5"/>'
        '<path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5 5.5 5.5 0 0 1-5.5 5.5H11"/>'
    ),
    "redo": (
        '<path d="m15 14 5-5-5-5"/>'
        '<path d="M20 9H9.5A5.5 5.5 0 0 0 4 14.5 5.5 5.5 0 0 0 9.5 20H13"/>'
    ),
    "refresh": (
        '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
        '<path d="M3 3v5h5"/>'
        '<path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/>'
        '<path d="M16 16h5v5"/>'
    ),
    "language": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M3 12h18"/>'
        '<path d="M12 3a14.5 14.5 0 0 0 0 18"/>'
        '<path d="M12 3a14.5 14.5 0 0 1 0 18"/>'
    ),
    "moon": '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<path d="M12 2v2"/>'
        '<path d="M12 20v2"/>'
        '<path d="m4.93 4.93 1.41 1.41"/>'
        '<path d="m17.66 17.66 1.41 1.41"/>'
        '<path d="M2 12h2"/>'
        '<path d="M20 12h2"/>'
        '<path d="m6.34 17.66-1.41 1.41"/>'
        '<path d="m19.07 4.93-1.41 1.41"/>'
    ),
    "connection_info": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M12 16v-4"/>'
        '<path d="M12 8h.01"/>'
    ),
    "switch_user": (
        '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/>'
        '<circle cx="9" cy="7" r="4"/>'
        '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/>'
        '<path d="M16 3.13a4 4 0 0 1 0 7.75"/>'
    ),
    "user": (
        '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/>'
        '<circle cx="12" cy="7" r="4"/>'
    ),
    "disconnect": (
        '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>'
        '<polyline points="16 17 21 12 16 7"/>'
        '<line x1="21" x2="9" y1="12" y2="12"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="7"/>'
        '<path d="m21 21-4.3-4.3"/>'
    ),
    "filter_clear": (
        '<polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/>'
        '<path d="m17 14 4 4"/>'
        '<path d="m21 14-4 4"/>'
    ),
    "edit": (
        '<path d="M12 20h9"/>'
        '<path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>'
    ),
    "note": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/>'
        '<path d="M14 2v6h6"/>'
        '<path d="M16 13H8"/>'
        '<path d="M16 17H8"/>'
        '<path d="M10 9H8"/>'
    ),
    "delete": (
        '<path d="M3 6h18"/>'
        '<path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>'
        '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>'
        '<line x1="10" x2="10" y1="11" y2="17"/>'
        '<line x1="14" x2="14" y1="11" y2="17"/>'
    ),
    "export": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7 10 12 15 17 10"/>'
        '<line x1="12" x2="12" y1="15" y2="3"/>'
    ),
    "import": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="17 8 12 3 7 8"/>'
        '<line x1="12" x2="12" y1="3" y2="15"/>'
    ),
    "folder_open": (
        '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>'
    ),
    "shield_check": (
        '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/>'
        '<path d="m9 12 2 2 4-4"/>'
    ),
}

_ICON_ALIASES: dict[str, str] = {
    "envanter": "inventory",
    "ekle": "add_material",
    "konumlar": "locations",
    "gecmis": "history",
    "yedekleme": "backup",
    "geri_al": "undo",
    "ileri_al": "redo",
    "yenile": "refresh",
    "dil": "language",
    "theme_dark": "moon",
    "theme_light": "sun",
    "baglanti_bilgi": "connection_info",
    "kullanici_degis": "switch_user",
    "baglanti_kes": "disconnect",
    "arama": "search",
    "duzenle": "edit",
    "not": "note",
    "sil": "delete",
    "disa_aktar": "export",
    "ice_aktar": "import",
    "klasor_ac": "folder_open",
}

_PIXMAP_CACHE: dict[tuple[str, str, int], QPixmap] = {}
_ICON_CACHE: dict[tuple[str, str, int, str], QIcon] = {}


def _resolve_icon_name(name: str) -> str:
    key = str(name or "").strip()
    canonical = _ICON_ALIASES.get(key, key)
    if canonical not in _ICON_PATHS:
        raise KeyError(f"Bilinmeyen SVG ikon anahtarı: {name!r}")
    return canonical


def available_icons() -> tuple[str, ...]:
    """Kayıtlı tüm kanonik SVG ikon isimlerini döndürür."""
    return tuple(_ICON_PATHS.keys())


def render_svg_pixmap(name: str, color: str, size: int = 18) -> QPixmap:
    """Belirtilen SVG ikonunu HiDPI uyumlu QPixmap olarak render eder ve önbellekler."""
    canonical = _resolve_icon_name(name)
    norm_color = str(color or "#A1A1AA").strip().lower()
    norm_size = max(8, int(size))

    cache_key = (canonical, norm_color, norm_size)
    cached = _PIXMAP_CACHE.get(cache_key)
    if cached is not None and not cached.isNull():
        return cached

    svg_str = _SVG_TEMPLATE.format(color=norm_color, body=_ICON_PATHS[canonical])
    renderer = QSvgRenderer(QByteArray(svg_str.encode("utf-8")))

    dpr = 2
    px_size = norm_size * dpr
    pixmap = QPixmap(px_size, px_size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    if renderer.isValid():
        renderer.render(painter, QRectF(0, 0, px_size, px_size))
    painter.end()

    pixmap.setDevicePixelRatio(float(dpr))
    _PIXMAP_CACHE[cache_key] = pixmap
    return pixmap


def get_icon(
    name: str,
    color: str,
    size: int = 18,
    disabled_color: str | None = None,
) -> QIcon:
    """Dinamik renkli ve önbellekli QIcon üretir."""
    canonical = _resolve_icon_name(name)
    norm_color = str(color or "#A1A1AA").strip().lower()
    norm_disabled = str(disabled_color or "").strip().lower()
    norm_size = max(8, int(size))

    cache_key = (canonical, norm_color, norm_size, norm_disabled)
    cached = _ICON_CACHE.get(cache_key)
    if cached is not None:
        return cached

    icon = QIcon()
    normal_pm = render_svg_pixmap(canonical, norm_color, norm_size)
    icon.addPixmap(normal_pm, QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(normal_pm, QIcon.Mode.Active, QIcon.State.Off)
    if norm_disabled:
        disabled_pm = render_svg_pixmap(canonical, norm_disabled, norm_size)
        icon.addPixmap(disabled_pm, QIcon.Mode.Disabled, QIcon.State.Off)

    _ICON_CACHE[cache_key] = icon
    return icon
