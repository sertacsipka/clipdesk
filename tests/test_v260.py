"""2.6.0: anahtar asla yenisiyle değiştirilmez, parola alanı (UI Automation), duman testi, güncelleme hatırlatması."""
import sys
import types

import pytest
from PySide6.QtWidgets import QMessageBox

from clipdesk import vault


# ---------------------------------------------------------------- anahtar deposu
def _fake_security(copy_status, add_status=0, calls=None):
    calls = calls if calls is not None else []
    mod = types.SimpleNamespace(
        kSecClass="class", kSecClassGenericPassword="genp", kSecAttrService="svce", kSecAttrAccount="acct",
        kSecReturnData="r_data", kSecMatchLimit="m_limit", kSecMatchLimitOne="one", kSecValueData="v_data",
        kSecAttrAccessible="acc", kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly="afu", kSecAttrLabel="labl",
        SecItemCopyMatching=lambda q, _: (copy_status, b"k" * 32 if copy_status == 0 else None),
        SecItemAdd=lambda item, _: (calls.append("add"), (add_status, None))[1],
        SecItemDelete=lambda q: calls.append("delete"),
    )
    return mod, calls


def test_mac_missing_key_is_none_but_denied_access_raises(monkeypatch):
    mod, _ = _fake_security(vault.ERR_SEC_ITEM_NOT_FOUND)
    monkeypatch.setitem(sys.modules, "Security", mod)
    assert vault._mac_load() is None
    for status in (-25293, -128, -25308):       # izin reddi, iptal, etkileşime izin yok
        mod, _ = _fake_security(status)
        monkeypatch.setitem(sys.modules, "Security", mod)
        with pytest.raises(vault.KeyAccessError):
            vault._mac_load()


def test_mac_store_never_deletes_existing_key(monkeypatch):
    foundation = types.SimpleNamespace(NSData=types.SimpleNamespace(dataWithBytes_length_=lambda b, n: b))
    monkeypatch.setitem(sys.modules, "Foundation", foundation)
    mod, calls = _fake_security(0, add_status=vault.ERR_SEC_DUPLICATE_ITEM)
    monkeypatch.setitem(sys.modules, "Security", mod)
    with pytest.raises(vault.KeyAccessError):
        vault._mac_store(b"x" * 32)
    assert calls == ["add"]                      # silme yok


def test_open_vault_does_not_create_key_when_access_denied(monkeypatch):
    monkeypatch.delenv("CLIPDESK_NO_KEYSTORE", raising=False)
    monkeypatch.setattr(vault, "keystore_available", lambda: True)

    def denied():
        raise vault.KeyAccessError("reddedildi")

    stored = []
    monkeypatch.setattr(vault, "load_key", denied)
    monkeypatch.setattr(vault, "store_key", lambda k: stored.append(k))
    with pytest.raises(vault.KeyAccessError):
        vault.open_vault()
    assert stored == []


def test_open_vault_creates_key_only_when_missing(monkeypatch):
    monkeypatch.delenv("CLIPDESK_NO_KEYSTORE", raising=False)
    monkeypatch.setattr(vault, "keystore_available", lambda: True)
    box = {}
    monkeypatch.setattr(vault, "load_key", lambda: box.get("k"))
    monkeypatch.setattr(vault, "store_key", lambda k: box.__setitem__("k", k))
    v = vault.open_vault()
    assert v is not None and box["k"] == v.key


def test_windows_key_file_is_never_overwritten(monkeypatch, tmp_path):
    key_file = tmp_path / "key.dpapi"
    key_file.write_bytes(b"eski")
    monkeypatch.setattr(vault, "_win_key_file", lambda: key_file)
    with pytest.raises(vault.KeyAccessError):
        vault._win_store(b"y" * 32)
    assert key_file.read_bytes() == b"eski"


