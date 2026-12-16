"""Verilerin diskte şifrelenmesi.

Panolar, hazır metinler, notlar ve görseller AES-256-GCM ile şifrelenir.
256 bitlik veri anahtarı işletim sisteminin anahtar deposunda durur:
- macOS: Anahtar Zinciri (yalnızca bu cihaz, ilk kilit açılıştan sonra erişilebilir)
- Windows: DPAPI ile kullanıcı hesabına bağlı olarak şifrelenmiş bir dosya

Böylece veri klasörü kopyalansa bile anahtar olmadan okunamaz. Aynı kullanıcı hesabında
çalışan kötü amaçlı bir yazılıma karşı tam koruma değildir (işletim sistemi anahtarı ona da
verebilir), ama yedekten, çalınan diskten ve başka hesaplardan gelen okumaya karşı korur.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import sys
from pathlib import Path
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import paths

log = logging.getLogger(__name__)

TEXT_PREFIX = "e1:"
BLOB_MAGIC = b"CDE1"
SERVICE = "org.clipdesk.app"
ERR_SEC_ITEM_NOT_FOUND = -25300
ERR_SEC_DUPLICATE_ITEM = -25299
ACCOUNT = "data-key"


class VaultError(Exception):
    pass


class KeyAccessError(VaultError):
    """Anahtar depoda var ama işletim sistemi şu an vermedi (izin reddedildi, kilitli, iptal edildi).

    Bu durumda yeni anahtar ÜRETİLMEZ: yeni anahtar eskisinin yerine geçer ve eski veriler bir daha açılamaz.
    """


class Vault:
    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("Anahtar 32 bayt olmalı")
        self.key = key
        self._aead = AESGCM(key)
        self._mac_key = hmac.new(key, b"clipdesk-mac-v1", hashlib.sha256).digest()

    # --- metin alanları
    def enc(self, text: str) -> str:
        if not text:
            return ""
        nonce = os.urandom(12)
        ct = self._aead.encrypt(nonce, text.encode("utf-8"), None)
        return TEXT_PREFIX + base64.b64encode(nonce + ct).decode("ascii")

    def dec(self, value: str) -> str:
        if not value or not value.startswith(TEXT_PREFIX):
            return value or ""          # eski, şifrelenmemiş kayıt
        raw = base64.b64decode(value[len(TEXT_PREFIX):])
        try:
            return self._aead.decrypt(raw[:12], raw[12:], None).decode("utf-8")
        except InvalidTag as exc:
            raise VaultError("Kayıt bu anahtarla açılamıyor") from exc

    # --- dosyalar (görseller)
    def enc_bytes(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return BLOB_MAGIC + nonce + self._aead.encrypt(nonce, data, BLOB_MAGIC)

    def dec_bytes(self, data: bytes) -> bytes:
        if not data.startswith(BLOB_MAGIC):
            return data                 # eski, şifrelenmemiş dosya
        try:
            return self._aead.decrypt(data[4:16], data[16:], BLOB_MAGIC)
        except InvalidTag as exc:
            raise VaultError("Dosya bu anahtarla açılamıyor") from exc

    # --- tekrar algılama için anahtarlı özet (düz SHA-256 kısa metinlerde tahmin edilebilir)
    def mac(self, data: bytes) -> str:
        return hmac.new(self._mac_key, data, hashlib.sha256).hexdigest()

    def fingerprint(self) -> str:
        return self.mac(b"fingerprint")[:16]


# ------------------------------------------------------------------ anahtar depoları
def _mac_load() -> Optional[bytes]:
    import Security
    query = {Security.kSecClass: Security.kSecClassGenericPassword, Security.kSecAttrService: SERVICE,
             Security.kSecAttrAccount: ACCOUNT, Security.kSecReturnData: True,
             Security.kSecMatchLimit: Security.kSecMatchLimitOne}
    status, result = Security.SecItemCopyMatching(query, None)
    if status == 0 and result is not None:
        return bytes(result)
    if status == ERR_SEC_ITEM_NOT_FOUND:
        return None
    # Uygulama güncellenince imzası değişir; macOS anahtara erişim için izin sorar. "Reddet", iptal ya da
    # kilitli anahtar zinciri "anahtar yok" sayılmamalı.
    raise KeyAccessError(f"Anahtar Zinciri anahtarı vermedi ({status})")


def _mac_store(key: bytes) -> None:
    import Security
    from Foundation import NSData
    base = {Security.kSecClass: Security.kSecClassGenericPassword, Security.kSecAttrService: SERVICE,
            Security.kSecAttrAccount: ACCOUNT}
    # Var olan anahtar asla silinmez ya da üzerine yazılmaz (eski verilerin tek anahtarı olabilir).
    item = dict(base)
    item[Security.kSecValueData] = NSData.dataWithBytes_length_(key, len(key))
    item[Security.kSecAttrAccessible] = Security.kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
    item[Security.kSecAttrLabel] = "ClipDesk veri anahtarı"
    status = Security.SecItemAdd(item, None)
    status = status[0] if isinstance(status, tuple) else status
    if status == ERR_SEC_DUPLICATE_ITEM:
        raise KeyAccessError("Anahtar Zinciri'nde ClipDesk anahtarı zaten var ama okunamadı")
    if status != 0:
        raise VaultError(f"Anahtar Zinciri'ne yazılamadı ({status})")


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = BLOB()
    entropy_raw = b"ClipDesk data key"
    ebuf = ctypes.create_string_buffer(entropy_raw, len(entropy_raw))
    entropy = BLOB(len(entropy_raw), ctypes.cast(ebuf, ctypes.POINTER(ctypes.c_char)))
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(blob_in), None if not protect else "ClipDesk", ctypes.byref(entropy), None, None,
            0x1, ctypes.byref(blob_out))   # CRYPTPROTECT_UI_FORBIDDEN
    if not ok:
        raise VaultError(f"DPAPI hatası {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _win_key_file() -> Path:
    return paths.data_dir() / "key.dpapi"


def _win_load() -> Optional[bytes]:
    p = _win_key_file()
    if not p.is_file():
        return None
    try:
        return _dpapi(p.read_bytes(), protect=False)
    except VaultError as exc:
        raise KeyAccessError(str(exc)) from exc


def _win_store(key: bytes) -> None:
    p = _win_key_file()
    if p.exists():
        raise KeyAccessError("Anahtar dosyası zaten var; üzerine yazılmaz")
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(_dpapi(key, protect=True))
    os.replace(tmp, p)


def keystore_available() -> bool:
    if sys.platform == "darwin":
        import importlib.util
        return importlib.util.find_spec("Security") is not None
    return sys.platform == "win32"


def load_key() -> Optional[bytes]:
    if sys.platform == "darwin":
        return _mac_load()
    if sys.platform == "win32":
        return _win_load()
    return None


def store_key(key: bytes) -> None:
    if sys.platform == "darwin":
        _mac_store(key)
    elif sys.platform == "win32":
        _win_store(key)
    else:
        raise VaultError("Bu sistemde anahtar deposu yok")


def open_vault(create: bool = True) -> Optional[Vault]:
    """Anahtar deposundaki anahtarla bir Vault döndürür; yoksa (create=True ise) yenisini üretir.

    Anahtar depoda olduğu halde verilmezse KeyAccessError yükseltir (yeni anahtar üretilmez).
    """
    if os.environ.get("CLIPDESK_NO_KEYSTORE") or not keystore_available():
        return None
    try:
        key = load_key()
        if key is None and create:
            key = os.urandom(32)
            store_key(key)
            if load_key() != key:
                raise VaultError("Anahtar kaydedildi ama geri okunamadı")
        return Vault(key) if key else None
    except KeyAccessError:
        log.warning("Anahtar deposu anahtarı vermedi; yeni anahtar üretilmedi")
        raise
    except Exception:
        log.exception("Anahtar deposuna erişilemedi; veriler şifrelenmeden saklanacak")
        return None
