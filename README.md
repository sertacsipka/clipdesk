# ClipDesk 2

macOS ve Windows için kalıcı panolar, hazır metinler, not tahtası ve Türkçe yazım yardımcısı.
Eski ClipDesk'in (yalnızca Windows) özellikleri baştan, güvenlik önceliğiyle yeniden yazıldı.

![ClipDesk ekran görüntüleri](docs/ekran-goruntuleri.png)

**Gizlilik:** Kopyaladıkların izlenmez ve kaydedilmez. Kaydettiklerin yalnız bilgisayarında, şifreli kalır. Reklam, takip, analitik yoktur; güncelleme yalnız sen tepsiden tıklayıp onaylayınca indirilir.
Klavye dinleme ve Google Çeviri kapalı gelir. Ayrıntılar: [SECURITY.md](SECURITY.md).

## İndirme

[Sürümler](../../releases) sayfasından indir: Windows için kurulum sihirbazı (`…-Windows-Kurulum.exe`,
yönetici izni istemez) ya da taşınabilir zip; macOS için DMG ya da zip. Paketler ücretli bir kod
imzası taşımaz: Windows'ta "Ek bilgi > Yine de çalıştır"; macOS 15 ve sonrasında ilk açılış uyarısından
sonra Sistem Ayarları > Gizlilik ve Güvenlik > "Yine de Aç" (macOS 14 ve öncesinde sağ tık > "Aç").

Doğrulama: her sürümde `SHA256SUMS.txt` ve GitHub kaynak kanıtı (build provenance) bulunur.
Dosyanın bu depoda, bu iş akışıyla derlendiğini doğrulamak için:
`gh attestation verify ClipDesk-…-macOS.dmg --repo sertacsipka/clipdesk`

## Özellikler

| | |
|---|---|
| **Kopyalananlar kaydedilmez** | ClipDesk panoyu izlemez; kopyaladığın hiçbir şey (kullanıcı adı, parola…) kendiliğinden saklanmaz. Yalnız senin bilerek bir panoya ya da hazır metne kaydettiklerin tutulur. Parola yöneticisinden kopyalanan içerik hiç kaydedilmez; kart numarası, gizli anahtar gibi içerik için önce onay istenir. |
| **Panolar** | İstediğin kadar kalıcı pano (en çok 99). Seçili metni, görseli ya da dosyaları kısayolla panoya kaydet, istediğin yerde kısayolla yapıştır; kısayol rakamını (1–9) dilediğin dokuz panoya ver. Biçim (Word/Outlook, Excel tabloları) birebir korunur; tek tıkla düz yapıştırma. ★ ile sabitle, dönüşümleri ↩ ile geri al. Yapıştırdıktan sonra sistem panosu eski haline döner. |
| **Hazır metinler** | Her metnin bir **konusu** (listede görünür) ve `#etiketleri` var; etikete göre tek tıkla süz. Başlığa tek tıkla, odağı çalmadan yapıştırma. Biçimli düzenleyici (kalın, renk, yazı tipi, punto, bağlantı, tablo) ya da Word/Outlook/Excel'den **olduğu gibi alma**; e-posta uyumlu satır içi biçim, gömülü görseller. Sürükle-bırak sıralama; **seçerek dışa aktarma** (tek tek ya da etikete göre); `{tarih}`, `{saat}`, `{gün}`, `{yıl}`, `{pano}` yer tutucuları; yapıştırırken sorulan `{?Ad}` alanları; `/imza` gibi kısaltmalar. |
| **Not tahtası (Kanban)** | Yapılacaklar · Devam Edenler · Acil · Tamamlandı ve istediğin kadar sütun; renk ve çalışmada sınırı, sürükle-bırak kartlar. Karta tıkla: uygulama içinde, yan alanda düzenle (yazdıkça kaydedilir); çift tıkla: masaüstünde göster. Her notta 📅 takvim tarihi (geçince kırmızı) ve ⏰ hatırlatıcı. 8 renk, öncelik, kategori, #etiket ve canlı süzgeçler. |
| **Masaüstü notları** | Her kart tek tıkla çerçevesiz, sürüklenebilir, her zaman üstte tutulabilen, tek satıra katlanabilen nota dönüşür; tahtayla anlık eşitlenir. Basamakla, sağ kenara diz, tahtaya topla. |
| **Alarm** | +15 dk, +1 saat, Yarın 09:00 ya da tarih/saat; tekrarlayan alarmlar. Zamanı gelince ses, sistem bildirimi ve uyarı kartı: 5 dk / 15 dk / 1 saat / özel erteleme, notu aç, tamamlandı. |
| **Not takvimi** | Tarihli ve hatırlatıcılı notları gösteren, masaüstünde kart gibi açık kalabilen takvim. Notu tek tıkla **Outlook / Apple Takvim**'e (.ics) ya da **Google Takvim**'e ekle; ya da bütün tarihli notları tek .ics dosyası olarak aktar. |
| **Baloncuklar** | Panel küçülünce masaüstünde yüzen baloncuk; Notlar için alarm sayaçlı ayrı baloncuk. ✕ ile sistem tepsisine iner. Başlıktaki 📌 ile “her zaman üstte”; Windows'ta sistem/izin pencereleri açılınca geri çekilir. |
| **Seçili metin işlemleri** | Seçimi düzelt, çevir, BÜYÜK/küçük/Başlık Düzeni, boşluk temizle, üç renkli yazım denetimi, panoya/nota kaydet. |
| **Ekran görüntüsü ve metin okuma** | Bütün ekranlarda kırp; kopyala, ilk boş panoya, masaüstüne PNG ya da içindeki yazıyı oku (Türkçe öncelikli, cihaz üzerinde: macOS Vision, Windows OCR). Fare tekerine çift tıkla hızlı menü. |
| **Türkçe yazım** | İşletim sisteminin Türkçe sözlüğü (macOS NSSpellChecker, Windows yazım denetleyicisi) + kurallar: sık yanlışlar (herkez → herkes, şuan → şu an), soru eki “mi”, noktalama boşlukları. Kural hataları kırmızı, sözlükte olmayanlar turuncu alt çizgiyle. |
| **Canlı yazım** *(isteğe bağlı)* | Yazarken yanlışı düzeltir, kısaltmaları açar; yazım (kırmızı), TDK (turuncu) ya da noktalama (mavi) hatasında imlecin yanında öneri kartı — `Ctrl+Space` ile yerinde düzelt. Kapalı gelir, açık rıza ister. |
| **Seçim balonu** | Bir uygulamada metni seçince imlecin altında küçük düğme; üç renkli denetim ve “Tümünü düzelt ve yapıştır”. |
| **Çeviri** | macOS 26+: Apple'ın cihaz içi çevirisi, metin internete çıkmaz. Windows ya da istenirse: Google Çeviri (kapalı gelir, açık rıza ister). |
| **Şifreli yedek** | Tüm veriler tek dosyaya, senin parolanla AES-256-GCM şifreli; geri yükleme. |
| **Diskte şifreleme** | Panolar, hazır metinler, notlar ve görseller AES-256-GCM ile şifreli; anahtar Mac Anahtar Zinciri'nde / Windows DPAPI'de. |
| **Hazır metin aktarımı** | JSON olarak dışa/içe aktarma. |
| **Güncelleme** | Tepsi menüsünde “Güncellemeleri denetle”; yeni sürüm varsa “ClipDesk X sürümünü yükle”ye tıkla — dosya GitHub sürüm sayfasından indirilip SHA256 ile doğrulanır, kurulum açılır. İstersen günlük otomatik denetim (kapalı gelir). |
| **Açık / koyu tema** | Sistem temasını izler. |