def test_controller_asks_again_instead_of_new_key(qapp, monkeypatch):
    import clipdesk.app as appmod
    attempts = []

    def fake_open():
        attempts.append(1)
        if len(attempts) == 1:
            raise vault.KeyAccessError("reddedildi")
        return "kasa"

    monkeypatch.setattr(vault, "open_vault", fake_open)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self.defaultButton())   # "Tekrar dene"
    assert appmod.Controller._open_vault() == "kasa"
    assert len(attempts) == 2


# ---------------------------------------------------------------- duman testi
def test_smoke_failure_is_written_to_file(monkeypatch, tmp_path):
    import clipdesk.app as appmod
    out = tmp_path / "smoke.txt"
    monkeypatch.setenv("CLIPDESK_SMOKE_OUT", str(out))

    def boom(argv, smoke=False):
        raise RuntimeError("açılışta hata")

    monkeypatch.setattr(appmod, "_run", boom)
    assert appmod.run(["ClipDesk", appmod.SMOKE_FLAG]) == 1
    text = out.read_text(encoding="utf-8")
    assert text.startswith("SMOKE FAIL") and "açılışta hata" in text


# ---------------------------------------------------------------- güncelleme
@pytest.fixture
def ctl(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "c"))
    from clipdesk.settings import Settings
    s = Settings()
    s.show_welcome = False
    s.selection_bubble_enabled = False
    s.middle_click_menu_enabled = False
    s.save()
    import clipdesk.app as appmod
    c = appmod.Controller(qapp)
    c.toasts = []
    monkeypatch.setattr(c, "toast", lambda msg, kind="info", msec=0: c.toasts.append(msg))
    yield c
    c.shutdown()
    for t in (c._maint, c._reminders, c._update_timer, getattr(c.watcher, "_timer", None)):
        if t is not None:
            t.stop()
    c.toaster.close()
    qapp.processEvents()


def test_update_hint_shown_once_when_check_is_off(ctl):
    ctl.settings.update_check_enabled = False
    ctl._update_hint()
    ctl._update_hint()
    assert len(ctl.toasts) == 1 and "Yeni sürümleri denetle" in ctl.toasts[0]
    assert ctl.settings.update_hint_shown


def test_update_hint_skipped_when_check_is_on(ctl):
    ctl.settings.update_check_enabled = True
    ctl._update_hint()
    assert ctl.toasts == []


def test_enabling_update_check_checks_right_away(ctl, monkeypatch):
    import time
    started = []
    monkeypatch.setattr(ctl, "run_async", lambda fn, done, fail: started.append(fn))
    ctl.settings.update_check_enabled = True
    ctl.settings.last_update_check = int(time.time())
    ctl.check_for_updates()
    assert started == []                     # günlük sınır
    ctl.check_for_updates(force=True)
    assert len(started) == 1


# ---------------------------------------------------------------- Windows: UI Automation
@pytest.mark.skipif(sys.platform != "win32", reason="yalnız Windows")
def test_uia_detects_password_edit():
    import ctypes
    import os
    import threading
    from ctypes import wintypes

    from clipdesk.platform.win_uia import UIA

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    made, ready = {}, threading.Event()

    def ui_thread():
        style = 0x10000000 | 0x00CF0000      # WS_VISIBLE | WS_OVERLAPPEDWINDOW
        made["pw"] = user32.CreateWindowExW(0, "EDIT", "", style | 0x20, 0, 0, 240, 40, None, None, None, None)
        made["plain"] = user32.CreateWindowExW(0, "EDIT", "", style, 0, 60, 240, 40, None, None, None, None)
        made["tid"] = kernel32.GetCurrentThreadId()
        ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=ui_thread, daemon=True).start()
    assert ready.wait(10) and made["pw"] and made["plain"]
    try:
        uia = UIA()
        assert uia.window_process_id(made["pw"]) == os.getpid()       # sanal tablo sırası doğru
        assert uia.window_is_password(made["pw"]) is True
        assert uia.window_is_password(made["plain"]) is False
        assert isinstance(uia.focused_is_password(0), bool)
    finally:
        user32.PostThreadMessageW(made["tid"], 0x0012, 0, 0)          # WM_QUIT
