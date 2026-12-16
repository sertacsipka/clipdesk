"""Paketlenmiş uygulamayı gerçekten açıp kapatan duman testi (CI'da, yayından önce).

Birim testleri Qt'yi ekransız ('offscreen') çalıştırır; paketten eksik bir modül, Qt eklentisi ya da
açılışta çıkan bir hata onlarda görünmez. Bu betik dist/ altındaki uygulamayı geçici bir veri
klasörüyle `--smoke-test` kipinde başlatır: uygulama paneli ve tüm sayfalarını açar, sonra kendini kapatır.

    python tools/smoke_test.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 120


def app_path() -> Path:
    if sys.platform == "darwin":
        return ROOT / "dist" / "ClipDesk.app" / "Contents" / "MacOS" / "ClipDesk"
    if sys.platform == "win32":
        return ROOT / "dist" / "ClipDesk" / "ClipDesk.exe"
    return ROOT / "dist" / "ClipDesk" / "ClipDesk"


def main() -> int:
    exe = app_path()
    if not exe.is_file():
        print(f"::error::Paket bulunamadı: {exe}")
        return 1
    with tempfile.TemporaryDirectory(prefix="clipdesk-smoke-") as tmp:
        tmp = Path(tmp)
        out = tmp / "smoke.txt"
        env = dict(os.environ)
        env.update({"CLIPDESK_DATA_DIR": str(tmp / "data"), "CLIPDESK_SMOKE_OUT": str(out),
                    "CLIPDESK_NO_KEYSTORE": "1"})
        try:
            proc = subprocess.run([str(exe), "--smoke-test"], env=env, timeout=TIMEOUT,
                                  capture_output=True, text=True, errors="replace")
            code = proc.returncode
            tail = (proc.stdout + proc.stderr)[-4000:]
        except subprocess.TimeoutExpired as exc:
            code = "zaman aşımı"
            tail = str(exc)
        result = out.read_text(encoding="utf-8", errors="replace") if out.exists() else ""
        print(result or "(uygulama sonuç yazmadı)")
        if code == 0 and result.startswith("SMOKE OK"):
            print("Duman testi geçti.")
            return 0
        print(f"::error::Paket açılış testi başarısız (çıkış: {code})")
        print(tail)
        log = tmp / "data" / "logs" / "clipdesk.log"
        if log.exists():
            print("--- clipdesk.log ---")
            print(log.read_text(encoding="utf-8", errors="replace")[-6000:])
        return 1


if __name__ == "__main__":
    sys.exit(main())
