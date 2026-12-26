"""Otomatik 5'li yedekleme rotasyonu ve CSV/JSON transfer testleri."""

from __future__ import annotations

import json
import re
from pathlib import Path

from src import backup
from src.db import DatabaseManager

DSN = "postgresql://user:pass@localhost:5432/labdb"


def test_auto_backup_rotation_keeps_max_5_and_millisecond_unique(tmp_path: Path):
    yedek_dir = tmp_path / "Yedekler"
    olusturulanlar: list[Path] = []
    for idx in range(7):
        yol = backup.otomatik_yedek_al(
            {"malzemeler": [{"id": idx + 1, "isim": f"Madde {idx + 1}"}]},
            app_data_dir=tmp_path,
            max_yedek=5,
        )
        olusturulanlar.append(yol)
        assert re.fullmatch(r"oto_yedek_\d{8}_\d{6}_\d{3}\.json", yol.name)

    kalanlar = sorted(yedek_dir.glob("oto_yedek_*.json"))
    assert len(kalanlar) == 5
    # En son eklenen 5 yedek korunmuş olmalı
    assert kalanlar == sorted(olusturulanlar[-5:])


def test_csv_export_import_roundtrip_and_legacy_5_column_compatibility(
    tmp_path: Path, fake_server
):
    db = DatabaseManager(
        connect_fn=fake_server.connect,
        app_data_dir=tmp_path,
        aktif_kullanici="Erdem",
    )
    db.baglanti_kur(DSN)
    db.konum_ekle("Z Dolabı")
    db.konum_ekle("A Dolabı")

    db.malzeme_ekle(
        "Kloroform",
        [{"deger": "1", "birim": "Litre"}],
        konum="Z Dolabı",
        notlar="Çeker ocakta sakla",
        son_kullanma_tarihi="2027-08-01",
    )
    db.malzeme_ekle(
        "Aseton",
        [{"deger": "500", "birim": "ml"}, {"deger": "2", "birim": "Şişe"}],
        konum="A Dolabı",
        notlar="",
        son_kullanma_tarihi=None,
    )

    csv_yolu = tmp_path / "export.csv"
    db.csv_disa_aktar(csv_yolu)

    # UTF-8 BOM, ';' ayracı ve konuma göre sıralama doğrulaması
    raw_bytes = csv_yolu.read_bytes()
    assert raw_bytes.startswith(b"\xef\xbb\xbf")
    lines = csv_yolu.read_text(encoding="utf-8-sig").splitlines()
    assert lines[0] == "ID;Konum;Malzeme Adi;Miktarlar;Notlar;Son Kullanma Tarihi"
    assert lines[1].split(";")[1] == "A Dolabı"
    assert lines[2].split(";")[1] == "Z Dolabı"
    assert lines[2].split(";")[5] == "2027-08-01"

    # Yeni CSV'yi içe aktar
    db.malzeme_sil(db.malzeme_listele("Aseton")[0]["id"])
    yuklenen_sayi = db.csv_ice_aktar(csv_yolu)
    assert yuklenen_sayi == 2
    assert db.malzeme_listele("Kloroform")[0]["son_kullanma_tarihi"] == "2027-08-01"
    assert db.malzeme_listele("Aseton")[0]["miktarlar"] == [
        {"deger": "500", "birim": "ml"},
        {"deger": "2", "birim": "Şişe"},
    ]

    # Eski 5 sütunlu (SKT sütunu olmayan) CSV ile geriye uyumluluk
    eski_csv = tmp_path / "eski_v2.csv"
    eski_csv.write_text(
        "\ufeffID;Konum;Malzeme Adi;Miktarlar;Notlar\n"
        "55;Yeni Dolap;Toluene;2.5 Litre;Eski format notu\n",
        encoding="utf-8",
    )
    assert db.csv_ice_aktar(eski_csv) == 1
    tol = db.malzeme_getir(55)
    assert tol is not None
    assert tol["isim"] == "Toluene"
    assert tol["konum"] == "Yeni Dolap"
    assert tol["son_kullanma_tarihi"] is None


def test_json_export_and_import_roundtrip(tmp_path: Path, fake_server):
    db = DatabaseManager(
        connect_fn=fake_server.connect,
        app_data_dir=tmp_path,
        aktif_kullanici="Erdem",
    )
    db.baglanti_kur(DSN)
    db.kullanici_ekle("Erdem")
    db.konum_ekle("Dolap X")
    db.malzeme_ekle(
        "Bakır Sülfat",
        [{"deger": "250", "birim": "Gram"}],
        konum="Dolap X",
        notlar="Mavi kristal",
        son_kullanma_tarihi="2029-03-10",
    )

    json_yolu = tmp_path / "tam_yedek.json"
    db.json_disa_aktar(json_yolu)
    icerik = json.loads(json_yolu.read_text(encoding="utf-8"))
    assert icerik["kullanicilar"] == ["Erdem"]
    assert icerik["konumlar"] == ["Dolap X"]
    assert len(icerik["malzemeler"]) == 1

    # Veritabanını değiştirip JSON'dan geri yükle
    db.malzeme_ekle("Geçici", [{"deger": "1", "birim": "Adet"}])
    assert len(db.malzeme_listele()) == 2

    ozet = db.json_ice_aktar(json_yolu)
    assert ozet["malzemeler"] == 1
    malzemeler = db.malzeme_listele()
    assert len(malzemeler) == 1
    assert malzemeler[0]["isim"] == "Bakır Sülfat"
    assert malzemeler[0]["son_kullanma_tarihi"] == "2029-03-10"
