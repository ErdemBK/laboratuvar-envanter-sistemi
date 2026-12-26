"""Otomatik döngüsel yerel yedekleme ve CSV/JSON içe-dışa aktarma modülü."""

from __future__ import annotations

import csv
import datetime
import json
import os
from pathlib import Path
from typing import Any

from src.config import dil, get_app_data_dir, get_logger

CSV_HEADERS = [
    "ID",
    "Konum",
    "Malzeme Adi",
    "Miktarlar",
    "Notlar",
    "Son Kullanma Tarihi",
]

GECMIS_CSV_HEADERS = [
    "Islem",
    "Tarih",
    "Kullanici",
    "Detay",
]


class BackupError(RuntimeError):
    """Yedekleme ve dosya transferi sırasında oluşan hatalar."""


def _format_miktarlar(miktarlar: Any) -> str:
    if not isinstance(miktarlar, list):
        return ""
    parcalar: list[str] = []
    for item in miktarlar:
        if isinstance(item, dict):
            deger = str(item.get("deger", "")).strip()
            birim = str(item.get("birim", "")).strip()
            birlesik = f"{deger} {birim}".strip()
            if birlesik:
                parcalar.append(birlesik)
    return ", ".join(parcalar)


def _parse_miktarlar(miktar_str: str) -> list[dict[str, str]]:
    miktarlar: list[dict[str, str]] = []
    for parca in miktar_str.split(","):
        temiz = parca.strip()
        if not temiz:
            continue
        bolumler = temiz.split(None, 1)
        if len(bolumler) >= 2:
            miktarlar.append({"deger": bolumler[0].strip(), "birim": bolumler[1].strip()})
        else:
            miktarlar.append({"deger": bolumler[0].strip(), "birim": "Adet"})
    return miktarlar


def _normalize_miktarlar_list(miktarlar: Any) -> list[dict[str, str]]:
    if isinstance(miktarlar, str):
        try:
            miktarlar = json.loads(miktarlar)
        except json.JSONDecodeError:
            return _parse_miktarlar(miktarlar)
    if not isinstance(miktarlar, list):
        return []
    sonuc: list[dict[str, str]] = []
    for item in miktarlar:
        if isinstance(item, dict):
            deger = str(item.get("deger", "")).strip()
            birim = str(item.get("birim", "Adet")).strip() or "Adet"
            if deger:
                sonuc.append({"deger": deger, "birim": birim})
    return sonuc


def otomatik_yedek_al(
    veri_sozlugu: dict[str, Any],
    app_data_dir: str | os.PathLike[str] | None = None,
    max_yedek: int = 5,
) -> Path:
    """Yedekler/ altına milisaniye zaman damgalı JSON yedeği yazar ve en fazla son N dosyayı tutar."""
    data_dir = get_app_data_dir(app_data_dir)
    logger = get_logger("backup", app_data_dir=data_dir)
    yedek_dir = data_dir / "Yedekler"

    try:
        yedek_dir.mkdir(parents=True, exist_ok=True)
        dt = datetime.datetime.now()
        while True:
            zaman_etiketi = dt.strftime("%Y%m%d_%H%M%S_") + f"{dt.microsecond // 1000:03d}"
            hedef = yedek_dir / f"oto_yedek_{zaman_etiketi}.json"
            if not hedef.exists():
                break
            # Aynı milisaniye içinde ardışık yazımlarda dosya ezilmesini önle.
            dt += datetime.timedelta(milliseconds=1)

        with hedef.open("w", encoding="utf-8") as f:
            json.dump(veri_sozlugu, f, ensure_ascii=False, indent=2)

        dosyalar = sorted(yedek_dir.glob("oto_yedek_*.json"))
        while len(dosyalar) > max(1, max_yedek):
            en_eski = dosyalar.pop(0)
            en_eski.unlink()

        return hedef
    except (OSError, TypeError, ValueError) as exc:
        msg = dil(
            f"Otomatik yerel yedek oluşturulamadı: {exc}",
            f"Could not create automatic local backup: {exc}",
        )
        logger.error(msg)
        raise BackupError(msg) from exc


