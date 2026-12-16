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
        ctl.show_panel()
        for key in ("slots", "snippets", "notes", "tools", "settings"):
            ctl.panel.show_page(key)
        assert "history" not in ctl.panel.pages
        ctl.storage.set_slot(5, ClipContent(text="deneme metni"))
        ctl.signals.slots_changed.emit()
        sp = ctl.panel.pages["slots"]
        sp.set_query("deneme")
        assert [c.number for c in sp.cards.values() if not c.isHidden()] == [5]
        # pano izlenmez: kopyalanan hiçbir şey kendiliğinden kaydedilmez
        ctl.copy_content(ClipContent(text="kendi yazdığımız"))
        qapp.processEvents()
        assert all(sl.content.text != "kendi yazdığımız" for sl in ctl.storage.list_slots())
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
