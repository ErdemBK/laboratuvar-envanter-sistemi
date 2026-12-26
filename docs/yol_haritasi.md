# Yol Haritası — Laboratuvar Envanter Sistemi v3.0

## v2.0 -> v3.0 Geçiş Özeti

- **Arayüz:** Flet -> **PySide6** (native masaüstü performansı, `tkinter` tamamen kaldırılır).
- **Veritabanı:** Tek satır JSON (`lab_bulut_verisi`) -> **İlişkisel PostgreSQL** (`kullanicilar`, `konumlar`, `malzemeler`, `gecmis`).
- **Eşzamanlılık:** Bloklayıcı UI çağrıları -> **`QThreadPool` arka plan worker'ları**.
- **Dosya Yolları:** Çalışma dizini bağımlı yollar -> **`QStandardPaths`** (`AppConfigLocation`, `AppDataLocation`).
- **Geri Al / İleri Al:** Tüm DB snapshot'ı -> **Satır bazlı Undo/Redo**.
- **Yeni Alan:** Malzemeler için opsiyonel **SKT (Son Kullanma Tarihi)**.

## Kapsam Dışı Kurallar

- Rol tabanlı yetkilendirme veya şifreli kullanıcı girişi yoktur (yalnızca işlem takibi için kullanıcı seçimi).
- Kritik stok eşiği veya otomatik stok alarmı yoktur.
- Mobil veya web sürümü yoktur (yalnızca Windows, Linux ve macOS masaüstü).

## Ticket Takip Listesi

- [x] **Ticket 1:** `.venv` kurulumu, sürüm pinli `requirements.txt`, klasör yapısı (`src/`, `src/ui/`, `docs/`, `tests/`), artık temizliği, `.gitignore`, `AGENTS.md` ve `docs/` dokümantasyonu.
- [x] **Ticket 2:** İlişkisel PostgreSQL veritabanı katmanı, şema kurulumu, `lab_bulut_verisi` tek seferlik migrasyonu ve `pytest` birim testleri.
- [x] **Ticket 3:** Çekirdek servisler (`QStandardPaths` yapılandırma/yedekleme, `QThreadPool` worker altyapısı, satır bazlı Undo/Redo, tema/dil yönetimi).
- [x] **Ticket 4:** PySide6 masaüstü arayüz ekranları (`src/ui/`: bağlantı, kullanıcı, envanter listesi + opsiyonel SKT, malzeme ekle/düzenle, konum yönetimi, işlem geçmişi, yedekleme/CSV).
- [x] **Ticket 5:** Uçtan uca doğrulama, görsel SVG ikon sistemi ve arayüz iyileştirmeleri.
- [x] **Ticket 6:** Eski Flet dosyalarının temizliği, kök `main.py` geçişi, Windows `--onedir` + `.zip` dağıtım paketi, görsel rehberli v3.0 `README.md`, `docs/images/` ve final doğrulama.
