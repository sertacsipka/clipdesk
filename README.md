# ClipDesk 2

macOS ve Windows için pano yöneticisi, yapışkan not ve Türkçe yazım yardımcısı.
Eski ClipDesk'in (yalnızca Windows) özellikleri baştan, güvenlik önceliğiyle yeniden yazıldı.

![ClipDesk ekran görüntüleri](docs/ekran-goruntuleri.png)

**Gizlilik:** Tüm veriler bilgisayarında kalır. Reklam, takip, analitik ya da otomatik güncelleme yoktur.
Klavye dinleme ve Google Çeviri kapalı gelir. Ayrıntılar: [SECURITY.md](SECURITY.md).

## İndirme

[Sürümler](../../releases) sayfasından indir: Windows için kurulum sihirbazı (`…-Windows-Kurulum.exe`,
yönetici izni istemez) ya da taşınabilir zip; macOS için DMG ya da zip. Paketler şimdilik kod imzalı
değildir: Windows'ta "Ek bilgi > Yine de çalıştır", macOS'ta sağ tık > "Aç" ile açılır.

Doğrulama: her sürümde `SHA256SUMS.txt` ve GitHub kaynak kanıtı (build provenance) bulunur.
Dosyanın bu depoda, bu iş akışıyla derlendiğini doğrulamak için:
`gh attestation verify ClipDesk-…-macOS.dmg --repo sertacsipka/clipdesk`

## Özellikler

| | |
|---|---|
| **Pano geçmişi** | Metin, biçimli metin, görsel ve dosya listeleri. Arama, türe göre süzme, sabitleme, düz metin yapıştırma, görseldeki metni okuma. Çoklu seçimle **sırayla yapıştırma** ya da birleştirip kopyalama. |
| **Yuvalar (1–9)** | Seçili metni, görseli ya da dosyaları kısayolla yuvaya kaydet, istediğin yerde kısayolla yapıştır. Biçim (Word/Outlook, Excel tabloları) birebir korunur; tek tıkla düz yapıştırma. ★ ile sabitle, dönüşümleri ↩ ile geri al. Yapıştırdıktan sonra pano eski haline döner. |
| **Hazır metinler** | Başlığa tek tıkla, odağı çalmadan yapıştırma. Biçimli düzenleyici (kalın, renk, punto, bağlantı, tablo) ya da Word/Outlook/Excel'den **olduğu gibi alma**; e-posta uyumlu satır içi biçim, gömülü görseller. Sürükle-bırak sıralama; `{tarih}`, `{saat}`, `{gün}`, `{yıl}`, `{pano}` yer tutucuları; yapıştırırken sorulan `{?Ad}` alanları; `/imza` gibi kısaltmalar. |
| **Not panosu (Kanban)** | Yapılacaklar · Devam Edenler · Acil · Tamamlandı ve istediğin kadar sütun; renk ve çalışmada sınırı, sürükle-bırak kartlar. 8 renk, öncelik, kategori, #etiket ve canlı süzgeçler. |
| **Masaüstü notları** | Her kart tek tıkla çerçevesiz, sürüklenebilir, her zaman üstte tutulabilen, tek satıra katlanabilen nota dönüşür; panoyla anlık eşitlenir. Basamakla, sağ kenara diz, panoya topla. |
| **Alarm** | +15 dk, +1 saat, Yarın 09:00 ya da tarih/saat; tekrarlayan alarmlar. Zamanı gelince ses, sistem bildirimi ve uyarı kartı: 5 dk / 15 dk / 1 saat / özel erteleme, notu aç, tamamlandı. |
| **Baloncuklar** | Panel küçülünce masaüstünde yüzen baloncuk; Notlar için alarm sayaçlı ayrı baloncuk. ✕ ile sistem tepsisine iner. Başlıktaki 📌 ile “her zaman üstte”; Windows'ta sistem/izin pencereleri açılınca geri çekilir. |
| **Seçili metin işlemleri** | Seçimi düzelt, çevir, BÜYÜK/küçük/Başlık Düzeni, boşluk temizle, yuvaya/nota kaydet. |
| **Ekran görüntüsü ve metin okuma** | Bütün ekranlarda kırp; panoya kopyala, ilk boş yuvaya, masaüstüne PNG ya da içindeki yazıyı oku (Türkçe öncelikli, cihaz üzerinde: macOS Vision, Windows OCR). Fare tekerine çift tıkla hızlı menü. |
| **Türkçe yazım** | İşletim sisteminin Türkçe sözlüğü (macOS NSSpellChecker, Windows yazım denetleyicisi) + kurallar: sık yanlışlar (herkez → herkes, şuan → şu an), soru eki “mi”, noktalama boşlukları. Kural hataları kırmızı, sözlükte olmayanlar turuncu alt çizgiyle. |
| **Canlı yazım** *(isteğe bağlı)* | Yazarken yanlışı düzeltir, kısaltmaları açar; yazım (kırmızı), TDK (turuncu) ya da noktalama (mavi) hatasında imlecin yanında öneri kartı — `Ctrl+Space` ile yerinde düzelt. Kapalı gelir, açık rıza ister. |
| **Seçim balonu** | Bir uygulamada metni seçince imlecin altında küçük düğme; üç renkli denetim ve “Tümünü düzelt ve yapıştır”. |
| **Çeviri** | macOS 26+: Apple'ın cihaz içi çevirisi, metin internete çıkmaz. Windows ya da istenirse: Google Çeviri (kapalı gelir, açık rıza ister). |
| **Şifreli yedek** | Tüm veriler tek dosyaya, senin parolanla AES-256-GCM şifreli; geri yükleme. |
| **Kayıt dışı uygulamalar** | Belirlediğin uygulamalardan (parola yöneticileri vb.) kopyalananlar geçmişe hiç yazılmaz. |
| **Diskte şifreleme** | Geçmiş, yuvalar, hazır metinler, notlar ve görseller AES-256-GCM ile şifreli; anahtar Mac Anahtar Zinciri'nde / Windows DPAPI'de. |
| **Bağlantı arıtma** | Kopyalanan bağlantılardan `utm_*`, `fbclid`, `gclid` gibi izleme ekleri çıkarılır. |
| **Hassas pano temizleme** | İstenirse parola/kart/IBAN gibi hassas içerik birkaç saniye sonra panodan silinir. |
| **Görsellerde arama** | Geçmişteki görsellerin yazısı arka planda, cihaz üzerinde okunur ve aranabilir. |
| **Hazır metin aktarımı** | JSON olarak dışa/içe aktarma. |
| **Sürüm denetimi** *(isteğe bağlı)* | Yeni sürüm çıkınca haber verir; kendiliğinden indirmez. |
| **Açık / koyu tema** | Sistem temasını izler. |

