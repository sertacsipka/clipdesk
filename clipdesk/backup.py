"""Şifreli yedek alma ve geri yükleme.

Biçim:  MAGIC (16 bayt) | tuz (16) | nonce (12) | AES-256-GCM şifreli ZIP
Anahtar parolardan scrypt ile türetilir (N=2^15, r=8, p=1). Parola hiçbir yere kaydedilmez.
GCM doğrulama etiketi sayesinde yanlış parola ya da değiştirilmiş dosya açılmaz.
ZIP içeriği: clipdesk.db (tutarlı anlık kopya), images/*.png, settings.json
"""
from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import paths

MAGIC = b"CLIPDESK-BAK\x00\x00\x00\x01"
MIN_PASSWORD = 8
MAX_BACKUP = 2 * 1024 * 1024 * 1024
MAX_UNPACKED = 4 * 1024 * 1024 * 1024     # açılmış toplam boyut sınırı (zip bombasına karşı)
MAX_ENTRIES = 200_000
_IMAGE_NAME = re.compile(r"^images/[0-9a-f]{32}\.png$")
_ALLOWED = {"clipdesk.db", "settings.json", "datakey"}


class BackupError(Exception):
    pass


def _derive(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode("utf-8"))


def create_backup(storage, target: Path, password: str) -> int:
    """Yedeği oluşturur, yazılan bayt sayısını döndürür."""
    if len(password) < MIN_PASSWORD:
        raise BackupError(f"Parola en az {MIN_PASSWORD} karakter olmalı")
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory(dir=str(paths.temp_dir())) as tmp:
        snap = Path(tmp) / "clipdesk.db"
        storage.snapshot_to(snap)
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(snap, "clipdesk.db")
            sp = paths.settings_path()
            if sp.is_file():
                zf.write(sp, "settings.json")
            for img in sorted(storage.image_dir.glob("*.png")):
                zf.write(img, f"images/{img.name}")
            if storage.v is not None:
                # Veriler cihaz anahtarıyla şifreli; başka cihazda açılabilmesi için anahtar yedeğe
                # (yedek parolasıyla şifrelenmiş olarak) eklenir.
                zf.writestr("datakey", storage.v.key)
    salt, nonce = os.urandom(16), os.urandom(12)
    blob = MAGIC + salt + nonce + AESGCM(_derive(password, salt)).encrypt(nonce, buf.getvalue(), MAGIC)
    target = Path(target)
    tmp_target = target.with_name(target.name + ".tmp")
    with open(tmp_target, "wb") as fh:
        fh.write(blob)
    paths.restrict_file(tmp_target)
    os.replace(tmp_target, target)
    return len(blob)


def read_backup(source: Path, password: str) -> zipfile.ZipFile:
    source = Path(source)
    if source.stat().st_size > MAX_BACKUP:
        raise BackupError("Dosya çok büyük")
    data = source.read_bytes()
    if not data.startswith(MAGIC) or len(data) < len(MAGIC) + 28 + 16:
        raise BackupError("Bu bir ClipDesk yedeği değil")
    salt = data[len(MAGIC):len(MAGIC) + 16]
    nonce = data[len(MAGIC) + 16:len(MAGIC) + 28]
    try:
        plain = AESGCM(_derive(password, salt)).decrypt(nonce, data[len(MAGIC) + 28:], MAGIC)
    except InvalidTag as exc:
        raise BackupError("Parola yanlış ya da dosya bozulmuş") from exc
    zf = zipfile.ZipFile(io.BytesIO(plain))
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise BackupError("Yedek açıldığında çok büyük; geri yüklenmedi")
    for name in zf.namelist():
        if name not in _ALLOWED and not _IMAGE_NAME.match(name):
            raise BackupError("Yedekte beklenmeyen dosya var; geri yüklenmedi")
    if "clipdesk.db" not in zf.namelist():
        raise BackupError("Yedekte veritabanı yok")
    return zf


def restore_backup(source: Path, password: str, data_dir: Path) -> None:
    """Yedeği doğrular ve veri klasörüne yazar. Çağırmadan önce veritabanı kapatılmalı."""
    zf = read_backup(source, password)
    data_dir = Path(data_dir)
    staging = Path(tempfile.mkdtemp(prefix="restore-", dir=str(paths.temp_dir())))
    try:
        for name in zf.namelist():           # adlar yukarıda beyaz listeyle denetlendi (yol geçişi yok)
            dest = staging / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(name) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
            paths.restrict_file(dest)
        # mevcut veriyi yenisiyle değiştir
        for suffix in ("", "-wal", "-shm"):
            p = data_dir / f"clipdesk.db{suffix}"
            if p.exists():
                p.unlink()
        os.replace(staging / "clipdesk.db", data_dir / "clipdesk.db")
        if (staging / "datakey").exists():
            from . import vault
            key = (staging / "datakey").read_bytes()
            if len(key) != 32:
                raise BackupError("Yedekteki anahtar bozuk")
            vault.store_key(key)
        if (staging / "settings.json").exists():
            os.replace(staging / "settings.json", data_dir / "settings.json")
        img_dir = paths.ensure_private_dir(data_dir / "images")
        for old in img_dir.glob("*.png"):
            old.unlink()
        if (staging / "images").is_dir():
            for img in (staging / "images").glob("*.png"):
                os.replace(img, img_dir / img.name)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