## Varsayılan kısayollar

| İş | macOS | Windows |
|---|---|---|
| Paneli aç | ⌃⌘V | Ctrl+Shift+V |
| Düz metin olarak yapıştır | ⌃⇧⌘V | Ctrl+Alt+Shift+V |
| Seçili metin işlemleri | ⇧⌘Space | Ctrl+Shift+Space |
| Ekrandan metin oku | ⌥⇧⌘O | Ctrl+Alt+Shift+O |
| Ekran görüntüsü al | ⌥⇧⌘S | Ctrl+Alt+Shift+S |
| Yeni not | ⌥⇧⌘N | Ctrl+Alt+Shift+N |
| Panodan yapıştır | ⌃⌥1…9 | Alt+1…9 |
| Seçimi panoya kaydet | ⌃⌥⇧1…9 | Alt+Shift+1…9 |

Hepsi **Ayarlar > Kısayollar**'dan değiştirilebilir. Panoya kaydetme için `Ctrl+Shift+1…9` de seçilebilir; ancak Excel'in sayı biçimi kısayollarıyla (`Ctrl+Shift+1` sayı, `Ctrl+Shift+4` para birimi…) çakıştığı için varsayılan değildir. Öneri kartı açıkken `Ctrl+Space` (macOS'ta ⌃Space) kelimeyi düzeltir.

## Geliştirme

```bash
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.lock
.venv/bin/pip install "pytest>=9.0.3" pyinstaller==6.22.3   # Python 3.9'da: pytest==8.4.2
.venv/bin/python -m clipdesk          # çalıştır
.venv/bin/python -m pytest -q         # testler
```

Windows'ta `.venv\Scripts\python` kullanın.

## Paketleme

```bash
./tools/build_mac_helper.sh            # yalnızca macOS: cihaz içi çeviri yardımcısı (Xcode/macOS 26 SDK)
.venv/bin/python tools/make_icons.py
.venv/bin/pyinstaller --noconfirm packaging/clipdesk.spec
```

macOS'ta `dist/ClipDesk.app`, Windows'ta `dist/ClipDesk/ClipDesk.exe` oluşur.
Depo GitHub'a gönderilirse `.github/workflows/build.yml` her iki sistem için de testleri çalıştırıp paket üretir.
İmzalama ve notarizasyon için: [packaging/README.md](packaging/README.md).

## Proje yapısı

```
clipdesk/
  app.py            uygulama denetleyicisi (kısayollar, yapıştırma akışı, tepsi, notlar)
  clipboard.py      pano okuma/yazma ve izleme
  storage.py        SQLite veri katmanı
  security.py       hassas içerik algılama, HTML temizleme
  turkish.py        Türkçe yazım kuralları
  live_engine.py    canlı yazım motoru (platformdan bağımsız)
  translate.py      isteğe bağlı çeviri
  actions.py        metin dönüştürme araçları
  platform/         macOS (Carbon, Quartz, Vision) ve Windows (Win32, WinRT OCR) katmanları
  ui/               arayüz: panel, sayfalar, not penceresi, tema, simgeler
tests/              birim ve arayüz testleri
packaging/          PyInstaller tanımı
```

Güvenlik tasarımı için: [SECURITY.md](SECURITY.md).

## Lisans

[MIT](LICENSE). Katkı vermek için: [CONTRIBUTING.md](CONTRIBUTING.md).
