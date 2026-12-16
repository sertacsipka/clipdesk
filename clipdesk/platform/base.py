"""Platform katmanı arayüzü ve kısayol ayrıştırma."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence


@dataclass(frozen=True)
class Hotkey:
    key: int                  # Qt.Key değeri
    ctrl: bool = False        # macOS'ta Command (⌘)
    alt: bool = False         # macOS'ta Option (⌥)
    shift: bool = False
    meta: bool = False        # macOS'ta Control (⌃), Windows'ta Win


def parse_hotkey(text: str) -> Optional[Hotkey]:
    """'Ctrl+Shift+V' gibi taşınabilir Qt metnini çözümler. En az bir değiştirici tuş şarttır."""
    if not text:
        return None
    seq = QKeySequence.fromString(text, QKeySequence.PortableText)
    if seq.count() != 1:
        return None
    combo = seq[0]
    mods = combo.keyboardModifiers()
    hk = Hotkey(
        key=int(combo.key()),
        ctrl=bool(mods & Qt.ControlModifier),
        alt=bool(mods & Qt.AltModifier),
        shift=bool(mods & Qt.ShiftModifier),
        meta=bool(mods & Qt.MetaModifier),
    )
    if not (hk.ctrl or hk.alt or hk.meta):
        return None   # yalnızca Shift ya da değiştiricisiz kısayol, yazmayı engeller
    return hk


def hotkey_label(text: str) -> str:
    seq = QKeySequence.fromString(text, QKeySequence.PortableText)
    return seq.toString(QKeySequence.NativeText) or "—"


class LiveTypingHook:
    """Klavye kancası; platforma özgü alt sınıflar uygular."""

    def __init__(self, on_char: Callable[[str], None], on_reset: Callable[[], None],
                 on_backspace: Callable[[], None]):
        self.on_char = on_char
        self.on_reset = on_reset
        self.on_backspace = on_backspace

    def start(self) -> bool:
        return False

    def stop(self) -> None:
        pass

    def type_replacement(self, backspaces: int, text: str) -> None:
        pass


class Platform:
    name = "generic"
    supports_hotkeys = False
    supports_paste = False
    supports_ocr = False
    supports_live_typing = False

    def __init__(self):
        self._callbacks = {}

    # --- kısayollar
    def register_hotkey(self, hotkey_id: int, hk: Hotkey, callback: Callable[[], None]) -> bool:
        return False

    def unregister_all(self) -> None:
        pass

    # --- odak ve tuş gönderme
    def remember_foreground(self) -> None:
        pass

    def restore_foreground(self) -> None:
        pass

    def unregister_hotkey(self, hotkey_id: int) -> None:
        """Tek bir kısayolu bırakır (geçici kısayollar için: örn. öneri kartı açıkken Ctrl+Space)."""

    def caret_rect(self):
        """Odaktaki uygulamada yazı imlecinin ekran konumu (QRect, mantıksal piksel) ya da None."""
        return None

    def create_mouse_watcher(self, on_selection, on_middle_double):
        """Genel fare hareketlerini izler (tuş/metin okumaz):
        on_selection(x, y): sürükleyerek ya da çift tıklayarak metin seçildi;
        on_middle_double(x, y): fare tekerine çift tıklandı. Desteklenmiyorsa None."""
        return None

    def play_alert(self) -> None:
        """Alarm sesi (sistemin bildirim sesi)."""
        from PySide6.QtWidgets import QApplication
        QApplication.beep()

    def activate_window(self, widget) -> None:
        """Pencereyi öne getirip klavye odağını verir (Windows'ta ön plan kilidine takılmadan)."""
        widget.raise_()
        widget.activateWindow()

    def foreground_is_system_prompt(self) -> bool:
        """Önde bir sistem/izin penceresi var mı? (Windows; diğerlerinde sistem bunu kendisi çözer.)"""
        return False

    def we_are_foreground(self) -> bool:
        """Ön plandaki pencere bize mi ait? (Bilinmiyorsa True.)"""
        return True

    def set_no_activate(self, widget, enabled: bool) -> None:
        """Pencereye tıklanınca odak almasın (yalnız Windows); metin kutuları yine odak alır."""

    def set_topmost(self, widget, on: bool) -> None:
        """'Her zaman üstte'yi pencereyi yeniden oluşturmadan aç/kapat."""
        from PySide6.QtCore import Qt
        visible = widget.isVisible()
        widget.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        if visible:
            widget.show()

    def lift_window(self, widget) -> None:
        """Modal iletişim kutusunu 'her zaman üstte' panelin de önüne çıkar (yoksa arkada kalıp
        tıklamaları engelliyordu)."""
        widget.raise_()

    def pause_topmost(self, widget, paused: bool) -> None:
        """Yerel (işletim sistemi) dosya penceresi açıkken panelin 'her zaman üstte'sini geçici bırak."""

    def activate_self(self) -> None:
        """Kendi penceremizi öne getirip klavye odağını almak için."""
        pass

    def modifiers_down(self) -> bool:
        return False

    def focused_is_password(self) -> bool:
        """Klavye odağı bir parola alanında mı? (Bilinmiyorsa False.)"""
        return False

    def send_copy(self) -> bool:
        return False

    def send_paste(self) -> bool:
        return False

    # --- bilgiler
    def frontmost_app_name(self) -> str:
        return ""

    def clipboard_change_count(self) -> Optional[int]:
        return None

    def clipboard_extra_types(self) -> List[str]:
        return []

    # --- izinler (macOS)
    def accessibility_granted(self, prompt: bool = False) -> bool:
        return True

    def input_monitoring_granted(self, prompt: bool = False) -> bool:
        return True

    def screen_capture_granted(self, prompt: bool = False) -> bool:
        return True

    def open_privacy_settings(self, pane: str) -> None:
        pass

    # --- OCR
    def ocr_image(self, png_path: str) -> str:
        raise RuntimeError("Bu sistemde ekrandan metin okuma desteklenmiyor")

    # --- canlı yazım
    def create_live_hook(self, on_char, on_reset, on_backspace) -> Optional[LiveTypingHook]:
        return None

    # --- açılışta başlatma
    def set_start_at_login(self, enabled: bool) -> bool:
        return False

    def prepare_app(self) -> None:
        pass
