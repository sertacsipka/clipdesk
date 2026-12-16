"""2.6.1: not düzenleyicide saat, açılır pencere olmadan doğrudan seçilir."""
import time
from datetime import datetime

from PySide6.QtCore import QDate

from clipdesk.ui.note_editor import parse_time
from test_v260 import ctl  # noqa: F401  (aynı denetleyici kurulumu)


def test_parse_time():
    assert parse_time("14:30") == (14, 30)
    assert parse_time("9.05") == (9, 5)
    assert parse_time("1420") == (14, 20)
    assert parse_time("24:00") is None and parse_time("ab") is None


def _editor(ctl):
    from clipdesk.models import Note
    ctl.show_panel("notes")
    page = ctl.panel.pages["notes"]
    nid = ctl.storage.save_note(Note(id=None, title="Diş hekimi", body=""))
    page.reload()
    page.editor.open_note(nid)
    return page.editor, nid


def test_time_is_picked_inline_and_sets_reminder(ctl):
    ed, nid = _editor(ctl)
    assert ed.time.count() == 48 and not ed.time.isEnabled()
    ed.has_date.setChecked(True)
    ed.date.setDate(QDate(2030, 3, 5))
    ed.has_time.setChecked(True)
    assert ed.time.isEnabled() and ed.repeat.isEnabled()
    ed.time.setCurrentText("14:20")
    ed.repeat.setCurrentIndex(ed.repeat.findData("daily"))
    ed.save()
    n = ctl.storage.get_note(nid)
    assert n.remind_at == datetime(2030, 3, 5, 14, 20).timestamp() and n.repeat == "daily" and not n.reminded
    assert "14:20" in ed.alarm_hint.text()
    ed.has_time.setChecked(False)
    ed.save()
    assert ctl.storage.get_note(nid).remind_at == 0


def test_checking_time_without_date_picks_today_or_tomorrow(ctl):
    ed, nid = _editor(ctl)
    assert not ed.has_date.isChecked()
    ed.time.setCurrentText("00:00")                      # her zaman geçmiş: yarına kurulur
    ed.has_time.setChecked(True)
    assert ed.has_date.isChecked() and ed.date.date() == QDate.currentDate().addDays(1)
    ed.save()
    assert ctl.storage.get_note(nid).remind_at > time.time()


def test_past_time_is_not_set_and_warns(ctl):
    ed, nid = _editor(ctl)
    ed.has_date.setChecked(True)
    ed.date.setDate(QDate(2020, 1, 1))
    ed.has_time.setChecked(True)
    ed.time.setCurrentText("10:00")
    ed.save()
    assert ctl.storage.get_note(nid).remind_at == 0
    assert "geçti" in ed.alarm_hint.text()


def test_unchecking_date_also_clears_time(ctl):
    ed, nid = _editor(ctl)
    ed.has_time.setChecked(True)
    ed.has_date.setChecked(False)
    assert not ed.has_time.isChecked() and not ed.time.isEnabled()
