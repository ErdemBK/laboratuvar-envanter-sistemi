"""src/config.py için birim testleri."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.config import (
    APP_NAME,
    ConfigError,
    LOCALIZED,
    aktif_dil_degistir,
    aktif_tema_degistir,
    dil,
    get_app_data_dir,
    get_logger,
    get_theme_colors,
    load_settings,
    save_settings,
    set_app_data_dir_override,
    t,
    update_settings,
)


def test_app_data_dir_default_uses_qstandardpaths_app_name(monkeypatch, tmp_path: Path):
    from PySide6.QtCore import QStandardPaths

    monkeypatch.setattr(
        QStandardPaths,
        "writableLocation",
        lambda _loc: str(tmp_path / "AppData" / APP_NAME),
    )
    resolved = get_app_data_dir()
    assert resolved.name == APP_NAME
    assert resolved.exists()


def test_app_data_dir_override_uses_tmp_path(tmp_path: Path):
    custom = tmp_path / "ozel_veri"
    set_app_data_dir_override(custom)
    resolved = get_app_data_dir()
    assert resolved == custom
    assert resolved.exists()


def test_settings_save_load_update_and_corrupt_json_raises(tmp_path: Path):
    saved_path = save_settings(
        {"son_link": "  postgresql://user:pass@localhost/db  ", "tema": "light", "dil": "EN"},
        app_data_dir=tmp_path,
    )
    assert saved_path == tmp_path / "settings.json"

    loaded = load_settings(app_data_dir=tmp_path)
    assert loaded == {
        "son_link": "postgresql://user:pass@localhost/db",
        "tema": "light",
        "dil": "EN",
    }

    updated = update_settings(app_data_dir=tmp_path, tema="dark")
    assert updated["tema"] == "dark"
    assert updated["dil"] == "EN"

    # Bozuk settings.json dosyası loglanmalı ve ConfigError fırlatmalı
    saved_path.write_text("{bozuk_json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(app_data_dir=tmp_path)

    log_file = tmp_path / "app.log"
    assert log_file.exists()
    log_text = log_file.read_text(encoding="utf-8")
    assert "Could not read settings file" in log_text or "Ayar dosyası okunamadı" in log_text


def test_legacy_yerel_hafiza_migrates_once_to_settings(tmp_path: Path):
    legacy = tmp_path / "yerel_hafiza.json"
    legacy.write_text(
        json.dumps({"son_link": "  postgresql://u:p@ep-test.neon.tech/neondb  "}),
        encoding="utf-8",
    )

    first_load = load_settings(app_data_dir=tmp_path, legacy_path=legacy)
    assert first_load["son_link"] == "postgresql://u:p@ep-test.neon.tech/neondb"
    assert (tmp_path / "settings.json").exists()

    # Eski dosyadaki link değişse bile settings.json varken tekrar içe aktarılmamalı
    legacy.write_text(
        json.dumps({"son_link": "postgresql://degismis@host/db"}),
        encoding="utf-8",
    )
    second_load = load_settings(app_data_dir=tmp_path, legacy_path=legacy)
    assert second_load["son_link"] == "postgresql://u:p@ep-test.neon.tech/neondb"


def test_rotating_logger_writes_app_log(tmp_path: Path):
    logger = get_logger("test_mod", app_data_dir=tmp_path)
    logger.info("Test log mesajı")
    log_file = tmp_path / "app.log"
    assert log_file.exists()
    assert "Test log mesajı" in log_file.read_text(encoding="utf-8")


def test_theme_tokens_and_localization():
    dark_colors = aktif_tema_degistir("dark")
    light_colors = aktif_tema_degistir("light")
    assert dark_colors["arkaplan"] != light_colors["arkaplan"]
    assert get_theme_colors("dark")["kart"] == "#1E1E1E"
    assert get_theme_colors("light")["kart"] == "#FFFFFF"

    aktif_dil_degistir("TR")
    assert t("envanter") == LOCALIZED["TR"]["envanter"]
    assert dil("Merhaba", "Hello") == "Merhaba"

    aktif_dil_degistir("EN")
    assert t("envanter") == LOCALIZED["EN"]["envanter"]
    assert dil("Merhaba", "Hello") == "Hello"
