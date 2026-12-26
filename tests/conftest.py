"""Pytest ortak fixture'ları ve canlı PostgreSQL gerektirmeyen sahte DB adaptörü."""

from __future__ import annotations

import copy
import datetime
import json
import re
from typing import Any

import psycopg2
import pytest

from src.config import aktif_dil_degistir, aktif_tema_degistir, close_logging, set_app_data_dir_override


@pytest.fixture(autouse=True)
def reset_config_and_logging():
    """Her testten sonra loglayıcıyı kapatır ve global tema/dil/yol durumunu sıfırlar."""
    yield
    close_logging()
    set_app_data_dir_override(None)
    aktif_tema_degistir("dark")
    aktif_dil_degistir("TR")


class FakePgServer:
    """PostgreSQL tablolarını, transaction'ları ve kopma/hata simülasyonunu bellekte tutar."""

    def __init__(self, db_size_bytes: int = 8_388_608) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {}
        self.sequences: dict[str, int] = {}
        self.db_size_bytes = db_size_bytes
        self.connect_calls: list[dict[str, Any]] = []
        self.connections: list[FakePgConnection] = []
        self.queued_query_errors: list[Exception] = []
        self.queued_connect_errors: list[Exception] = []

    def connect(self, dsn: str, **kwargs: Any) -> FakePgConnection:
        self.connect_calls.append({"dsn": dsn, **kwargs})
        if self.queued_connect_errors:
            raise self.queued_connect_errors.pop(0)
        conn = FakePgConnection(self)
        self.connections.append(conn)
        return conn

    def _snapshot(self) -> dict[str, Any]:
        return {
            "tables": copy.deepcopy(self.tables),
            "sequences": copy.deepcopy(self.sequences),
        }

    def _restore(self, snap: dict[str, Any]) -> None:
        self.tables = copy.deepcopy(snap["tables"])
        self.sequences = copy.deepcopy(snap["sequences"])


class FakePgConnection:
    """Transaction ve kapatma durumunu yöneten sahte psycopg2 bağlantısı."""

    def __init__(self, server: FakePgServer) -> None:
        self.server = server
        self.autocommit = False
        self.closed = 0
        self._tx_snapshot: dict[str, Any] | None = None

    def _ensure_tx(self) -> None:
        if not self.autocommit and self._tx_snapshot is None:
            self._tx_snapshot = self.server._snapshot()

    def cursor(self) -> FakePgCursor:
        if self.closed:
            raise psycopg2.InterfaceError("connection already closed")
        self._ensure_tx()
        return FakePgCursor(self)

    def commit(self) -> None:
        if self.closed:
            raise psycopg2.InterfaceError("connection already closed")
        self._tx_snapshot = None

    def rollback(self) -> None:
        if self.closed:
            return
        if self._tx_snapshot is not None:
            self.server._restore(self._tx_snapshot)
            self._tx_snapshot = None

    def close(self) -> None:
        if not self.closed:
            self.rollback()
            self.closed = 1


