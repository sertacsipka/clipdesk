"""Windows katmanı.

- Genel kısayollar: RegisterHotKey (klavye kancası GEREKTİRMEZ).
- Yapıştırma/kopyalama: SendInput ile Ctrl+V / Ctrl+C.
- Ekrandan metin okuma: Windows.Media.Ocr (cihaz üzerinde). PowerShell tam yolundan
  çağrılır; görsel yolu komut metnine eklenmez, ortam değişkeniyle aktarılır
  (komut enjeksiyonu yok).
- Canlı yazım: WH_KEYBOARD_LL kancası ayrı bir iş parçacığında, yalnızca açık rızayla.
  Başka programların gönderdiği (enjekte) tuşlar yok sayılır.
"""
from __future__ import annotations

import base64
import ctypes
import logging
import os
import subprocess
import sys
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Qt, QTimer, Signal

from .base import Hotkey, LiveTypingHook, Platform

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_HOTKEY = 0x0312
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
WM_QUIT = 0x0012
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
VK_BACK, VK_TAB, VK_RETURN, VK_SHIFT, VK_CONTROL, VK_MENU, VK_CAPITAL = 0x08, 0x09, 0x0D, 0x10, 0x11, 0x12, 0x14
VK_ESCAPE, VK_SPACE, VK_LWIN, VK_RWIN = 0x1B, 0x20, 0x5B, 0x5C
VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL, VK_LMENU, VK_RMENU = 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0002, 0x0004
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN = 0x0201, 0x0204, 0x0207
LLKHF_INJECTED = 0x10
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
CREATE_NO_WINDOW = 0x08000000

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
WM_LBUTTONUP, WM_MBUTTONUP = 0x0202, 0x0208
LLMHF_INJECTED = 0x01


