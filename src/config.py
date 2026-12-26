"""Uygulama yapılandırma, veri yolları, dönen loglama, tema ve dil modülü."""

from __future__ import annotations

import json
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QStandardPaths

APP_NAME = "BulutEnvanterSistemi"
APP_VERSION = "3.0"

BIRIMLER: list[str] = [
    "Adet",
    "Litre",
    "ml",
    "Kg",
    "Gram",
    "mg",
    "Kutu",
    "Koli",
    "Paket",
    "Rulo",
    "Şişe",
]

VALID_THEME_MODES: tuple[str, ...] = ("system", "dark", "light")

DEFAULT_SETTINGS: dict[str, str] = {
    "son_link": "",
    "tema": "system",
    "dil": "TR",
}

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "arkaplan": "#121212",
        "kart": "#1E1E1E",
        "kart_ikincil": "#27272A",
        "kenarlik": "#3F3F46",
        "girdi_arkaplan": "#18181B",
        "vurgu_mavi": "#3B82F6",
        "vurgu_mavi_hover": "#2563EB",
        "basari_yesil": "#10B981",
        "uyari_sari": "#F59E0B",
        "tehlike_kirmizi": "#EF4444",
        "metin_ana": "#FFFFFF",
        "metin_ikincil": "#A1A1AA",
    },
    "light": {
        "arkaplan": "#F3F4F6",
        "kart": "#FFFFFF",
        "kart_ikincil": "#F9FAFB",
        "kenarlik": "#E5E7EB",
        "girdi_arkaplan": "#FFFFFF",
        "vurgu_mavi": "#2563EB",
        "vurgu_mavi_hover": "#1D4ED8",
        "basari_yesil": "#059669",
        "uyari_sari": "#D97706",
        "tehlike_kirmizi": "#DC2626",
        "metin_ana": "#111827",
        "metin_ikincil": "#6B7280",
    },
}

TEMA_RENKLER: dict[str, str] = dict(THEMES["dark"])
AKTIF_TEMA: str = "dark"
DIL: str = "TR"

LOCALIZED: dict[str, dict[str, str]] = {
    "TR": {
        "menu": "MENÜ",
        "envanter": "Envanter Listesi",
        "ekle": "Malzeme Ekle",
        "konumlar": "Konum Yönetimi",
        "gecmis": "İşlem Geçmişi",
        "yedekleme": "Yedekleme",
        "geri_al": "Geri Al",
        "ileri_al": "İleri Al",
        "kullanici_degis": "Kullanıcı Değiştir",
        "tema_degis": "Tema Değiştir",
        "baglanti_bilgi": "Bağlantı Bilgim",
        "baglanti_kes": "Bağlantıyı Kes",
        "arama_label": "Malzeme ve Konum Ara...",
        "uygulama_baslik": f"Bulut Envanter Sistemi v{APP_VERSION}",
        "sonuc_yok": "Sonuç Bulunamadı",
        "excel_aktar": "Excel'e Aktar",
        "temizle": "Temizle",
        "kaydet": "Kaydet",
        "skt": "Son Kullanma Tarihi",
        "skt_opsiyonel": "Son Kullanma Tarihi (Opsiyonel)",
        "yer_belirtilmiyor": "Yer Belirtilmiyor",
        "baglanti_hatasi": "Veritabanı bağlantısı kurulamadı: {detay}",
        "gecersiz_link": "Geçersiz PostgreSQL bağlantı linki. Link 'postgresql://' veya 'postgres://' ile başlamalıdır.",
        "yedek_hatasi": "Yedekleme/transfer işlemi başarısız: {detay}",
        "geri_alindi": "İşlem geri alındı.",
        "ileri_alindi": "İşlem ileri alındı.",
    },
    "EN": {
        "menu": "MENU",
        "envanter": "Inventory List",
        "ekle": "Add Material",
        "konumlar": "Location Mgmt",
        "gecmis": "Transaction Logs",
        "yedekleme": "Backup && Safety",
        "geri_al": "Undo",
        "ileri_al": "Redo",
        "kullanici_degis": "Change User",
        "tema_degis": "Toggle Theme",
        "baglanti_bilgi": "Connection Info",
        "baglanti_kes": "Disconnect",
        "arama_label": "Search Material or Location...",
        "uygulama_baslik": f"Cloud Inventory System v{APP_VERSION}",
        "sonuc_yok": "No Results Found",
        "excel_aktar": "Export to Excel",
        "temizle": "Clear Form",
        "kaydet": "Save Data",
        "skt": "Expiration Date",
        "skt_opsiyonel": "Expiration Date (Optional)",
        "yer_belirtilmiyor": "Not Specified",
        "baglanti_hatasi": "Database connection failed: {detay}",
        "gecersiz_link": "Invalid PostgreSQL connection link. Link must start with 'postgresql://' or 'postgres://'.",
        "yedek_hatasi": "Backup/transfer operation failed: {detay}",
        "geri_alindi": "Action undone.",
        "ileri_alindi": "Action redone.",
    },
}

