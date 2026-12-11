"""Arayüzün çökmeden kurulduğunu ve temel akışların çalıştığını denetler (ekransız)."""
from clipdesk.models import ClipContent


def test_controller_and_panel(qapp, monkeypatch):
    from clipdesk.settings import Settings
    s = Settings()
    s.show_welcome = False
    s.save()
    import clipdesk.app as appmod
    ctl = appmod.Controller(qapp)
    try:
        ctl.storage.add_clip(ClipContent(text="deneme metni"))
        ctl.signals.history_changed.emit()
        ctl.show_panel()
        for key in ("history", "slots", "snippets", "notes", "tools", "settings"):
            ctl.panel.show_page(key)
        hp = ctl.panel.pages["history"]
        assert hp.model.rowCount() >= 1
        hp.set_query("deneme")
        assert hp.model.rowCount() == 1
        # yuva atama
        hp.view.setCurrentIndex(hp.model.index(0))
        hp.assign_slot(5)
        assert ctl.storage.get_slot(5).content.text == "deneme metni"
        # kendi pano yazımımız geçmişe düşmemeli
        before = len(ctl.storage.list_clips())
        ctl.copy_content(ClipContent(text="kendi yazdığımız"))
        qapp.processEvents()
        ctl.watcher._poll() if hasattr(ctl.watcher, "_timer") else None
        assert len(ctl.storage.list_clips()) == before
        # not aç/kapat
        ctl.new_note(body="not gövdesi")
        assert ctl.note_windows
        for w in list(ctl.note_windows.values()):
            w.close()
        # araçlar sayfası yazım önerisi
        tp = ctl.panel.pages["tools"]
        tp.set_text("herkez geldi")
        assert tp.issues.count() >= 1
        tp.apply(lambda t: t.upper())
        assert tp.input.toPlainText() == "HERKEZ GELDI"
    finally:
        ctl.platform.unregister_all()
        ctl.storage.close()
