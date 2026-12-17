"""2.3: geçmiş yok, sınırsız pano, güvenli kaydetme, notlar masaüstünde kalır, tepsiden güncelleme."""
import hashlib

import pytest

from clipdesk import updates
from clipdesk.models import ClipContent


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
    for w in list(c.note_windows.values()):
        w.close()
    c.shutdown()
    for t in (c._maint, c._reminders, c._update_timer):
        if t is not None:
            t.stop()
    c.toaster.close()
    qapp.processEvents()


def test_clipboard_is_never_recorded(ctl, qapp):
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.clipboard().setText("kullanıcı: ali  parola: Gizli-123")
    qapp.processEvents()
    assert not hasattr(ctl, "_on_capture") and not hasattr(ctl.watcher, "captured")
    assert all(sl.content.is_empty() for sl in ctl.storage.list_slots())
    assert not hasattr(ctl.storage, "list_clips")


def test_password_manager_content_is_refused(ctl, monkeypatch):
    from PySide6.QtCore import QByteArray, QMimeData
    from PySide6.QtGui import QGuiApplication
    m = QMimeData()
    m.setText("Gizli-123")
    m.setData("org.nspasteboard.ConcealedType", QByteArray(b""))
    QGuiApplication.clipboard().setMimeData(m)
    assert ctl._clipboard_is_concealed()
    assert ctl.current_clipboard_content() is None
    assert any("Parola yöneticisinden" in t for t in ctl.toasts)


def test_sensitive_content_needs_confirmation(ctl, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self.text()) or QMessageBox.No)
    assert not ctl.confirm_sensitive_save(ClipContent(text="Kart 4111 1111 1111 1111"))
    assert asked and "kart numarası" in asked[0]
    assert ctl.confirm_sensitive_save(ClipContent(text="Toplantı saat 14:00"))
    assert len(asked) == 1


def test_hotkey_digit_follows_assigned_slot(ctl, monkeypatch):
    pasted = []
    monkeypatch.setattr(ctl, "paste_content", lambda c, **kw: pasted.append(c.text))
    n = ctl.storage.add_slot()
    ctl.storage.set_slot(n, ClipContent(text="onuncu"))
    ctl.storage.set_slot_hotkey(n, 1)
    ctl.paste_slot_hotkey(1)
    assert pasted == ["onuncu"]
    ctl.storage.set_slot_hotkey(n, 0)
    ctl.paste_slot_hotkey(1)
    assert pasted == ["onuncu"] and any("atanmamış" in t for t in ctl.toasts)


def test_slots_page_add_and_assign(ctl, qapp):
    ctl.show_panel("slots")
    page = ctl.panel.pages["slots"]
    page.add_slot()
    assert 10 in page.cards
    card = page.cards[10]
    card.keys.setCurrentIndex(card.keys.findData(4))
    card._hotkey_chosen(0)
    assert ctl.storage.slot_for_hotkey(4) == 10 and ctl.storage.get_slot(4).hotkey == 0
    assert "10 pano" in page.count.text()
    assert ctl.panel.nav_buttons["tools"].property("full_text") == "Yazım Aracı"


def test_desktop_notes_stay_when_app_deactivates(ctl, qapp):
    from PySide6.QtCore import Qt
    ctl.new_note(body="kalmalı")
    win = list(ctl.note_windows.values())[0]
    assert win.testAttribute(Qt.WA_MacAlwaysShowToolWindow)
    ctl.show_panel()
    ctl.panel.hide_panel()                               # Esc / ✕
    assert win.isVisible()


def test_update_download_is_verified(tmp_path, monkeypatch):
    data = b"kurulum-dosyasi"
    good = hashlib.sha256(data).hexdigest()
    base = "https://github.com/sertacsipka/clipdesk/releases/download/v9.9.9/"
    info = {"version": "9.9.9", "url": "u", "assets": {
        "ClipDesk-9.9.9-Windows-Kurulum.exe": base + "ClipDesk-9.9.9-Windows-Kurulum.exe",
        "ClipDesk-9.9.9-macOS.dmg": base + "ClipDesk-9.9.9-macOS.dmg",
        "SHA256SUMS.txt": base + "SHA256SUMS.txt"}}
    name = updates.installer_name(info["assets"])
    sums = {"value": f"{good}  {name}\n"}
    monkeypatch.setattr(updates, "_get", lambda url, limit, accept="": sums["value"].encode() if url.endswith(".txt")
                        else data)
    path = updates.download_installer(info, tmp_path)
    assert path.read_bytes() == data and path.name == name
    sums["value"] = f"{'0' * 64}  {name}\n"
    path.unlink()
    with pytest.raises(ValueError):
        updates.download_installer(info, tmp_path)
    assert not path.exists()                              # doğrulanmayan dosya diske yazılmaz


def test_release_assets_limited_to_repo(monkeypatch):
    import json
    payload = {"tag_name": "v3.0.0", "html_url": "https://evil.example/x", "assets": [
        {"name": "ClipDesk-3.0.0-macOS.dmg", "browser_download_url": "https://evil.example/x.dmg"},
        {"name": "SHA256SUMS.txt",
         "browser_download_url": "https://github.com/sertacsipka/clipdesk/releases/download/v3.0.0/SHA256SUMS.txt"}]}
    monkeypatch.setattr(updates, "_get", lambda *a, **k: json.dumps(payload).encode())
    info = updates.release_info("sertacsipka/clipdesk")
    assert list(info["assets"]) == ["SHA256SUMS.txt"]
    assert info["url"] == "https://github.com/sertacsipka/clipdesk/releases/latest"


