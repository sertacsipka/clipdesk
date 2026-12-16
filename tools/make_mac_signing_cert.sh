#!/bin/bash
# ClipDesk için kendinden imzalı macOS kod imzalama sertifikası üretir (bir kez).
#
#   tools/make_mac_signing_cert.sh <çıktı-klasörü>
#
# Klasöre iki dosya yazar; içeriklerini GitHub deposunda Settings > Secrets and variables > Actions
# altında aynı adlı iki gizli değişkene yapıştırın: MAC_SIGN_P12 ve MAC_SIGN_PASSWORD.
# Sonra klasörü güvenli bir yerde saklayın ya da silin: aynı sertifika kaybolursa yeni sertifikayla
# imzalanan ilk sürümde macOS izinleri bir kez daha sorar. Bu klasör depoya EKLENMEZ.
set -euo pipefail
OUT="${1:?çıktı klasörü}"
mkdir -p "$OUT"
chmod 700 "$OUT"
cd "$OUT"
OPENSSL=/usr/bin/openssl     # macOS'un LibreSSL'i: security import'un okuyabildiği .p12 üretir
cat > cert.cnf <<'CNF'
[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = ClipDesk Self-Signed Code Signing
[ext]
basicConstraints = critical, CA:false
keyUsage = critical, digitalSignature
extendedKeyUsage = critical, codeSigning
CNF
"$OPENSSL" req -x509 -newkey rsa:3072 -sha256 -days 7300 -nodes -keyout key.pem -out cert.pem -config cert.cnf 2>/dev/null
PW="$("$OPENSSL" rand -hex 24)"
"$OPENSSL" pkcs12 -export -inkey key.pem -in cert.pem -name "ClipDesk Self-Signed Code Signing" \
  -out sign.p12 -passout "pass:$PW"
base64 < sign.p12 | tr -d '\n' > MAC_SIGN_P12.txt
printf '%s' "$PW" > MAC_SIGN_PASSWORD.txt
rm -f key.pem cert.cnf
chmod 600 ./*
echo "Hazır: $OUT/MAC_SIGN_P12.txt ve $OUT/MAC_SIGN_PASSWORD.txt"
