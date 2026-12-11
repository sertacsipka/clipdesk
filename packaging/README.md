# Dağıtım: imzalama ve notarizasyon

İmzasız uygulamalar macOS Gatekeeper ve Windows SmartScreen uyarısı alır ve kullanıcının
dosyanın kaynağını doğrulamasını zorlaştırır. Dağıtmadan önce imzalayın.

## macOS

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

## Windows

1. Bir kod imzalama sertifikası edinin (OV ya da EV).
2. İmzalayın:
   ```powershell
   signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a dist\ClipDesk\ClipDesk.exe
   ```
3. İsterseniz Inno Setup ya da MSIX ile kurulum paketi üretin; kurulum paketini de imzalayın.
4. Dağıtırken SHA-256 özetini yayımlayın: `Get-FileHash dist\ClipDesk-windows.zip`.