_APP_DATA_DIR_OVERRIDE: Path | None = None
_LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


class ConfigError(RuntimeError):
    """Yapılandırma ve dosya yolu işlemlerinde oluşan hatalar."""


def dil(tr_metin: str, en_metin: str, lang: str | None = None) -> str:
    """Aktif dile veya verilen dil koduna göre TR/EN metin döndürür."""
    hedef_dil = (lang or DIL).upper()
    return tr_metin if hedef_dil == "TR" else en_metin


def t(key: str, lang: str | None = None, **kwargs: Any) -> str:
    """LOCALIZED sözlüğünden çeviri anahtarını çözer."""
    hedef_dil = (lang or DIL).upper()
    if hedef_dil not in LOCALIZED:
        hedef_dil = "TR"
    sozluk = LOCALIZED[hedef_dil]
    metin = sozluk.get(key, LOCALIZED["TR"].get(key, key))
    if kwargs:
        try:
            return metin.format(**kwargs)
        except (KeyError, ValueError):
            return metin
    return metin


def set_app_data_dir_override(path: str | os.PathLike[str] | None) -> None:
    """Testler için uygulama veri dizini override değerini ayarlar."""
    global _APP_DATA_DIR_OVERRIDE
    _APP_DATA_DIR_OVERRIDE = Path(path) if path is not None else None


def get_app_data_dir(app_data_dir: str | os.PathLike[str] | None = None) -> Path:
    """İşletim sistemine uygun uygulama veri dizinini çözer ve oluşturur."""
    if app_data_dir is not None:
        target = Path(app_data_dir)
    elif _APP_DATA_DIR_OVERRIDE is not None:
        target = _APP_DATA_DIR_OVERRIDE
    else:
        if not QCoreApplication.applicationName():
            QCoreApplication.setApplicationName(APP_NAME)
        raw_location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppDataLocation
        )
        if not raw_location:
            target = Path.home() / ".local" / "share" / APP_NAME
        else:
            target = Path(raw_location)
            if target.name != APP_NAME:
                target = target / APP_NAME

    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ConfigError(
            dil(
                f"Uygulama veri dizini oluşturulamadı ({target}): {exc}",
                f"Could not create application data directory ({target}): {exc}",
            )
        ) from exc
    return target


