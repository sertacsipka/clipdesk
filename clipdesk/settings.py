"""Ayarlar: doğrulanarak yüklenir, atomik olarak kaydedilir.

Bozuk ya da elle değiştirilmiş bir ayar dosyası uygulamayı çökertmez;
geçersiz her değer varsayılana döner.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Dict, List

from . import paths

IS_MAC = sys.platform == "darwin"

# Kısayollar Qt'nin taşınabilir biçimindedir. macOS'ta Qt "Ctrl" yazısını Command (⌘),
# "Meta" yazısını Control (⌃) tuşu olarak yorumlar.
def default_hotkeys() -> Dict[str, str]:
    # macOS'ta ⇧⌘V birçok uygulamanın "biçimsiz yapıştır" kısayolu; bu yüzden ⌃⌘V kullanılır.
    keys = {
        "panel": "Meta+Ctrl+V" if IS_MAC else "Ctrl+Shift+V",
        "paste_plain": "Meta+Ctrl+Shift+V" if IS_MAC else "Ctrl+Alt+Shift+V",
        "paste_next": "Meta+Ctrl+B" if IS_MAC else "Ctrl+Alt+Shift+B",
        "selection_actions": "Ctrl+Shift+Space",
        "ocr": "Ctrl+Alt+Shift+O",
        "screenshot": "Ctrl+Alt+Shift+S",
        "new_note": "Ctrl+Alt+Shift+N",
    }
    for i in range(1, 10):
        if IS_MAC:
            keys[f"slot_paste_{i}"] = f"Meta+Alt+{i}"
            keys[f"slot_save_{i}"] = f"Meta+Alt+Shift+{i}"
        else:
            keys[f"slot_paste_{i}"] = f"Alt+{i}"
            keys[f"slot_save_{i}"] = f"Alt+Shift+{i}"
    return keys


DEFAULT_EXCLUDED_APPS = [
    # Parola yöneticileri ve terminaller: canlı yazım bu uygulamalarda hiç çalışmaz.
    "1Password", "Bitwarden", "KeePass", "KeePassXC", "LastPass", "Dashlane",
    "Keychain Access", "Anahtar Zinciri Erişimi", "Terminal", "iTerm2",
    "WindowsTerminal", "cmd", "powershell", "pwsh", "mstsc",
]

DEFAULT_HISTORY_EXCLUDED = [
    # Bu uygulamalardan kopyalananlar geçmişe hiç yazılmaz (ad içinde geçmesi yeter).
    "1Password", "Bitwarden", "KeePass", "LastPass", "Dashlane", "Keychain", "Anahtar Zinciri",
    "Enpass", "Proton Pass",
]

SETTINGS_VERSION = 2

BROWSERS = ["chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "arc", "iexplore", "Safari", "Google Chrome",
            "Microsoft Edge"]

LANGUAGES = {
    "en": "İngilizce", "tr": "Türkçe", "de": "Almanca", "fr": "Fransızca",
    "es": "İspanyolca", "it": "İtalyanca", "ar": "Arapça", "ru": "Rusça",
    "uk": "Ukraynaca", "fa": "Farsça", "nl": "Felemenkçe", "ja": "Japonca",
}


@dataclass
class Settings:
    settings_version: int = SETTINGS_VERSION
    theme: str = "system"                      # system | light | dark
    history_enabled: bool = True
    history_max_items: int = 500
    history_retention_days: int = 30           # 0 = süresiz
    skip_sensitive: bool = True
    clear_history_on_exit: bool = False
    max_image_mb: int = 8
    restore_clipboard_after_paste: bool = True
    keep_panel_open_after_paste: bool = sys.platform == "win32"   # tek tıkla yapıştırınca panel açık kalsın
    snippet_single_click_paste: bool = True    # hazır metin başlığına tek tık = yapıştır (düzenleme ayrı düğmeyle)
    clean_tracking_urls: bool = True           # kopyalanan bağlantılardan utm_*, fbclid… çıkar
    clear_sensitive_seconds: int = 0           # hassas içerik panodan N sn sonra silinsin (0 = kapalı)
    ocr_index_images: bool = True              # görsellerdeki yazıyı (cihaz üzerinde) aramaya kat
    update_check_enabled: bool = False         # GitHub'da yeni sürüm denetimi (ağ; açık rıza)
    last_update_check: int = 0
    translate_enabled: bool = False            # Google Çeviri: açık rıza olmadan hiçbir metin dışarı gitmez
    translate_target: str = "en"
    translate_engine: str = "local"            # local (macOS cihaz içi) | google
    history_excluded_apps: List[str] = field(default_factory=lambda: list(DEFAULT_HISTORY_EXCLUDED))
    live_typing_enabled: bool = False          # klavye izleme yalnızca açık rıza ile
    autocorrect_enabled: bool = True
    snippet_expansion_enabled: bool = True
    live_suggestions_enabled: bool = True     # canlı yazımda hata olunca imlecin yanında öneri kartı
    selection_bubble_enabled: bool = sys.platform == "win32"   # metin seçince imleç altında küçük denetim balonu
    middle_click_menu_enabled: bool = sys.platform == "win32"  # fare tekerine çift tık: ekran görüntüsü/OCR menüsü
    live_skip_browsers: bool = sys.platform == "win32"   # Windows tarayıcı parola alanlarını işletim sistemi bildirmiyor
    excluded_apps: List[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDED_APPS))
    start_at_login: bool = False
    panel_on_top: bool = True                 # panel her zaman üstte (başlıktaki 📌 ile aç/kapat)
    sidebar_compact: bool = True               # kenar çubuğunda yalnız simgeler
    panel_w: int = 0                           # son panel boyutu (0 = varsayılan)
    panel_h: int = 0
    bubble_enabled: bool = True                # küçültünce masaüstünde yüzen baloncuk (kapalıysa tepsi)
    bubble_x: int = -1
    bubble_y: int = -1
    notes_bubble_x: int = -1
    notes_bubble_y: int = -1
    show_welcome: bool = True
    hotkeys: Dict[str, str] = field(default_factory=default_hotkeys)

    # ---- doğrulama ----
    _RANGES = {
        "history_max_items": (50, 5000),
        "settings_version": (0, 1000),
        "history_retention_days": (0, 3650),
        "max_image_mb": (1, 50),
        "clear_sensitive_seconds": (0, 600),
        "last_update_check": (0, 4_000_000_000),
        "panel_w": (0, 10000), "panel_h": (0, 10000),
        "bubble_x": (-100000, 100000), "bubble_y": (-100000, 100000),
        "notes_bubble_x": (-100000, 100000), "notes_bubble_y": (-100000, 100000),
    }

    def validate(self) -> "Settings":
        defaults = Settings()
        for f in fields(self):
            value = getattr(self, f.name)
            default = getattr(defaults, f.name)
            if type(default) is bool:
                ok = isinstance(value, bool)
            elif type(default) is int:
                ok = isinstance(value, int) and not isinstance(value, bool)
                if ok and f.name in self._RANGES:
                    lo, hi = self._RANGES[f.name]
                    ok = lo <= value <= hi
            elif type(default) is str:
                ok = isinstance(value, str) and len(value) <= 64
            elif isinstance(default, list):
                ok = isinstance(value, list) and all(isinstance(x, str) and len(x) <= 128 for x in value)
                if ok:
                    value = value[:200]
                    setattr(self, f.name, value)
            elif isinstance(default, dict):
                ok = isinstance(value, dict)
                if ok:
                    merged = dict(default)
                    for k, v in value.items():
                        if k in merged and isinstance(v, str) and len(v) <= 64:
                            merged[k] = v
                    setattr(self, f.name, merged)
                    continue
            else:
                ok = False
            if not ok:
                setattr(self, f.name, default)
        if self.theme not in ("system", "light", "dark"):
            self.theme = "system"
        if self.translate_target not in LANGUAGES:
            self.translate_target = "en"
        if self.translate_engine not in ("local", "google"):
            self.translate_engine = "local"
        return self

    # ---- kalıcılık ----
    @classmethod
    def load(cls, path: Path = None) -> "Settings":
        path = path or paths.settings_path()
        s = cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s
        if not isinstance(raw, dict):
            return s
        known = {f.name for f in fields(cls)}
        for k, v in raw.items():
            if k in known:
                setattr(s, k, v)
        s.validate()
        return s.migrate(raw)

    def migrate(self, raw: dict) -> "Settings":
        version = raw.get("settings_version", 1) if isinstance(raw.get("settings_version", 1), int) else 1
        if version < 2:
            # Eski varsayılan ⇧⌘V macOS'ta "biçimsiz yapıştır" ile çakışıyordu; kullanıcı değiştirmediyse yenisine geç.
            if IS_MAC and self.hotkeys.get("panel") == "Ctrl+Shift+V":
                self.hotkeys["panel"] = default_hotkeys()["panel"]
        self.settings_version = SETTINGS_VERSION
        return self

    def save(self, path: Path = None) -> None:
        path = path or paths.settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(asdict(self), ensure_ascii=False, indent=2)
        fd, tmp = tempfile.mkstemp(prefix=".settings-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(data)
            paths.restrict_file(Path(tmp))
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
