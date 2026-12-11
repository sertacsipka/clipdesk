import os
import stat
import sys
import time

import pytest

from clipdesk.models import ClipContent, Note, Snippet
from clipdesk.storage import Storage, content_hash


@pytest.fixture
def st(tmp_path):
    s = Storage(tmp_path / "t.db", tmp_path / "img")
    yield s
    s.close()


def test_dedupe_and_order(st):
    a = st.add_clip(ClipContent(text="bir"))
    st.add_clip(ClipContent(text="iki"))
    time.sleep(0.01)
    a2 = st.add_clip(ClipContent(text="bir"))
    assert a == a2
    assert [c.content.text for c in st.list_clips()] == ["bir", "iki"]


def test_search_escapes_wildcards(st):
    st.add_clip(ClipContent(text="yüzde 100% indirim"))
    st.add_clip(ClipContent(text="başka"))
    assert len(st.list_clips("100%")) == 1
    assert len(st.list_clips("%")) == 1
    assert len(st.list_clips("' OR 1=1 --")) == 0


def test_prune_keeps_pinned(st):
    ids = [st.add_clip(ClipContent(text=f"k{i}")) for i in range(10)]
    st.set_pinned(ids[0], True)
    st.prune(max_items=3, retention_days=0)
    texts = {c.content.text for c in st.list_clips()}
    assert "k0" in texts and len(texts) == 4


def test_images_are_deleted_with_clip(st):
    name = st.save_image(b"\x89PNG fake")
    cid = st.add_clip(ClipContent(kind="image", image_path=name, text="Görsel"), digest="x")
    assert st.image_file(name)
    st.delete_clip(cid)
    assert st.image_file(name) is None


def test_image_name_traversal_rejected(st):
    assert st.image_file("../t.db") is None
    assert st.image_file("/etc/passwd") is None


def test_slots_and_labels(st):
    st.set_slot(3, ClipContent(text="merhaba"), "Selam")
    st.set_slot(3, ClipContent(text="yeni"))
    s = st.get_slot(3)
    assert s.content.text == "yeni" and s.label == "Selam"
    with pytest.raises(ValueError):
        st.set_slot(10, ClipContent(text="x"))
    st.clear_slot(3)
    assert st.get_slot(3).content.is_empty()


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


def test_content_hash_depends_on_image():
    c = ClipContent(kind="image", text="Görsel")
    assert content_hash(c, b"a") != content_hash(c, b"b")
