"""İlişkisel PostgreSQL veritabanı, reconnect, CRUD ve satır bazlı Undo/Redo katmanı."""

from __future__ import annotations

import datetime
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TypeVar
from urllib.parse import urlparse

import psycopg2

from src import backup
from src.config import (
    DIL,
    dil,
    get_logger,
    update_settings,
)

T = TypeVar("T")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS kullanicilar (
    id SERIAL PRIMARY KEY,
    ad TEXT UNIQUE NOT NULL,
    olusturma_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS konumlar (
    id SERIAL PRIMARY KEY,
    ad TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS malzemeler (
    id SERIAL PRIMARY KEY,
    isim TEXT NOT NULL,
    konum TEXT NOT NULL DEFAULT 'Yer Belirtilmiyor',
    miktarlar JSONB NOT NULL DEFAULT '[]'::jsonb,
    notlar TEXT NOT NULL DEFAULT '',
    son_kullanma_tarihi TEXT NULL,
    guncellenme_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS gecmis (
    id SERIAL PRIMARY KEY,
    islem TEXT NOT NULL,
    tarih TEXT NOT NULL,
    kullanici TEXT NOT NULL,
    detay TEXT NOT NULL,
    olusturma_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


class DatabaseError(RuntimeError):
    """Veritabanı bağlantısı veya sorgu hataları."""


def _format_db_user_error(exc: BaseException, context: str = "query") -> str:
    """Ham psycopg2 hatasını gizleyip kullanıcı dostu tek satırlık TR/EN özet döndürür."""
    pgcode = str(getattr(exc, "pgcode", "") or "").strip()
    raw_lower = str(exc or "").lower()

    if context == "connect":
        if pgcode == "28P01" or "password authentication failed" in raw_lower:
            return dil(
                "Veritabanı kimlik doğrulaması başarısız. Bağlantı linkindeki kullanıcı/şifreyi kontrol edin.",
                "Database authentication failed. Check the username/password in the connection link.",
            )
        if "could not translate host name" in raw_lower or "name or service not known" in raw_lower:
            return dil(
                "Veritabanı sunucu adresi çözümlenemedi. Bağlantı linkini kontrol edin.",
                "Could not resolve database host name. Check the connection link.",
            )
        if any(
            k in raw_lower
            for k in ("connection refused", "timed out", "timeout", "network is unreachable")
        ):
            return dil(
                "Veritabanı sunucusuna ulaşılamadı. Bağlantı linkini ve ağ erişimini kontrol edin.",
                "Could not reach the database server. Check the connection link and network.",
            )
        if "ssl" in raw_lower:
            return dil(
                "Veritabanı SSL bağlantısı kurulamadı. Bağlantı parametrelerini kontrol edin.",
                "Could not establish SSL connection to database. Check connection parameters.",
            )
        return dil(
            "Veritabanına bağlanılamadı. Ayrıntılar app.log dosyasına kaydedildi.",
            "Could not connect to the database. Details were saved to app.log.",
        )

    if context == "reconnect_failed":
        return dil(
            "Veritabanı bağlantısı koptu; yeniden bağlanma denemesi başarısız oldu.",
            "Database connection lost; reconnect attempt failed.",
        )

    if pgcode == "23505":
        return dil(
            "Bu kayıt zaten veritabanında mevcut.",
            "This record already exists in the database.",
        )
    if pgcode == "23503":
        return dil(
            "İlişkili kayıt bulunduğu için işlem tamamlanamadı.",
            "Operation failed due to a related record.",
        )
    if pgcode in ("42703", "42P01"):
        return dil(
            "Veritabanı tablo şeması beklenen yapıyla uyuşmuyor. Ayrıntılar app.log dosyasına kaydedildi.",
            "Database schema does not match the expected structure. Details were saved to app.log.",
        )
    return dil(
        "Veritabanı işlemi tamamlanamadı. Ayrıntılar app.log dosyasına kaydedildi.",
        "Database operation could not be completed. Details were saved to app.log.",
    )


class InvalidConnectionLinkError(DatabaseError, ValueError):
    """Geçersiz PostgreSQL bağlantı linki hatası."""


@dataclass
class UndoCommand:
    """Satır bazlı geri al / ileri al komut kaydı."""

    action_type: str
    payload: dict[str, Any]


def clean_and_validate_link(link: str) -> str:
    """Bağlantı linkini temizler ve postgresql:// veya postgres:// şemasını doğrular."""
    if not isinstance(link, str):
        raise InvalidConnectionLinkError(
            dil(
                "Bağlantı linki metin formatında olmalıdır.",
                "Connection link must be a text string.",
            )
        )

    cleaned = link.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise InvalidConnectionLinkError(
            dil(
                "Geçersiz bağlantı linki: link boş olamaz ve boşluk içeremez.",
                "Invalid connection link: link cannot be empty or contain whitespace.",
            )
        )

    if not (cleaned.startswith("postgresql://") or cleaned.startswith("postgres://")):
        raise InvalidConnectionLinkError(
            dil(
                "Geçersiz bağlantı linki: 'postgresql://' veya 'postgres://' ile başlamalıdır.",
                "Invalid connection link: must start with 'postgresql://' or 'postgres://'.",
            )
        )

    parsed = urlparse(cleaned)
    if not parsed.hostname:
        raise InvalidConnectionLinkError(
            dil(
                "Geçersiz bağlantı linki: sunucu adresi (host) bulunamadı.",
                "Invalid connection link: server host is missing.",
            )
        )

    return cleaned


def _now_log_str() -> str:
    return datetime.datetime.now().strftime("%d.%m.%Y - %H:%M")


def _normalize_miktarlar(miktarlar: Any) -> list[dict[str, str]]:
    if isinstance(miktarlar, str):
        try:
            miktarlar = json.loads(miktarlar)
        except json.JSONDecodeError:
            return []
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


def _format_miktarlar_ozet(miktarlar: list[dict[str, str]]) -> str:
    return ", ".join(f"{m['deger']} {m['birim']}".strip() for m in miktarlar)


def _normalize_skt(skt: str | None) -> str | None:
    if skt is None:
        return None
    temiz = str(skt).strip()
    return temiz if temiz else None


class DatabaseManager:
    """Çok kullanıcılı, satır bazlı Undo/Redo ve otomatik yedekleme destekli PostgreSQL yöneticisi."""

    def __init__(
        self,
        connect_fn: Callable[..., Any] | None = None,
        app_data_dir: str | os.PathLike[str] | None = None,
        aktif_kullanici: str = "Bilinmiyor",
        auto_backup: bool = True,
    ) -> None:
        self._connect_fn = connect_fn
        self.app_data_dir = app_data_dir
        self.aktif_kullanici = aktif_kullanici
        self.auto_backup = auto_backup
        self.conn: Any = None
        self.aktif_link: str = ""
        self._undo_stack: list[UndoCommand] = []
        self._redo_stack: list[UndoCommand] = []
        self._lock = threading.RLock()
        self._logger = get_logger("db", app_data_dir=app_data_dir)

    def _safe_close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception as exc:
                self._logger.warning("Mevcut veritabanı bağlantısı kapatılırken uyarı: %s", exc)
            finally:
                self.conn = None

    def _safe_rollback(self) -> None:
        if self.conn is not None:
            try:
                self.conn.rollback()
            except Exception as exc:
                self._logger.warning("Rollback sırasında uyarı: %s", exc)

    def _open_raw_connection(self, cleaned_link: str) -> None:
        self._safe_close()
        connector = self._connect_fn or psycopg2.connect
        self.conn = connector(
            cleaned_link,
            connect_timeout=10,
            keepalives=1,
            keepalives_idle=30,
            keepalives_interval=10,
            keepalives_count=5,
        )
        self.conn.autocommit = False

    def _execute_with_retry(self, operation: Callable[[Any], T]) -> T:
        with self._lock:
            if not self.aktif_link and self.conn is None:
                raise DatabaseError(
                    dil(
                        "Aktif veritabanı bağlantısı yok. Önce bağlantı kurun.",
                        "No active database connection. Connect first.",
                    )
                )

            if self.conn is None or getattr(self.conn, "closed", 0):
                try:
                    self._open_raw_connection(self.aktif_link)
                except psycopg2.Error as exc:
                    self._logger.error("Veritabanına yeniden bağlanılamadı: %s", exc)
                    raise DatabaseError(_format_db_user_error(exc, "reconnect_failed")) from exc

            try:
                return operation(self.conn)
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as first_exc:
                self._logger.warning(
                    "Veritabanı bağlantısı koptu veya uyku moduna geçti, 1 kez yeniden bağlanılıyor: %s",
                    first_exc,
                )
                self._safe_close()
                if not self.aktif_link:
                    self._logger.error(
                        "Veritabanı bağlantısı koptu ve yeniden bağlanılamadı: %s",
                        first_exc,
                    )
                    raise DatabaseError(
                        _format_db_user_error(first_exc, "reconnect_failed")
                    ) from first_exc

                try:
                    self._open_raw_connection(self.aktif_link)
                    return operation(self.conn)
                except psycopg2.Error as retry_exc:
                    self._safe_rollback()
                    self._logger.error(
                        "Veritabanı işlemi yeniden bağlanma sonrası başarısız oldu: %s",
                        retry_exc,
                    )
                    raise DatabaseError(
                        _format_db_user_error(retry_exc, "reconnect_failed")
                    ) from retry_exc
            except psycopg2.Error as exc:
                self._safe_rollback()
                self._logger.error("Veritabanı hatası: %s", exc)
                raise DatabaseError(_format_db_user_error(exc, "query")) from exc

    def _trigger_auto_backup(self) -> None:
        if not self.auto_backup:
            return
        try:
            snapshot = self.tam_veri_getir()
            backup.otomatik_yedek_al(snapshot, app_data_dir=self.app_data_dir, max_yedek=5)
        except (DatabaseError, backup.BackupError) as exc:
            self._logger.warning("Otomatik yerel yedekleme atlandı: %s", exc)

    def _insert_gecmis(
        self,
        cur: Any,
        islem: str,
        detay: str,
        kullanici: str | None = None,
        tarih: str | None = None,
    ) -> None:
        aktif_kisi = (kullanici or self.aktif_kullanici or "Bilinmiyor").strip() or "Bilinmiyor"
        zaman = tarih or _now_log_str()
        cur.execute(
            "INSERT INTO gecmis (islem, tarih, kullanici, detay) VALUES (%s, %s, %s, %s)",
            (islem, zaman, aktif_kisi, detay),
        )

    def _sync_malzeme_sequence(self, cur: Any) -> None:
        cur.execute(
            "SELECT setval(pg_get_serial_sequence('malzemeler', 'id'), "
            "COALESCE((SELECT MAX(id) FROM malzemeler), 1), true)"
        )

    def sema_olustur(self) -> None:
        """İlişkisel PostgreSQL tablolarını oluşturur."""

        def _op(conn: Any) -> None:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
            conn.commit()

        self._execute_with_retry(_op)

    def baglanti_kur(self, link: str, save_to_settings: bool = True) -> dict[str, Any]:
        """PostgreSQL bağlantısını kurar ve ilişkisel tabloları oluşturur."""
        cleaned = clean_and_validate_link(link)
        with self._lock:
            self._undo_stack.clear()
            self._redo_stack.clear()

            try:
                self._open_raw_connection(cleaned)
            except psycopg2.Error as exc:
                self._safe_close()
                self.aktif_link = ""
                self._logger.error("PostgreSQL bağlantısı kurulamadı: %s", exc)
                raise DatabaseError(_format_db_user_error(exc, "connect")) from exc

            self.aktif_link = cleaned
            self.sema_olustur()

            if save_to_settings:
                update_settings(app_data_dir=self.app_data_dir, son_link=cleaned)

            return {
                "basarili": True,
                "link": cleaned,
            }

    def baglantiyi_kes(self, clear_saved_link: bool = False) -> None:
        """Aktif veritabanı bağlantısını kapatır ve isteğe bağlı olarak kayıtlı linki temizler."""
        with self._lock:
            self._safe_close()
            self.aktif_link = ""
            self._undo_stack.clear()
            self._redo_stack.clear()
            if clear_saved_link:
                update_settings(app_data_dir=self.app_data_dir, son_link="")

    # --- Kullanıcı CRUD ---

    def kullanici_listele(self) -> list[dict[str, Any]]:
        """Tüm kullanıcıları listeler."""

        def _op(conn: Any) -> list[dict[str, Any]]:
            with conn.cursor() as cur:
                cur.execute("SELECT id, ad, olusturma_tarihi FROM kullanicilar ORDER BY id ASC")
                rows = cur.fetchall()
            conn.commit()
            return [
                {"id": r[0], "ad": r[1], "olusturma_tarihi": str(r[2]) if r[2] else ""}
                for r in rows
            ]

        return self._execute_with_retry(_op)

    def kullanici_ekle(self, ad: str) -> dict[str, Any]:
        """Yeni kullanıcı ekler."""
        temiz_ad = str(ad or "").strip()
        if not temiz_ad:
            raise DatabaseError(
                dil("Kullanıcı adı boş olamaz.", "User name cannot be empty.")
            )

        def _op(conn: Any) -> dict[str, Any]:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM kullanicilar WHERE ad = %s", (temiz_ad,))
                if cur.fetchone():
                    raise DatabaseError(
                        dil(
                            f"'{temiz_ad}' kullanıcısı zaten mevcut.",
                            f"User '{temiz_ad}' already exists.",
                        )
                    )
                cur.execute(
                    "INSERT INTO kullanicilar (ad) VALUES (%s) RETURNING id, ad, olusturma_tarihi",
                    (temiz_ad,),
                )
                row = cur.fetchone()
            conn.commit()
            return {
                "id": row[0],
                "ad": row[1],
                "olusturma_tarihi": str(row[2]) if row[2] else "",
            }

        sonuc = self._execute_with_retry(_op)
        self._trigger_auto_backup()
        return sonuc

    def kullanici_sil(self, ad_veya_id: str | int) -> bool:
        """Kullanıcıyı ad veya ID ile siler."""

        def _op(conn: Any) -> bool:
            with conn.cursor() as cur:
                if isinstance(ad_veya_id, int):
                    cur.execute("DELETE FROM kullanicilar WHERE id = %s RETURNING id", (ad_veya_id,))
                else:
                    cur.execute(
                        "DELETE FROM kullanicilar WHERE ad = %s RETURNING id",
                        (str(ad_veya_id).strip(),),
                    )
                silinen = cur.fetchone()
            conn.commit()
            return silinen is not None

        silindi = self._execute_with_retry(_op)
        if silindi:
            self._trigger_auto_backup()
        return silindi

    # --- Konum CRUD ---

    def konum_listele(self) -> list[dict[str, Any]]:
        """Tüm konumları listeler."""

        def _op(conn: Any) -> list[dict[str, Any]]:
            with conn.cursor() as cur:
                cur.execute("SELECT id, ad FROM konumlar ORDER BY id ASC")
                rows = cur.fetchall()
            conn.commit()
            return [{"id": r[0], "ad": r[1]} for r in rows]

        return self._execute_with_retry(_op)

    def konum_ekle(
        self,
        ad: str,
        kullanici: str | None = None,
        record_undo: bool = True,
    ) -> dict[str, Any]:
        """Yeni konum ekler."""
        temiz_ad = str(ad or "").strip()
        if not temiz_ad or temiz_ad == "Yer Belirtilmiyor":
            raise DatabaseError(
                dil("Geçerli bir konum adı giriniz.", "Please enter a valid location name.")
            )

        def _op(conn: Any) -> dict[str, Any]:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM konumlar WHERE ad = %s", (temiz_ad,))
                if cur.fetchone():
                    raise DatabaseError(
                        dil(
                            f"'{temiz_ad}' konumu zaten mevcut.",
                            f"Location '{temiz_ad}' already exists.",
                        )
                    )
                cur.execute("INSERT INTO konumlar (ad) VALUES (%s) RETURNING id, ad", (temiz_ad,))
                row = cur.fetchone()
            conn.commit()
            return {"id": row[0], "ad": row[1]}

        sonuc = self._execute_with_retry(_op)
        if record_undo:
            self._undo_stack.append(
                UndoCommand(action_type="konum_ekle", payload={"id": sonuc["id"], "ad": sonuc["ad"]})
            )
            self._redo_stack.clear()
        self._trigger_auto_backup()
        return sonuc

    def konum_yeniden_adlandir(
        self,
        eski_ad: str,
        yeni_ad: str,
        kullanici: str | None = None,
        record_undo: bool = True,
    ) -> int:
        """Konum adını günceller ve bağlı malzemelerin konum sütununu SQL UPDATE ile taşır."""
        eski_temiz = str(eski_ad or "").strip()
        yeni_temiz = str(yeni_ad or "").strip()
        if not eski_temiz or not yeni_temiz or yeni_temiz == "Yer Belirtilmiyor":
            raise DatabaseError(
                dil("Geçersiz konum adı.", "Invalid location name.")
            )
        if eski_temiz == yeni_temiz:
            return 0

        def _op(conn: Any) -> tuple[int, list[int]]:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM konumlar WHERE ad = %s", (yeni_temiz,))
                if cur.fetchone():
                    raise DatabaseError(
                        dil(
                            f"'{yeni_temiz}' konumu zaten mevcut.",
                            f"Location '{yeni_temiz}' already exists.",
                        )
                    )

                cur.execute(
                    "UPDATE konumlar SET ad = %s WHERE ad = %s RETURNING id",
                    (yeni_temiz, eski_temiz),
                )
                konum_row = cur.fetchone()
                if not konum_row:
                    raise DatabaseError(
                        dil(
                            f"'{eski_temiz}' konumu bulunamadı.",
                            f"Location '{eski_temiz}' not found.",
                        )
                    )
                konum_id = int(konum_row[0])

                cur.execute(
                    "UPDATE malzemeler SET konum = %s, guncellenme_tarihi = CURRENT_TIMESTAMP "
                    "WHERE konum = %s RETURNING id",
                    (yeni_temiz, eski_temiz),
                )
                etkilenen_idler = [int(r[0]) for r in cur.fetchall()]
                self._insert_gecmis(
                    cur,
                    islem="Güncellendi" if DIL == "TR" else "Updated",
                    detay=f"Konum: '{eski_temiz}' -> '{yeni_temiz}'",
                    kullanici=kullanici,
                )
            conn.commit()
            return konum_id, etkilenen_idler

        konum_id, etkilenen_idler = self._execute_with_retry(_op)
        if record_undo:
            self._undo_stack.append(
                UndoCommand(
                    action_type="konum_yeniden_adlandir",
                    payload={
                        "konum_id": konum_id,
                        "eski_ad": eski_temiz,
                        "yeni_ad": yeni_temiz,
                        "affected_material_ids": etkilenen_idler,
                    },
                )
            )
            self._redo_stack.clear()
        self._trigger_auto_backup()
        return len(etkilenen_idler)

    def konum_sil(
        self,
        konum_adi: str,
        kullanici: str | None = None,
        record_undo: bool = True,
    ) -> bool:
        """Konumu siler ve bağlı malzemelerin konumunu 'Yer Belirtilmiyor' olarak günceller."""
        temiz_ad = str(konum_adi or "").strip()
        if not temiz_ad:
            return False

        def _op(conn: Any) -> tuple[bool, int | None, list[int]]:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM konumlar WHERE ad = %s", (temiz_ad,))
                row = cur.fetchone()
                if not row:
                    conn.commit()
                    return False, None, []
                konum_id = int(row[0])

                cur.execute(
                    "UPDATE malzemeler SET konum = 'Yer Belirtilmiyor', "
                    "guncellenme_tarihi = CURRENT_TIMESTAMP WHERE konum = %s RETURNING id",
                    (temiz_ad,),
                )
                etkilenen_idler = [int(r[0]) for r in cur.fetchall()]
                cur.execute("DELETE FROM konumlar WHERE id = %s", (konum_id,))
                self._insert_gecmis(
                    cur,
                    islem="Silindi" if DIL == "TR" else "Deleted",
                    detay=f"Konum '{temiz_ad}' silindi.",
                    kullanici=kullanici,
                )
            conn.commit()
            return True, konum_id, etkilenen_idler

        silindi, konum_id, etkilenen_idler = self._execute_with_retry(_op)
        if silindi:
            if record_undo and konum_id is not None:
                self._undo_stack.append(
                    UndoCommand(
                        action_type="konum_sil",
                        payload={
                            "konum_id": konum_id,
                            "ad": temiz_ad,
                            "affected_material_ids": etkilenen_idler,
                        },
                    )
                )
                self._redo_stack.clear()
            self._trigger_auto_backup()
        return silindi

    # --- Malzeme CRUD ---

    @staticmethod
    def _row_to_malzeme(row: tuple[Any, ...]) -> dict[str, Any]:
        return {
            "id": int(row[0]),
            "isim": str(row[1]),
            "konum": str(row[2] or "Yer Belirtilmiyor"),
            "miktarlar": _normalize_miktarlar(row[3]),
            "notlar": str(row[4] or ""),
            "son_kullanma_tarihi": _normalize_skt(row[5]),
            "guncellenme_tarihi": str(row[6]) if len(row) > 6 and row[6] else "",
        }

    def malzeme_listele(self, arama: str = "") -> list[dict[str, Any]]:
        """Malzemeleri listeler; arama metni varsa isim veya konumda filtreler."""
        terim = str(arama or "").strip()

        def _op(conn: Any) -> list[dict[str, Any]]:
            with conn.cursor() as cur:
                if terim:
                    like_pat = f"%{terim}%"
                    cur.execute(
                        "SELECT id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi "
                        "FROM malzemeler WHERE isim ILIKE %s OR konum ILIKE %s "
                        "ORDER BY LOWER(isim) ASC, id ASC",
                        (like_pat, like_pat),
                    )
                else:
                    cur.execute(
                        "SELECT id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi "
                        "FROM malzemeler ORDER BY LOWER(isim) ASC, id ASC"
                    )
                rows = cur.fetchall()
            conn.commit()
            return [self._row_to_malzeme(r) for r in rows]

        return self._execute_with_retry(_op)

    def malzeme_getir(self, malzeme_id: int) -> dict[str, Any] | None:
        """ID ile tek bir malzemeyi getirir."""

        def _op(conn: Any) -> dict[str, Any] | None:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi "
                    "FROM malzemeler WHERE id = %s",
                    (malzeme_id,),
                )
                row = cur.fetchone()
            conn.commit()
            return self._row_to_malzeme(row) if row else None

        return self._execute_with_retry(_op)

    def malzeme_ekle(
        self,
        isim: str,
        miktarlar: list[dict[str, str]],
        konum: str = "Yer Belirtilmiyor",
        notlar: str = "",
        son_kullanma_tarihi: str | None = None,
        kullanici: str | None = None,
        record_undo: bool = True,
    ) -> dict[str, Any]:
        """Yeni malzeme ekler ve geçmiş kaydı üretir."""
        temiz_isim = str(isim or "").strip()
        if not temiz_isim:
            raise DatabaseError(
                dil("Malzeme adı boş olamaz.", "Material name cannot be empty.")
            )
        temiz_miktarlar = _normalize_miktarlar(miktarlar)
        if not temiz_miktarlar:
            raise DatabaseError(
                dil("En az bir miktar bilgisi girilmelidir.", "At least one quantity is required.")
            )
        temiz_konum = str(konum or "Yer Belirtilmiyor").strip() or "Yer Belirtilmiyor"
        temiz_notlar = str(notlar or "")
        temiz_skt = _normalize_skt(son_kullanma_tarihi)

        def _op(conn: Any) -> dict[str, Any]:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO malzemeler (isim, konum, miktarlar, notlar, son_kullanma_tarihi) "
                    "VALUES (%s, %s, %s::jsonb, %s, %s) "
                    "RETURNING id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi",
                    (
                        temiz_isim,
                        temiz_konum,
                        json.dumps(temiz_miktarlar, ensure_ascii=False),
                        temiz_notlar,
                        temiz_skt,
                    ),
                )
                row = cur.fetchone()
                ozet = _format_miktarlar_ozet(temiz_miktarlar)
                self._insert_gecmis(
                    cur,
                    islem="Eklendi" if DIL == "TR" else "Added",
                    detay=f"'{temiz_isim}' ({ozet})",
                    kullanici=kullanici,
                )
            conn.commit()
            return self._row_to_malzeme(row)

        eklenen = self._execute_with_retry(_op)
        if record_undo:
            self._undo_stack.append(
                UndoCommand(action_type="malzeme_ekle", payload={"material": dict(eklenen)})
            )
            self._redo_stack.clear()
        self._trigger_auto_backup()
        return eklenen

    def malzeme_guncelle(
        self,
        malzeme_id: int,
        isim: str,
        miktarlar: list[dict[str, str]],
        konum: str = "Yer Belirtilmiyor",
        notlar: str = "",
        son_kullanma_tarihi: str | None = None,
        kullanici: str | None = None,
        record_undo: bool = True,
    ) -> dict[str, Any]:
        """Malzemeyi günceller, değişen alanları karşılaştırarak detaylı geçmiş logu üretir."""
        yeni_isim = str(isim or "").strip()
        if not yeni_isim:
            raise DatabaseError(
                dil("Malzeme adı boş olamaz.", "Material name cannot be empty.")
            )
        yeni_miktarlar = _normalize_miktarlar(miktarlar)
        if not yeni_miktarlar:
            raise DatabaseError(
                dil("En az bir miktar bilgisi girilmelidir.", "At least one quantity is required.")
            )
        yeni_konum = str(konum or "Yer Belirtilmiyor").strip() or "Yer Belirtilmiyor"
        yeni_notlar = str(notlar or "")
        yeni_skt = _normalize_skt(son_kullanma_tarihi)

        def _op(conn: Any) -> tuple[dict[str, Any], dict[str, Any], bool]:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi "
                    "FROM malzemeler WHERE id = %s",
                    (malzeme_id,),
                )
                eski_row = cur.fetchone()
                if not eski_row:
                    raise DatabaseError(
                        dil(
                            f"ID={malzeme_id} malzemesi bulunamadı.",
                            f"Material with ID={malzeme_id} not found.",
                        )
                    )
                eski = self._row_to_malzeme(eski_row)

                degisimler: list[str] = []
                if eski["isim"] != yeni_isim:
                    degisimler.append(f"İsim: '{eski['isim']}' -> '{yeni_isim}'")
                if eski["konum"] != yeni_konum:
                    degisimler.append(f"Konum: '{eski['konum']}' -> '{yeni_konum}'")
                if eski["notlar"] != yeni_notlar:
                    degisimler.append("Notlar güncellendi")
                eski_mik_str = _format_miktarlar_ozet(eski["miktarlar"]) or "0"
                yeni_mik_str = _format_miktarlar_ozet(yeni_miktarlar) or "0"
                if eski_mik_str != yeni_mik_str:
                    degisimler.append(f"Miktar: [{eski_mik_str}] -> [{yeni_mik_str}]")
                if eski["son_kullanma_tarihi"] != yeni_skt:
                    degisimler.append(
                        f"SKT: '{eski['son_kullanma_tarihi'] or '-'}' -> '{yeni_skt or '-'}'"
                    )

                if not degisimler:
                    conn.commit()
                    return eski, eski, False

                cur.execute(
                    "UPDATE malzemeler SET isim = %s, konum = %s, miktarlar = %s::jsonb, "
                    "notlar = %s, son_kullanma_tarihi = %s, guncellenme_tarihi = CURRENT_TIMESTAMP "
                    "WHERE id = %s "
                    "RETURNING id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi",
                    (
                        yeni_isim,
                        yeni_konum,
                        json.dumps(yeni_miktarlar, ensure_ascii=False),
                        yeni_notlar,
                        yeni_skt,
                        malzeme_id,
                    ),
                )
                guncel = self._row_to_malzeme(cur.fetchone())
                detay_metni = f"'{eski['isim']}' - " + " | ".join(degisimler)
                self._insert_gecmis(
                    cur,
                    islem="Güncellendi" if DIL == "TR" else "Updated",
                    detay=detay_metni,
                    kullanici=kullanici,
                )
            conn.commit()
            return eski, guncel, True

        eski_veri, yeni_veri, degisti = self._execute_with_retry(_op)
        if degisti:
            if record_undo:
                self._undo_stack.append(
                    UndoCommand(
                        action_type="malzeme_guncelle",
                        payload={"id": malzeme_id, "old": eski_veri, "new": yeni_veri},
                    )
                )
                self._redo_stack.clear()
            self._trigger_auto_backup()
        return yeni_veri

    def malzeme_sil(
        self,
        malzeme_id: int,
        kullanici: str | None = None,
        record_undo: bool = True,
    ) -> dict[str, Any]:
        """Malzemeyi siler ve Undo için eski satır verisini döndürür."""

        def _op(conn: Any) -> dict[str, Any]:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi "
                    "FROM malzemeler WHERE id = %s",
                    (malzeme_id,),
                )
                row = cur.fetchone()
                if not row:
                    raise DatabaseError(
                        dil(
                            f"ID={malzeme_id} malzemesi bulunamadı.",
                            f"Material with ID={malzeme_id} not found.",
                        )
                    )
                silinen = self._row_to_malzeme(row)
                cur.execute("DELETE FROM malzemeler WHERE id = %s", (malzeme_id,))
                self._insert_gecmis(
                    cur,
                    islem="Silindi" if DIL == "TR" else "Deleted",
                    detay=f"'{silinen['isim']}' silindi.",
                    kullanici=kullanici,
                )
            conn.commit()
            return silinen

        silinen = self._execute_with_retry(_op)
        if record_undo:
            self._undo_stack.append(
                UndoCommand(action_type="malzeme_sil", payload={"material": dict(silinen)})
            )
            self._redo_stack.clear()
        self._trigger_auto_backup()
        return silinen

    # --- Geçmiş ve Boyut ---

    def gecmis_listele(self, limit: int | None = None) -> list[dict[str, Any]]:
        """İşlem geçmişini en yeniden eskiye listeler."""

        def _op(conn: Any) -> list[dict[str, Any]]:
            with conn.cursor() as cur:
                if limit is not None and limit > 0:
                    cur.execute(
                        "SELECT id, islem, tarih, kullanici, detay FROM gecmis "
                        "ORDER BY id DESC LIMIT %s",
                        (limit,),
                    )
                else:
                    cur.execute(
                        "SELECT id, islem, tarih, kullanici, detay FROM gecmis ORDER BY id DESC"
                    )
                rows = cur.fetchall()
            conn.commit()
            return [
                {
                    "id": int(r[0]),
                    "islem": str(r[1]),
                    "tarih": str(r[2]),
                    "kullanici": str(r[3]),
                    "detay": str(r[4]),
                }
                for r in rows
            ]

        return self._execute_with_retry(_op)

    def gecmis_temizle(self) -> int:
        """Geçmiş tablosunu temizler ve silinen kayıt sayısını döndürür."""

        def _op(conn: Any) -> int:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM gecmis")
                sayi = int(cur.fetchone()[0])
                cur.execute("DELETE FROM gecmis")
            conn.commit()
            return sayi

        silinen_sayi = self._execute_with_retry(_op)
        self._trigger_auto_backup()
        return silinen_sayi

    def bulut_boyutunu_getir(self) -> float:
        """PostgreSQL veritabanı boyutunu MB cinsinden float olarak döndürür."""
        if not self.aktif_link and self.conn is None:
            return 0.0

        def _op(conn: Any) -> float:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_database_size(current_database())")
                row = cur.fetchone()
            conn.commit()
            if not row or row[0] is None:
                return 0.0
            return round(float(row[0]) / (1024 * 1024), 2)

        try:
            return self._execute_with_retry(_op)
        except DatabaseError:
            return 0.0

    # --- Satır Bazlı Undo / Redo ---

    def can_undo(self) -> bool:
        return len(self._undo_stack) > 0

    def can_redo(self) -> bool:
        return len(self._redo_stack) > 0

    def _apply_material_insert_with_id(self, cur: Any, m: dict[str, Any]) -> None:
        cur.execute(
            "INSERT INTO malzemeler (id, isim, konum, miktarlar, notlar, son_kullanma_tarihi) "
            "VALUES (%s, %s, %s, %s::jsonb, %s, %s)",
            (
                int(m["id"]),
                m["isim"],
                m["konum"],
                json.dumps(_normalize_miktarlar(m.get("miktarlar", [])), ensure_ascii=False),
                m.get("notlar", ""),
                _normalize_skt(m.get("son_kullanma_tarihi")),
            ),
        )
        self._sync_malzeme_sequence(cur)

    def _execute_command(self, cmd: UndoCommand, reverse: bool, kullanici: str | None) -> None:
        """Tek bir UndoCommand kaydını yalnızca ilgili satırlar üzerinde uygular (reverse=True: geri al)."""

        def _op(conn: Any) -> None:
            with conn.cursor() as cur:
                if cmd.action_type == "malzeme_ekle":
                    m = cmd.payload["material"]
                    if reverse:
                        cur.execute("DELETE FROM malzemeler WHERE id = %s", (int(m["id"]),))
                        self._insert_gecmis(
                            cur,
                            islem="Geri Alındı" if DIL == "TR" else "Undone",
                            detay=f"'{m['isim']}' ekleme işlemi geri alındı.",
                            kullanici=kullanici,
                        )
                    else:
                        self._apply_material_insert_with_id(cur, m)
                        self._insert_gecmis(
                            cur,
                            islem="İleri Alındı" if DIL == "TR" else "Redone",
                            detay=f"'{m['isim']}' ekleme işlemi ileri alındı.",
                            kullanici=kullanici,
                        )

                elif cmd.action_type == "malzeme_sil":
                    m = cmd.payload["material"]
                    if reverse:
                        self._apply_material_insert_with_id(cur, m)
                        self._insert_gecmis(
                            cur,
                            islem="Geri Alındı" if DIL == "TR" else "Undone",
                            detay=f"'{m['isim']}' silme işlemi geri alındı.",
                            kullanici=kullanici,
                        )
                    else:
                        cur.execute("DELETE FROM malzemeler WHERE id = %s", (int(m["id"]),))
                        self._insert_gecmis(
                            cur,
                            islem="İleri Alındı" if DIL == "TR" else "Redone",
                            detay=f"'{m['isim']}' silme işlemi ileri alındı.",
                            kullanici=kullanici,
                        )

                elif cmd.action_type == "malzeme_guncelle":
                    hedef = cmd.payload["old"] if reverse else cmd.payload["new"]
                    cur.execute(
                        "UPDATE malzemeler SET isim = %s, konum = %s, miktarlar = %s::jsonb, "
                        "notlar = %s, son_kullanma_tarihi = %s, guncellenme_tarihi = CURRENT_TIMESTAMP "
                        "WHERE id = %s",
                        (
                            hedef["isim"],
                            hedef["konum"],
                            json.dumps(
                                _normalize_miktarlar(hedef.get("miktarlar", [])),
                                ensure_ascii=False,
                            ),
                            hedef.get("notlar", ""),
                            _normalize_skt(hedef.get("son_kullanma_tarihi")),
                            int(cmd.payload["id"]),
                        ),
                    )
                    self._insert_gecmis(
                        cur,
                        islem=("Geri Alındı" if reverse else "İleri Alındı")
                        if DIL == "TR"
                        else ("Undone" if reverse else "Redone"),
                        detay=f"'{hedef['isim']}' güncellemesi "
                        + ("geri alındı." if reverse else "ileri alındı."),
                        kullanici=kullanici,
                    )

                elif cmd.action_type == "konum_yeniden_adlandir":
                    konum_id = int(cmd.payload["konum_id"])
                    eski_ad = cmd.payload["eski_ad"]
                    yeni_ad = cmd.payload["yeni_ad"]
                    etkilenen_idler: list[int] = list(cmd.payload.get("affected_material_ids", []))
                    kaynak_ad = yeni_ad if reverse else eski_ad
                    hedef_ad = eski_ad if reverse else yeni_ad

                    cur.execute(
                        "UPDATE konumlar SET ad = %s WHERE id = %s",
                        (hedef_ad, konum_id),
                    )
                    if etkilenen_idler:
                        cur.execute(
                            "UPDATE malzemeler SET konum = %s, guncellenme_tarihi = CURRENT_TIMESTAMP "
                            "WHERE id = ANY(%s) AND konum = %s",
                            (hedef_ad, etkilenen_idler, kaynak_ad),
                        )
                    self._insert_gecmis(
                        cur,
                        islem=("Geri Alındı" if reverse else "İleri Alındı")
                        if DIL == "TR"
                        else ("Undone" if reverse else "Redone"),
                        detay=f"Konum '{kaynak_ad}' -> '{hedef_ad}'",
                        kullanici=kullanici,
                    )

                elif cmd.action_type == "konum_ekle":
                    konum_id = int(cmd.payload["id"])
                    ad = cmd.payload["ad"]
                    if reverse:
                        cur.execute("DELETE FROM konumlar WHERE id = %s", (konum_id,))
                    else:
                        cur.execute(
                            "INSERT INTO konumlar (id, ad) VALUES (%s, %s) ON CONFLICT (ad) DO NOTHING",
                            (konum_id, ad),
                        )
                        cur.execute(
                            "SELECT setval(pg_get_serial_sequence('konumlar', 'id'), "
                            "COALESCE((SELECT MAX(id) FROM konumlar), 1), true)"
                        )

                elif cmd.action_type == "konum_sil":
                    konum_id = int(cmd.payload["konum_id"])
                    ad = cmd.payload["ad"]
                    etkilenen_idler = list(cmd.payload.get("affected_material_ids", []))
                    if reverse:
                        cur.execute(
                            "INSERT INTO konumlar (id, ad) VALUES (%s, %s) ON CONFLICT (ad) DO NOTHING",
                            (konum_id, ad),
                        )
                        cur.execute(
                            "SELECT setval(pg_get_serial_sequence('konumlar', 'id'), "
                            "COALESCE((SELECT MAX(id) FROM konumlar), 1), true)"
                        )
                        if etkilenen_idler:
                            cur.execute(
                                "UPDATE malzemeler SET konum = %s, guncellenme_tarihi = CURRENT_TIMESTAMP "
                                "WHERE id = ANY(%s) AND konum = 'Yer Belirtilmiyor'",
                                (ad, etkilenen_idler),
                            )
                    else:
                        if etkilenen_idler:
                            cur.execute(
                                "UPDATE malzemeler SET konum = 'Yer Belirtilmiyor', "
                                "guncellenme_tarihi = CURRENT_TIMESTAMP "
                                "WHERE id = ANY(%s) AND konum = %s",
                                (etkilenen_idler, ad),
                            )
                        cur.execute("DELETE FROM konumlar WHERE id = %s", (konum_id,))

            conn.commit()

        self._execute_with_retry(_op)

    def geri_al(self, kullanici: str | None = None) -> bool:
        """Bu oturumdaki son işlemi satır bazında geri alır."""
        if not self._undo_stack:
            return False
        cmd = self._undo_stack.pop()
        try:
            self._execute_command(cmd, reverse=True, kullanici=kullanici)
        except Exception:
            self._undo_stack.append(cmd)
            raise
        self._redo_stack.append(cmd)
        self._trigger_auto_backup()
        return True

    def ileri_al(self, kullanici: str | None = None) -> bool:
        """Geri alınan son işlemi satır bazında ileri alır."""
        if not self._redo_stack:
            return False
        cmd = self._redo_stack.pop()
        try:
            self._execute_command(cmd, reverse=False, kullanici=kullanici)
        except Exception:
            self._redo_stack.append(cmd)
            raise
        self._undo_stack.append(cmd)
        self._trigger_auto_backup()
        return True

    # --- Tam Veri, Yedekleme ve CSV/JSON Transfer ---

    def tam_veri_getir(self) -> dict[str, Any]:
        """Yedekleme ve dışa aktarma için tüm tabloları tek sözlükte toplar."""

        def _op(conn: Any) -> dict[str, Any]:
            with conn.cursor() as cur:
                cur.execute("SELECT ad FROM kullanicilar ORDER BY id ASC")
                kullanicilar = [str(r[0]) for r in cur.fetchall()]

                cur.execute("SELECT ad FROM konumlar ORDER BY id ASC")
                konumlar = [str(r[0]) for r in cur.fetchall()]

                cur.execute(
                    "SELECT id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi "
                    "FROM malzemeler ORDER BY id ASC"
                )
                malzemeler = [self._row_to_malzeme(r) for r in cur.fetchall()]

                cur.execute("SELECT islem, tarih, kullanici, detay FROM gecmis ORDER BY id DESC")
                gecmis = [
                    {
                        "islem": str(r[0]),
                        "tarih": str(r[1]),
                        "kullanici": str(r[2]),
                        "detay": str(r[3]),
                    }
                    for r in cur.fetchall()
                ]
            conn.commit()
            return {
                "kullanicilar": kullanicilar,
                "konumlar": konumlar,
                "malzemeler": malzemeler,
                "gecmis": gecmis,
            }

        return self._execute_with_retry(_op)

    def csv_disa_aktar(self, dosya_yolu: str | os.PathLike[str]) -> Path:
        """Mevcut malzemeleri CSV olarak dışa aktarır."""
        malzemeler = self.malzeme_listele()
        return backup.csv_disa_aktar(malzemeler, dosya_yolu, app_data_dir=self.app_data_dir)

    def gecmis_csv_disa_aktar(self, dosya_yolu: str | os.PathLike[str]) -> Path:
        """İşlem geçmişini CSV olarak dışa aktarır."""
        gecmis = self.gecmis_listele()
        return backup.gecmis_csv_disa_aktar(gecmis, dosya_yolu, app_data_dir=self.app_data_dir)

    def csv_ice_aktar(
        self,
        dosya_yolu: str | os.PathLike[str],
        kullanici: str | None = None,
    ) -> int:
        """CSV dosyasından malzemeleri tek transaction'da veritabanına aktarır."""
        kayitlar = backup.csv_ice_aktar_oku(dosya_yolu, app_data_dir=self.app_data_dir)

        def _op(conn: Any) -> int:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM malzemeler")
                kullanilan_idler: set[int] = set()
                for m in kayitlar:
                    konum = m["konum"]
                    if konum and konum != "Yer Belirtilmiyor":
                        cur.execute(
                            "INSERT INTO konumlar (ad) VALUES (%s) ON CONFLICT (ad) DO NOTHING",
                            (konum,),
                        )
                    mik_json = json.dumps(m["miktarlar"], ensure_ascii=False)
                    if m["id"] is not None and m["id"] > 0 and m["id"] not in kullanilan_idler:
                        kullanilan_idler.add(m["id"])
                        cur.execute(
                            "INSERT INTO malzemeler "
                            "(id, isim, konum, miktarlar, notlar, son_kullanma_tarihi) "
                            "VALUES (%s, %s, %s, %s::jsonb, %s, %s)",
                            (m["id"], m["isim"], konum, mik_json, m["notlar"], m["son_kullanma_tarihi"]),
                        )
                    else:
                        cur.execute(
                            "INSERT INTO malzemeler "
                            "(isim, konum, miktarlar, notlar, son_kullanma_tarihi) "
                            "VALUES (%s, %s, %s::jsonb, %s, %s)",
                            (m["isim"], konum, mik_json, m["notlar"], m["son_kullanma_tarihi"]),
                        )
                self._sync_malzeme_sequence(cur)
                self._insert_gecmis(
                    cur,
                    islem="İçe Aktarıldı" if DIL == "TR" else "Imported",
                    detay=f"CSV ile {len(kayitlar)} malzeme yüklendi.",
                    kullanici=kullanici,
                )
            conn.commit()
            return len(kayitlar)

        sayi = self._execute_with_retry(_op)
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._trigger_auto_backup()
        return sayi

    def json_disa_aktar(self, dosya_yolu: str | os.PathLike[str]) -> Path:
        """Tüm veritabanı içeriğini JSON dosyasına dışa aktarır."""
        veri = self.tam_veri_getir()
        return backup.json_disa_aktar(veri, dosya_yolu, app_data_dir=self.app_data_dir)

    def json_ice_aktar(
        self,
        dosya_yolu: str | os.PathLike[str],
        kullanici: str | None = None,
    ) -> dict[str, int]:
        """Tam JSON yedeğini tek transaction içinde ilişkisel tablolara geri yükler."""
        veri = backup.json_ice_aktar_oku(dosya_yolu, app_data_dir=self.app_data_dir)

        def _op(conn: Any) -> dict[str, int]:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM malzemeler")
                cur.execute("DELETE FROM konumlar")
                cur.execute("DELETE FROM kullanicilar")
                cur.execute("DELETE FROM gecmis")

                for ad in veri["kullanicilar"]:
                    cur.execute(
                        "INSERT INTO kullanicilar (ad) VALUES (%s) ON CONFLICT (ad) DO NOTHING",
                        (ad,),
                    )

                for ad in veri["konumlar"]:
                    cur.execute(
                        "INSERT INTO konumlar (ad) VALUES (%s) ON CONFLICT (ad) DO NOTHING",
                        (ad,),
                    )

                kullanilan_idler: set[int] = set()
                for m in veri["malzemeler"]:
                    konum = m["konum"]
                    if konum and konum != "Yer Belirtilmiyor":
                        cur.execute(
                            "INSERT INTO konumlar (ad) VALUES (%s) ON CONFLICT (ad) DO NOTHING",
                            (konum,),
                        )
                    mik_json = json.dumps(m["miktarlar"], ensure_ascii=False)
                    if m["id"] is not None and m["id"] > 0 and m["id"] not in kullanilan_idler:
                        kullanilan_idler.add(m["id"])
                        cur.execute(
                            "INSERT INTO malzemeler "
                            "(id, isim, konum, miktarlar, notlar, son_kullanma_tarihi) "
                            "VALUES (%s, %s, %s, %s::jsonb, %s, %s)",
                            (m["id"], m["isim"], konum, mik_json, m["notlar"], m["son_kullanma_tarihi"]),
                        )
                    else:
                        cur.execute(
                            "INSERT INTO malzemeler "
                            "(isim, konum, miktarlar, notlar, son_kullanma_tarihi) "
                            "VALUES (%s, %s, %s::jsonb, %s, %s)",
                            (m["isim"], konum, mik_json, m["notlar"], m["son_kullanma_tarihi"]),
                        )

                self._sync_malzeme_sequence(cur)

                for g in reversed(veri["gecmis"]):
                    cur.execute(
                        "INSERT INTO gecmis (islem, tarih, kullanici, detay) VALUES (%s, %s, %s, %s)",
                        (g["islem"], g["tarih"], g["kullanici"], g["detay"]),
                    )

                self._insert_gecmis(
                    cur,
                    islem="İçe Aktarıldı" if DIL == "TR" else "Imported",
                    detay=f"JSON ile {len(veri['malzemeler'])} malzeme geri yüklendi.",
                    kullanici=kullanici,
                )
            conn.commit()
            return {
                "kullanicilar": len(veri["kullanicilar"]),
                "konumlar": len(veri["konumlar"]),
                "malzemeler": len(veri["malzemeler"]),
                "gecmis": len(veri["gecmis"]),
            }

        ozet = self._execute_with_retry(_op)
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._trigger_auto_backup()
        return ozet