def _to_logical(x: int, y: int):
    """Windows'un fiziksel piksel koordinatını Qt'nin mantıksal koordinatına çevirir (yüksek DPI)."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication
    for scr in QGuiApplication.screens():
        g = scr.geometry()
        r = scr.devicePixelRatio() or 1.0
        if g.x() <= x < g.x() + g.width() * r and g.y() <= y < g.y() + g.height() * r:
            return QPoint(int(g.x() + (x - g.x()) / r), int(g.y() + (y - g.y()) / r))
    return QPoint(x, y)

user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = wintypes.HKL
user32.ToUnicodeEx.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_ubyte), wintypes.LPWSTR,
                               ctypes.c_int, wintypes.UINT, wintypes.HKL]
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def _qt_key_to_vk(key: int) -> Optional[int]:
    if ord("A") <= key <= ord("Z") or ord("0") <= key <= ord("9"):
        return key
    table = {
        int(Qt.Key_Space): VK_SPACE, int(Qt.Key_Return): VK_RETURN, int(Qt.Key_Enter): VK_RETURN,
        int(Qt.Key_Tab): VK_TAB, int(Qt.Key_Escape): VK_ESCAPE, int(Qt.Key_Backspace): VK_BACK,
        int(Qt.Key_Insert): 0x2D, int(Qt.Key_Delete): 0x2E, int(Qt.Key_Home): 0x24, int(Qt.Key_End): 0x23,
        int(Qt.Key_PageUp): 0x21, int(Qt.Key_PageDown): 0x22, int(Qt.Key_Left): 0x25, int(Qt.Key_Up): 0x26,
        int(Qt.Key_Right): 0x27, int(Qt.Key_Down): 0x28, int(Qt.Key_Comma): 0xBC, int(Qt.Key_Period): 0xBE,
        int(Qt.Key_Minus): 0xBD, int(Qt.Key_Plus): 0xBB, int(Qt.Key_Equal): 0xBB,
    }
    if int(Qt.Key_F1) <= key <= int(Qt.Key_F24):
        return 0x70 + key - int(Qt.Key_F1)
    for sym, digit in zip("!\"#$%&/()=", "1234567890"):
        table.setdefault(ord(sym), ord(digit))
    return table.get(key)


def _key_input(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return inp


def _send(inputs: List[INPUT]) -> bool:
    if not inputs:
        return True
    arr = (INPUT * len(inputs))(*inputs)
    return user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) == len(inputs)


def _send_unicode(text: str) -> List[INPUT]:
    out = []
    for unit in _utf16_units(text):
        out.append(_key_input(0, unit, KEYEVENTF_UNICODE))
        out.append(_key_input(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    return out


def _utf16_units(text: str):
    data = text.replace("\n", "\r").encode("utf-16-le")
    for i in range(0, len(data), 2):
        yield int.from_bytes(data[i:i + 2], "little")


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long


WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
SW_RESTORE = 9
ASFW_ANY = 0xFFFFFFFF

user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wintypes.UINT]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]


def _is_text_input(widget) -> bool:
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit, QTextEdit
    w = widget
    while w is not None:
        if isinstance(w, (QLineEdit, QPlainTextEdit, QAbstractSpinBox)):
            return True
        if isinstance(w, QTextEdit) and not w.isReadOnly():
            return True
        if isinstance(w, QComboBox) and w.isEditable():
            return True
        w = w.parentWidget()
    return False


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callbacks):
        super().__init__()
        self.callbacks = callbacks
        self.no_activate = set()            # tıklanınca odak almayacak pencerelerin HWND'leri

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG" or event_type == "windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY:
                cb = self.callbacks.get(int(msg.wParam))
                if cb:
                    QTimer.singleShot(0, cb)
                    return True, 0
            elif msg.message == WM_MOUSEACTIVATE and int(msg.hWnd or 0) in self.no_activate:
                # Paneldeki bir öğeye tıklamak, yazı yazılan uygulamanın odağını çalmasın.
                # Arama kutusu gibi metin alanlarına tıklanınca normal şekilde odak alınır.
                from PySide6.QtGui import QCursor
                from PySide6.QtWidgets import QApplication
                target = QApplication.widgetAt(QCursor.pos())
                if not _is_text_input(target):
                    return True, MA_NOACTIVATE
        return False, 0


def _process_name(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return Path(buf.value).stem
        return ""
    finally:
        kernel32.CloseHandle(h)


class _Relay(QObject):
    char = Signal(str)
    reset = Signal()
    backspace = Signal()


class WinLiveHook(LiveTypingHook):
    def __init__(self, on_char, on_reset, on_backspace):
        super().__init__(on_char, on_reset, on_backspace)
        self.relay = _Relay()
        self.relay.char.connect(on_char, Qt.QueuedConnection)
        self.relay.reset.connect(on_reset, Qt.QueuedConnection)
        self.relay.backspace.connect(on_backspace, Qt.QueuedConnection)
        self._thread = None
        self._thread_id = 0
        self._hook = None
        self._mouse_hook = None
        self._proc = HOOKPROC(self._hook_proc)
        self._mouse_proc = HOOKPROC(self._mouse_hook_proc)
        self._last_hwnd = None
        self._ready = threading.Event()

    def start(self) -> bool:
        self._thread = threading.Thread(target=self._run, name="ClipDeskKeyHook", daemon=True)
        self._thread.start()
        self._ready.wait(2.0)
        return bool(self._hook)

    def _run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
        # Fare tıklaması imleci başka yere taşır; tamponu sıfırlamak için yalnızca tıklamaları dinler.
        self._mouse_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc, kernel32.GetModuleHandleW(None), 0)
        self._ready.set()
        if not self._hook:
            log.error("Klavye kancası kurulamadı: %s", ctypes.get_last_error())
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        user32.UnhookWindowsHookEx(self._hook)
        if self._mouse_hook:
            user32.UnhookWindowsHookEx(self._mouse_hook)
        self._hook = None
        self._mouse_hook = None

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread_id = 0

    def _hook_proc(self, n_code, w_param, l_param):
        try:
            if n_code == 0 and w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                kb = KBDLLHOOKSTRUCT.from_address(l_param)
                if not (kb.flags & LLKHF_INJECTED):
                    self._handle_key(kb)
        except Exception:
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _mouse_hook_proc(self, n_code, w_param, l_param):
        if n_code == 0 and w_param in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN):
            self.relay.reset.emit()
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _handle_key(self, kb: KBDLLHOOKSTRUCT):
        vk = kb.vkCode
        hwnd = user32.GetForegroundWindow()
        if hwnd != self._last_hwnd:
            self._last_hwnd = hwnd
            self.relay.reset.emit()
        if vk in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT, VK_CAPITAL):
            return
        if vk == VK_BACK:
            self.relay.backspace.emit()
            return
        ctrl = user32.GetAsyncKeyState(VK_CONTROL) & 0x8000
        alt = user32.GetAsyncKeyState(VK_MENU) & 0x8000
        win = (user32.GetAsyncKeyState(VK_LWIN) | user32.GetAsyncKeyState(VK_RWIN)) & 0x8000
        altgr = ctrl and (user32.GetAsyncKeyState(VK_RMENU) & 0x8000)
        if ctrl and not alt and not win and vk == VK_SPACE:
            return              # öneri kartı kısayolu (Ctrl+Space): satır belleği korunur
        if win or ((ctrl or alt) and not altgr):
            self.relay.reset.emit()
            return
        if vk == VK_RETURN:
            self.relay.char.emit("\n")
            return
        state = (ctypes.c_ubyte * 256)()
        for k in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT, VK_CONTROL, VK_LCONTROL, VK_RCONTROL, VK_MENU, VK_LMENU, VK_RMENU):
            if user32.GetAsyncKeyState(k) & 0x8000:
                state[k] = 0x80
        if user32.GetKeyState(VK_CAPITAL) & 1:
            state[VK_CAPITAL] = 0x01
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(hwnd, None))
        buf = ctypes.create_unicode_buffer(8)
        # wFlags=4: klavye durumunu değiştirme (ölü tuşları bozmaz, Windows 10 1607+)
        n = user32.ToUnicodeEx(vk, kb.scanCode, state, buf, 8, 4, layout)
        if n == 1 and buf.value and buf.value[0].isprintable():
            self.relay.char.emit(buf.value[0])
        else:
            self.relay.reset.emit()

    def type_replacement(self, backspaces: int, text: str) -> None:
        inputs = []
        for _ in range(backspaces):
            inputs.append(_key_input(VK_BACK, 0, 0))
            inputs.append(_key_input(VK_BACK, 0, KEYEVENTF_KEYUP))
        inputs.extend(_send_unicode(text))
        _send(inputs)


OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) {
  $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime] | Out-Null
$path = $env:CLIPDESK_OCR_IMAGE
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = $null
$tr = New-Object Windows.Globalization.Language 'tr'
if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($tr)) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($tr) }
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $engine) { [Console]::Error.WriteLine('NO_OCR_LANGUAGE'); exit 3 }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
foreach ($line in $result.Lines) { [Console]::Out.WriteLine($line.Text) }
"""