def setup_logging(app_data_dir: str | os.PathLike[str] | None = None) -> logging.Logger:
    """Uygulama veri dizininde app.log için RotatingFileHandler kurar."""
    logger = logging.getLogger(APP_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    data_dir = get_app_data_dir(app_data_dir)
    log_file = (data_dir / "app.log").resolve()

    # Aynı hedef dosyaya bağlı aktif bir handler varsa yeniden açma;
    # farklı bir dizine geçildiyse eski handler'ı kapatarak Windows kilitlerini önle.
    mevcut_handler = None
    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            try:
                handler_path = Path(handler.baseFilename).resolve()
            except OSError:
                handler_path = None
            if handler_path == log_file:
                mevcut_handler = handler
            else:
                handler.close()
                logger.removeHandler(handler)

    if mevcut_handler is None:
        try:
            file_handler = RotatingFileHandler(
                log_file,
                maxBytes=2 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
        except OSError as exc:
            raise ConfigError(
                dil(
                    f"Log dosyası açılamadı ({log_file}): {exc}",
                    f"Could not open log file ({log_file}): {exc}",
                )
            ) from exc
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
        logger.addHandler(file_handler)

    return logger


def get_logger(
    name: str = APP_NAME,
    app_data_dir: str | os.PathLike[str] | None = None,
) -> logging.Logger:
    """Kök uygulama loglayıcısını garanti ederek alt logger döndürür."""
    root_logger = setup_logging(app_data_dir=app_data_dir)
    if name == APP_NAME or name.startswith(f"{APP_NAME}."):
        return logging.getLogger(name)
    return root_logger.getChild(name)


def close_logging() -> None:
    """Açık tüm RotatingFileHandler nesnelerini kapatıp temizler."""
    logger = logging.getLogger(APP_NAME)
    for handler in list(logger.handlers):
        try:
            handler.close()
        except OSError:
            pass
        logger.removeHandler(handler)


def resolve_system_color_scheme() -> str:
    """İşletim sistemi renk şemasını ('light' veya 'dark') algılar."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is not None:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Light:
                return "light"
            if scheme == Qt.ColorScheme.Dark:
                return "dark"
    except (ImportError, RuntimeError, AttributeError):
        pass
    return "dark"


def aktif_tema_degistir(mod: str) -> dict[str, str]:
    """Aktif temayı ('system', 'dark' veya 'light') günceller ve renk sözlüğünü döndürür."""
    global AKTIF_TEMA
    normalized = str(mod or "dark").strip().lower()
    if normalized == "system":
        normalized = resolve_system_color_scheme()
    elif normalized not in THEMES:
        normalized = "dark"
    AKTIF_TEMA = normalized
    TEMA_RENKLER.clear()
    TEMA_RENKLER.update(THEMES[normalized])
    return dict(TEMA_RENKLER)


def get_theme_colors(mod: str | None = None) -> dict[str, str]:
    """Belirtilen veya aktif temanın renk token kopyasını döndürür."""
    if mod is None:
        return dict(TEMA_RENKLER)
    normalized = str(mod).strip().lower()
    if normalized == "system":
        normalized = resolve_system_color_scheme()
    return dict(THEMES.get(normalized, THEMES["dark"]))


def aktif_dil_degistir(yeni_dil: str) -> str:
    """Aktif dili ('TR' veya 'EN') günceller."""
    global DIL
    normalized = str(yeni_dil or "TR").strip().upper()
    if normalized not in LOCALIZED:
        normalized = "TR"
    DIL = normalized
    return DIL


def get_active_language() -> str:
    """Aktif dil kodunu döndürür."""
    return DIL


def _normalize_settings(raw: dict[str, Any]) -> dict[str, str]:
    son_link = raw.get("son_link", "")
    son_link_str = son_link.strip() if isinstance(son_link, str) else ""

    tema_raw = str(raw.get("tema", DEFAULT_SETTINGS["tema"])).strip().lower()
    tema = tema_raw if tema_raw in VALID_THEME_MODES else DEFAULT_SETTINGS["tema"]

    dil_raw = str(raw.get("dil", DEFAULT_SETTINGS["dil"])).strip().upper()
    lang = dil_raw if dil_raw in LOCALIZED else DEFAULT_SETTINGS["dil"]

    return {
        "son_link": son_link_str,
        "tema": tema,
        "dil": lang,
    }


def save_settings(
    settings: dict[str, Any],
    app_data_dir: str | os.PathLike[str] | None = None,
) -> Path:
    """Ayarları settings.json dosyasına UTF-8 JSON olarak yazar."""
    data_dir = get_app_data_dir(app_data_dir)
    logger = get_logger("config", app_data_dir=data_dir)
    settings_file = data_dir / "settings.json"
    normalized = _normalize_settings(settings)

    try:
        with settings_file.open("w", encoding="utf-8") as f:
            json.dump(normalized, f, ensure_ascii=False, indent=4)
    except OSError as exc:
        msg = dil(
            f"Ayar dosyası kaydedilemedi ({settings_file}): {exc}",
            f"Could not save settings file ({settings_file}): {exc}",
        )
        logger.error(msg)
        raise ConfigError(msg) from exc

    aktif_tema_degistir(normalized["tema"])
    aktif_dil_degistir(normalized["dil"])
    return settings_file


def load_settings(
    app_data_dir: str | os.PathLike[str] | None = None,
    legacy_path: str | os.PathLike[str] | None = None,
) -> dict[str, str]:
    """settings.json dosyasını okur; yoksa eski yerel_hafiza.json'dan tek seferlik son_link aktarır."""
    data_dir = get_app_data_dir(app_data_dir)
    logger = get_logger("config", app_data_dir=data_dir)
    settings_file = data_dir / "settings.json"

    if legacy_path is not None:
        legacy_file = Path(legacy_path)
    elif app_data_dir is None and _APP_DATA_DIR_OVERRIDE is None:
        legacy_file = Path("yerel_hafiza.json")
    else:
        legacy_file = data_dir / "yerel_hafiza.json"

    if not settings_file.exists():
        ayarlar = dict(DEFAULT_SETTINGS)
        if legacy_file.exists():
            try:
                with legacy_file.open("r", encoding="utf-8") as f:
                    eski_veri = json.load(f)
                if isinstance(eski_veri, dict) and isinstance(eski_veri.get("son_link"), str):
                    ayarlar["son_link"] = eski_veri["son_link"].strip()
                    save_settings(ayarlar, app_data_dir=data_dir)
                    logger.info(
                        "Eski yerel_hafiza.json dosyasından son_link settings.json dosyasına aktarıldı."
                    )
                    return ayarlar
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning(
                    "Eski yerel_hafiza.json okunamadı, varsayılan ayarlarla devam ediliyor: %s",
                    exc,
                )
        aktif_tema_degistir(ayarlar["tema"])
        aktif_dil_degistir(ayarlar["dil"])
        return ayarlar

    try:
        with settings_file.open("r", encoding="utf-8") as f:
            raw_data = json.load(f)
        if not isinstance(raw_data, dict):
            raise ConfigError(
                dil(
                    "Ayar dosyası geçerli bir JSON nesnesi değil.",
                    "Settings file is not a valid JSON object.",
                )
            )
    except (OSError, json.JSONDecodeError) as exc:
        msg = dil(
            f"Ayar dosyası okunamadı ({settings_file}): {exc}",
            f"Could not read settings file ({settings_file}): {exc}",
        )
        logger.error(msg)
        raise ConfigError(msg) from exc

    normalized = _normalize_settings(raw_data)
    aktif_tema_degistir(normalized["tema"])
    aktif_dil_degistir(normalized["dil"])
    return normalized


def update_settings(
    app_data_dir: str | os.PathLike[str] | None = None,
    legacy_path: str | os.PathLike[str] | None = None,
    **updates: Any,
) -> dict[str, str]:
    """Mevcut ayarları günceller ve settings.json'a kaydeder."""
    current = load_settings(app_data_dir=app_data_dir, legacy_path=legacy_path)
    merged = {**current, **updates}
    save_settings(merged, app_data_dir=app_data_dir)
    return _normalize_settings(merged)
