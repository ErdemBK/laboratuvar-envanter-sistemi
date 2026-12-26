"""Bağlantı linki doğrulama, reconnect ve kullanıcı dostu hata özeti testleri."""

from __future__ import annotations

from pathlib import Path

import psycopg2
import pytest

from src.config import load_settings
from src.db import (
    DatabaseError,
    DatabaseManager,
    InvalidConnectionLinkError,
    clean_and_validate_link,
)


VALID_DSN = "postgresql://user:secret@ep-lab-123.eu-central-1.aws.neon.tech/neondb?sslmode=require"


@pytest.mark.parametrize(
    "raw_link,expected",
    [
        (f"  {VALID_DSN}\n ", VALID_DSN),
        ("postgres://user:pass@localhost:5432/lab", "postgres://user:pass@localhost:5432/lab"),
    ],
)
def test_clean_and_validate_link_accepts_valid(raw_link: str, expected: str):
    assert clean_and_validate_link(raw_link) == expected


@pytest.mark.parametrize(
    "bad_link",
    [
        "",
        "   ",
        "mysql://user:pass@localhost/db",
        "http://localhost/db",
        "postgresql://",
        "postgresql://user:pass@host with space/db",
    ],
)
def test_clean_and_validate_link_rejects_invalid(bad_link: str):
    with pytest.raises(InvalidConnectionLinkError):
        clean_and_validate_link(bad_link)


def test_connect_uses_keepalives_closes_previous_and_saves_settings(
    tmp_path: Path, fake_server
):
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    res1 = db.baglanti_kur(f"  {VALID_DSN}  ")
    assert res1["basarili"] is True
    assert "migrasyon_yapildi" not in res1
    first_conn = fake_server.connections[0]

    call_kwargs = fake_server.connect_calls[0]
    assert call_kwargs["dsn"] == VALID_DSN
    assert call_kwargs["connect_timeout"] == 10
    assert call_kwargs["keepalives"] == 1
    assert call_kwargs["keepalives_idle"] == 30
    assert call_kwargs["keepalives_interval"] == 10
    assert call_kwargs["keepalives_count"] == 5

    # settings.json kaydedilmiş olmalı
    assert load_settings(app_data_dir=tmp_path)["son_link"] == VALID_DSN

    # Yeni bağlantı kurulurken önceki bağlantı güvenle kapatılmalı
    db.baglanti_kur("postgres://u:p@localhost/db2")
    assert first_conn.closed == 1


@pytest.mark.parametrize(
    "error_cls",
    [psycopg2.OperationalError, psycopg2.InterfaceError],
)
def test_reconnect_retries_once_on_connection_drop(
    tmp_path: Path, fake_server, error_cls
):
    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    db.baglanti_kur(VALID_DSN)
    db.kullanici_ekle("Dr. Ayşe")

    # Bir sonraki sorguda geçici kopma simüle et; 1 kez yeniden bağlanıp başarmalı
    fake_server.queued_query_errors.append(error_cls("SSL SYSCALL error: EOF detected"))
    kullanicilar = db.kullanici_listele()
    assert [k["ad"] for k in kullanicilar] == ["Dr. Ayşe"]
    assert len(fake_server.connect_calls) == 2

    # Hem ilk hem ikinci deneme başarısız olursa net DatabaseError fırlatmalı
    fake_server.queued_query_errors.extend(
        [error_cls("connection dropped"), error_cls("still sleeping")]
    )
    with pytest.raises(DatabaseError) as exc_info:
        db.kullanici_listele()
    assert "yeniden bağlanma" in str(exc_info.value).lower() or "reconnect" in str(
        exc_info.value
    ).lower()


def test_multiline_psycopg2_error_becomes_single_line_user_toast(
    tmp_path: Path, fake_server
):
    from src.workers import format_worker_error

    db = DatabaseManager(connect_fn=fake_server.connect, app_data_dir=tmp_path)
    db.baglanti_kur(VALID_DSN)

    multiline_exc = psycopg2.ProgrammingError(
        'column "ad" does not exist\n'
        "LINE 1: SELECT id, ad FROM kullanicilar\n"
        "                   ^\n"
        'HINT: Perhaps you meant to reference the column "kullanicilar.id".'
    )
    fake_server.queued_query_errors.append(multiline_exc)

    with pytest.raises(DatabaseError) as exc_info:
        db.kullanici_listele()

    msg = str(exc_info.value)
    assert "\n" not in msg
    assert "LINE 1:" not in msg
    assert "HINT:" not in msg

    toast_msg = format_worker_error(exc_info.value)
    assert "\n" not in toast_msg
    assert "LINE 1:" not in toast_msg

    raw_toast = format_worker_error(multiline_exc)
    assert "\n" not in raw_toast
    assert "LINE 1:" not in raw_toast

    log_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "LINE 1: SELECT id, ad FROM kullanicilar" in log_text
