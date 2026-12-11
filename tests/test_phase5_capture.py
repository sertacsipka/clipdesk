"""5. aşama: kırpılan görüntünün hedefleri, ilk boş yuva, masaüstüne PNG, teker menüsü, fare izleyicisi."""
import pytest

from clipdesk.models import ClipContent


@pytest.fixture
def ctl(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "c"))
    from PySide6.QtCore import QStandardPaths
    desk = tmp_path / "Masaüstü"
    monkeypatch.setattr(QStandardPaths, "writableLocation", staticmethod(lambda loc: str(desk)))
    from clipdesk.settings import Settings
    s = Settings()
    s.show_welcome = False
    s.selection_bubble_enabled = False
    s.middle_click_menu_enabled = False
    s.save()
    import clipdesk.app as appmod
    c = appmod.Controller(qapp)
    c.toasts = []
    c.desk = desk
    monkeypatch.setattr(c, "toast", lambda msg, kind="info", msec=0: c.toasts.append(msg))
    yield c
    c.shutdown()
    for t in (c._maint, c._reminders, c._update_timer, getattr(c.watcher, "_timer", None)):
        if t is not None:
            t.stop()
    c.toaster.close()
    qapp.processEvents()


def _img(w=40, h=20):
    from PySide6.QtGui import QColor, QImage
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor("#4C6FFF"))
    return img


def test_capture_to_clipboard_keeps_full_resolution(ctl, qapp):
    from PySide6.QtGui import QGuiApplication
    ctl.capture_to(_img(321, 123), "copy")
    got = QGuiApplication.clipboard().image()
    assert (got.width(), got.height()) == (321, 123)
    item = ctl.storage.list_clips()[0]
    assert item.content.kind == "image" and item.content.text == "Görsel 321×123"


def test_capture_to_first_free_unpinned_slot(ctl):
    st = ctl.storage
    st.set_slot(1, ClipContent(text="dolu"))
    st.set_slot_pinned(1, True)
    ctl.capture_to(_img(), "slot")
    s2 = st.get_slot(2)
    assert s2.content.kind == "image" and st.image_bytes(s2.content.image_path).startswith(b"\x89PNG")
    for n in range(3, 10):
        st.set_slot(n, ClipContent(text=str(n)))
    ctl.capture_to(_img(), "slot")
    assert any("Boş yuva yok" in t for t in ctl.toasts)


def test_capture_to_desktop_never_overwrites(ctl):
    ctl.capture_to(_img(), "desktop")
    ctl.capture_to(_img(), "desktop")
    files = sorted(p.name for p in ctl.desk.glob("ClipDesk *.png"))
    assert len(files) == 2 and all(p.read_bytes().startswith(b"\x89PNG") for p in ctl.desk.glob("*.png"))


def test_capture_actions_bar(qapp):
    from clipdesk.ui.capture_ui import CaptureActions
    from PySide6.QtCore import QPoint
    bar = CaptureActions()
    got = []
    bar.chosen.connect(got.append)
    cancelled = []
    bar.cancelled.connect(lambda: cancelled.append(1))
    bar.popup(QPoint(200, 200))
    bar.findChildren(type(bar.layout().itemAt(0).widget()))[1].click()     # "İlk boş yuvaya"
    assert got == ["slot"] and not cancelled
    bar2 = CaptureActions()
    bar2.cancelled.connect(lambda: cancelled.append(1))
    bar2.close()
    assert cancelled == [1]


def test_mouse_watcher_follows_settings_and_middle_menu(ctl, monkeypatch):
    made = []

    class W:
        def __init__(self, sel, mid):
            self.sel, self.mid, self.running = sel, mid, False
            made.append(self)

        def start(self):
            self.running = True
            return True

        def stop(self):
            self.running = False

    monkeypatch.setattr(ctl.platform, "create_mouse_watcher", lambda s, m: W(s, m))
    ctl.refresh_mouse_watcher()
    assert ctl.mouse_watcher is None
    ctl.settings.middle_click_menu_enabled = True
    ctl.refresh_mouse_watcher()
    assert ctl.mouse_watcher is made[0] and made[0].running
    shown = []
    monkeypatch.setattr(ctl, "capture_menu", lambda pos=None: shown.append(pos))
    made[0].mid("nokta")
    assert shown == ["nokta"]
    ctl.settings.middle_click_menu_enabled = False
    made[0].mid("nokta")
    assert shown == ["nokta"]
    ctl.refresh_mouse_watcher()
    assert ctl.mouse_watcher is None and not made[0].running
