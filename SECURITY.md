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

- Yayımlanan paketler yalnızca bu deponun GitHub Actions iş akışında üretilir; her paketin SHA-256 özeti sürüm notlarında yer alır.
- İş akışlarındaki üçüncü taraf eylemler değişmez commit kimliğiyle sabitlenmiştir; iş akışı belirteci yalnızca okuma iznine sahiptir.
- Dependabot bağımlılık ve eylem güncellemelerini, CodeQL kod güvenlik taramasını her hafta çalıştırır.
- Paketler şimdilik kod imzalı değildir (bkz. packaging/README.md).

# Güvenlik tasarımı

ClipDesk kopyalanan her şeyi ve (canlı yazım açıksa) klavyeyi görebilen bir uygulama. Bu yüzden
varsayılan olarak en az yetkiyle çalışır ve hiçbir veri bilgisayardan çıkmaz.

## Eski sürümle karşılaştırma

| Konu | Eski ClipDesk (1.x, Windows) | ClipDesk 2 |
|---|---|---|
| Klavye izleme | Canlı yazım için her zaman düşük seviyeli klavye kancası | **Kapalı gelir**; açık rıza ister, tepsiden tek tıkla kapanır. Kısayollar kancasız çalışır (`RegisterHotKey` / Carbon). |
| Fare izleme | Metin seçimini algılamak için genel fare kancası | **Kaldırıldı.** Yerine “Seçili metin işlemleri” kısayolu geldi. Canlı yazım açıkken yalnızca tıklamalar, tamponu sıfırlamak için dinlenir. |
| OCR komutu | Görsel yolu PowerShell betiğine metin olarak ekleniyordu (komut enjeksiyonu riski) | Yol **ortam değişkeniyle** aktarılır; PowerShell tam yolundan, `-NoProfile -NonInteractive` ile çağrılır. |
| Parola yöneticileri | Ayrım yok | Gizli işaretli pano içerikleri (macOS `org.nspasteboard.ConcealedType`, Windows `ExcludeClipboardContentFromMonitorProcessing`) **hiç kaydedilmez**. |
| Hassas veri | Ayrım yok | Kart no (Luhn), IBAN (mod-97), T.C. kimlik no, özel anahtar ve API jetonları geçmişe yazılmaz. |
| Silme | Normal SQLite silme | `PRAGMA secure_delete`: silinen içerik diskte üzerine yazılır; görseller dosya olarak silinir. |
| Dosya izinleri | Varsayılan | Veri klasörü 0700, veritabanı ve görseller 0600 (macOS). Windows'ta kullanıcı profilinin ACL'si. |
| Çeviri | Her zaman Google | macOS 26+'da **cihaz içi** (Apple Translation, ağ yok). Google Çeviri kapalı gelir; HTTPS + sertifika doğrulaması, 5000 karakter ve yanıt boyutu sınırı. |
| Yedek | Yok | AES-256-GCM, anahtar parolardan scrypt (N=2¹⁵) ile türetilir; parola saklanmaz; değiştirilmiş dosya ve beklenmeyen ZIP yolları reddedilir. |
| Uygulama bazlı kayıt dışı | Yok | Listedeki uygulamalardan kopyalananlar geçmişe yazılmaz (ad içinde geçmesi yeter). |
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

- Çalışan veritabanı diskte şifreli değil (yedek dosyaları şifreli); koruma işletim sisteminin kullanıcı hesabı izinlerine ve disk şifrelemesine (FileVault / BitLocker) dayanır. Disk şifrelemesinin açık olması önerilir.
- Canlı yazım düzeltmeyi, kullanıcı yazmaya devam ederken gönderdiği için çok hızlı yazımda nadiren yanlış yere silme/yazma yapabilir. Bu yüzden kapalı gelir.
- Çeviri açıldığında metin Google'ın koşullarına tabidir.
