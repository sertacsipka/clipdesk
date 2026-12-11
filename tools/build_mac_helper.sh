#!/bin/sh
# macOS cihaz içi çeviri yardımcısını derler: clipdesk/bin/clipdesk-translate
set -eu
cd "$(dirname "$0")/.."
mkdir -p clipdesk/bin
xcrun swiftc -parse-as-library -O -target arm64-apple-macos26.0 tools/mac_translate/main.swift -o clipdesk/bin/clipdesk-translate-arm64
if xcrun swiftc -parse-as-library -O -target x86_64-apple-macos26.0 tools/mac_translate/main.swift -o clipdesk/bin/clipdesk-translate-x86_64 2>/dev/null; then
  xcrun lipo -create clipdesk/bin/clipdesk-translate-arm64 clipdesk/bin/clipdesk-translate-x86_64 -output clipdesk/bin/clipdesk-translate
  rm clipdesk/bin/clipdesk-translate-arm64 clipdesk/bin/clipdesk-translate-x86_64
else
  mv clipdesk/bin/clipdesk-translate-arm64 clipdesk/bin/clipdesk-translate
fi
echo "Hazır: clipdesk/bin/clipdesk-translate"
