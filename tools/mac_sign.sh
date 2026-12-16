#!/bin/bash
# macOS paketini kalıcı bir (kendinden imzalı) sertifikayla imzalar.
#
# Neden: PyInstaller paketleri "ad-hoc" imzalanır; her derlemede imza değişir. macOS, Anahtar Zinciri'ndeki
# veri anahtarına erişimi ve Erişilebilirlik / Girdi İzleme izinlerini imzaya bağlar; bu yüzden her
# güncellemeden sonra yeniden izin sorar. Aynı sertifikayla imzalanan sürümler macOS'a göre "aynı
# uygulama"dır ve bir kez verilen izin güncellemelerden sonra da geçerli kalır.
# Bu Gatekeeper uyarısını kaldırmaz (onun için ücretli Apple Developer ID gerekir).
#
# CI'da: MAC_SIGN_P12 (base64 .p12) ve MAC_SIGN_PASSWORD gizli değişkenleri tanımlıysa paketi imzalar.
#   tools/mac_sign.sh dist/ClipDesk.app
# Tanımlı değilse paket ad-hoc kalır ve yöntem, atılacak geçici bir sertifikayla paketin bir kopyasında
# sınanır (böylece sertifika eklendiğinde ilk yayın bozulmaz):
#   tools/mac_sign.sh --dry-run dist/ClipDesk.app
set -euo pipefail

DRY=0
if [ "${1:-}" = "--dry-run" ]; then DRY=1; shift; fi
APP="${1:?uygulama yolu}"
TMP="$(mktemp -d)"
KC="$TMP/sign.keychain-db"
KCPW="$(/usr/bin/openssl rand -hex 16)"
OLD_LIST="$(security list-keychains -d user | tr -d '"' | xargs)"
cleanup() {
  security list-keychains -d user -s $OLD_LIST >/dev/null 2>&1 || true
  security delete-keychain "$KC" >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT

if [ "$DRY" = 1 ]; then
  echo "Gizli sertifika yok: paket ad-hoc kalıyor; imza yöntemi geçici sertifikayla bir kopyada sınanıyor."
  ./tools/make_mac_signing_cert.sh "$TMP/cert" >/dev/null
  MAC_SIGN_P12="$(cat "$TMP/cert/MAC_SIGN_P12.txt")"
  MAC_SIGN_PASSWORD="$(cat "$TMP/cert/MAC_SIGN_PASSWORD.txt")"
  ditto "$APP" "$TMP/ClipDesk.app"
  APP="$TMP/ClipDesk.app"
elif [ -z "${MAC_SIGN_P12:-}" ] || [ -z "${MAC_SIGN_PASSWORD:-}" ]; then
  echo "::error::MAC_SIGN_P12 ya da MAC_SIGN_PASSWORD eksik"; exit 1
fi

printf '%s' "$MAC_SIGN_P12" | base64 --decode > "$TMP/sign.p12"
security create-keychain -p "$KCPW" "$KC"
security set-keychain-settings -lut 3600 "$KC"
security unlock-keychain -p "$KCPW" "$KC"
security import "$TMP/sign.p12" -k "$KC" -P "$MAC_SIGN_PASSWORD" -T /usr/bin/codesign >/dev/null
security set-key-partition-list -S apple-tool:,apple: -s -k "$KCPW" "$KC" >/dev/null
security list-keychains -d user -s "$KC" $OLD_LIST
ID="$(security find-identity -p codesigning "$KC" | awk '/ClipDesk/ {print $2; exit}')"
[ -n "$ID" ] || { echo "::error::İmza kimliği bulunamadı"; security find-identity -p codesigning "$KC"; exit 1; }

codesign --force --deep --timestamp=none --keychain "$KC" --sign "$ID" "$APP"
codesign --verify --deep --strict "$APP"
echo "Tasarlanan gereksinim (güncellemelerde aynı kalmalı):"
codesign -d -r- "$APP" 2>&1 | grep designated
codesign -d -r- "$APP" 2>&1 | grep -q 'certificate leaf' || { echo "::error::İmza sertifikaya bağlı değil"; exit 1; }
echo "İmza tamam."
