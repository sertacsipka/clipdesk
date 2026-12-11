"""Uygulama verilerinin yerleri.

Tüm veriler yalnızca bu kullanıcının erişebildiği bir klasörde tutulur:
- macOS: ~/Library/Application Support/ClipDesk (izin 0700)
- Windows: %LOCALAPPDATA%\\ClipDesk (kullanıcı profili ACL'si ile korunur)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME


def ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
    return path


def restrict_file(path: Path) -> None:
    """Dosyayı yalnızca sahibinin okuyup yazabileceği hale getirir (POSIX)."""
    if os.name != "nt" and path.exists():
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def data_dir() -> Path:
    override = os.environ.get("CLIPDESK_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / APP_NAME
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "clipdesk"
    return ensure_private_dir(base)


def images_dir() -> Path:
    return ensure_private_dir(data_dir() / "images")


def temp_dir() -> Path:
    return ensure_private_dir(data_dir() / "tmp")


def log_dir() -> Path:
    return ensure_private_dir(data_dir() / "logs")


def db_path() -> Path:
    return data_dir() / "clipdesk.db"


def settings_path() -> Path:
    return data_dir() / "settings.json"


def resource_path(relative: str) -> Path:
    """Paketlenmiş (PyInstaller) ya da kaynak koddan çalışırken kaynak dosyasının yolu."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative
