import os
import stat
import sys
import time

import pytest

from clipdesk.models import ClipContent, Note, Snippet
from clipdesk.storage import MAX_SLOTS, Storage


@pytest.fixture
def st(tmp_path):
    s = Storage(tmp_path / "t.db", tmp_path / "img")
    yield s
    s.close()


def test_no_history_table_and_images_deleted_with_slot(st):
    tables = {r[0] for r in st.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "clips" not in tables                     # otomatik pano geçmişi yok
    name = st.save_image(b"\x89PNG fake")
    st.set_slot(1, ClipContent(kind="image", image_path=name, text="Görsel"))
    assert st.image_file(name)
    n = st.add_slot()
    st.set_slot(n, ClipContent(text="x"))
    st.delete_slot(1)
    assert st.image_file(name) is None and 1 not in st.slot_numbers()


def test_image_name_traversal_rejected(st):
    assert st.image_file("../t.db") is None
    assert st.image_file("/etc/passwd") is None


def test_slots_and_labels(st):
    st.set_slot(3, ClipContent(text="merhaba"), "Selam")
    st.set_slot(3, ClipContent(text="yeni"))
    s = st.get_slot(3)
    assert s.content.text == "yeni" and s.label == "Selam"
    with pytest.raises(ValueError):
        st.set_slot(MAX_SLOTS + 1, ClipContent(text="x"))
    st.clear_slot(3)
    assert st.get_slot(3).content.is_empty() and 3 in st.slot_numbers()     # boşaltılan pano kalır


def test_unlimited_slots_and_assignable_hotkeys(st):
    assert [s.hotkey for s in st.list_slots()] == list(range(1, 10))      # ilk dokuzu kendi rakamıyla
    n = st.add_slot()
    assert n == 10 and st.get_slot(10).hotkey == 0
    st.set_slot(10, ClipContent(text="onuncu"))
    st.set_slot_hotkey(10, 3)                       # 3 rakamı Pano 3'ten alınıp Pano 10'a verilir
    assert st.slot_for_hotkey(3) == 10 and st.get_slot(3).hotkey == 0
    st.set_slot_hotkey(10, 0)
    assert st.slot_for_hotkey(3) is None
    with pytest.raises(ValueError):
        st.set_slot_hotkey(10, 12)
    while st.add_slot() is not None:
        pass
    assert len(st.slot_numbers()) == MAX_SLOTS


def test_snippets_and_notes(st):
    sid = st.save_snippet(Snippet(id=None, title="İmza", text="Saygılarımla", abbreviation="/imza"))
    assert st.list_snippets("imza")[0].id == sid
    nid = st.save_note(Note(id=None, title="Not", body="x", remind_at=time.time() - 1))
    assert [n.id for n in st.due_reminders()] == [nid]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX izinleri")
def test_db_file_is_private(tmp_path):
    s = Storage(tmp_path / "p.db", tmp_path / "img")
    mode = stat.S_IMODE(os.stat(tmp_path / "p.db").st_mode)
    assert mode == 0o600
    assert stat.S_IMODE(os.stat(tmp_path / "img").st_mode) == 0o700
    s.close()
