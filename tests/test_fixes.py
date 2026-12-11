"""Düzeltilen kusurların testleri: not silme, çıkış temizliği, izin mesajı, tek seferlik izin istemi."""
import pytest
from PySide6.QtWidgets import QMessageBox

from clipdesk.models import ClipContent, Note


@pytest.fixture
def ctl(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path))
    from clipdesk.settings import Settings
    s = Settings()
    s.show_welcome = False
    s.save()
    import clipdesk.app as appmod
    c = appmod.Controller(qapp)
    c.toasts = []
    monkeypatch.setattr(c, "toast", lambda msg, kind="info", msec=0: c.toasts.append((msg, kind)))
    yield c
    # Testler aynı süreçte birden çok denetleyici kurduğu için öncekinin zamanlayıcılarını tamamen durdur.
    if not getattr(c, "_shut_down", False):
        c.shutdown()
    for timer in (c._maint, c._reminders, getattr(c.watcher, "_timer", None)):
        if timer is not None:
            timer.stop()
    c.watcher.captured.disconnect()
    c.toaster.close()
    qapp.processEvents()


def test_delete_note_closes_window_and_removes_row(ctl, monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.Yes)
    ctl.new_note(body="silinecek")
    nid = next(iter(ctl.note_windows))
    assert ctl.delete_note(nid)
    assert nid not in ctl.note_windows
    assert ctl.storage.get_note(nid) is None


def test_delete_note_can_be_cancelled(ctl, monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.No)
    nid = ctl.storage.save_note(Note(id=None, title="kalsın"))
    assert not ctl.delete_note(nid)
    assert ctl.storage.get_note(nid) is not None


def test_archive_and_restore(ctl):
    nid = ctl.storage.save_note(Note(id=None, title="a"))
    ctl.set_note_archived(nid, True)
    assert ctl.storage.get_note(nid).archived
    ctl.set_note_archived(nid, False)
    assert not ctl.storage.get_note(nid).archived


def test_shutdown_clears_history_and_is_idempotent(ctl):
    ctl.settings.clear_history_on_exit = True
    keep = ctl.storage.add_clip(ClipContent(text="sabit"))
    ctl.storage.set_pinned(keep, True)
    ctl.storage.add_clip(ClipContent(text="silinecek"))
    ctl.end_session_cleanup()                  # kapanış iptal edilirse uygulama çalışmaya devam edebilmeli
    assert [c.content.text for c in ctl.storage.list_clips()] == ["sabit"]
    ctl.shutdown()
    ctl.shutdown()                             # ikinci çağrı hata vermemeli
    assert ctl._shut_down


def test_about_to_quit_runs_shutdown(ctl, qapp):
    qapp.aboutToQuit.connect(ctl.shutdown)
    try:
        qapp.aboutToQuit.emit()
    finally:
        qapp.aboutToQuit.disconnect(ctl.shutdown)
    assert ctl._shut_down


def test_missing_permission_gives_permission_message(ctl, monkeypatch):
    monkeypatch.setattr(ctl.platform, "send_copy", lambda: False)
    monkeypatch.setattr(ctl.platform, "modifiers_down", lambda: False)
    ctl.storage.set_slot(1, ClipContent(text="eski"))
    results = []
    ctl.copy_selection(lambda content, backup, reason: results.append(reason))
    ctl.save_slot(1)
    from PySide6.QtCore import QCoreApplication, QElapsedTimer
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < 400:
        QCoreApplication.processEvents()
    assert results == ["permission"]
    assert any("izin" in m.lower() or "kopyalanamadı" in m for m, _ in ctl.toasts)
    assert not any("Önce bir metin seç" in m for m, _ in ctl.toasts)
    assert ctl.storage.get_slot(1).content.text == "eski"   # izin yokken yuva değişmemeli


def test_mac_permission_prompt_only_once(monkeypatch):
    import sys
    if sys.platform != "darwin":
        pytest.skip("macOS")
    from clipdesk.platform.macos import MacPlatform
    pf = MacPlatform()
    prompts = []

    def fake(prompt=False):
        if prompt:
            prompts.append(1)
        return False

    monkeypatch.setattr(pf, "accessibility_granted", fake)
    assert pf.send_paste() is False
    assert pf.send_paste() is False
    assert pf.send_copy() is False
    assert len(prompts) == 1