## Varsayılan kısayollar

| İş | macOS | Windows |
|---|---|---|
| Paneli aç | ⌃⌘V | Ctrl+Shift+V |
| Düz metin olarak yapıştır | ⌃⇧⌘V | Ctrl+Alt+Shift+V |
| Sıradakini yapıştır | ⌃⌘B | Ctrl+Alt+Shift+B |
| Seçili metin işlemleri | ⇧⌘Space | Ctrl+Shift+Space |
| Ekrandan metin oku | ⌥⇧⌘O | Ctrl+Alt+Shift+O |
| Ekran görüntüsü al | ⌥⇧⌘S | Ctrl+Alt+Shift+S |
| Yeni not | ⌥⇧⌘N | Ctrl+Alt+Shift+N |
| Yuvadan yapıştır | ⌃⌥1…9 | Alt+1…9 |
| Seçimi yuvaya kaydet | ⌃⌥⇧1…9 | Alt+Shift+1…9 |

Hepsi **Ayarlar > Kısayollar**'dan değiştirilebilir. Yuvaya kaydetme için `Ctrl+Shift+1…9` de seçilebilir; ancak Excel'in sayı biçimi kısayollarıyla (`Ctrl+Shift+1` sayı, `Ctrl+Shift+4` para birimi…) çakıştığı için varsayılan değildir. Öneri kartı açıkken `Ctrl+Space` (macOS'ta ⌃Space) kelimeyi düzeltir.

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
