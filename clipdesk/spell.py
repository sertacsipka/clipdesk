"""İşletim sisteminin Türkçe yazım denetleyicisi.

- macOS: NSSpellChecker (sistemin Türkçe sözlüğü)
- Windows: ISpellChecker COM arayüzü (Windows 8+; Türkçe dil paketi kuruluysa)

İkisi de tamamen cihaz üzerinde çalışır. Kullanılamazsa None döner ve ClipDesk
yalnızca kendi kural listesiyle devam eder.
"""
from __future__ import annotations

import logging
import sys
from functools import lru_cache
from typing import List, Optional

log = logging.getLogger(__name__)


class Speller:
    name = "none"

    def is_correct(self, word: str) -> bool:
        return True

    def suggestions(self, word: str) -> List[str]:
        return []


class MacSpeller(Speller):
    name = "macos"

    def __init__(self):
        import AppKit
        self.AppKit = AppKit
        self.sc = AppKit.NSSpellChecker.sharedSpellChecker()
        if "tr" not in list(self.sc.availableLanguages() or []):
            raise RuntimeError("macOS Türkçe yazım sözlüğü yok")
        self.tag = AppKit.NSSpellChecker.uniqueSpellDocumentTag()
        self.is_correct = lru_cache(maxsize=20000)(self._is_correct)
        self.suggestions = lru_cache(maxsize=2000)(self._suggestions)

    def _is_correct(self, word: str) -> bool:
        rng, _ = self.sc.checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
            word, 0, "tr", False, self.tag, None)
        return rng.location == self.AppKit.NSNotFound

    def _suggestions(self, word: str) -> List[str]:
        guesses = self.sc.guessesForWordRange_inString_language_inSpellDocumentWithTag_(
            (0, len(word)), word, "tr", self.tag)
        return [str(g) for g in (guesses or [])][:5]


class WinSpeller(Speller):
    """ISpellChecker'a ctypes ile doğrudan erişim (ek paket gerektirmez)."""
    name = "windows"

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct = ctypes
        ole32 = ctypes.OleDLL("ole32")
        self.ole32 = ole32
        ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED (zaten başlatılmışsa sorun değil)
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

        class GUID(ctypes.Structure):
            _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]

        def guid(s: str) -> GUID:
            g = GUID()
            ole32.CLSIDFromString(ctypes.c_wchar_p("{" + s + "}"), ctypes.byref(g))
            return g

        clsid = guid("7AB36653-1796-484B-BDFA-E74F1DB7C1DC")    # SpellCheckerFactory
        iid = guid("8E018A9D-2415-4677-BF08-794EA61F94BB")      # ISpellCheckerFactory
        factory = ctypes.c_void_p()
        ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(factory))
        self._factory = factory
        supported = wintypes.BOOL()
        self._call(factory, 4, [ctypes.c_wchar_p, ctypes.POINTER(wintypes.BOOL)], "tr-TR", ctypes.byref(supported))
        if not supported.value:
            raise RuntimeError("Windows Türkçe yazım denetleyicisi kurulu değil")
        checker = ctypes.c_void_p()
        self._call(factory, 5, [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p)], "tr-TR", ctypes.byref(checker))
        self._checker = checker
        self.is_correct = lru_cache(maxsize=20000)(self._is_correct)
        self.suggestions = lru_cache(maxsize=2000)(self._suggestions)

    def _call(self, obj, index: int, argtypes, *args):
        ct = self.ct
        vtbl = ct.cast(obj, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
        proto = ct.WINFUNCTYPE(ct.HRESULT, ct.c_void_p, *argtypes)
        return proto(vtbl[index])(obj, *args)

    def _release(self, obj):
        ct = self.ct
        if obj:
            vtbl = ct.cast(obj, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
            ct.WINFUNCTYPE(ct.c_ulong, ct.c_void_p)(vtbl[2])(obj)

    def _is_correct(self, word: str) -> bool:
        ct = self.ct
        enum = ct.c_void_p()
        self._call(self._checker, 4, [ct.c_wchar_p, ct.POINTER(ct.c_void_p)], word, ct.byref(enum))
        try:
            err = ct.c_void_p()
            # IEnumSpellingError::Next -> S_OK (0) hata var, S_FALSE (1) yok
            hr = ct.WINFUNCTYPE(ct.c_long, ct.c_void_p, ct.POINTER(ct.c_void_p))(
                ct.cast(enum, ct.POINTER(ct.POINTER(ct.c_void_p))).contents[3])(enum, ct.byref(err))
            if hr == 0 and err:
                self._release(err)
                return False
            return True
        finally:
            self._release(enum)

    def _suggestions(self, word: str) -> List[str]:
        ct = self.ct
        enum = ct.c_void_p()
        self._call(self._checker, 5, [ct.c_wchar_p, ct.POINTER(ct.c_void_p)], word, ct.byref(enum))
        out = []
        try:
            nxt = ct.WINFUNCTYPE(ct.c_long, ct.c_void_p, ct.c_ulong, ct.POINTER(ct.c_void_p), ct.POINTER(ct.c_ulong))(
                ct.cast(enum, ct.POINTER(ct.POINTER(ct.c_void_p))).contents[3])
            while len(out) < 5:
                p = ct.c_void_p()
                fetched = ct.c_ulong()
                if nxt(enum, 1, ct.byref(p), ct.byref(fetched)) != 0 or not fetched.value:
                    break
                out.append(ct.wstring_at(p.value))
                self.ole32.CoTaskMemFree(p)
        finally:
            self._release(enum)
        return out


_speller: Optional[Speller] = None
_loaded = False


def get_speller() -> Optional[Speller]:
    global _speller, _loaded
    if _loaded:
        return _speller
    _loaded = True
    try:
        if sys.platform == "darwin":
            _speller = MacSpeller()
        elif sys.platform == "win32":
            _speller = WinSpeller()
    except Exception as exc:
        log.info("Sistem yazım denetleyicisi kullanılamıyor: %s", exc)
        _speller = None
    return _speller


def disable() -> None:
    """Testler ve ayarlar için: yalnızca yerleşik kurallar kullanılsın."""
    global _speller, _loaded
    _speller, _loaded = None, True
