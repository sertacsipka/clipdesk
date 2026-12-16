"""2. aşama: Kanban sütunları, kart taşıma, masaüstü notlarıyla eşitleme, katlama, alarm ve erteleme."""
import time

import pytest

from clipdesk.models import Note, NoteColumn
from clipdesk.storage import Storage


@pytest.fixture
def st(tmp_path):
    s = Storage(tmp_path / "db.sqlite", tmp_path / "img")
    yield s
    s.close()


def test_default_columns_and_new_note_placement(st):
    cols = st.list_columns()
    assert [c.title for c in cols] == ["Yapılacaklar", "Devam Edenler", "Acil", "Tamamlandı"]
    assert [c.is_done for c in cols] == [False, False, False, True]
    a = st.save_note(Note(id=None, title="a"))
    b = st.save_note(Note(id=None, title="b"))
    notes = st.list_notes()
    assert all(n.column_id == cols[0].id for n in notes)
    assert [n.id for n in notes] == [b, a]                 # yeni kart sütunun en üstünde


def test_move_reorder_and_delete_column(st):
    cols = st.list_columns()
    ids = [st.save_note(Note(id=None, title=t)) for t in "abc"]      # sırayla: c, b, a
    st.move_note(ids[0], cols[1].id, 0)
    st.move_note(ids[1], cols[1].id, 0)
    assert [n.title for n in st.list_notes() if n.column_id == cols[1].id] == ["b", "a"]
    st.move_note(ids[1], cols[1].id, 5)                               # aynı sütunda sona
    assert [n.title for n in st.list_notes() if n.column_id == cols[1].id] == ["a", "b"]
    new = st.save_column(NoteColumn(id=None, title="Bekleyen", wip_limit=2))
    assert st.list_columns()[-1].title == "Bekleyen" and st.list_columns()[-1].wip_limit == 2
    st.move_note(ids[2], new, 0)
    assert st.delete_column(new)
    assert st.get_note(ids[2]).column_id == st.list_columns()[0].id    # notlar ilk sütuna taşındı
    for c in st.list_columns()[1:]:
        st.delete_column(c.id)
    assert not st.delete_column(st.list_columns()[0].id)             # son sütun silinmez


def test_update_note_is_partial_and_fields_roundtrip(st):
    nid = st.save_note(Note(id=None, title="Başlık", body="metin", category="İş", tags="#a #b", priority=3))
    st.update_note(nid, color="rose", shaded=True)
    n = st.get_note(nid)
    assert (n.title, n.body, n.category, n.priority, n.color, n.shaded) == ("Başlık", "metin", "İş", 3, "rose", True)
    assert n.tag_list() == ["#a", "#b"]
    assert st.list_notes(query="#b")[0].id == nid and st.list_notes(query="iş")[0].id == nid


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
    monkeypatch.setattr(c.platform, "play_alert", lambda: None)
    yield c
    for w in list(c.note_windows.values()) + list(c.alarm_cards.values()):
        w.close()
    c.shutdown()
    for t in (c._maint, c._reminders, c._update_timer, getattr(c.watcher, "_timer", None)):
        if t is not None:
            t.stop()
    c.toaster.close()
    qapp.processEvents()


def test_alarm_fires_card_snooze_and_complete(ctl, qapp):
    st = ctl.storage
    nid = st.save_note(Note(id=None, title="Ara", remind_at=time.time() - 1))
    ctl._check_reminders()
    assert nid in ctl.alarm_cards and st.get_note(nid).reminded
    card = ctl.alarm_cards[nid]
    card._snooze(15 * 60)
    qapp.processEvents()
    n = st.get_note(nid)
    assert not n.reminded and 14 * 60 < n.remind_at - time.time() <= 15 * 60
    assert nid not in ctl.alarm_cards
    ctl.fire_alarm(nid)
    ctl.alarm_cards[nid]._done()
    n = st.get_note(nid)
    assert n.column_id == st.done_column().id and n.remind_at == 0


def test_repeating_alarm_keeps_schedule_when_snoozed(ctl):
    st = ctl.storage
    due = time.time() - 5
    nid = st.save_note(Note(id=None, title="Haftalık", remind_at=due, repeat="weekly"))
    ctl._check_reminders()
    nxt = st.get_note(nid).remind_at
    assert nxt > time.time() + 6 * 86400
    ctl.snooze_note(nid, 300)
    assert st.get_note(nid).remind_at == nxt                # takvim kaymadı


def test_sticky_window_syncs_with_board_and_shades(ctl, qapp):
    st = ctl.storage
    nid = st.save_note(Note(id=None, title="Masaüstü", body="ilk"))
    ctl.open_note(nid)
    win = ctl.note_windows[nid]
    ctl.update_note(nid, color="sky", priority=3, title="Yeni başlık")
    assert win.note.color == "sky" and win.title.text() == "Yeni başlık"
    ctl.move_note(nid, st.list_columns()[2].id, 0)
    win.body.setPlainText("değişti")
    win.save()                                              # pencere sütunu/önceliği ezmemeli
    n = st.get_note(nid)
    assert n.column_id == st.list_columns()[2].id and n.priority == 3 and n.body == "değişti"
    h = win.height()
    win.set_shaded(True, save=True)
    assert win.height() < 100 and st.get_note(nid).shaded and st.get_note(nid).h == h
    win.set_shaded(False, save=True)
    assert win.height() == h and not st.get_note(nid).shaded


def test_window_arrangement_commands(ctl, qapp):
    st = ctl.storage
    ids = [st.save_note(Note(id=None, title=f"n{i}")) for i in range(3)]
    for i in ids:
        ctl.open_note(i)
    ctl.cascade_notes()
    xs = [ctl.note_windows[i].x() for i in ids]
    assert xs == sorted(xs) and len(set(xs)) == 3
    ctl.tile_notes_right()
    rights = {ctl.note_windows[i].geometry().right() for i in ids}
    assert len(rights) == 1
    ctl.collect_notes()
    qapp.processEvents()
    assert not any(n.is_open for n in st.list_notes())


def test_board_filters(ctl, qapp):
    from clipdesk.ui.notes_page import NotesPage
    st = ctl.storage
    st.save_note(Note(id=None, title="a", category="İş", color="rose", priority=3, remind_at=time.time() + 600))
    st.save_note(Note(id=None, title="b", category="Ev"))
    page = NotesPage(ctl)
    count = lambda: sum(len(page.board.itemAt(i).widget().cards) for i in range(page.board.count())
                        if page.board.itemAt(i).widget())
    assert count() == 2
    page.f_category.setCurrentIndex(page.f_category.findData("İş"))
    assert count() == 1
    page.f_category.setCurrentIndex(0)
    page.f_alarm.setChecked(True)
    assert count() == 1
    page.f_alarm.setChecked(False)
    page.f_priority.setCurrentIndex(page.f_priority.findData(0))
    assert count() == 0
    page.deleteLater()


def test_turkish_search_folding(st):
    from clipdesk.models import ClipContent, Snippet
    from clipdesk.storage import fold
    assert fold("İŞ") == fold("iş") == fold("IŞ") and fold("Istanbul") == fold("istanbul")
    st.set_slot(1, ClipContent(text="İSTANBUL Ofisi"))
    st.save_snippet(Snippet(id=None, title="İmza", text="x"))
    assert fold("istanbul") in fold(st.get_slot(1).content.text) and st.list_snippets(query="imza")