class _MouseRelay(QObject):
    selection = Signal(int, int)
    middle_double = Signal(int, int)


class WinMouseWatcher:
    """WH_MOUSE_LL ile yalnız fare tıklamalarını izler: sürükleyerek/çift tıklayarak seçim ve tekere çift tık.
    Klavye ve ekran içeriği okunmaz."""

    def __init__(self, on_selection, on_middle_double):
        self.relay = _MouseRelay()
        self.relay.selection.connect(lambda x, y: on_selection(_to_logical(x, y)), Qt.QueuedConnection)
        self.relay.middle_double.connect(lambda x, y: on_middle_double(_to_logical(x, y)), Qt.QueuedConnection)
        self._proc = HOOKPROC(self._hook_proc)
        self._hook = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._down = None            # (x, y, time)
        self._last_up = (0, 0, 0)
        self._last_mid = (0, 0, 0)
        self._dbl = user32.GetDoubleClickTime() or 500

    def start(self) -> bool:
        threading.Thread(target=self._run, name="ClipDeskMouse", daemon=True).start()
        self._ready.wait(2.0)
        return bool(self._hook)

    def _run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        self._hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
        self._ready.set()
        if not self._hook:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        user32.UnhookWindowsHookEx(self._hook)
        self._hook = None

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread_id = 0

    @staticmethod
    def _ours() -> bool:
        hwnd = user32.GetForegroundWindow()
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value == os.getpid()

    def _hook_proc(self, n_code, w_param, l_param):
        try:
            if n_code == 0:
                ms = MSLLHOOKSTRUCT.from_address(l_param)
                if not (ms.flags & LLMHF_INJECTED):
                    self._handle(w_param, ms.pt.x, ms.pt.y, ms.time)
        except Exception:
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _handle(self, msg, x, y, t):
        if msg == WM_LBUTTONDOWN:
            self._down = (x, y, t)
        elif msg == WM_LBUTTONUP and self._down is not None:
            dx, dy, dt = x - self._down[0], y - self._down[1], t - self._down[2]
            lx, ly, lt = self._last_up
            dbl = t - lt <= self._dbl and abs(x - lx) < 6 and abs(y - ly) < 6
            self._last_up = (x, y, t)
            self._down = None
            if (abs(dx) + abs(dy) >= 12 and dt >= 120) or dbl:
                if not self._ours():
                    self.relay.selection.emit(x, y)
        elif msg == WM_MBUTTONDOWN:
            lx, ly, lt = self._last_mid
            if t - lt <= self._dbl and abs(x - lx) < 8 and abs(y - ly) < 8:
                self._last_mid = (0, 0, 0)
                self.relay.middle_double.emit(x, y)
            else:
                self._last_mid = (x, y, t)