def csv_disa_aktar(
    malzemeler: list[dict[str, Any]],
    dosya_yolu: str | os.PathLike[str],
    app_data_dir: str | os.PathLike[str] | None = None,
) -> Path:
    """Malzeme listesini utf-8-sig, ';' ayraçlı ve konuma göre sıralı CSV dosyasına yazar."""
    logger = get_logger("backup", app_data_dir=app_data_dir)
    hedef = Path(dosya_yolu)

    try:
        if hedef.parent:
            hedef.parent.mkdir(parents=True, exist_ok=True)

        sirali = sorted(
            malzemeler,
            key=lambda m: (
                str(m.get("konum") or "Yer Belirtilmiyor").lower(),
                str(m.get("isim") or "").lower(),
            ),
        )

        with hedef.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";", lineterminator="\n")
            writer.writerow(CSV_HEADERS)
            for m in sirali:
                notlar = str(m.get("notlar") or "").replace("\r\n", " ").replace("\n", " ")
                skt = str(m.get("son_kullanma_tarihi") or "").strip()
                writer.writerow(
                    [
                        m.get("id", ""),
                        m.get("konum") or "Yer Belirtilmiyor",
                        m.get("isim") or "",
                        _format_miktarlar(m.get("miktarlar", [])),
                        notlar,
                        skt,
                    ]
                )
        return hedef
    except OSError as exc:
        msg = dil(
            f"CSV dışa aktarma başarısız ({hedef}): {exc}",
            f"CSV export failed ({hedef}): {exc}",
        )
        logger.error(msg)
        raise BackupError(msg) from exc


def gecmis_csv_disa_aktar(
    gecmis_listesi: list[dict[str, Any]],
    dosya_yolu: str | os.PathLike[str],
    app_data_dir: str | os.PathLike[str] | None = None,
) -> Path:
    """İşlem geçmişi kayıtlarını utf-8-sig ve ';' ayraçlı CSV dosyasına yazar."""
    logger = get_logger("backup", app_data_dir=app_data_dir)
    hedef = Path(dosya_yolu)

    try:
        if hedef.parent:
            hedef.parent.mkdir(parents=True, exist_ok=True)
        with hedef.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";", lineterminator="\n")
            writer.writerow(GECMIS_CSV_HEADERS)
            for item in gecmis_listesi:
                detay = str(item.get("detay") or "").replace("\r\n", " ").replace("\n", " ")
                writer.writerow(
                    [
                        str(item.get("islem") or ""),
                        str(item.get("tarih") or ""),
                        str(item.get("kullanici") or ""),
                        detay,
                    ]
                )
        return hedef
    except OSError as exc:
        msg = dil(
            f"Geçmiş CSV dışa aktarma başarısız ({hedef}): {exc}",
            f"History CSV export failed ({hedef}): {exc}",
        )
        logger.error(msg)
        raise BackupError(msg) from exc


def csv_ice_aktar_oku(
    dosya_yolu: str | os.PathLike[str],
    app_data_dir: str | os.PathLike[str] | None = None,
) -> list[dict[str, Any]]:
    """Hem eski 5 sütunlu hem yeni SKT sütunlu CSV dosyalarını okuyup normalize eder."""
    logger = get_logger("backup", app_data_dir=app_data_dir)
    kaynak = Path(dosya_yolu)

    if not kaynak.exists():
        msg = dil(
            f"CSV dosyası bulunamadı: {kaynak}",
            f"CSV file not found: {kaynak}",
        )
        logger.error(msg)
        raise BackupError(msg)

    try:
        with kaynak.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, delimiter=";")
            satirlar = [row for row in reader if any(cell.strip() for cell in row)]
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        msg = dil(
            f"CSV dosyası okunamadı ({kaynak}): {exc}",
            f"Could not read CSV file ({kaynak}): {exc}",
        )
        logger.error(msg)
        raise BackupError(msg) from exc

    if not satirlar:
        return []

    ilk_satir_kucuk = [c.strip().lower() for c in satirlar[0]]
    baslangic_idx = 0
    if ilk_satir_kucuk and (
        ilk_satir_kucuk[0] == "id"
        or (len(ilk_satir_kucuk) >= 3 and "malzeme" in ilk_satir_kucuk[2])
    ):
        baslangic_idx = 1

    malzemeler: list[dict[str, Any]] = []
    for idx, row in enumerate(satirlar[baslangic_idx:], start=baslangic_idx + 1):
        if len(row) < 4:
            msg = dil(
                f"CSV satır {idx} geçersiz formatta (en az 4 sütun bekleniyor).",
                f"CSV row {idx} has invalid format (at least 4 columns expected).",
            )
            logger.error(msg)
            raise BackupError(msg)

        id_ham = row[0].strip()
        malzeme_id = int(id_ham) if id_ham.isdigit() else None
        konum = row[1].strip() or "Yer Belirtilmiyor"
        isim = row[2].strip()
        if not isim:
            msg = dil(
                f"CSV satır {idx} içinde malzeme adı boş olamaz.",
                f"Material name cannot be empty in CSV row {idx}.",
            )
            logger.error(msg)
            raise BackupError(msg)

        miktarlar = _parse_miktarlar(row[3])
        notlar = row[4].strip() if len(row) > 4 else ""
        skt_ham = row[5].strip() if len(row) > 5 else ""
        son_kullanma_tarihi = skt_ham if skt_ham else None

        malzemeler.append(
            {
                "id": malzeme_id,
                "isim": isim,
                "konum": konum,
                "miktarlar": miktarlar,
                "notlar": notlar,
                "son_kullanma_tarihi": son_kullanma_tarihi,
            }
        )

    return malzemeler


