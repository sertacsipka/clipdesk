# Dağıtım: imzalama ve notarizasyon

İmzasız uygulamalar macOS Gatekeeper ve Windows SmartScreen uyarısı alır ve kullanıcının
dosyanın kaynağını doğrulamasını zorlaştırır. Dağıtmadan önce imzalayın.

## Ücretsiz ara çözüm: kalıcı kendinden imza (macOS)

Ücretli Developer ID olmadan da her sürüm aynı sertifikayla imzalanabilir. Gatekeeper ilk açılış
uyarısı kalır, ama macOS'un Anahtar Zinciri erişimini ve Erişilebilirlik / Girdi İzleme izinlerini
her güncellemeden sonra yeniden sorması biter (ad-hoc imza her derlemede değişiyordu).

1. Bir kez: `tools/make_mac_signing_cert.sh ~/clipdesk-imza` (depo dışında bir klasör).
2. GitHub deposu > Settings > Secrets and variables > Actions: `MAC_SIGN_P12` ve
   `MAC_SIGN_PASSWORD` adlı iki gizli değişken; değerleri klasördeki aynı adlı `.txt` dosyalarından.
3. Sonraki sürümlerde iş akışı paketi `tools/mac_sign.sh` ile imzalar. Gizli değişkenler yoksa paket
   ad-hoc kalır ve yöntem geçici bir sertifikayla paketin bir kopyasında sınanır.

Windows için açık kaynak projelere ücretsiz imza veren SignPath Foundation'a başvurulabilir; onaylanırsa
iş akışına imza adımı eklenir.

## macOS (Developer ID, ücretli)

1. Apple Developer hesabında **Developer ID Application** sertifikası oluşturun.
2. İmzalayın (hardened runtime ile):
   ```bash
   codesign --deep --force --options runtime --timestamp \
     --sign "Developer ID Application: <Ad> (<TEAMID>)" dist/ClipDesk.app
   ```
3. Notarize edip damgalayın:
   ```bash
   ditto -c -k --keepParent dist/ClipDesk.app ClipDesk.zip
   xcrun notarytool submit ClipDesk.zip --keychain-profile <profil> --wait
   xcrun stapler staple dist/ClipDesk.app
   ```
4. İlk açılışta macOS şu izinleri ister (yalnızca ilgili özellik kullanılınca):
   Erişilebilirlik (otomatik yapıştırma), Girdi İzleme (canlı yazım), Ekran Kaydı (ekrandan okuma).

## Windows (ücretli sertifika)

1. Bir kod imzalama sertifikası edinin (OV ya da EV).
2. İmzalayın:
   ```powershell
   signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a dist\ClipDesk\ClipDesk.exe
   ```
3. İsterseniz Inno Setup ya da MSIX ile kurulum paketi üretin; kurulum paketini de imzalayın.
4. Dağıtırken SHA-256 özetini yayımlayın: `Get-FileHash dist\ClipDesk-windows.zip`.
