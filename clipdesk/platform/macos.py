"""macOS katmanı.

- Genel kısayollar: Carbon RegisterEventHotKey. Klavye izleme izni GEREKTİRMEZ,
  yalnızca kayıtlı tuş birleşimi gelince haber verir.
- Yapıştırma/kopyalama: CGEvent ile ⌘V/⌘C; Erişilebilirlik izni gerekir.
- Ekrandan metin okuma: Apple Vision (tamamen cihaz üzerinde).
- Canlı yazım: CGEventTap (yalnızca dinler); Girdi İzleme izni gerekir. macOS
  parola alanlarında "güvenli giriş" kipine geçtiği için oradaki tuşlar zaten gelmez.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import plistlib
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QTimer, Qt

from .base import Hotkey, LiveTypingHook, Platform

log = logging.getLogger(__name__)

try:
    import objc  # noqa: F401
    import AppKit
    import Quartz
    HAVE_PYOBJC = True
except Exception:  # pragma: no cover
    HAVE_PYOBJC = False
    log.warning("pyobjc bulunamadı; macOS özellikleri sınırlı çalışacak")


def _fourcc(s: str) -> int:
    return int.from_bytes(s.encode("mac_roman"), "big")


# Qt tuşu -> macOS sanal tuş kodu (ANSI konumları; Türkçe Q klavyede de aynı konumlar)
_LETTERS = {"A": 0, "S": 1, "D": 2, "F": 3, "H": 4, "G": 5, "Z": 6, "X": 7, "C": 8, "V": 9, "B": 11,
            "Q": 12, "W": 13, "E": 14, "R": 15, "Y": 16, "T": 17, "O": 31, "U": 32, "I": 34, "P": 35,
            "L": 37, "J": 38, "K": 40, "N": 45, "M": 46}
_DIGITS = {"1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25, "0": 29}
KEYCODES = {}
for ch, code in {**_LETTERS, **_DIGITS}.items():
    KEYCODES[ord(ch)] = code
KEYCODES.update({
    int(Qt.Key_Space): 49, int(Qt.Key_Return): 36, int(Qt.Key_Enter): 76, int(Qt.Key_Tab): 48,
    int(Qt.Key_Escape): 53, int(Qt.Key_Backspace): 51, int(Qt.Key_Minus): 27, int(Qt.Key_Equal): 24,
    int(Qt.Key_Comma): 43, int(Qt.Key_Period): 47, int(Qt.Key_Slash): 44, int(Qt.Key_Semicolon): 41,
    int(Qt.Key_Apostrophe): 39, int(Qt.Key_BracketLeft): 33, int(Qt.Key_BracketRight): 30,
    int(Qt.Key_Backslash): 42, int(Qt.Key_QuoteLeft): 50,
    int(Qt.Key_Left): 123, int(Qt.Key_Right): 124, int(Qt.Key_Down): 125, int(Qt.Key_Up): 126,
})
for i, code in enumerate([122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111], start=1):
    KEYCODES[int(Qt.Key_F1) + i - 1] = code
# Shift ile gelen semboller (Qt bazen '!' gibi sembol üretir)
for sym, digit in zip("!\"#$%&/()=", "1234567890"):
    KEYCODES.setdefault(ord(sym), _DIGITS[digit])

CMD_KEY, SHIFT_KEY, OPTION_KEY, CONTROL_KEY = 1 << 8, 1 << 9, 1 << 11, 1 << 12
KC_V, KC_C, KC_DELETE = 9, 8, 51
EVENT_MARK = 0x434C4950  # 'CLIP' — kendi gönderdiğimiz olayları tanımak için


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


_HandlerProc = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


class _CarbonHotkeys:
    def __init__(self):
        self.carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        c = self.carbon
        c.GetApplicationEventTarget.restype = ctypes.c_void_p
        c.InstallEventHandler.argtypes = [ctypes.c_void_p, _HandlerProc, ctypes.c_uint32,
                                          ctypes.POINTER(_EventTypeSpec), ctypes.c_void_p,
                                          ctypes.POINTER(ctypes.c_void_p)]
        c.InstallEventHandler.restype = ctypes.c_int32
        c.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID, ctypes.c_void_p,
                                          ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
        c.RegisterEventHotKey.restype = ctypes.c_int32
        c.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
        c.GetEventParameter.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                        ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
        c.GetEventParameter.restype = ctypes.c_int32
        self.refs = {}
        self.callbacks = {}
        self._proc = _HandlerProc(self._handle)
        spec = _EventTypeSpec(_fourcc("keyb"), 5)  # kEventHotKeyPressed
        handler_ref = ctypes.c_void_p()
        err = c.InstallEventHandler(c.GetApplicationEventTarget(), self._proc, 1, ctypes.byref(spec), None,
                                    ctypes.byref(handler_ref))
        if err:
            raise OSError(f"InstallEventHandler hatası {err}")

    def _handle(self, _call_ref, event, _user):
        hk = _EventHotKeyID()
        err = self.carbon.GetEventParameter(event, _fourcc("----"), _fourcc("hkid"), None,
                                            ctypes.sizeof(hk), None, ctypes.byref(hk))
        if not err:
            cb = self.callbacks.get(hk.id)
            if cb:
                QTimer.singleShot(0, cb)
        return 0

    def register(self, hid: int, keycode: int, mods: int, cb) -> bool:
        ref = ctypes.c_void_p()
        err = self.carbon.RegisterEventHotKey(keycode, mods, _EventHotKeyID(_fourcc("CDsk"), hid),
                                              self.carbon.GetApplicationEventTarget(), 0, ctypes.byref(ref))
        if err:
            log.warning("Kısayol kaydedilemedi (kod %s, hata %s)", keycode, err)
            return False
        self.refs[hid] = ref
        self.callbacks[hid] = cb
        return True

    def unregister(self, hid: int):
        ref = self.refs.pop(hid, None)
        if ref is not None:
            self.carbon.UnregisterEventHotKey(ref)
        self.callbacks.pop(hid, None)

    def unregister_all(self):
        for ref in self.refs.values():
            self.carbon.UnregisterEventHotKey(ref)
        self.refs.clear()
        self.callbacks.clear()


_CARBON = None


def _carbon_hotkeys() -> "_CarbonHotkeys":
    """Carbon olay işleyicisi süreç başına bir kez kurulur ve hiç kaldırılmaz; geri çağırma
    işlevi çöp toplayıcıya gidip işleyici boşluğa atlamasın diye modül düzeyinde tutulur."""
    global _CARBON
    if _CARBON is None:
        _CARBON = _CarbonHotkeys()
    return _CARBON


def _ax_lib():
    lib = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
    lib.AXIsProcessTrusted.restype = ctypes.c_bool
    lib.AXIsProcessTrustedWithOptions.restype = ctypes.c_bool
    lib.AXIsProcessTrustedWithOptions.argtypes = [ctypes.c_void_p]
    return lib


class MacLiveHook(LiveTypingHook):
    def __init__(self, platform: "MacPlatform", on_char, on_reset, on_backspace):
        super().__init__(on_char, on_reset, on_backspace)
        self.platform = platform
        self.tap = None
        self.source = None
        self._cb = None

    def start(self) -> bool:
        if not HAVE_PYOBJC:
            return False
        if not self.platform.input_monitoring_granted(prompt=True):
            return False
        mask = Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown) | Quartz.CGEventMaskBit(Quartz.kCGEventLeftMouseDown)

        def callback(proxy, etype, event, refcon):
            try:
                if etype in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                    Quartz.CGEventTapEnable(self.tap, True)
                    return event
                if etype == Quartz.kCGEventLeftMouseDown:
                    self.on_reset()
                    return event
                if Quartz.CGEventGetIntegerValueField(event, Quartz.kCGEventSourceUserData) == EVENT_MARK:
                    return event
                flags = Quartz.CGEventGetFlags(event)
                if flags & Quartz.kCGEventFlagMaskControl and not flags & Quartz.kCGEventFlagMaskCommand and \
                        Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode) == 49:
                    return event      # ⌃Space: öneri kartı kısayolu, satır belleği korunur
                if flags & (Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskControl):
                    self.on_reset()
                    return event
                keycode = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
                if keycode == KC_DELETE:
                    self.on_backspace()
                    return event
                if keycode in (123, 124, 125, 126, 115, 116, 119, 121, 53):  # oklar, Home/End, Esc
                    self.on_reset()
                    return event
                length, chars = Quartz.CGEventKeyboardGetUnicodeString(event, 4, None, None)
                if length == 1 and chars:
                    self.on_char(chars)
                elif keycode in (36, 76):
                    self.on_char("\n")
                else:
                    self.on_reset()
            except Exception:
                log.exception("Canlı yazım olayı işlenemedi")
            return event

        self._cb = callback
        self.tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                                           Quartz.kCGEventTapOptionListenOnly, mask, callback, None)
        if not self.tap:
            return False
        self.source = Quartz.CFMachPortCreateRunLoopSource(None, self.tap, 0)
        Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetMain(), self.source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(self.tap, True)
        return True

    def stop(self) -> None:
        if self.tap:
            Quartz.CGEventTapEnable(self.tap, False)
            if self.source:
                Quartz.CFRunLoopRemoveSource(Quartz.CFRunLoopGetMain(), self.source, Quartz.kCFRunLoopCommonModes)
            Quartz.CFMachPortInvalidate(self.tap)
        self.tap = None
        self.source = None

    def type_replacement(self, backspaces: int, text: str) -> None:
        src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)
        for _ in range(backspaces):
            for down in (True, False):
                ev = Quartz.CGEventCreateKeyboardEvent(src, KC_DELETE, down)
                Quartz.CGEventSetFlags(ev, 0)
                Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGEventSourceUserData, EVENT_MARK)
                Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        # macOS tek olayda en fazla ~20 UTF-16 birimi kabul eder; parça parça gönder
        for i in range(0, len(text), 16):
            chunk = text[i:i + 16]
            for down in (True, False):
                ev = Quartz.CGEventCreateKeyboardEvent(src, 0, down)
                Quartz.CGEventSetFlags(ev, 0)
                Quartz.CGEventKeyboardSetUnicodeString(ev, len(chunk.encode("utf-16-le")) // 2, chunk)
                Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGEventSourceUserData, EVENT_MARK)
                Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)


class MacMouseWatcher:
    """NSEvent genel izleyicisi: yalnız fare tıklamaları (izin gerektirmez; tuşlar okunmaz)."""

    def __init__(self, on_selection, on_middle_double):
        self.on_selection = on_selection
        self.on_middle_double = on_middle_double
        self._monitor = None
        self._down = None
        self._last_mid = 0.0

    @staticmethod
    def _qt_point(loc):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QGuiApplication
        h = QGuiApplication.primaryScreen().geometry().height()
        return QPoint(int(loc.x), int(h - loc.y))

    def start(self) -> bool:
        mask = (AppKit.NSEventMaskLeftMouseDown | AppKit.NSEventMaskLeftMouseUp | AppKit.NSEventMaskOtherMouseDown)

        def handler(event):
            try:
                t = event.type()
                loc = AppKit.NSEvent.mouseLocation()
                if t == AppKit.NSEventTypeLeftMouseDown:
                    self._down = (loc.x, loc.y, event.timestamp())
                elif t == AppKit.NSEventTypeLeftMouseUp and self._down is not None:
                    dx, dy = loc.x - self._down[0], loc.y - self._down[1]
                    dt = event.timestamp() - self._down[2]
                    self._down = None
                    if (abs(dx) + abs(dy) >= 12 and dt >= 0.12) or event.clickCount() >= 2:
                        self.on_selection(self._qt_point(loc))
                elif t == AppKit.NSEventTypeOtherMouseDown and event.buttonNumber() == 2:
                    now = event.timestamp()
                    if now - self._last_mid <= AppKit.NSEvent.doubleClickInterval():
                        self._last_mid = 0.0
                        self.on_middle_double(self._qt_point(loc))
                    else:
                        self._last_mid = now
            except Exception:
                log.debug("Fare olayı işlenemedi", exc_info=True)

        self._monitor = AppKit.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(mask, handler)
        return self._monitor is not None

    def stop(self) -> None:
        if self._monitor is not None:
            AppKit.NSEvent.removeMonitor_(self._monitor)
            self._monitor = None


class MacPlatform(Platform):
    name = "macos"
    supports_hotkeys = True
    supports_paste = HAVE_PYOBJC
    supports_ocr = HAVE_PYOBJC
    supports_live_typing = HAVE_PYOBJC

    def __init__(self):
        super().__init__()
        self._hotkeys = None
        self._prev_app = None
        self._ax_prompted = False
        try:
            self._ax = _ax_lib()
        except OSError:
            self._ax = None

    def prepare_app(self) -> None:
        # Dock'ta simge gösterme; menü çubuğu uygulaması gibi davran.
        if HAVE_PYOBJC:
            AppKit.NSApplication.sharedApplication().setActivationPolicy_(
                AppKit.NSApplicationActivationPolicyAccessory)

    # --- kısayollar
    def register_hotkey(self, hotkey_id: int, hk: Hotkey, callback: Callable[[], None]) -> bool:
        if self._hotkeys is None:
            try:
                self._hotkeys = _carbon_hotkeys()
            except OSError:
                log.exception("Carbon kısayolları başlatılamadı")
                return False
        keycode = KEYCODES.get(hk.key)
        if keycode is None:
            return False
        mods = (CMD_KEY if hk.ctrl else 0) | (OPTION_KEY if hk.alt else 0) | \
               (SHIFT_KEY if hk.shift else 0) | (CONTROL_KEY if hk.meta else 0)
        return self._hotkeys.register(hotkey_id, keycode, mods, callback)

    def unregister_all(self) -> None:
        if self._hotkeys:
            self._hotkeys.unregister_all()

    def unregister_hotkey(self, hotkey_id: int) -> None:
        if self._hotkeys:
            self._hotkeys.unregister(hotkey_id)

    def create_mouse_watcher(self, on_selection, on_middle_double):
        return MacMouseWatcher(on_selection, on_middle_double) if HAVE_PYOBJC else None

    # --- odak
    def remember_foreground(self) -> None:
        if HAVE_PYOBJC:
            app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
            if app and app.processIdentifier() != os.getpid():
                self._prev_app = app

    def restore_foreground(self) -> None:
        if self._prev_app is not None:
            self._prev_app.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)

    def play_alert(self) -> None:
        if HAVE_PYOBJC:
            snd = AppKit.NSSound.soundNamed_("Glass")
            if snd is not None:
                snd.play()
                return
        super().play_alert()

    def we_are_foreground(self) -> bool:
        if not HAVE_PYOBJC:
            return True
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        return bool(app) and app.processIdentifier() == os.getpid()

    @staticmethod
    def _nswindow(widget):
        from PySide6.QtGui import QGuiApplication
        if not HAVE_PYOBJC or QGuiApplication.platformName() != "cocoa":   # testlerde 'offscreen'
            return None
        try:
            view = objc.objc_object(c_void_p=int(widget.winId()))
            return view.window()
        except Exception:
            return None

    def lift_window(self, widget) -> None:
        # Qt, 'her zaman üstte' pencereyi modal kutularla aynı düzeye (NSModalPanelWindowLevel) koyuyor;
        # kutu panelin arkasında kalınca görünmüyor ama tıklamaları engelliyordu. Kutuyu bir üst düzeye al.
        w = self._nswindow(widget)
        if w is None:
            widget.raise_()
            return
        w.setLevel_(AppKit.NSModalPanelWindowLevel + 1)
        w.orderFrontRegardless()

    def pause_topmost(self, widget, paused: bool) -> None:
        w = self._nswindow(widget)
        if w is None:
            return
        if paused:
            widget.setProperty("clipdesk_level", int(w.level()))
            w.setLevel_(AppKit.NSNormalWindowLevel)
        else:
            level = widget.property("clipdesk_level")
            if level is not None:
                w.setLevel_(int(level))
                widget.setProperty("clipdesk_level", None)

    def activate_self(self) -> None:
        if HAVE_PYOBJC:
            AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    def frontmost_app_name(self) -> str:
        if not HAVE_PYOBJC:
            return ""
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        return str(app.localizedName() or "") if app else ""

    def modifiers_down(self) -> bool:
        if not HAVE_PYOBJC:
            return False
        flags = Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateHIDSystemState)
        mask = (Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskShift |
                Quartz.kCGEventFlagMaskAlternate | Quartz.kCGEventFlagMaskControl)
        return bool(flags & mask)

    def _send_cmd(self, keycode: int) -> bool:
        if not HAVE_PYOBJC:
            return False
        if not self.accessibility_granted():
            # macOS izin penceresi oturum başına yalnızca bir kez açılır; sonrası uygulama içi uyarıyla anlatılır.
            if not self._ax_prompted:
                self._ax_prompted = True
                self.accessibility_granted(prompt=True)
            return False
        src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(src, keycode, down)
            Quartz.CGEventSetFlags(ev, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGEventSourceUserData, EVENT_MARK)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        return True

    def send_copy(self) -> bool:
        return self._send_cmd(KC_C)

    def send_paste(self) -> bool:
        return self._send_cmd(KC_V)

    # --- pano
    def clipboard_change_count(self) -> Optional[int]:
        if not HAVE_PYOBJC:
            return None
        return int(AppKit.NSPasteboard.generalPasteboard().changeCount())

    def clipboard_extra_types(self) -> List[str]:
        if not HAVE_PYOBJC:
            return []
        types = AppKit.NSPasteboard.generalPasteboard().types() or []
        return [str(t) for t in types]

    # --- izinler
    def accessibility_granted(self, prompt: bool = False) -> bool:
        if self._ax is None:
            return False
        if prompt and HAVE_PYOBJC:
            opts = AppKit.NSDictionary.dictionaryWithObject_forKey_(True, "AXTrustedCheckOptionPrompt")
            return bool(self._ax.AXIsProcessTrustedWithOptions(ctypes.c_void_p(objc.pyobjc_id(opts))))
        return bool(self._ax.AXIsProcessTrusted())

    def input_monitoring_granted(self, prompt: bool = False) -> bool:
        if not HAVE_PYOBJC or not hasattr(Quartz, "CGPreflightListenEventAccess"):
            return True
        if Quartz.CGPreflightListenEventAccess():
            return True
        return bool(Quartz.CGRequestListenEventAccess()) if prompt else False

    def screen_capture_granted(self, prompt: bool = False) -> bool:
        if not HAVE_PYOBJC or not hasattr(Quartz, "CGPreflightScreenCaptureAccess"):
            return True
        if Quartz.CGPreflightScreenCaptureAccess():
            return True
        return bool(Quartz.CGRequestScreenCaptureAccess()) if prompt else False

    def open_privacy_settings(self, pane: str) -> None:
        anchors = {"accessibility": "Privacy_Accessibility", "input": "Privacy_ListenEvent",
                   "screen": "Privacy_ScreenCapture"}
        anchor = anchors.get(pane, "Privacy")
        subprocess.run(["/usr/bin/open", f"x-apple.systempreferences:com.apple.preference.security?{anchor}"],
                       check=False)

    # --- OCR (Vision, cihaz üzerinde)
    def ocr_image(self, png_path: str) -> str:
        if not HAVE_PYOBJC:
            raise RuntimeError("Vision kütüphanesi yüklenemedi")
        import Vision
        from Foundation import NSURL
        url = NSURL.fileURLWithPath_(png_path)
        handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(url, None)
        req = Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        supported, _ = req.supportedRecognitionLanguagesAndReturnError_(None)
        langs = [l for l in ("tr-TR", "en-US") if supported and l in supported]
        if langs:
            req.setRecognitionLanguages_(langs)
        req.setUsesLanguageCorrection_(True)
        ok, err = handler.performRequests_error_([req], None)
        if not ok:
            raise RuntimeError(f"Metin okunamadı: {err}")
        lines = []
        for obs in req.results() or []:
            cands = obs.topCandidates_(1)
            if cands:
                lines.append(str(cands[0].string()))
        return "\n".join(lines)

    # --- canlı yazım
    def create_live_hook(self, on_char, on_reset, on_backspace) -> Optional[LiveTypingHook]:
        return MacLiveHook(self, on_char, on_reset, on_backspace) if HAVE_PYOBJC else None

    # --- açılışta başlatma (LaunchAgent)
    def set_start_at_login(self, enabled: bool) -> bool:
        agent = Path.home() / "Library" / "LaunchAgents" / "org.clipdesk.app.plist"
        if not enabled:
            try:
                agent.unlink()
            except FileNotFoundError:
                pass
            return True
        if not getattr(sys, "frozen", False):
            return False   # yalnızca paketlenmiş uygulama için
        # Uygulamayı yol yerine paket kimliğiyle aç: uygulama taşınsa da açılış kaydı bozulmaz.
        agent.parent.mkdir(parents=True, exist_ok=True)
        with open(agent, "wb") as fh:
            plistlib.dump({"Label": "org.clipdesk.app",
                           "ProgramArguments": ["/usr/bin/open", "-g", "-b", "org.clipdesk.app", "--args", "--background"],
                           "RunAtLoad": True, "ProcessType": "Interactive"}, fh)
        os.chmod(agent, 0o600)   # yalnızca sahibine açık; launchd için yeterli
        return True