def json_disa_aktar(
    veri_sozlugu: dict[str, Any],
    dosya_yolu: str | os.PathLike[str],
    app_data_dir: str | os.PathLike[str] | None = None,
) -> Path:
    """Tüm veritabanı içeriğini JSON dosyasına dışa aktarır."""
    logger = get_logger("backup", app_data_dir=app_data_dir)
    hedef = Path(dosya_yolu)

    payload = {
        "kullanicilar": list(veri_sozlugu.get("kullanicilar", [])),
        "konumlar": list(veri_sozlugu.get("konumlar", [])),
        "malzemeler": list(veri_sozlugu.get("malzemeler", [])),
        "gecmis": list(veri_sozlugu.get("gecmis", [])),
    }

    try:
        if hedef.parent:
            hedef.parent.mkdir(parents=True, exist_ok=True)
        with hedef.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=4)
        return hedef
    except (OSError, TypeError, ValueError) as exc:
        msg = dil(
            f"JSON dışa aktarma başarısız ({hedef}): {exc}",
            f"JSON export failed ({hedef}): {exc}",
        )
        logger.error(msg)
        raise BackupError(msg) from exc


def json_ice_aktar_oku(
    dosya_yolu: str | os.PathLike[str],
    app_data_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Tam JSON yedeğini (v2.0 ve v3.0 uyumlu) okuyup normalize eder."""
    logger = get_logger("backup", app_data_dir=app_data_dir)
    kaynak = Path(dosya_yolu)

    if not kaynak.exists():
        msg = dil(
            f"JSON dosyası bulunamadı: {kaynak}",
            f"JSON file not found: {kaynak}",
        )
        logger.error(msg)
        raise BackupError(msg)

    try:
        with kaynak.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = dil(
            f"JSON dosyası okunamadı ({kaynak}): {exc}",
            f"Could not read JSON file ({kaynak}): {exc}",
        )
        logger.error(msg)
        raise BackupError(msg) from exc

    if not isinstance(raw, dict):
        msg = dil(
            "JSON dosyası geçerli bir veritabanı yedeği nesnesi değil.",
            "JSON file is not a valid database backup object.",
        )
        logger.error(msg)
        raise BackupError(msg)

    kullanicilar: list[str] = []
    for item in raw.get("kullanicilar", []) or []:
        ad = item.get("ad", "") if isinstance(item, dict) else str(item)
        ad = ad.strip()
        if ad and ad not in kullanicilar:
            kullanicilar.append(ad)

    konumlar: list[str] = []
    for item in raw.get("konumlar", []) or []:
        ad = item.get("ad", "") if isinstance(item, dict) else str(item)
        ad = ad.strip()
        if ad and ad != "Yer Belirtilmiyor" and ad not in konumlar:
            konumlar.append(ad)

    malzemeler: list[dict[str, Any]] = []
    for item in raw.get("malzemeler", []) or []:
        if not isinstance(item, dict):
            continue
        isim = str(item.get("isim", "")).strip()
        if not isim:
            continue
        raw_id = item.get("id")
        malzeme_id = int(raw_id) if isinstance(raw_id, int) and raw_id > 0 else None
        konum = str(item.get("konum") or "Yer Belirtilmiyor").strip() or "Yer Belirtilmiyor"
        notlar = str(item.get("notlar") or "")
        skt_raw = item.get("son_kullanma_tarihi")
        if skt_raw is None:
            skt_raw = item.get("skt")
        skt = str(skt_raw).strip() if skt_raw else None

        malzemeler.append(
            {
                "id": malzeme_id,
                "isim": isim,
                "konum": konum,
                "miktarlar": _normalize_miktarlar_list(item.get("miktarlar", [])),
                "notlar": notlar,
                "son_kullanma_tarihi": skt,
            }
        )

    gecmis: list[dict[str, str]] = []
    for item in raw.get("gecmis", []) or []:
        if not isinstance(item, dict):
            continue
        gecmis.append(
            {
                "islem": str(item.get("islem") or "Bilgi").strip(),
                "tarih": str(item.get("tarih") or "").strip(),
                "kullanici": str(
                    item.get("kullanici") or item.get("kullanici_ad") or "Bilinmiyor"
                ).strip(),
                "detay": str(item.get("detay") or "").strip(),
            }
        )

    return {
        "kullanicilar": kullanicilar,
        "konumlar": konumlar,
        "malzemeler": malzemeler,
        "gecmis": gecmis,
    }