class FakePgCursor:
    """src/db.py içindeki SQL sorgularını bellekteki tablolar üzerinde çalıştıran imleç."""

    def __init__(self, conn: FakePgConnection) -> None:
        self.conn = conn
        self.server = conn.server
        self._results: list[tuple[Any, ...]] = []
        self._idx = 0

    def __enter__(self) -> FakePgCursor:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    def fetchone(self) -> tuple[Any, ...] | None:
        if self._idx >= len(self._results):
            return None
        row = self._results[self._idx]
        self._idx += 1
        return row

    def fetchall(self) -> list[tuple[Any, ...]]:
        rows = self._results[self._idx :]
        self._idx = len(self._results)
        return rows

    def _next_id(self, table: str) -> int:
        nxt = self.server.sequences.get(table, 0) + 1
        self.server.sequences[table] = nxt
        return nxt

    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None:
        if self.conn.closed:
            raise psycopg2.InterfaceError("connection closed")
        if self.server.queued_query_errors:
            raise self.server.queued_query_errors.pop(0)

        self._results = []
        self._idx = 0
        sql = " ".join(query.strip().split())
        params = params or ()

        # Çoklu CREATE TABLE IF NOT EXISTS bloğu
        if sql.startswith("CREATE TABLE IF NOT EXISTS"):
            for tbl in ("kullanicilar", "konumlar", "malzemeler", "gecmis"):
                if tbl in sql:
                    self.server.tables.setdefault(tbl, [])
                    self.server.sequences.setdefault(tbl, 0)
            return

        if sql == "SELECT pg_database_size(current_database())":
            self._results = [(self.server.db_size_bytes,)]
            return

        m_count = re.fullmatch(r"SELECT COUNT\(\*\) FROM (\w+)", sql)
        if m_count:
            tbl = m_count.group(1)
            self._results = [(len(self.server.tables.get(tbl, [])),)]
            return

        m_setval = re.search(
            r"setval\(pg_get_serial_sequence\('(\w+)', 'id'\)", sql
        )
        if m_setval:
            tbl = m_setval.group(1)
            rows = self.server.tables.get(tbl, [])
            max_id = max((int(r["id"]) for r in rows), default=1)
            self.server.sequences[tbl] = max_id
            self._results = [(max_id,)]
            return

        # --- KULLANICILAR ---
        if sql == "SELECT id, ad, olusturma_tarihi FROM kullanicilar ORDER BY id ASC":
            rows = sorted(self.server.tables["kullanicilar"], key=lambda r: r["id"])
            self._results = [(r["id"], r["ad"], r["olusturma_tarihi"]) for r in rows]
            return

        if sql == "SELECT ad FROM kullanicilar ORDER BY id ASC":
            rows = sorted(self.server.tables["kullanicilar"], key=lambda r: r["id"])
            self._results = [(r["ad"],) for r in rows]
            return

        if sql == "SELECT id FROM kullanicilar WHERE ad = %s":
            ad = params[0]
            self._results = [
                (r["id"],) for r in self.server.tables["kullanicilar"] if r["ad"] == ad
            ]
            return

        if sql.startswith("INSERT INTO kullanicilar (ad) VALUES (%s)"):
            ad = params[0]
            mevcut = [r for r in self.server.tables["kullanicilar"] if r["ad"] == ad]
            if mevcut:
                if "ON CONFLICT (ad) DO NOTHING" in sql:
                    return
                raise psycopg2.IntegrityError("duplicate key value violates unique constraint")
            row = {
                "id": self._next_id("kullanicilar"),
                "ad": ad,
                "olusturma_tarihi": datetime.datetime.now(),
            }
            self.server.tables["kullanicilar"].append(row)
            if "RETURNING" in sql:
                self._results = [(row["id"], row["ad"], row["olusturma_tarihi"])]
            return

        if sql == "DELETE FROM kullanicilar":
            self.server.tables["kullanicilar"].clear()
            return

        if sql.startswith("DELETE FROM kullanicilar WHERE"):
            hedef = params[0]
            alan = "id" if "WHERE id = %s" in sql else "ad"
            kalan = []
            for r in self.server.tables["kullanicilar"]:
                if r[alan] == hedef:
                    self._results.append((r["id"],))
                else:
                    kalan.append(r)
            self.server.tables["kullanicilar"] = kalan
            return

        # --- KONUMLAR ---
        if sql == "SELECT id, ad FROM konumlar ORDER BY id ASC":
            rows = sorted(self.server.tables["konumlar"], key=lambda r: r["id"])
            self._results = [(r["id"], r["ad"]) for r in rows]
            return

        if sql == "SELECT ad FROM konumlar ORDER BY id ASC":
            rows = sorted(self.server.tables["konumlar"], key=lambda r: r["id"])
            self._results = [(r["ad"],) for r in rows]
            return

        if sql == "SELECT id FROM konumlar WHERE ad = %s":
            ad = params[0]
            self._results = [
                (r["id"],) for r in self.server.tables["konumlar"] if r["ad"] == ad
            ]
            return

        if sql.startswith("INSERT INTO konumlar"):
            if "(id, ad)" in sql:
                konum_id, ad = int(params[0]), params[1]
            else:
                konum_id, ad = self._next_id("konumlar"), params[0]
            mevcut = [r for r in self.server.tables["konumlar"] if r["ad"] == ad]
            if mevcut:
                if "ON CONFLICT (ad) DO NOTHING" in sql:
                    return
                raise psycopg2.IntegrityError("duplicate key value violates unique constraint")
            self.server.sequences["konumlar"] = max(
                self.server.sequences.get("konumlar", 0), konum_id
            )
            row = {"id": konum_id, "ad": ad}
            self.server.tables["konumlar"].append(row)
            if "RETURNING" in sql:
                self._results = [(row["id"], row["ad"])]
            return

        if sql == "UPDATE konumlar SET ad = %s WHERE ad = %s RETURNING id":
            yeni_ad, eski_ad = params[0], params[1]
            for r in self.server.tables["konumlar"]:
                if r["ad"] == eski_ad:
                    r["ad"] = yeni_ad
                    self._results.append((r["id"],))
            return

        if sql == "UPDATE konumlar SET ad = %s WHERE id = %s":
            yeni_ad, konum_id = params[0], int(params[1])
            for r in self.server.tables["konumlar"]:
                if r["id"] == konum_id:
                    r["ad"] = yeni_ad
            return

        if sql == "DELETE FROM konumlar":
            self.server.tables["konumlar"].clear()
            return

        if sql == "DELETE FROM konumlar WHERE id = %s":
            konum_id = int(params[0])
            self.server.tables["konumlar"] = [
                r for r in self.server.tables["konumlar"] if r["id"] != konum_id
            ]
            return

        # --- MALZEMELER ---
        if sql.startswith(
            "SELECT id, isim, konum, miktarlar, notlar, son_kullanma_tarihi, guncellenme_tarihi FROM malzemeler"
        ):
            rows = list(self.server.tables["malzemeler"])
            if "WHERE isim ILIKE %s OR konum ILIKE %s" in sql:
                pat = params[0].strip("%").lower()
                rows = [
                    r
                    for r in rows
                    if pat in r["isim"].lower() or pat in r["konum"].lower()
                ]
            elif "WHERE id = %s" in sql:
                mid = int(params[0])
                rows = [r for r in rows if r["id"] == mid]

            if "ORDER BY LOWER(isim) ASC, id ASC" in sql:
                rows.sort(key=lambda r: (r["isim"].lower(), r["id"]))
            elif "ORDER BY id ASC" in sql:
                rows.sort(key=lambda r: r["id"])

            self._results = [
                (
                    r["id"],
                    r["isim"],
                    r["konum"],
                    copy.deepcopy(r["miktarlar"]),
                    r["notlar"],
                    r["son_kullanma_tarihi"],
                    r["guncellenme_tarihi"],
                )
                for r in rows
            ]
            return

        if sql.startswith("INSERT INTO malzemeler"):
            if "(id, isim, konum, miktarlar, notlar, son_kullanma_tarihi)" in sql:
                mid = int(params[0])
                isim, konum, mik_json, notlar, skt = params[1:]
                self.server.sequences["malzemeler"] = max(
                    self.server.sequences.get("malzemeler", 0), mid
                )
            else:
                mid = self._next_id("malzemeler")
                isim, konum, mik_json, notlar, skt = params
            row = {
                "id": mid,
                "isim": isim,
                "konum": konum,
                "miktarlar": json.loads(mik_json) if isinstance(mik_json, str) else mik_json,
                "notlar": notlar,
                "son_kullanma_tarihi": skt,
                "guncellenme_tarihi": datetime.datetime.now(),
            }
            self.server.tables["malzemeler"].append(row)
            if "RETURNING" in sql:
                self._results = [
                    (
                        row["id"],
                        row["isim"],
                        row["konum"],
                        copy.deepcopy(row["miktarlar"]),
                        row["notlar"],
                        row["son_kullanma_tarihi"],
                        row["guncellenme_tarihi"],
                    )
                ]
            return

        if sql.startswith("UPDATE malzemeler SET konum = %s, guncellenme_tarihi = CURRENT_TIMESTAMP"):
            if "WHERE konum = %s RETURNING id" in sql:
                yeni_konum, eski_konum = params[0], params[1]
                for r in self.server.tables["malzemeler"]:
                    if r["konum"] == eski_konum:
                        r["konum"] = yeni_konum
                        r["guncellenme_tarihi"] = datetime.datetime.now()
                        self._results.append((r["id"],))
                return
            if "WHERE id = ANY(%s) AND konum = %s" in sql:
                hedef_konum, id_list, kaynak_konum = params[0], set(params[1]), params[2]
                for r in self.server.tables["malzemeler"]:
                    if r["id"] in id_list and r["konum"] == kaynak_konum:
                        r["konum"] = hedef_konum
                        r["guncellenme_tarihi"] = datetime.datetime.now()
                return

        if sql.startswith(
            "UPDATE malzemeler SET konum = 'Yer Belirtilmiyor', guncellenme_tarihi = CURRENT_TIMESTAMP"
        ):
            if "WHERE konum = %s RETURNING id" in sql:
                eski_konum = params[0]
                for r in self.server.tables["malzemeler"]:
                    if r["konum"] == eski_konum:
                        r["konum"] = "Yer Belirtilmiyor"
                        r["guncellenme_tarihi"] = datetime.datetime.now()
                        self._results.append((r["id"],))
                return
            if "WHERE id = ANY(%s) AND konum = %s" in sql:
                id_list, eski_konum = set(params[0]), params[1]
                for r in self.server.tables["malzemeler"]:
                    if r["id"] in id_list and r["konum"] == eski_konum:
                        r["konum"] = "Yer Belirtilmiyor"
                        r["guncellenme_tarihi"] = datetime.datetime.now()
                return

        if sql.startswith("UPDATE malzemeler SET isim = %s, konum = %s"):
            isim, konum, mik_json, notlar, skt, mid = params
            for r in self.server.tables["malzemeler"]:
                if r["id"] == int(mid):
                    r["isim"] = isim
                    r["konum"] = konum
                    r["miktarlar"] = (
                        json.loads(mik_json) if isinstance(mik_json, str) else mik_json
                    )
                    r["notlar"] = notlar
                    r["son_kullanma_tarihi"] = skt
                    r["guncellenme_tarihi"] = datetime.datetime.now()
                    if "RETURNING" in sql:
                        self._results = [
                            (
                                r["id"],
                                r["isim"],
                                r["konum"],
                                copy.deepcopy(r["miktarlar"]),
                                r["notlar"],
                                r["son_kullanma_tarihi"],
                                r["guncellenme_tarihi"],
                            )
                        ]
            return

        if sql == "DELETE FROM malzemeler":
            self.server.tables["malzemeler"].clear()
            return

        if sql == "DELETE FROM malzemeler WHERE id = %s":
            mid = int(params[0])
            self.server.tables["malzemeler"] = [
                r for r in self.server.tables["malzemeler"] if r["id"] != mid
            ]
            return

        # --- GECMIS ---
        if sql == "INSERT INTO gecmis (islem, tarih, kullanici, detay) VALUES (%s, %s, %s, %s)":
            row = {
                "id": self._next_id("gecmis"),
                "islem": params[0],
                "tarih": params[1],
                "kullanici": params[2],
                "detay": params[3],
                "olusturma_tarihi": datetime.datetime.now(),
            }
            self.server.tables["gecmis"].append(row)
            return

        if sql.startswith("SELECT id, islem, tarih, kullanici, detay FROM gecmis ORDER BY id DESC"):
            rows = sorted(self.server.tables["gecmis"], key=lambda r: r["id"], reverse=True)
            if "LIMIT %s" in sql:
                rows = rows[: int(params[0])]
            self._results = [
                (r["id"], r["islem"], r["tarih"], r["kullanici"], r["detay"]) for r in rows
            ]
            return

        if sql == "SELECT islem, tarih, kullanici, detay FROM gecmis ORDER BY id DESC":
            rows = sorted(self.server.tables["gecmis"], key=lambda r: r["id"], reverse=True)
            self._results = [(r["islem"], r["tarih"], r["kullanici"], r["detay"]) for r in rows]
            return

        if sql == "DELETE FROM gecmis":
            self.server.tables["gecmis"].clear()
            return

        raise AssertionError(f"Sahte DB adaptöründe desteklenmeyen SQL: {sql}")


@pytest.fixture
def fake_server() -> FakePgServer:
    return FakePgServer()
