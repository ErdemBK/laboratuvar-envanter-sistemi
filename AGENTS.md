# Laboratuvar Envanter Sistemi v3.0

Laboratuvar envanteri ve kimyasal stoklarını çok kullanıcılı olarak takip eden, PySide6 ve ilişkisel PostgreSQL tabanlı çapraz platform masaüstü uygulamasıdır.

## Klasör Yapısı

- `main.py`: Kök giriş noktası (`src.app:main` için ince sarmalayıcı).
- `src/`: Uygulama çekirdeği, veritabanı katmanı, worker'lar ve yedekleme servisi.
- `src/ui/`: PySide6 arayüz ekranları, temalar ve SVG ikonlar.
- `docs/`: Mimari tasarım, yol haritası ve `docs/images/` rehber görselleri.
- `tests/`: `pytest` birim ve arayüz testleri.
- `requirements.txt`: Sürüm pinli Python bağımlılıkları.

## Komutlar (`.venv` Üzerinden)

- **Uygulamayı çalıştırma:** `.venv\Scripts\python.exe main.py` (veya `-m src.app`)
- **Testleri çalıştırma:** `.venv\Scripts\python.exe -m pytest`
- **Paketleme (PyInstaller):** `.venv\Scripts\pyinstaller.exe --noconfirm --clean --onedir --windowed --name Bulut_Envanter_Sistemi --specpath build --hidden-import=PySide6.QtSvg --hidden-import=psycopg2 --collect-submodules=src main.py`

## Kritik Kısıtlar

- **Arayüz:** Yalnızca `PySide6` kullanılır. `tkinter` ve `bare except:` kesinlikle yasaktır.
- **Veri Yolları:** Yapılandırma, yerel yedekler ve loglar için `QStandardPaths` (`AppConfigLocation`, `AppDataLocation`) kullanılır; çalışma dizinine sabit dosya yolu yazılmaz.
- **Asenkron DB/I/O:** Tüm PostgreSQL sorguları `QThreadPool` arka plan worker'ları üzerinden çalıştırılır; UI thread asla bloklanmaz.
- **Veritabanı:** Tek JSON satırı yerine ilişkisel PostgreSQL tabloları (`kullanicilar`, `konumlar`, `malzemeler`, `gecmis`) kullanılır.

## Dokümantasyon Haritası (`docs/`)

- `docs/mimari.md`: İlişkisel PostgreSQL şeması, `lab_bulut_verisi` tek seferlik migrasyon kuralı, `QStandardPaths`, `QThreadPool` worker yaklaşımı, satır bazlı Undo/Redo ve opsiyonel SKT alanı.
- `docs/yol_haritasi.md`: v2.0 (Flet/JSON) -> v3.0 (PySide6/İlişkisel SQL) geçiş özeti, kapsam dışı kurallar ve Ticket 1–6 takip listesi.
