"""Windows UI Automation ile "odaktaki alan parola alanı mı?" denetimi.

Klasik Win32 metin kutuları ES_PASSWORD biçemiyle anlaşılır; ama tarayıcılar, Electron, WPF ve
UWP uygulamalarındaki parola alanları ayrı pencere değildir. Bunlar parola olduklarını UI Automation'ın
IsPassword özelliğiyle bildirir. Ek bağımlılık olmasın diye COM arayüzü ctypes ile doğrudan çağrılır.

Yalnızca okuma yapılır; alanın içeriği okunmaz.
"""
from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes
from typing import Optional

log = logging.getLogger(__name__)

HRESULT = ctypes.c_long
CLSCTX_INPROC_SERVER = 0x1
COINIT_APARTMENTTHREADED = 0x2

# IUIAutomation sanal tablo sırası (UIAutomationClient.h)
_IUIA_ELEMENT_FROM_HANDLE = 6
_IUIA_GET_FOCUSED_ELEMENT = 8
# IUIAutomationElement sanal tablo sırası
_ELEM_GET_PROCESS_ID = 20
_ELEM_GET_IS_PASSWORD = 35
_RELEASE = 2


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text: str) -> "GUID":
        h = text.strip("{}").replace("-", "")
        data4 = (ctypes.c_ubyte * 8)(*bytes.fromhex(h[16:]))
        return cls(int(h[:8], 16), int(h[8:12], 16), int(h[12:16], 16), data4)


CLSID_CUIAutomation = GUID.parse("{FF48DBA4-60EF-4201-AA87-54103EEF594E}")
IID_IUIAutomation = GUID.parse("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")


def _method(obj: ctypes.c_void_p, index: int, *argtypes):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, *argtypes)(vtbl[index])


def _release(obj: ctypes.c_void_p) -> None:
    if obj:
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtbl[_RELEASE])(obj)


class UIA:
    """IUIAutomation örneği; ilk kullanımda oluşturulur, başarısızsa bir daha denenmez."""

    def __init__(self):
        self._uia: Optional[ctypes.c_void_p] = None
        self._failed = False
        self._cache = (0.0, 0, False)     # (zaman, ön plan penceresi, sonuç)

    def _instance(self) -> Optional[ctypes.c_void_p]:
        if self._uia is not None or self._failed:
            return self._uia
        try:
            ole32 = ctypes.WinDLL("ole32")
            ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)   # zaten açıksa S_FALSE / kip farkı: sorun değil
            ptr = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(ctypes.byref(CLSID_CUIAutomation), None, CLSCTX_INPROC_SERVER,
                                        ctypes.byref(IID_IUIAutomation), ctypes.byref(ptr))
            if hr != 0 or not ptr:
                raise OSError(f"CoCreateInstance {hr & 0xFFFFFFFF:#x}")
            self._uia = ptr
        except Exception:
            log.info("UI Automation kullanılamıyor; yalnız klasik parola kutuları algılanır", exc_info=True)
            self._failed = True
        return self._uia

    @staticmethod
    def _is_password(elem: ctypes.c_void_p) -> bool:
        flag = wintypes.BOOL()
        hr = _method(elem, _ELEM_GET_IS_PASSWORD, ctypes.POINTER(wintypes.BOOL))(elem, ctypes.byref(flag))
        return hr == 0 and bool(flag.value)

    def focused_is_password(self, foreground_hwnd: int = 0, max_age: float = 0.25) -> bool:
        """Odaktaki öğe parola alanıysa True. Her tuşta çapraz süreç çağrısı yapmamak için sonuç kısa süre saklanır."""
        now = time.monotonic()
        t, hwnd, result = self._cache
        if hwnd == foreground_hwnd and now - t < max_age:
            return result
        uia = self._instance()
        result = False
        if uia:
            elem = ctypes.c_void_p()
            try:
                hr = _method(uia, _IUIA_GET_FOCUSED_ELEMENT, ctypes.POINTER(ctypes.c_void_p))(uia, ctypes.byref(elem))
                if hr == 0 and elem:
                    result = self._is_password(elem)
            except Exception:
                log.debug("UI Automation odak sorgusu başarısız", exc_info=True)
            finally:
                _release(elem)
        self._cache = (now, foreground_hwnd, result)
        return result

    def window_is_password(self, hwnd: int) -> Optional[bool]:
        """Bir pencerenin (ör. metin kutusu) UI Automation'a göre parola alanı olup olmadığı. Testler için."""
        uia = self._instance()
        if not uia:
            return None
        elem = ctypes.c_void_p()
        try:
            hr = _method(uia, _IUIA_ELEMENT_FROM_HANDLE, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                uia, hwnd, ctypes.byref(elem))
            if hr != 0 or not elem:
                return None
            return self._is_password(elem)
        finally:
            _release(elem)

    def window_process_id(self, hwnd: int) -> Optional[int]:
        """Sanal tablo sırasının doğruluğunu sınamak için: öğenin süreç kimliği."""
        uia = self._instance()
        if not uia:
            return None
        elem = ctypes.c_void_p()
        try:
            hr = _method(uia, _IUIA_ELEMENT_FROM_HANDLE, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                uia, hwnd, ctypes.byref(elem))
            if hr != 0 or not elem:
                return None
            pid = ctypes.c_int()
            hr = _method(elem, _ELEM_GET_PROCESS_ID, ctypes.POINTER(ctypes.c_int))(elem, ctypes.byref(pid))
            return pid.value if hr == 0 else None
        finally:
            _release(elem)
