"""1. aşama: ham pano biçimleri, görsel gömme, biçimli hazır metinler, yuva sabitleme/geri alma, not görünürlüğü."""
import base64
import os
import sqlite3

import pytest

from clipdesk.models import ClipContent, Snippet
from clipdesk.storage import Storage
from clipdesk.vault import Vault

WIN_RTF = 'application/x-qt-windows-mime;value="Rich Text Format"'
WIN_BIFF = 'application/x-qt-windows-mime;value="Biff12"'
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


@pytest.fixture(params=[False, True], ids=["plain", "encrypted"])
def st(tmp_path, request):
    v = Vault(os.urandom(32)) if request.param else None
    s = Storage(tmp_path / "db.sqlite", tmp_path / "img", vault=v)
    yield s
    s.close()


def test_formats_roundtrip_clip_slot_snippet(st):
    fm = {WIN_RTF: b"{\\rtf1 kal\\'fdn}", WIN_BIFF: bytes(range(256)) * 10}
    cid = st.add_clip(ClipContent(kind="html", text="tablo", html="<table></table>", formats=fm))
    assert st.get_clip(cid).content.formats == fm
    assert st.list_clips()[0].content.formats == {}          # liste hızlı kalsın: ham biçim yüklenmez
    assert st.clip_formats(cid) == fm
    st.set_slot(3, ClipContent(kind="html", text="t", html="<b>t</b>", formats=fm))
    assert st.get_slot(3).content.formats == fm
    sid = st.save_snippet(Snippet(id=None, title="İmza", text="Saygılarımla", html="<p><b>Saygılarımla</b></p>",
                                  formats=fm))
    got = [s for s in st.list_snippets() if s.id == sid][0]
    assert got.html == "<p><b>Saygılarımla</b></p>" and got.formats == fm
    if st.v:
        raw = st.db.execute("SELECT formats, html FROM snippets").fetchone()
        assert bytes(raw[0]).startswith(b"CDE1") and raw[1].startswith("e1:")   # diskte şifreli


def test_migration_from_v3_keeps_data(tmp_path):
    db = tmp_path / "old.sqlite"
    s = Storage(db, tmp_path / "img")
    s.add_clip(ClipContent(text="eski kayıt"))
    s.set_slot(1, ClipContent(text="yuva"))
    s.save_snippet(Snippet(id=None, text="metin"))
    s.close()
    con = sqlite3.connect(db)        # v3'e geri çevir: yeni sütunlar olmadan
    con.executescript("""
        ALTER TABLE clips DROP COLUMN formats; ALTER TABLE slots DROP COLUMN formats;
        ALTER TABLE slots DROP COLUMN pinned; ALTER TABLE snippets DROP COLUMN html;
        ALTER TABLE snippets DROP COLUMN formats; DROP TABLE slot_history; PRAGMA user_version=3;""")
    con.close()
    s = Storage(db, tmp_path / "img")
    from clipdesk.storage import SCHEMA_VERSION
    assert s.db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert s.list_clips()[0].content.text == "eski kayıt"
    assert s.get_slot(1).content.text == "yuva" and not s.get_slot(1).pinned
    assert s.list_snippets()[0].text == "metin"
    s.close()


def test_slot_undo_pin_and_history_images(st):
    img1 = st.save_image(PNG_1PX)
    st.set_slot(2, ClipContent(kind="image", text="Görsel", image_path=img1))
    st.set_slot(2, ClipContent(text="ikinci"))
    assert st.image_file(img1) is not None                   # geri alınabilsin diye görsel silinmez
    st.set_slot(2, ClipContent(text="ÜÇÜNCÜ"))
    assert st.get_slot(2).can_undo
    assert st.undo_slot(2) and st.get_slot(2).content.text == "ikinci"
    assert st.undo_slot(2) and st.get_slot(2).content.image_path == img1
    assert not st.undo_slot(2)
    st.clear_slot(2)
    assert st.get_slot(2).content.is_empty() and st.undo_slot(2)
    assert st.get_slot(2).content.image_path == img1
    st.set_slot_pinned(2, True)
    st.set_slot_label(2, "Logo")
    s = st.get_slot(2)
    assert s.pinned and s.label == "Logo"
    for i in range(15):                                       # geçmiş derinliği sınırlı
        st.set_slot(5, ClipContent(text=f"v{i}"))
    assert st.db.execute("SELECT COUNT(*) FROM slot_history WHERE number=5").fetchone()[0] == 10


def test_snippet_reorder(st):
    ids = [st.save_snippet(Snippet(id=None, title=t, text=t)) for t in ("a", "b", "c")]
    assert [s.title for s in st.list_snippets()] == ["a", "b", "c"]
    st.reorder_snippets([ids[2], ids[0], ids[1]])
    assert [s.title for s in st.list_snippets()] == ["c", "a", "b"]


