"""2.6.5: macOS'ta listede tek tık açar (yapıştırıp paneli kapatmaz); Excel sınıf renkleri içe aktarmada korunur."""
import json
import sys

import pytest
from PySide6.QtCore import Qt

from clipdesk.security import sanitize_html
from clipdesk.settings import Settings


def test_excel_class_colours_are_inlined_and_unsafe_parts_dropped():
    h = ("<html><head><style><!--td {font-family:Arial;}\n.xl65 {color:white; font-weight:700; "
         "background:#1F4E78; background-image:url(x);}--></style></head><body><table><tr>"
         "<td class=xl65 onclick=x>BAŞLIK</td><td bgcolor=#FFF2CC>2</td></tr></table>"
         "<script>alert(1)</script></body></html>")
    out = sanitize_html(h)
    assert "background:#1F4E78" in out and "color:white" in out and 'bgcolor="#FFF2CC"' in out
    assert "url(" not in out and "onclick" not in out and "script" not in out and "class" not in out


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS geçişi")
def test_mac_migration_turns_off_single_click_paste(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"settings_version": 2, "snippet_single_click_paste": True}), encoding="utf-8")
    s = Settings.load(path)
    assert s.snippet_single_click_paste is False and s.settings_version == 3


def test_double_click_pastes_and_single_click_only_opens_in_edit_mode(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "c"))
    s = Settings()
    s.show_welcome = False
    s.selection_bubble_enabled = False
    s.middle_click_menu_enabled = False
    s.snippet_single_click_paste = False
    s.save()
    import clipdesk.app as appmod
    from clipdesk.models import Snippet
    c = appmod.Controller(qapp)
    try:
        pasted = []
        monkeypatch.setattr(c, "paste_snippet", lambda snip, from_live=False: pasted.append(snip.title))
        c.storage.save_snippet(Snippet(id=None, title="A", text="a"))
        c.storage.save_snippet(Snippet(id=None, title="B", text="b"))
        c.show_panel("snippets")
        page = c.panel.pages["snippets"]
        page.reload()
        item = page.list.item(1)
        page.list.itemClicked.emit(item)
        assert pasted == []                             # tek tık: yalnız açar
        page.list.itemDoubleClicked.emit(item)
        assert pasted == [item.data(Qt.UserRole).title]
        page.btn_mode.click()                           # kalem düğmesi kapatılınca tek tık yapıştırır, kalıcı
        assert c.settings.snippet_single_click_paste is True
    finally:
        c.shutdown()
        for t in (c._maint, c._reminders, c._update_timer):
            t.stop()
        c.toaster.close()
