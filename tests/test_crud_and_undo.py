"""Satır bazlı CRUD, detaylı değişiklik logu ve Undo/Redo izolasyon testleri."""

from __future__ import annotations

from pathlib import Path

from src.db import DatabaseManager

DSN = "postgresql://user:pass@localhost:5432/labdb"


def test_crud_users_locations_materials_logs_and_db_size(tmp_path: Path, fake_server):
    db = DatabaseManager(
        connect_fn=fake_server.connect,
        app_data_dir=tmp_path,
        aktif_kullanici="Erdem",
    )
    db.baglanti_kur(DSN)

    # Kullanıcı CRUD
    u1 = db.kullanici_ekle("Erdem")
    u2 = db.kullanici_ekle("Ayşe")
    assert [u["ad"] for u in db.kullanici_listele()] == ["Erdem", "Ayşe"]
    assert db.kullanici_sil("Ayşe") is True
    assert [u["ad"] for u in db.kullanici_listele()] == ["Erdem"]
    assert u1["id"] != u2["id"]

    # Konum CRUD + yeniden adlandırma + silme
    db.konum_ekle("Raf 1")
    db.konum_ekle("Raf 2")
    m1 = db.malzeme_ekle(
        "Hidroklorik Asit",
        [{"deger": "1", "birim": "Litre"}],
        konum="Raf 1",
        notlar="Asit dolabı",
        son_kullanma_tarihi="2027-12-31",
    )
    m2 = db.malzeme_ekle(
        "Sodyum Klorür",
        [{"deger": "500", "birim": "Gram"}],
        konum="Raf 2",
    )
    assert m1["son_kullanma_tarihi"] == "2027-12-31"
    assert m2["son_kullanma_tarihi"] is None

    etkilenen = db.konum_yeniden_adlandir("Raf 1", "Asit Dolabı")
    assert etkilenen == 1
    assert db.malzeme_getir(m1["id"])["konum"] == "Asit Dolabı"

    # Konum silindiğinde bağlı malzemeler 'Yer Belirtilmiyor' olmalı
    assert db.konum_sil("Raf 2") is True
    assert db.malzeme_getir(m2["id"])["konum"] == "Yer Belirtilmiyor"

    # Malzeme arama
    bulunanlar = db.malzeme_listele(arama="hidro")
    assert len(bulunanlar) == 1
    assert bulunanlar[0]["id"] == m1["id"]

    # Malzeme güncelleme ve detaylı değişim logu
    db.malzeme_guncelle(
        m1["id"],
        isim="HCl %37",
        miktarlar=[{"deger": "750", "birim": "ml"}],
        konum="Asit Dolabı",
        notlar="Yeni kapak",
        son_kullanma_tarihi="2028-01-15",
    )
    guncel = db.malzeme_getir(m1["id"])
    assert guncel["isim"] == "HCl %37"
    assert guncel["miktarlar"] == [{"deger": "750", "birim": "ml"}]
    assert guncel["son_kullanma_tarihi"] == "2028-01-15"

    son_log = db.gecmis_listele(limit=1)[0]
    assert son_log["islem"] == "Güncellendi"
    assert "İsim: 'Hidroklorik Asit' -> 'HCl %37'" in son_log["detay"]
    assert "Miktar: [1 Litre] -> [750 ml]" in son_log["detay"]
    assert "SKT: '2027-12-31' -> '2028-01-15'" in son_log["detay"]

    # Veritabanı boyutu (8 MB) ve geçmiş temizleme
    assert db.bulut_boyutunu_getir() == 8.0
    silinen_log_sayisi = db.gecmis_temizle()
    assert silinen_log_sayisi >= 3
    assert db.gecmis_listele() == []


def test_row_level_undo_redo_and_multiuser_isolation(tmp_path: Path, fake_server):
    # İki eşzamanlı istemci: Oturum A (Erdem) ve Oturum B (Zeynep)
    oturum_a = DatabaseManager(
        connect_fn=fake_server.connect,
        app_data_dir=tmp_path / "a",
        aktif_kullanici="Erdem",
        auto_backup=False,
    )
    oturum_b = DatabaseManager(
        connect_fn=fake_server.connect,
        app_data_dir=tmp_path / "b",
        aktif_kullanici="Zeynep",
        auto_backup=False,
    )
    oturum_a.baglanti_kur(DSN, save_to_settings=False)
    oturum_b.baglanti_kur(DSN, save_to_settings=False)

    oturum_a.konum_ekle("Dolap 1")
    m_a = oturum_a.malzeme_ekle(
        "Glikoz",
        [{"deger": "250", "birim": "Gram"}],
        konum="Dolap 1",
        notlar="İlk not",
        son_kullanma_tarihi="2027-05-01",
    )

    # Oturum B bu sırada kendi malzemesini ekler
    m_b = oturum_b.malzeme_ekle(
        "Zeynep Malzemesi",
        [{"deger": "10", "birim": "Adet"}],
        konum="Dolap 1",
    )

    # Oturum A kendi malzemesini günceller -> geri alır -> ileri alır
    oturum_a.malzeme_guncelle(
        m_a["id"],
        isim="D-Glikoz",
        miktarlar=[{"deger": "500", "birim": "Gram"}],
        konum="Dolap 1",
        notlar="Güncel not",
        son_kullanma_tarihi="2028-05-01",
    )
    assert oturum_a.geri_al() is True
    geri_alinan = oturum_a.malzeme_getir(m_a["id"])
    assert geri_alinan["isim"] == "Glikoz"
    assert geri_alinan["miktarlar"] == [{"deger": "250", "birim": "Gram"}]
    assert geri_alinan["son_kullanma_tarihi"] == "2027-05-01"

    # Oturum B'nin kaydı kesinlikle etkilenmemiş olmalı
    assert oturum_a.malzeme_getir(m_b["id"])["isim"] == "Zeynep Malzemesi"

    assert oturum_a.ileri_al() is True
    assert oturum_a.malzeme_getir(m_a["id"])["isim"] == "D-Glikoz"

    # Oturum A malzemesini siler -> geri alır (aynı ID ve alanlarla dönmeli) -> tekrar siler
    oturum_a.malzeme_sil(m_a["id"])
    assert oturum_a.malzeme_getir(m_a["id"]) is None
    assert oturum_a.geri_al() is True
    kurtarilan = oturum_a.malzeme_getir(m_a["id"])
    assert kurtarilan is not None
    assert kurtarilan["isim"] == "D-Glikoz"
    assert kurtarilan["son_kullanma_tarihi"] == "2028-05-01"
    assert oturum_a.malzeme_getir(m_b["id"]) is not None

    # Konum yeniden adlandırma geri alma: yalnızca o işlemde taşınan malzemeler geri döner
    oturum_a.konum_yeniden_adlandir("Dolap 1", "Dolap Yeni")
    assert oturum_a.malzeme_getir(m_a["id"])["konum"] == "Dolap Yeni"
    assert oturum_a.malzeme_getir(m_b["id"])["konum"] == "Dolap Yeni"
    assert oturum_a.geri_al() is True
    assert oturum_a.malzeme_getir(m_a["id"])["konum"] == "Dolap 1"
    assert oturum_a.malzeme_getir(m_b["id"])["konum"] == "Dolap 1"

    # Oturum A eklemeyi geri alırsa yalnızca kendi eklediği satırlar silinir, m_b kalır
    oturum_a.ileri_al()  # Dolap Yeni
    oturum_a.geri_al()   # Dolap 1
    assert oturum_a.malzeme_getir(m_b["id"]) is not None
