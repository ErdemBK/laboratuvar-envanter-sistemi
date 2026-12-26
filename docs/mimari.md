# Mimari Tasarım — Laboratuvar Envanter Sistemi v3.0

## 1. İlişkisel PostgreSQL Şema Tasarımı

Normalize edilmiş ilişkisel PostgreSQL tabloları kullanılır (`CREATE TABLE IF NOT EXISTS` ile ilk bağlantıda otomatik oluşturulur):

- `kullanicilar`
  - `id SERIAL PRIMARY KEY`
  - `ad TEXT UNIQUE NOT NULL`
  - `olusturma_tarihi TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `konumlar`
  - `id SERIAL PRIMARY KEY`
  - `ad TEXT UNIQUE NOT NULL`
  - `olusturma_tarihi TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `malzemeler`
  - `id SERIAL PRIMARY KEY`
  - `isim TEXT NOT NULL`
  - `konum_id INT REFERENCES konumlar(id) ON DELETE SET NULL`
  - `miktarlar JSONB NOT NULL` (ör. `[{"deger": "500", "birim": "ml"}]`)
  - `notlar TEXT NOT NULL DEFAULT ''`
  - `skt DATE NULL` (opsiyonel Son Kullanma Tarihi)
  - `olusturma_tarihi TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `guncelleme_tarihi TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `gecmis`
  - `id SERIAL PRIMARY KEY`
  - `islem TEXT NOT NULL`
  - `tarih TIMESTAMPTZ NOT NULL DEFAULT NOW()`
  - `kullanici_ad TEXT NOT NULL`
  - `detay TEXT NOT NULL`

## 2. Çapraz Platform Veri Yolları (`QStandardPaths`)

Çalışma dizinine sabit dosya yolu yazılmaz; işletim sistemine uygun standart konumlar kullanılır:

- `QStandardPaths.AppConfigLocation`: Yerel bağlantı ayarları (`settings.json`).
- `QStandardPaths.AppDataLocation`: Otomatik 5'li döngüsel JSON yedekleri (`Yedekler/`) ve uygulama log dosyaları (`app.log`).

## 3. Arka Plan Worker Yaklaşımı (`QThreadPool`)

- Tüm PostgreSQL sorguları ve dosya/yedekleme I/O operasyonları `QRunnable` tabanlı worker sınıfları ile `QThreadPool.globalInstance()` üzerinde yürütülür.
- Sonuçlar ve hatalar `QObject` sinyalleri (`started`, `finished`, `error`) aracılığıyla UI thread'e aktarılır; arayüz hiçbir aşamada bloklanmaz.

## 4. Satır Bazlı Undo / Redo

- Yalnızca ilgili satırı hedefleyen komut tabanlı (satır bazlı) Undo/Redo uygulanır (`INSERT` <-> `DELETE`, `UPDATE` eski/yeni alan değerleri).
- Böylece çok kullanıcılı ortamda başka bir kullanıcının yaptığı eşzamanlı değişiklikler ezilmez.

## 5. Opsiyonel SKT (Son Kullanma Tarihi) Alanı

- `malzemeler.skt` kolonu opsiyoneldir; malzeme ekleme ve düzenleme formlarında boş bırakılabilir (`NULL`).
