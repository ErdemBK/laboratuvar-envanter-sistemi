# Bulut Tabanlı Laboratuvar Envanter Sistemi v3.0

Laboratuvar envanterini, kimyasal stoklarını ve malzeme hareketlerini çok kullanıcılı olarak takip eden; **PySide6** (Qt) native masaüstü arayüzü ve **ilişkisel PostgreSQL** (Neon.tech) altyapısı üzerine kurulu çapraz platform masaüstü uygulamasıdır.

---

## Öne Çıkan Özellikler

* **PySide6 Native Masaüstü Arayüzü:** Windows, Linux ve macOS üzerinde yerel performansla çalışan, donma yapmayan modern kullanıcı arayüzü (`QThreadPool` arka plan worker'ları ile asenkron veritabanı ve G/Ç işlemleri).
* **İlişkisel PostgreSQL Mimarisi:** Veriler tek JSON satırı yerine normalize edilmiş ilişkisel tablolarda (`kullanicilar`, `konumlar`, `malzemeler`, `gecmis`) tutulur; eski v2.0 `lab_bulut_verisi` kayıtları tek seferlik olarak otomatik taşınır.
* **Çoklu Kullanıcı Oturum Takibi:** Laboratuvarda hangi kullanıcının hangi işlemi gerçekleştirdiğini izleyen oturum seçimi ve detaylı hareket geçmişi.
* **Opsiyonel SKT (Son Kullanma Tarihi):** Kimyasal ve sarf malzemeler için isteğe bağlı son kullanma tarihi takibi ve durum gösterimi.
* **Satır Bazlı Geri Al / İleri Al (Undo/Redo):** Bellek üzerinde satır bazlı çalışan hızlı ve güvenli Geri Al / İleri Al motoru.
* **Otomatik Yerel Yedekleme (`QStandardPaths`):** İşletim sisteminin standart veri dizininde (`AppDataLocation`) otomatik olarak en güncel **son 5 yedeği** (`.json`) saklar; yapılandırma ise `AppConfigLocation` altında tutulur.
* **CSV & JSON İçe / Dışa Aktarma:** Envanter ve işlem geçmişini CSV olarak dışa aktarma, CSV/JSON dosyalarından güvenli içe aktarma ve yedekten geri yükleme.
* **Açık / Koyu Tema ve TR / EN Çift Dil:** Tek tıkla Aydınlık/Karanlık tema ve Türkçe/İngilizce dil geçişi.
* **Neon 500 MB Kota Takibi:** Bağlantı bilgileri penceresinden veritabanı doluluk oranını anlık takip edebilme.

---

## Neon Bağlantı Linki Nasıl Alınır? (Adım Adım Rehber)

Uygulamayı bulut veritabanına bağlamak için ücretsiz bir **Neon PostgreSQL** veritabanı oluşturabilirsiniz:

1. **[neon.tech](https://neon.tech)** adresinden ücretsiz hesap oluşturun ve yeni bir proje (**New project**) açın. Panelinize giriş yaptıktan sonra sol menüdeki **Projects** ekranından oluşturduğunuz projeye tıklayın:

   ![Neon Projeler Ekranı](docs/images/neon_projeler.png)

2. Proje paneliniz açıldığında sol üstteki **Connect** butonuna tıklayın:

   ![Neon Connect Butonu](docs/images/neon_connect_buton.png)

3. Açılan bağlantı penceresinde **Show password** seçeneği kapalıyken **Copy** (veya **Copy snippet**) butonuna tıklayarak `postgresql://...` ile başlayan bağlantı adresini kopyalayın:

   ```text
   postgresql://KULLANICI_ADI:SIFRE@ep-ornek-123456.eu-central-1.aws.neon.tech/neondb?sslmode=require
   ```

   ![Neon Bağlantı Adresi](docs/images/neon_connection_string.png)

4. Uygulamayı başlatıp kopyaladığınız bağlantı adresini **PostgreSQL Bağlantı Linki** alanına yapıştırın ve **Bağlan** butonuna tıklayın:

   ![Uygulama Bağlantı Ekranı](docs/images/uygulama_baglanti.png)

5. Bağlantı kurulduğunda ve kullanıcı seçildiğinde envanter ekranınız kullanıma hazır olacaktır:

   ![Uygulama Envanter Ekranı](docs/images/uygulama_envanter.png)

---

## Kullanılan Teknolojiler ve Proje Yapısı

* **Dil:** Python 3.11+
* **Arayüz:** PySide6 (`PySide6`, `PySide6.QtSvg`)
* **Veritabanı:** PostgreSQL (`psycopg2-binary`)
* **Test:** `pytest`
* **Paketleme:** PyInstaller

```text
├── main.py              # Kök giriş noktası (src.app:main çağrısı)
├── requirements.txt     # Sürüm pinli bağımlılıklar
├── src/
│   ├── app.py           # QApplication başlatıcı ve sys.excepthook
│   ├── config.py        # QStandardPaths yapılandırma, loglama ve dil
│   ├── db.py            # İlişkisel PostgreSQL şeması, CRUD, Undo/Redo, migrasyon
│   ├── backup.py        # Otomatik son 5 yerel yedek, CSV/JSON içe-dışa aktarma
│   ├── workers.py       # QThreadPool arka plan worker altyapısı
│   └── ui/              # PySide6 ekranları, tema stilleri ve SVG ikonlar
├── tests/               # pytest birim ve arayüz testleri
└── docs/                # Mimari tasarım, yol haritası ve rehber görselleri
```

---

## Kurulum ve Çalıştırma

Depoyu bilgisayarınıza klonlayın ve proje dizinine girin:

```bash
git clone https://github.com/ErdemBK/laboratuvar-envanter-sistemi.git
cd laboratuvar-envanter-sistemi
```

### Windows

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 main.py
```

*(Alternatif olarak her platformda `python -m src.app` komutuyla da başlatılabilir.)*

---

## Dağıtım ve PyInstaller Paketleme

Uygulamayı son kullanıcılar için bağımsız çalıştırılabilir paket (`--onedir`) haline getirmek için sanal ortam içinde aşağıdaki komutu kullanabilirsiniz:

### Windows

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onedir --windowed --name "Bulut_Envanter_Sistemi" --specpath build --hidden-import=PySide6.QtSvg --hidden-import=psycopg2 --collect-submodules=src main.py
```

Çıktı `dist/Bulut_Envanter_Sistemi/Bulut_Envanter_Sistemi.exe` dizininde oluşur.

### Linux / macOS

```bash
pyinstaller --noconfirm --clean --onedir --windowed --name "Bulut_Envanter_Sistemi" --specpath build --hidden-import=PySide6.QtSvg --hidden-import=psycopg2 --collect-submodules=src main.py
```

Linux üzerinde çalıştırmadan önce ikili dosyaya çalıştırma izni verin:

```bash
chmod +x dist/Bulut_Envanter_Sistemi/Bulut_Envanter_Sistemi
```

---

> [!IMPORTANT]
> **Güvenlik ve Kota Notu**
> 1. PostgreSQL sistem katalogları ve şema dosyaları nedeniyle yeni oluşturulan boş bir veritabanı dahi standart olarak **~7.5 MB** yer kaplar. Eklenen her malzeme kaydı yalnızca birkaç bayt boyutunda olduğu için Neon Free Tier'ın **500 MB** ücretsiz kotası binlerce kayıt için fazlasıyla yeterlidir.
> 2. Güvenliğiniz için veritabanı bağlantı linkinizi (`postgresql://...`) üçüncü kişilerle veya herkese açık repolarda kesinlikle paylaşmayınız.

---
**Geliştirici:** [Erdem Büyükkahraman](https://github.com/ErdemBK)
