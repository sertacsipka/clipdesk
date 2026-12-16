"""Bağlantı arıtma, hazır metin aktarımı, hassas pano temizleme, görsel yazısı, sürüm denetimi."""
import json

import pytest

from clipdesk import actions, updates
from clipdesk.models import Snippet


def test_snippets_json_roundtrip_and_validation():
    raw = actions.snippets_to_json([Snippet(id=1, title="İmza", text="Saygılarımla", abbreviation="/imza",
                                            tags="#imza bağış")])
    items = actions.snippets_from_json(raw)
    assert items == [{"title": "İmza", "text": "Saygılarımla", "abbreviation": "/imza", "tags": "#imza #bağış"}]
    legacy = json.dumps({"items": [{"title": "A", "text": "x", "folder": "Bağış İşleri"}]})   # eski klasörlü dosya
    assert actions.snippets_from_json(legacy)[0]["tags"] == "#Bağış-İşleri"
    bad = json.dumps({"items": [{"title": 1, "text": "x"}, {"text": ""}, {"text": "ok", "abbreviation": "bo şluk"}, "x"]})
    assert actions.snippets_from_json(bad) == [{"title": "", "text": "ok", "abbreviation": "", "tags": ""}]
    with pytest.raises(ValueError):
        actions.snippets_from_json("[]")


def test_version_compare():
    assert updates.is_newer("2.1.0", "2.0.0") and updates.is_newer("v2.0.10", "2.0.9")
    assert not updates.is_newer("2.0.0", "2.0.0") and not updates.is_newer("1.9", "2.0.0")
    with pytest.raises(ValueError):
        updates.latest_release("../../etc")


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
    yield c
    c.shutdown()
    for t in (c._maint, c._reminders, c._update_timer, getattr(c.watcher, "_timer", None)):
        if t is not None:
            t.stop()
    c.toaster.close()
    qapp.processEvents()


def wait(qapp, ms):
    from PySide6.QtCore import QElapsedTimer
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        qapp.processEvents()
