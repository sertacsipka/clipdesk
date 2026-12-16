"""2.5: hazır metinde konu ve etiketler, seçerek dışa aktarma, not takvimi ve takvime aktarma."""
import time

import pytest

from clipdesk import calendar_export as cal
from clipdesk.models import Note, Snippet, normalize_tags
from clipdesk.storage import Storage


def test_tags_normalize_and_legacy_folder(tmp_path):
    assert normalize_tags("bağış, #çelenk  #Bağış imza") == ["#bağış", "#çelenk", "#imza"]
    st = Storage(tmp_path / "d.db", tmp_path / "img")
    st.db.execute("INSERT INTO snippets (title, text, folder, updated_at) VALUES ('A', 'x', 'Bağış İşleri', 0)")
    st.db.commit()
    assert st.list_snippets()[0].tags == "#Bağış-İşleri"              # eski klasör etikete dönüştü
    sid = st.save_snippet(Snippet(id=None, title="Çelenk", text="metin", tags="çelenk bağış"))
    got = next(s for s in st.list_snippets() if s.id == sid)
    assert got.tag_list() == ["#çelenk", "#bağış"]
    assert st.list_snippets(query="çelenk")[0].id == sid
    st.close()


def test_ics_timed_allday_and_repeat():
    t = time.mktime((2027, 1, 15, 14, 30, 0, 0, 0, -1))
    timed = Note(id=7, title="Toplantı; bütçe", body="Gündem,\nmadde", remind_at=t, repeat="weekly")
    allday = Note(id=8, title="Rapor teslimi", due_at=time.mktime((2027, 2, 1, 12, 0, 0, 0, 0, -1)))
    nodate = Note(id=9, title="tarihsiz")
    ics = cal.to_ics([timed, allday, nodate])
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == 2
    assert "SUMMARY:Toplantı\; bütçe" in ics and "DESCRIPTION:Gündem\\,\\nmadde" in ics
    assert "RRULE:FREQ=WEEKLY" in ics and "BEGIN:VALARM" in ics
    assert "DTSTART;VALUE=DATE:20270201" in ics and "DTEND;VALUE=DATE:20270202" in ics
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
    url = cal.google_url(allday)
    assert url.startswith("https://calendar.google.com/calendar/render?") and "dates=20270201%2F20270202" in url
    with pytest.raises(ValueError):
        cal.google_url(nodate)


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
    if c.calendar_window is not None:
        c.calendar_window.close()
    c.shutdown()
    for t in (c._maint, c._reminders, c._update_timer):
        if t is not None:
            t.stop()
    c.toaster.close()
    qapp.processEvents()


def test_export_dialog_selects_by_tag(qapp):
    from PySide6.QtCore import Qt
    from clipdesk.ui.snippet_export import ExportDialog
    sn = [Snippet(id=1, title="A", text="a", tags="#bağış"), Snippet(id=2, title="B", text="b", tags="#imza"),
          Snippet(id=3, title="C", text="c", tags="#bağış #imza")]
    d = ExportDialog(sn)
    assert [s.id for s in d.selected()] == [1, 2, 3]
    d.select_tag("#imza")
    assert [s.id for s in d.selected()] == [2, 3]
    d.list.item(1).setCheckState(Qt.Unchecked)
    assert [s.id for s in d.selected()] == [3] and "1 metni aktar" in d.ok.text()
    d2 = ExportDialog(sn, preselect_tag="#bağış")
    assert [s.id for s in d2.selected()] == [1, 3]


def test_snippet_page_requires_topic_and_filters_by_tag(ctl, qapp):
    ctl.show_panel("snippets")
    page = ctl.panel.pages["snippets"]
    page.btn_mode.setChecked(True)
    page.new()
    page.ed_text.set_plain("Arzu Hanım merhaba")
    page.save()
    assert not ctl.storage.list_snippets() and any("konu" in t for t in ctl.toasts)
    page.ed_title.setText("Çelenk bağış yanıtı")
    page.ed_tags.setText("çelenk bağış")
    page.save()
    ctl.storage.save_snippet(Snippet(id=None, title="İmza", text="Saygılarımla", tags="#imza"))
    ctl.signals.snippets_changed.emit()
    assert page.tags_bar.isVisible() and page.list.count() == 2
    page.tag_filter = "#çelenk"
    page.reload()
    assert page.list.count() == 1 and page.list.item(0).text() == "Çelenk bağış yanıtı"


def test_calendar_window_and_add_to_calendar(ctl, qapp, monkeypatch):
    from PySide6.QtCore import QDate
    opened = []
    monkeypatch.setattr("clipdesk.app.QDesktopServices.openUrl", lambda url: opened.append(url.toString()))
    st = ctl.storage
    tomorrow = time.time() + 86400
    nid = st.save_note(Note(id=None, title="Rapor", due_at=tomorrow))
    st.save_note(Note(id=None, title="Tarihsiz"))
    ctl.show_calendar()
    w = ctl.calendar_window
    d = time.localtime(tomorrow)
    w.cal.setSelectedDate(QDate(d.tm_year, d.tm_mon, d.tm_mday))
    assert w.list.count() == 1 and "Rapor" in w.list.item(0).text()
    ctl.add_note_to_calendar(nid, "ics")
    assert opened and opened[-1].endswith(f"ClipDesk-not-{nid}.ics")
    ctl.add_note_to_calendar(nid, "google")
    assert opened[-1].startswith("https://calendar.google.com/")
    nodate = st.save_note(Note(id=None, title="x"))
    ctl.add_note_to_calendar(nodate, "ics")
    assert any("tarih" in t for t in ctl.toasts)
    w.list.itemClicked.emit(w.list.item(0))               # notu Notlar ekranında aç
    assert ctl.panel.pages["notes"].editor.note_id == nid
