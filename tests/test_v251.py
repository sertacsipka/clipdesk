"""2.5.1: modal kutular 'her zaman üstte' panelin arkasında kalıp tıklamaları engellemesin."""
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox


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


def test_modal_dialog_is_lifted_when_focused(ctl, monkeypatch):
    lifted = []
    monkeypatch.setattr(ctl.platform, "lift_window", lambda w: lifted.append(w))
    box = QMessageBox(QMessageBox.Warning, "t", "m")
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: box))
    box.show()
    ctl._on_focus_window()
    QApplication.processEvents()
    assert box in lifted
    QApplication.processEvents()
    lifted.clear()
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: None))
    ctl._on_focus_window()
    QApplication.processEvents()
    assert lifted == []
    box.close()


def test_file_dialog_pauses_and_restores_topmost(monkeypatch):
    from clipdesk.app import Controller
    calls = []

    class P:
        def pause_topmost(self, w, paused):
            calls.append(paused)

    class Panel:
        def isVisible(self):
            return True

    class S:
        panel_on_top = True

    fake = type("F", (), {})()
    fake.panel, fake.platform, fake.settings = Panel(), P(), S()
    monkeypatch.setattr("clipdesk.app.shiboken6.isValid", lambda o: True)
    with Controller.file_dialog(fake):
        assert calls == [True]
    assert calls == [True, False]
    S.panel_on_top = False
    calls.clear()
    with Controller.file_dialog(fake):
        pass
    assert calls == []
