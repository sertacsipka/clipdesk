"""Bağlantı arıtma, hazır metin aktarımı, hassas pano temizleme, görsel yazısı, sürüm denetimi."""
import json
import time

import pytest

from clipdesk import actions, updates
from clipdesk.models import ClipContent, Snippet


def test_clean_url():
    c = actions.clean_url
    assert c("https://example.org/a?utm_source=x&id=5&fbclid=abc#top") == "https://example.org/a?id=5#top"
    assert c("https://youtu.be/xyz?si=AAA&t=10") == "https://youtu.be/xyz?t=10"
    assert c("https://example.org/a?si=keep") is None          # yalnızca YouTube'da "si" izleme parametresidir
    assert c("https://example.org/a?id=5") is None
    assert c("iki kelime https://x.org/?utm_a=1") is None       # yalnızca tek başına bağlantı
    assert c("javascript:alert(1)?utm_x=1") is None


def test_snippets_json_roundtrip_and_validation():
    raw = actions.snippets_to_json([Snippet(id=1, title="İmza", text="Saygılarımla", abbreviation="/imza")])
    items = actions.snippets_from_json(raw)
    assert items == [{"title": "İmza", "text": "Saygılarımla", "abbreviation": "/imza", "folder": ""}]
    bad = json.dumps({"items": [{"title": 1, "text": "x"}, {"text": ""}, {"text": "ok", "abbreviation": "bo şluk"}, "x"]})
    assert actions.snippets_from_json(bad) == [{"title": "", "text": "ok", "abbreviation": "", "folder": ""}]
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
    c.watcher.captured.disconnect()
    c.toaster.close()
    qapp.processEvents()


def wait(qapp, ms):
    from PySide6.QtCore import QElapsedTimer
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        qapp.processEvents()


def test_capture_cleans_tracking_url(ctl):
    ctl._on_capture(ClipContent(text="https://example.org/p?utm_campaign=x&id=7"), b"", "Safari")
    assert ctl.storage.list_clips()[0].content.text == "https://example.org/p?id=7"
    assert any("izleme" in m for m in ctl.toasts)
    ctl.settings.clean_tracking_urls = False
    ctl._on_capture(ClipContent(text="https://example.org/q?utm_campaign=y"), b"", "Safari")
    assert ctl.storage.list_clips()[0].content.text.endswith("utm_campaign=y")


def test_sensitive_clipboard_is_cleared(ctl, qapp, monkeypatch):
    from PySide6.QtCore import QMimeData
    from PySide6.QtGui import QGuiApplication
    m = QMimeData()
    m.setText("4111 1111 1111 1111")
    QGuiApplication.clipboard().setMimeData(m)
    ctl.settings.clear_sensitive_seconds = 1
    monkeypatch.setattr(ctl.watcher, "serial", lambda: 1)
    ctl._schedule_sensitive_clear()
    wait(qapp, 1300)
    assert not QGuiApplication.clipboard().text()
    assert any("silindi" in m for m in ctl.toasts)


def test_image_text_is_indexed(ctl, qapp, monkeypatch):
    monkeypatch.setattr(type(ctl.platform), "supports_ocr", True, raising=False)
    monkeypatch.setattr(ctl.platform, "ocr_image", lambda path: "fatura numarası 4417")
    name = ctl.storage.save_image(b"\x89PNG sahte")
    ctl.storage.add_clip(ClipContent(kind="image", image_path=name, text="Görsel"), digest="img1")
    ctl._index_next_image()
    deadline = time.time() + 5
    while time.time() < deadline and not ctl.storage.list_clips("4417"):
        wait(qapp, 50)
    assert len(ctl.storage.list_clips("fatura")) == 1
    assert not list((ctl.storage.image_dir.parent / "tmp").glob("*.png"))   # geçici kopya silindi
