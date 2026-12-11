"""Çeviri (isteğe bağlı).

Yalnızca kullanıcı ayarlardan açık rıza verdiyse çalışır. Seçilen metin HTTPS ile
Google Çeviri'ye gönderilir; sertifika doğrulaması açıktır, metin kaydedilmez,
günlüğe yazılmaz. Uzunluk ve yanıt boyutu sınırlıdır.
"""
from __future__ import annotations

import json
import ssl
import urllib.parse
import urllib.request
from typing import Tuple

ENDPOINT = "https://translate.googleapis.com/translate_a/single"
MAX_CHARS = 5000
MAX_RESPONSE = 2_000_000
TIMEOUT = 10


class TranslateError(Exception):
    pass


def parse_response(raw: bytes) -> Tuple[str, str]:
    try:
        data = json.loads(raw.decode("utf-8"))
        parts = data[0] or []
        text = "".join(p[0] for p in parts if p and isinstance(p[0], str))
        src = data[2] if len(data) > 2 and isinstance(data[2], str) else ""
    except (ValueError, IndexError, TypeError) as exc:
        raise TranslateError("Çeviri yanıtı okunamadı") from exc
    return text, src


def translate(text: str, target: str, source: str = "auto") -> Tuple[str, str]:
    """(çeviri, algılanan_dil) döndürür."""
    text = text.strip()
    if not text:
        return "", ""
    if len(text) > MAX_CHARS:
        raise TranslateError(f"Çeviri için metin en fazla {MAX_CHARS} karakter olabilir")
    if not target.isalpha() or len(target) > 5:
        raise TranslateError("Geçersiz hedef dil")
    body = urllib.parse.urlencode({"client": "gtx", "sl": source, "tl": target, "dt": "t", "q": text}).encode()
    req = urllib.request.Request(
        ENDPOINT,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8", "User-Agent": "ClipDesk/2"},
        method="POST",
    )
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            if resp.status != 200:
                raise TranslateError(f"Çeviri hizmeti yanıt vermedi ({resp.status})")
            raw = resp.read(MAX_RESPONSE + 1)
    except TranslateError:
        raise
    except Exception as exc:  # ağ hatası, zaman aşımı, sertifika hatası
        raise TranslateError("Çeviri hizmetine ulaşılamadı") from exc
    if len(raw) > MAX_RESPONSE:
        raise TranslateError("Çeviri yanıtı çok büyük")
    return parse_response(raw)


# --------------------------------------------------------------------- cihaz içi (macOS)
def local_helper_path():
    """macOS 26+ üzerinde Apple Translation yardımcısının yolu; yoksa None."""
    import platform
    import sys
    if sys.platform != "darwin":
        return None
    try:
        major = int(platform.mac_ver()[0].split(".")[0])
    except (ValueError, IndexError):
        return None
    if major < 26:
        return None
    from .paths import resource_path
    for rel in ("clipdesk/bin/clipdesk-translate", "bin/clipdesk-translate"):
        p = resource_path(rel)
        if p.is_file():
            return p
    return None


def local_available() -> bool:
    return local_helper_path() is not None


def translate_local(text: str, target: str) -> Tuple[str, str]:
    """Metni internete göndermeden, macOS'un kurulu dil paketleriyle çevirir."""
    import subprocess
    text = text.strip()
    if not text:
        return "", ""
    if len(text) > 50_000:
        raise TranslateError("Metin çok uzun")
    if not target.isalpha() or len(target) > 5:
        raise TranslateError("Geçersiz hedef dil")
    helper = local_helper_path()
    if helper is None:
        raise TranslateError("Cihaz içi çeviri bu sistemde yok")
    try:
        proc = subprocess.run([str(helper), target, "auto"], input=text.encode("utf-8"),
                              capture_output=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise TranslateError("Çeviri zaman aşımına uğradı") from exc
    err = proc.stderr.decode("utf-8", "replace")
    if proc.returncode == 2:
        raise TranslateError("Bu dil çifti için çeviri paketi kurulu değil: Sistem Ayarları > Genel > "
                             "Dil ve Bölge > Çeviri Dilleri'nden indirebilirsin.")
    if proc.returncode != 0:
        raise TranslateError("Çeviri yapılamadı")
    src = ""
    for line in err.splitlines():
        if line.startswith("SOURCE "):
            src = line[7:].strip()
    return proc.stdout.decode("utf-8", "replace").rstrip("\n"), src