def test_capture_and_restore_raw_formats(qapp):
    from PySide6.QtCore import QByteArray, QMimeData
    from clipdesk.clipboard import capture_formats, read_mime, to_mime
    m = QMimeData()
    m.setText("A\tB")
    m.setHtml("<table><tr><td>A</td><td>B</td></tr></table>")
    m.setData(WIN_BIFF, QByteArray(b"BIFF"))
    m.setData(WIN_RTF, QByteArray(b"{\\rtf1}"))
    m.setData('application/x-qt-windows-mime;value="Link Source"', QByteArray(b"ole"))
    m.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"', QByteArray(b"1"))
    fm = capture_formats(m)
    assert set(fm) == {WIN_BIFF, WIN_RTF}
    c, _ = read_mime(m, 8 << 20)
    assert c.kind == "html" and c.formats == fm
    back = to_mime(c)
    assert bytes(back.data(WIN_BIFF)) == b"BIFF" and back.hasHtml() and back.text() == "A\tB"
    plain = to_mime(c, plain=True)
    assert not plain.hasHtml() and plain.data(WIN_BIFF).isEmpty()


def test_embed_local_images(tmp_path):
    from PySide6.QtCore import QUrl
    from clipdesk.clipboard import embed_local_images
    img = tmp_path / "clip_image001.png"
    img.write_bytes(PNG_1PX)
    fake = tmp_path / "secret.txt"
    fake.write_text("parola")
    url = QUrl.fromLocalFile(str(img)).toString()
    html = (f'<p><img width=1 src="{url}"> <img src="{QUrl.fromLocalFile(str(fake)).toString()}">'
            f' <img src="https://example.org/x.png"></p>')
    out = embed_local_images(html)
    assert "data:image/png;base64," + base64.b64encode(PNG_1PX).decode() in out
    assert "secret.txt" in out and "parola" not in out        # görsel olmayan dosya okunmaz / gömülmez
    assert "https://example.org/x.png" in out


def test_email_html_inline_and_tables(qapp):
    from clipdesk.richtext import html_to_email_html
    out = html_to_email_html('<p><b>Kalın</b> <a href="https://x.org">bağ</a></p>'
                             '<table border=1 width=300><tr><td bgcolor="#ffff00" valign="middle" align="center" '
                             'width=100>A</td><td>B</td></tr></table>')
    frag = out.split("<!--StartFragment-->")[1].split("<!--EndFragment-->")[0]
    assert "<style" not in out
    assert 'class="MsoNormal"' in frag and "font-weight:bold" in frag and 'href="https://x.org"' in frag
    assert 'bgcolor="#ffff00"' in frag and 'valign="middle"' in frag and 'align="center"' in frag
    assert 'width="100"' in frag and frag.endswith("</table>")
    long = "x" * 6000
    assert long in html_to_email_html(f"<p>{long}</p>")      # uzun metin kesilmez


def test_snippet_content_placeholders_and_formats(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "c"))
    import clipdesk.app as appmod
    ctl = appmod.Controller.__new__(appmod.Controller)        # yalnız saf yöntemi sına
    monkeypatch.setattr(ctl, "clipboard_text", lambda: "<pano>", raising=False)
    fm = {WIN_RTF: b"{\\rtf1}"}
    c = appmod.Controller.snippet_content(ctl, Snippet(id=1, text="Sabit", html="<b>Sabit</b>", formats=fm))
    assert c.kind == "html" and c.formats == fm
    c = appmod.Controller.snippet_content(ctl, Snippet(id=1, text="Sayın {?Ad} {pano}",
                                                       html="<b>Sayın {?Ad} {pano}</b>", formats=fm),
                                          {"Ad": "A&B"})
    assert c.text == "Sayın A&B <pano>" and "A&amp;B &lt;pano&gt;" in c.html and c.formats == {}


def test_new_note_not_hidden_behind_panel(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "n"))
    from clipdesk.settings import Settings
    s = Settings()
    s.show_welcome = False
    s.save()
    import clipdesk.app as appmod
    ctl = appmod.Controller(qapp)
    monkeypatch.setattr(ctl, "toast", lambda *a, **k: None)
    try:
        ctl.show_panel("notes")
        ctl.new_note()
        win = list(ctl.note_windows.values())[0]
        assert win.isVisible()
        assert not ctl.panel.isVisible() or not ctl.panel.frameGeometry().intersects(win.frameGeometry())
        for w in list(ctl.note_windows.values()):
            w.close()
    finally:
        ctl.shutdown()
        for t in (ctl._maint, ctl._reminders, ctl._update_timer, getattr(ctl.watcher, "_timer", None)):
            if t is not None:
                t.stop()
        ctl.toaster.close()
        qapp.processEvents()