def test_tray_update_item(ctl, monkeypatch):
    assert "Güncellemeleri denetle" in ctl.act_update.text()
    ctl._update_info = {"version": "9.9.9", "url": "u", "assets": {}}
    ctl._update_tray_update_item()
    assert "9.9.9" in ctl.act_update.text()
    called = []
    monkeypatch.setattr(ctl, "install_update", lambda: called.append(1))
    ctl.update_action()
    assert called == [1]


def test_snippet_single_click_pastes_formatted_text_into_active_app(ctl, monkeypatch):
    """E-posta yazarken hazır metne tek tık: Ctrl+C/V gerekmeden biçimiyle birlikte yapıştırılır."""
    from clipdesk.models import Snippet
    ctl.storage.save_snippet(Snippet(id=None, title="İmza", text="Saygılarımla\nAd Soyad",
                                     html="<p><b>Saygılarımla</b><br>Ad Soyad</p>"))
    sent = []
    monkeypatch.setattr(ctl.platform, "send_paste", lambda: sent.append("paste") or True)
    monkeypatch.setattr(ctl.platform, "modifiers_down", lambda: False)
    ctl.settings.snippet_single_click_paste = True        # Windows varsayılanı (macOS'ta tek tık açar)
    ctl.show_panel("snippets")
    page = ctl.panel.pages["snippets"]
    ctl.signals.snippets_changed.emit()
    assert not page.btn_mode.isChecked()                 # tek tık yapıştırır kipi
    from PySide6.QtGui import QGuiApplication
    page._item_clicked(page.list.item(0))
    from PySide6.QtCore import QElapsedTimer
    from PySide6.QtWidgets import QApplication
    t = QElapsedTimer()
    t.start()
    while not sent and t.elapsed() < 2000:
        QApplication.processEvents()
    assert sent == ["paste"]
    mime = QGuiApplication.clipboard().mimeData()
    assert "Saygılarımla" in mime.text() and "<b>Saygılarımla</b>" in mime.html()


def test_empty_notes_are_not_restored_or_kept(ctl, qapp):
    import time as _t
    from clipdesk.models import Note
    st = ctl.storage
    empty_open = st.save_note(Note(id=None, is_open=True))
    alarm_only = st.save_note(Note(id=None, remind_at=_t.time() + 3600))
    real_open = st.save_note(Note(id=None, title="Dolu", is_open=True))
    assert st.purge_empty_notes() == 1
    assert st.get_note(empty_open) is None and st.get_note(alarm_only) and st.get_note(real_open)
    ctl.new_note()                                   # yazmadan kapatılan yeni not iz bırakmaz
    nid = next(iter(ctl.note_windows))
    ctl.note_windows[nid].close()
    qapp.processEvents()
    assert st.get_note(nid) is None
    ctl.open_note(real_open)
    ctl.note_windows[real_open].close()
    assert st.get_note(real_open) is not None and not st.get_note(real_open).is_open


def test_note_is_edited_in_app_and_desktop_only_on_request(ctl, qapp):
    from clipdesk.models import Note
    ctl.show_panel("notes")
    page = ctl.panel.pages["notes"]
    nid = ctl.storage.save_note(Note(id=None, title="Toplantı", body="gündem"))
    page.reload()
    card = next(c for i in range(page.board.count()) if page.board.itemAt(i).widget()
                for c in page.board.itemAt(i).widget().cards if c.note.id == nid)
    card.clicked.emit(nid)                                  # tek tık: uygulama içinde düzenle
    ed = page.editor
    assert ed.isVisible() and ed.note_id == nid and not ctl.note_windows
    ed.body.setPlainText("gündem: bütçe")
    ed.has_date.setChecked(True)
    from PySide6.QtCore import QDate
    ed.date.setDate(QDate(2027, 1, 15))
    ed.save()
    n = ctl.storage.get_note(nid)
    assert n.body == "gündem: bütçe" and __import__("time").localtime(n.due_at)[:3] == (2027, 1, 15)
    ed._quick_alarm("+1 saat")
    assert ctl.storage.get_note(nid).remind_at > 0
    card2 = next(c for i in range(page.board.count()) if page.board.itemAt(i).widget()
                 for c in page.board.itemAt(i).widget().cards if c.note.id == nid)
    card2.double_clicked.emit(nid)                          # çift tık: masaüstünde göster
    assert nid in ctl.note_windows
    ed.close_editor()
    assert not ed.isVisible()


def test_new_note_from_board_opens_editor_and_empty_is_discarded(ctl):
    ctl.show_panel("notes")
    page = ctl.panel.pages["notes"]
    before = len(ctl.storage.list_notes())
    page.add_note(0)
    assert page.editor.isVisible() and len(ctl.storage.list_notes()) == before + 1
    page.editor.close_editor()                              # hiçbir şey yazılmadı
    assert len(ctl.storage.list_notes()) == before


def test_font_picker_lists_email_safe_fonts_first(qapp):
    from PySide6.QtGui import QFontDatabase
    from clipdesk.ui.rich_editor import EMAIL_SAFE_FONTS, FontPicker
    fp = FontPicker("Arial")
    installed = {f.casefold() for f in QFontDatabase.families()}
    safe = [n for n in EMAIL_SAFE_FONTS if n.casefold() in installed]
    assert [fp.itemData(i) for i in range(len(safe))] == safe
    assert not fp.isEditable() and fp.count() >= len(safe)
    if not safe:          # ekransız CI makinesinde (Windows) sistem yazı tipi görünmeyebilir
        return
    got = []
    fp.family_chosen.connect(got.append)
    fp.activated.emit(0)
    assert got == [safe[0]]
