# Güvenlik

## Güvenlik açığı bildirme

Bir güvenlik açığı bulduysan lütfen **herkese açık bir issue açma**. Bunun yerine deponun
**Security > Report a vulnerability** sayfasından gizli bildirim gönder
(GitHub'ın özel güvenlik açığı bildirimi). Bildirimler yalnızca bakımcılara görünür.

- Mümkünse açığın nasıl yeniden üretileceğini, etkilenen sürümü ve işletim sistemini yaz.
- Bildirimi aldığımızı birkaç gün içinde yanıtlamayı, doğrulanan açıkları düzeltip sürüm
  notlarında (bildiren isterse adıyla) duyurmayı hedefleriz.
- Düzeltme yayımlanana kadar ayrıntıları paylaşmamanı rica ederiz.

Desteklenen sürüm: en son yayımlanan sürüm.

## Dağıtım güvenliği

- Yayımlanan paketler yalnızca bu deponun GitHub Actions iş akışında üretilir; her sürümde `SHA256SUMS.txt` ve
  Sigstore imzalı kaynak kanıtı (build provenance) bulunur: `gh attestation verify <dosya> --repo sertacsipka/clipdesk`.
- Bağımlılıklar `requirements.lock` dosyasında dosya özetleriyle (hash) kilitlidir; derleme `--require-hashes` ile yapılır.
- İş akışlarındaki üçüncü taraf eylemler değişmez commit kimliğiyle sabitlenmiştir; iş akışı belirteci yalnızca okuma iznine sahiptir.
- Dependabot bağımlılık ve eylem güncellemelerini, CodeQL kod güvenlik taramasını her hafta çalıştırır.
- Paketler şimdilik kod imzalı değildir (bkz. packaging/README.md).

# Güvenlik tasarımı

ClipDesk panoya ve (canlı yazım açıksa) klavyeye erişebilen bir uygulama. 2.3'ten beri **panoyu izlemez ve
kopyalananları kendiliğinden kaydetmez**; yalnız kullanıcının bilerek kaydettikleri, şifreli olarak saklanır.
Varsayılan olarak en az yetkiyle çalışır ve hiçbir veri bilgisayardan çıkmaz.

## Eski sürümle karşılaştırma

| Konu | Eski ClipDesk (1.x, Windows) | ClipDesk 2 |
|---|---|---|
| Klavye izleme | Canlı yazım için her zaman düşük seviyeli klavye kancası | **Kapalı gelir**; açık rıza ister, tepsiden tek tıkla kapanır. Kısayollar kancasız çalışır (`RegisterHotKey` / Carbon). |
| Fare izleme | Metin seçimini algılamak için genel fare kancası, seçilen metin hemen okunuyordu | Yalnız **tıklama konumları** izlenir (seçim balonu ve tekere çift tık menüsü için; Windows'ta varsayılan açık, macOS'ta kapalı, Ayarlar'dan kapanır). Seçili metin, balona **tıklanana kadar okunmaz**; parola alanlarında ve dışlanan uygulamalarda balon çıkmaz. Başka programların ürettiği (enjekte) tıklamalar yok sayılır. |
| Canlı öneri kartı | — | Canlı yazım açıkken yalnız son satır (en çok 400 karakter) **bellekte** tutulur; Enter, tıklama, uygulama değişimi ya da 60 sn sessizlikte silinir. Düzeltme geri silip yeniden yazarak yapılır, pano kullanılmaz. `Ctrl+Space` yalnız kart açıkken kaydedilir. |
| Ham pano biçimleri | — | RTF, Excel (Biff12 / XML Spreadsheet) gibi biçimler sıkıştırılıp diğer verilerle aynı anahtarla şifrelenir. OLE/canlı bağlantı biçimleri ve pano gizlilik işaretleri hiç saklanmaz. Yerel görseller ancak dosya imzası görsel olduğu doğrulanırsa gömülür. |
| OCR komutu | Görsel yolu PowerShell betiğine metin olarak ekleniyordu (komut enjeksiyonu riski) | Yol **ortam değişkeniyle** aktarılır; PowerShell tam yolundan, `-NoProfile -NonInteractive` ile çağrılır. |
| Parola yöneticileri | Ayrım yok | Gizli işaretli pano içerikleri (macOS `org.nspasteboard.ConcealedType`, Windows `ExcludeClipboardContentFromMonitorProcessing`) **hiç kaydedilmez**. |
| Pano geçmişi | Kopyalanan her şey (parolalar dahil) kaydediliyordu | **Kaldırıldı.** Pano izlenmez, kopyalananlar kaydedilmez. 2.3'e geçişte eski geçmiş ve görselleri diskte üzerine yazılarak silinir (secure_delete, VACUUM, WAL kesme). |
| Hassas veri | Ayrım yok | Parola yöneticisinin “gizli” işaretli içeriği bilerek de olsa hiçbir panoya kaydedilmez; kart no (Luhn), IBAN (mod-97), T.C. kimlik no, özel anahtar ve API jetonu içeren metin için önce onay istenir. |
| Silme | Normal SQLite silme | `PRAGMA secure_delete`: silinen içerik diskte üzerine yazılır; görseller dosya olarak silinir. |
| Dosya izinleri | Varsayılan | Veri klasörü 0700, veritabanı ve görseller 0600 (macOS). Windows'ta kullanıcı profilinin ACL'si. |
| Çeviri | Her zaman Google | macOS 26+'da **cihaz içi** (Apple Translation, ağ yok). Google Çeviri kapalı gelir; HTTPS + sertifika doğrulaması, 5000 karakter ve yanıt boyutu sınırı. |
| Yedek | Yok | AES-256-GCM, anahtar parolardan scrypt (N=2¹⁵) ile türetilir; parola saklanmaz; değiştirilmiş dosya ve beklenmeyen ZIP yolları reddedilir. |
| Diskte şifreleme | Yok | Metin alanları ve görseller AES-256-GCM; anahtar macOS Anahtar Zinciri'nde ("bu cihaz, ilk kilit açılıştan sonra") ya da Windows DPAPI ile kullanıcı hesabına bağlı. Tekrar algılama özetleri anahtarlı (HMAC). Eski şifresiz veri ilk açılışta şifrelenir ve VACUUM ile kalıntısı silinir. |
| Windows parola alanları | Ayrım yok | Klasik Windows parola kutularında (ES_PASSWORD) canlı yazım çalışmaz; tarayıcılarda varsayılan olarak kapalı. |
| Bağlantı izleme ekleri | Ayrım yok | `utm_*`, `fbclid`, `gclid` vb. kopyalanırken çıkarılır (kapatılabilir). |
| Güncelleme | Yok | Yalnız tıklayıp onaylayınca; adres bu deponun sürüm sayfasıyla sınırlı, boyut sınırlı, dosya yayımlanan SHA256SUMS ile doğrulanmadan açılmaz. |
| HTML önizleme | — | Betik, dış kaynak, olay öznitelikleri ve `javascript:` bağlantıları ayıklanır; uzaktan görsel yüklenmez. |
| Kaynak | Anonim dosya paylaşım sitesi, imzasız | İmzalı dağıtım önerilir (packaging/README.md). |
| Tek kopya | Genel ad | Kullanıcıya özel, yalnızca o kullanıcıya açık yerel soket. |

## İlkeler

- **Ağ:** Uygulama yalnızca kullanıcı Google Çeviri'ye izin verip kullandığında `translate.googleapis.com`'a bağlanır. macOS'ta cihaz içi çeviri yardımcısı (`clipdesk-translate`) metni standart girdiden alır, ağ kullanmaz.
- **Yazım denetimi:** İşletim sisteminin sözlüğü cihaz üzerinde çalışır. Sözlük önerileri kendiliğinden uygulanmaz (özel adları bozmasın diye); yalnızca kurallar “Tümünü düzelt” ile uygulanır. Güncelleme denetimi, analitik, hata raporu gönderimi yoktur.
- **Canlı yazım:** Bellekte yalnızca o an yazılan kelime (en fazla 48 karakter) tutulur; kelime bitince silinir. Fare tıklaması, uygulama değişimi, 8 saniyelik duraklama ve kısayol tuşları tamponu sıfırlar. Hariç tutulan uygulamalarda (parola yöneticileri, terminaller) hiç çalışmaz. macOS parola alanlarında “güvenli giriş” nedeniyle tuşlar zaten gelmez. Windows'ta başka programların enjekte ettiği tuşlar yok sayılır.
- **Günlükler:** Yalnızca olay türü ve hata yığını yazılır; pano içeriği, tuşlar ya da çeviri metni yazılmaz. 512 KB × 3 döngü.
- **Girdi doğrulama:** Ayar dosyası tür ve aralık denetiminden geçer; bozuk dosya varsayılanlara döner. SQL sorgularının tamamı parametrelidir; arama ifadesindeki `%` ve `_` kaçışlanır. Görsel dosya adları rastgele ve biçim denetimli (yol geçişi yok).
- **Bağımlılıklar:** Sürümleri sabitlenmiş: PySide6 (Qt) ve macOS'ta pyobjc. Windows'ta ek paket yok (yalnızca `ctypes`).

## Bilinen sınırlar

- Diskte şifreleme, aynı kullanıcı hesabında çalışan kötü amaçlı bir yazılıma karşı tam koruma değildir (işletim sistemi anahtarı ona da verebilir); yedekten, çalınan diskten ve başka hesaplardan okumaya karşı korur. Disk şifrelemesinin (FileVault / BitLocker) de açık olması önerilir. Anahtar deposu olmayan sistemlerde (Linux) veriler şifresiz kalır.
- Hazır metinlerin JSON dışa aktarımı şifresizdir.
- Windows'ta tarayıcı içindeki parola alanları işletim sistemince bildirilmez; bu yüzden canlı yazım tarayıcılarda varsayılan olarak kapalıdır.
- Canlı yazım düzeltmeyi, kullanıcı yazmaya devam ederken gönderdiği için çok hızlı yazımda nadiren yanlış yere silme/yazma yapabilir. Bu yüzden kapalı gelir.
- Çeviri açıldığında metin Google'ın koşullarına tabidir.