class WindowsPlatform(Platform):
    name = "windows"
    supports_hotkeys = True
    supports_paste = True
    supports_ocr = True
    supports_live_typing = True

    def __init__(self):
        super().__init__()
        self._callbacks = {}
        self._filter = None
        self._registered = []
        self._prev_hwnd = None

    def _ensure_filter(self):
        if self._filter is None:
            self._filter = _HotkeyFilter(self._callbacks)
            QCoreApplication.instance().installNativeEventFilter(self._filter)
        return self._filter

    @staticmethod
    def _force_foreground(hwnd) -> bool:
        """Windows'un ön plan kilidini aşarak pencereyi öne getirir (iş parçacığı girdisini geçici bağlar)."""
        if not hwnd or not user32.IsWindow(hwnd):
            return False
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        fg = user32.GetForegroundWindow()
        if fg == hwnd:
            return True
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            user32.AllowSetForegroundWindow(ASFW_ANY)
            user32.BringWindowToTop(hwnd)
            ok = bool(user32.SetForegroundWindow(hwnd))
        finally:
            if attached:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return ok or user32.GetForegroundWindow() == hwnd

    def activate_window(self, widget) -> None:
        widget.raise_()
        widget.activateWindow()
        try:
            self._force_foreground(int(widget.winId()))
        except Exception:
            log.debug("Pencere öne getirilemedi", exc_info=True)

    def play_alert(self) -> None:
        import winsound
        try:
            winsound.PlaySound("SystemNotification", winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except RuntimeError:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)

    # Öne gelince "her zaman üstte" pencerelerimizin önünü kapatmaması gereken sistem/izin pencereleri
    _PROMPT_PROCESSES = {"consent", "credentialuibroker", "systemsettings", "applicationframehost", "sechealthui",
                         "mmc", "taskmgr", "msiexec", "useraccountcontrolsettings", "control", "systempropertiesadvanced",
                         "windowsdefender", "smartscreen", "lockapp", "searchhost", "shellexperiencehost",
                         "startmenuexperiencehost", "pickerhost", "filepicker"}

    def foreground_is_system_prompt(self) -> bool:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return False
        if _process_name(hwnd).lower() in self._PROMPT_PROCESSES:
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        return cls.value == "#32770"          # standart iletişim kutusu (Kaydet, izin, uyarı…)

    def we_are_foreground(self) -> bool:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value == os.getpid()

    def set_no_activate(self, widget, enabled: bool) -> None:
        f = self._ensure_filter()
        hwnd = int(widget.winId())
        if enabled:
            f.no_activate.add(hwnd)
        else:
            f.no_activate.discard(hwnd)

    def set_topmost(self, widget, on: bool) -> None:
        # Pencereyi yeniden oluşturmadan (titremeden) değiştir; panel her gösterildiğinde yeniden uygulanır.
        hwnd = int(widget.winId())
        user32.SetWindowPos(hwnd, HWND_TOPMOST if on else HWND_NOTOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        widget.setProperty("clipdesk_topmost", on)

    def lift_window(self, widget) -> None:
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.platformName() != "windows":   # testlerde 'offscreen'
            widget.raise_()
            return
        # Sahipsiz bir modal kutu, 'her zaman üstte' panelin arkasında kalıp tıklamaları engellemesin.
        user32.SetWindowPos(int(widget.winId()), HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        widget.raise_()

    def pause_topmost(self, widget, paused: bool) -> None:
        from PySide6.QtGui import QGuiApplication
        if not widget.property("clipdesk_topmost") or QGuiApplication.platformName() != "windows":
            return
        user32.SetWindowPos(int(widget.winId()), HWND_NOTOPMOST if paused else HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def prepare_app(self) -> None:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ClipDesk.App")
        except Exception:
            pass

    def register_hotkey(self, hotkey_id: int, hk: Hotkey, callback: Callable[[], None]) -> bool:
        vk = _qt_key_to_vk(hk.key)
        if vk is None:
            return False
        self._ensure_filter()
        mods = MOD_NOREPEAT | (MOD_CONTROL if hk.ctrl else 0) | (MOD_ALT if hk.alt else 0) | \
               (MOD_SHIFT if hk.shift else 0) | (MOD_WIN if hk.meta else 0)
        if not user32.RegisterHotKey(None, hotkey_id, mods, vk):
            log.warning("Kısayol başka bir uygulamada kullanılıyor (id %s)", hotkey_id)
            return False
        self._callbacks[hotkey_id] = callback
        self._registered.append(hotkey_id)
        return True

    def unregister_hotkey(self, hotkey_id: int) -> None:
        if hotkey_id in self._registered:
            user32.UnregisterHotKey(None, hotkey_id)
            self._registered.remove(hotkey_id)
        self._callbacks.pop(hotkey_id, None)

    def caret_rect(self):
        from PySide6.QtCore import QRect
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)) or not info.hwndCaret:
            return None
        rc = info.rcCaret
        pt = wintypes.POINT(rc.left, rc.top)
        user32.ClientToScreen(info.hwndCaret, ctypes.byref(pt))
        top = _to_logical(pt.x, pt.y)
        bottom = _to_logical(pt.x, pt.y + max(1, rc.bottom - rc.top))
        return QRect(top.x(), top.y(), 2, max(1, bottom.y() - top.y()))

    def create_mouse_watcher(self, on_selection, on_middle_double):
        return WinMouseWatcher(on_selection, on_middle_double)

    def unregister_all(self) -> None:
        for hid in self._registered:
            user32.UnregisterHotKey(None, hid)
        self._registered.clear()
        self._callbacks.clear()

    def remember_foreground(self) -> None:
        hwnd = user32.GetForegroundWindow()
        if hwnd:
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != os.getpid():
                self._prev_hwnd = hwnd

    def restore_foreground(self) -> None:
        if self._prev_hwnd and user32.IsWindow(self._prev_hwnd):
            self._force_foreground(self._prev_hwnd)

    def frontmost_app_name(self) -> str:
        hwnd = user32.GetForegroundWindow()
        return _process_name(hwnd) if hwnd else ""

    _uia = None

    def focused_is_password(self) -> bool:
        """Klasik metin kutularında ES_PASSWORD biçemine, diğerlerinde UI Automation'a bakar."""
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)) or not info.hwndFocus:
            return False
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(info.hwndFocus, cls, 64)
        if cls.value.lower().startswith(("edit", "richedit", "windowsforms10.edit")):
            style = user32.GetWindowLongW(info.hwndFocus, -16)   # GWL_STYLE
            if style & 0x20:                                      # ES_PASSWORD
                return True
        # Tarayıcı, Electron, WPF ve UWP parola alanları: UI Automation'ın IsPassword özelliği
        if self._uia is None:
            from .win_uia import UIA
            self._uia = UIA()
        return self._uia.focused_is_password(int(hwnd))

    def modifiers_down(self) -> bool:
        for vk in (VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN):
            if user32.GetAsyncKeyState(vk) & 0x8000:
                return True
        return False

    def _send_ctrl(self, vk: int) -> bool:
        return _send([_key_input(VK_CONTROL), _key_input(vk), _key_input(vk, 0, KEYEVENTF_KEYUP),
                      _key_input(VK_CONTROL, 0, KEYEVENTF_KEYUP)])

    def send_copy(self) -> bool:
        return self._send_ctrl(ord("C"))

    def send_paste(self) -> bool:
        return self._send_ctrl(ord("V"))

    def clipboard_extra_types(self) -> List[str]:
        return []

    def ocr_image(self, png_path: str) -> str:
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        ps = Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        if not ps.is_file():
            raise RuntimeError("PowerShell bulunamadı")
        encoded = base64.b64encode(OCR_SCRIPT.encode("utf-16-le")).decode("ascii")
        env = dict(os.environ)
        env["CLIPDESK_OCR_IMAGE"] = str(Path(png_path).resolve())
        proc = subprocess.run(
            [str(ps), "-NoProfile", "-NonInteractive", "-NoLogo", "-EncodedCommand", encoded],
            capture_output=True, env=env, timeout=30, creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode == 3:
            raise RuntimeError("Windows'ta OCR için yüklü dil paketi bulunamadı (Ayarlar > Saat ve dil)")
        if proc.returncode != 0:
            raise RuntimeError("Metin okunamadı")
        return proc.stdout.decode("utf-8", "replace").strip()

    def create_live_hook(self, on_char, on_reset, on_backspace) -> Optional[LiveTypingHook]:
        return WinLiveHook(on_char, on_reset, on_backspace)

    def set_start_at_login(self, enabled: bool) -> bool:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                if not getattr(sys, "frozen", False):
                    return False
                winreg.SetValueEx(key, "ClipDesk", 0, winreg.REG_SZ, f'"{Path(sys.executable).resolve()}" --background')
            else:
                try:
                    winreg.DeleteValue(key, "ClipDesk")
                except FileNotFoundError:
                    pass
        return True
