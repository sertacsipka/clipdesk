"""3. aşama: kompakt panel, her zaman üstte, sistem penceresine yol verme, ana ve Notlar baloncukları."""
import time

import pytest

from clipdesk.models import Note


@pytest.fixture
def ctl(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "c"))
    from clipdesk.settings import Settings
    s = Settings()
    s.show_welcome = False
    s.save()
    import clipdesk.app as appmod
    c = appmod.Controller(qapp)
    c.toasts = []
    monkeypatch.setattr(c, "toast", lambda msg, kind="info", msec=0: c.toasts.append(msg))
    yield c
    for w in (c.main_bubble, c.notes_bubble):
        if w is not None:
            w.close()
    if c.notes_tray is not None:
        c.notes_tray.hide()
    if c._topmost_timer is not None:
        c._topmost_timer.stop()
    c.shutdown()
    for t in (c._maint, c._reminders, c._update_timer, getattr(c.watcher, "_timer", None)):
        if t is not None:
            t.stop()
    c.toaster.close()
    qapp.processEvents()


def test_minimize_to_bubble_and_back(ctl, qapp):
    ctl.show_panel()
    assert ctl.panel.isVisible()
    ctl.toggle_panel()                                  # panel üstteyken kısayol küçültür
    assert not ctl.panel.isVisible() and ctl.main_bubble.isVisible()
    ctl.main_bubble.activated.emit()
    assert ctl.panel.isVisible() and not ctl.main_bubble.isVisible()
    ctl.minimize_panel()
    ctl.main_bubble.dismissed.emit()                    # ✕: tepsiye in
    assert not ctl.main_bubble.isVisible() and any("tepsi" in t for t in ctl.toasts)
    ctl.settings.bubble_enabled = False
    ctl.show_panel()
    ctl.minimize_panel()
    assert not ctl.main_bubble.isVisible()


def test_bubble_position_is_remembered(ctl):
    ctl.minimize_panel()
    ctl.main_bubble.moved.emit(123, 234)
    from clipdesk.settings import Settings
    s = Settings.load()
    assert (s.bubble_x, s.bubble_y) == (123, 234)


def test_notes_bubble_badge_and_tray(ctl, qapp):
    st = ctl.storage
    st.save_note(Note(id=None, title="a", remind_at=time.time() + 600))
    st.save_note(Note(id=None, title="b"))
    ctl.show_panel("notes")
    ctl.minimize_notes()
    assert not ctl.panel.isVisible() and ctl.notes_bubble.isVisible()
    assert ctl.notes_bubble.badge == "⏰1"
    st.update_note(st.list_notes()[-1].id, remind_at=0)
    ctl.signals.notes_changed.emit()
    assert ctl.notes_bubble.badge == "2"
    ctl.notes_bubble.dismissed.emit()
    assert not ctl.notes_bubble.isVisible() and ctl.notes_tray is not None
    ctl.notes_bubble.activated.emit()
    assert ctl.panel.isVisible() and ctl.panel.stack.currentWidget() is ctl.panel.pages["notes"]


def test_on_top_toggle_and_compact_sidebar(ctl, qapp):
    from PySide6.QtCore import Qt
    ctl.show_panel()
    ctl.set_panel_on_top(False)
    assert not ctl.settings.panel_on_top and not ctl.panel.btn_pin.isChecked()
    assert ctl.panel.pages["settings"].t_on_top.isChecked() is False
    ctl.set_panel_on_top(True)
    assert ctl.panel.windowFlags() & Qt.WindowStaysOnTopHint
    ctl.panel.set_compact(False, save=True)
    assert ctl.panel.side.width() == 206 and not ctl.settings.sidebar_compact
    assert ctl.panel.nav_buttons["notes"].text() == "Notlar"
    ctl.panel.set_compact(True, save=True)
    assert ctl.panel.side.width() == 68 and ctl.panel.nav_buttons["notes"].text() == ""
    assert ctl.panel.nav_buttons["notes"].toolTip() == "Notlar"


def test_panel_size_is_remembered(ctl):
    ctl.show_panel()
    ctl.panel.resize(900, 700)
    ctl.panel.hide_panel()
    m = ctl.panel.MARGIN
    assert (ctl.settings.panel_w, ctl.settings.panel_h) == (900 - 2 * m, 700 - 2 * m)


def test_topmost_steps_aside_for_system_prompt(ctl, monkeypatch):
    calls = []
    monkeypatch.setattr(ctl.platform, "name", "windows")
    monkeypatch.setattr(ctl.platform, "set_topmost", lambda w, on: calls.append(on))
    prompt = {"on": False}
    monkeypatch.setattr(ctl.platform, "foreground_is_system_prompt", lambda: prompt["on"])
    ctl.show_panel()
    assert ctl._topmost_timer.isActive()
    calls.clear()
    prompt["on"] = True
    ctl._topmost_tick()
    ctl._topmost_tick()
    assert calls == [False] and ctl._topmost_suspended
    prompt["on"] = False
    ctl._topmost_tick()
    assert calls == [False, True] and not ctl._topmost_suspended
