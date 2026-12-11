"""Geliştirme turu: yazım sözlüğü, çeviri, kayıt dışı uygulamalar, sıralı yapıştırma, yedek, hatırlatıcı."""
import json
import sqlite3
import sys
import time
from datetime import datetime

import pytest

from clipdesk import actions, backup, security
from clipdesk.models import ClipContent, Note
from clipdesk.settings import Settings
from clipdesk.storage import Storage


# ------------------------------------------------------------------ ayarlar ve geçiş
def test_mac_panel_hotkey_migration(tmp_path, monkeypatch):
    import clipdesk.settings as st
    monkeypatch.setattr(st, "IS_MAC", True)
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"hotkeys": {"panel": "Ctrl+Shift+V"}}), encoding="utf-8")
    s = Settings.load(p)
    assert s.hotkeys["panel"] != "Ctrl+Shift+V" and s.settings_version == st.SETTINGS_VERSION
    # kullanıcının kendi seçtiği kısayola dokunulmaz
    p.write_text(json.dumps({"hotkeys": {"panel": "Ctrl+Alt+P"}}), encoding="utf-8")
    assert Settings.load(p).hotkeys["panel"] == "Ctrl+Alt+P"


def test_app_matching_is_partial_and_case_insensitive():
    pats = security.normalize_apps(["1Password", "KeePass", "ab"])
    assert security.app_matches("1Password 7", pats)
    assert security.app_matches("KeePassXC.exe", pats)
    assert not security.app_matches("Notes", pats)
    assert not security.app_matches("", pats)
    assert "ab" not in pats        # çok kısa adlar her şeyle eşleşmesin


# ------------------------------------------------------------------ veri katmanı
def test_kind_filter(tmp_path):
    st = Storage(tmp_path / "d.db", tmp_path / "img")
    st.add_clip(ClipContent(kind="text", text="a"))
    st.add_clip(ClipContent(kind="html", text="b", html="<b>b</b>"))
    st.add_clip(ClipContent(kind="files", files=["/x"], text="/x"))
    pid = st.add_clip(ClipContent(kind="text", text="c"))
    st.set_pinned(pid, True)
    assert len(st.list_clips(kind="text")) == 3
    assert len(st.list_clips(kind="files")) == 1
    assert [c.content.text for c in st.list_clips(kind="pinned")] == ["c"]
    with pytest.raises(KeyError):
        st.list_clips(kind="1=1; DROP TABLE clips")
    st.close()


def test_schema_upgrade_from_v1(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
          color TEXT NOT NULL DEFAULT 'sun', x INTEGER NOT NULL DEFAULT -1, y INTEGER NOT NULL DEFAULT -1,
          w INTEGER NOT NULL DEFAULT 300, h INTEGER NOT NULL DEFAULT 300, on_top INTEGER NOT NULL DEFAULT 0,
          is_open INTEGER NOT NULL DEFAULT 0, remind_at REAL NOT NULL DEFAULT 0, reminded INTEGER NOT NULL DEFAULT 0,
          archived INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
        INSERT INTO notes (title, created_at, updated_at) VALUES ('eski not', 1, 1);
        PRAGMA user_version=1;""")
    con.close()
    st = Storage(db, tmp_path / "img")
    n = st.list_notes()[0]
    assert n.title == "eski not" and n.repeat == ""
    n.repeat = "weekly"
    st.save_note(n)
    assert st.get_note(n.id).repeat == "weekly"
    st.close()


# ------------------------------------------------------------------ alanlar ve tekrar
def test_fields():
    assert actions.find_fields("Sayın {?Ad} {?Soyad}, {?Ad}") == ["Ad", "Soyad"]
    assert actions.fill_fields("Sayın {?Ad}!", {"Ad": "Ayşe"}) == "Sayın Ayşe!"
    assert actions.find_fields("{tarih} {pano}") == []


def test_next_occurrence():
    t = datetime(2026, 3, 10, 9, 0).timestamp()
    assert datetime.fromtimestamp(actions.next_occurrence(t, "daily", t)).day == 11
    assert datetime.fromtimestamp(actions.next_occurrence(t, "weekly", t)).day == 17
    nxt = datetime.fromtimestamp(actions.next_occurrence(datetime(2026, 1, 31, 9).timestamp(), "monthly",
                                                         datetime(2026, 2, 1).timestamp()))
    assert (nxt.month, nxt.day) == (2, 28)
    assert actions.next_occurrence(t, "", t) == 0.0
    # uzun süre kapalı kaldıysa geçmiş tekrarları atlayıp ilk gelecek zamana gider
    assert actions.next_occurrence(t, "daily", t + 10 * 86400 + 5) > t + 10 * 86400


# ------------------------------------------------------------------ şifreli yedek
@pytest.fixture
def filled(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "data"))
    from clipdesk import paths
    st = Storage(paths.db_path(), paths.images_dir())
    st.add_clip(ClipContent(text="yedeklenecek metin"))
    name = st.save_image(b"\x89PNGsahte")
    st.set_slot(2, ClipContent(kind="image", image_path=name, text="Görsel"))
    st.save_note(Note(id=None, title="Not başlığı", body="gizli not"))
    Settings().save()
    yield st, tmp_path
    st.close()


def test_backup_roundtrip(filled):
    st, tmp = filled
    from clipdesk import paths
    target = tmp / "y.clipdesk"
    backup.create_backup(st, target, "çok-gizli-parola")
    raw = target.read_bytes()
    assert raw.startswith(backup.MAGIC)
    assert b"yedeklenecek" not in raw and b"gizli not" not in raw    # şifreli
    st.delete_clip(st.list_clips()[0].id)
    st.close()
    backup.restore_backup(target, "çok-gizli-parola", paths.data_dir())
    st2 = Storage(paths.db_path(), paths.images_dir())
    assert st2.list_clips()[0].content.text == "yedeklenecek metin"
    assert st2.list_notes()[0].body == "gizli not"
    assert st2.image_file(st2.get_slot(2).content.image_path)
    st2.close()


def test_backup_wrong_password_and_tamper(filled):
    st, tmp = filled
    target = tmp / "y.clipdesk"
    backup.create_backup(st, target, "dogru-parola")
    with pytest.raises(backup.BackupError):
        backup.read_backup(target, "yanlis-parola")
    data = bytearray(target.read_bytes())
    data[-5] ^= 0x01
    target.write_bytes(bytes(data))
    with pytest.raises(backup.BackupError):
        backup.read_backup(target, "dogru-parola")
    with pytest.raises(backup.BackupError):
        backup.create_backup(st, tmp / "k.clipdesk", "kisa")


def test_backup_rejects_unexpected_paths(tmp_path):
    import io
    import os
    import zipfile
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("clipdesk.db", b"x")
        zf.writestr("../../evil.sh", b"rm -rf /")
    salt, nonce = os.urandom(16), os.urandom(12)
    blob = backup.MAGIC + salt + nonce + AESGCM(backup._derive("parola123", salt)).encrypt(nonce, buf.getvalue(), backup.MAGIC)
    p = tmp_path / "kotu.clipdesk"
    p.write_bytes(blob)
    with pytest.raises(backup.BackupError):
        backup.read_backup(p, "parola123")


# ------------------------------------------------------------------ sistem sözlüğü ve cihaz içi çeviri (macOS)
@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_mac_system_spellchecker():
    from clipdesk import spell, turkish
    sp = spell.get_speller()
    if sp is None:
        pytest.skip("Türkçe sözlük yok")
    assert sp.is_correct("gönüllü") and not sp.is_correct("bilgisayr")
    issues = turkish.check_text("Bugün bilgisayr başındaydım. NPSP ve iPhone.")
    spell_issues = [i for i in issues if i.kind == "spell"]
    assert len(spell_issues) == 1 and "bilgisayar" in spell_issues[0].alternatives
    # sözlük önerileri kendiliğinden uygulanmaz
    assert "bilgisayr" in turkish.fix_text("Bugün bilgisayr başındaydım.")


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_mac_local_translation():
    from clipdesk import translate
    if not translate.local_available():
        pytest.skip("cihaz içi çeviri yardımcısı derlenmemiş ya da macOS < 26")
    try:
        text, src = translate.translate_local("Merhaba dünya", "en")
    except translate.TranslateError as exc:
        pytest.skip(f"dil paketi yok: {exc}")
    assert "hello" in text.lower() and src == "tr"
    with pytest.raises(translate.TranslateError):
        translate.translate_local("x", "en; rm -rf /")


# ------------------------------------------------------------------ denetleyici akışları
@pytest.fixture
def ctl(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "ctl"))
    s = Settings()
    s.show_welcome = False
    s.save()
    import clipdesk.app as appmod
    c = appmod.Controller(qapp)
    c.toasts = []
    c.pasted = []
    monkeypatch.setattr(c, "toast", lambda msg, kind="info", msec=0: c.toasts.append(msg))
    monkeypatch.setattr(c, "paste_content", lambda content, **kw: c.pasted.append((content.text, kw)))
    yield c
    c.shutdown()
    for t in (c._maint, c._reminders, getattr(c.watcher, "_timer", None)):
        if t is not None:
            t.stop()
    c.watcher.captured.disconnect()
    c.toaster.close()
    qapp.processEvents()


def test_paste_queue(ctl):
    ctl.paste_next()
    assert "boş" in ctl.toasts[-1]
    ctl.start_paste_queue([ClipContent(text="bir"), ClipContent(text="iki"), ClipContent(text="")])
    ctl.paste_next()
    ctl.paste_next()
    assert [p[0] for p in ctl.pasted] == ["bir", "iki"]
    assert "bitti" in ctl.toasts[-1]


def test_paste_plain_hotkey(ctl, monkeypatch):
    monkeypatch.setattr(ctl, "clipboard_text", lambda: "biçimli metin")
    ctl.paste_plain_clipboard()
    text, kw = ctl.pasted[-1]
    assert text == "biçimli metin" and kw.get("plain") is True and kw.get("refocus") is False


def test_history_excluded_app_is_not_recorded(ctl, monkeypatch):
    from PySide6.QtCore import QMimeData
    monkeypatch.setattr(ctl.platform, "frontmost_app_name", lambda: "1Password 8")
    mime = QMimeData()
    mime.setText("parola-gibi-bir-sey")
    monkeypatch.setattr(ctl.watcher.cb, "mimeData", lambda *a: mime)
    ctl.watcher._suppress_until = 0
    captured = []
    ctl.watcher.captured.connect(lambda *a: captured.append(a))
    ctl.watcher._on_changed()
    assert captured == []
    monkeypatch.setattr(ctl.platform, "frontmost_app_name", lambda: "Notes")
    ctl.watcher._on_changed()
    assert len(captured) == 1


def test_repeating_reminder_reschedules(ctl, monkeypatch):
    monkeypatch.setattr(ctl, "open_note", lambda nid: None)
    past = time.time() - 60
    nid = ctl.storage.save_note(Note(id=None, title="Haftalık", remind_at=past, repeat="weekly"))
    once = ctl.storage.save_note(Note(id=None, title="Bir kez", remind_at=past))
    ctl._check_reminders()
    weekly = ctl.storage.get_note(nid)
    assert not weekly.reminded and weekly.remind_at > time.time() + 6 * 86400
    assert ctl.storage.get_note(once).reminded


def test_translation_mode_falls_back_to_google_consent(ctl, monkeypatch):
    from clipdesk import translate
    monkeypatch.setattr(translate, "local_available", lambda: False)
    ctl.settings.translate_enabled = False
    assert ctl.translation_mode() == "google" and not ctl.can_translate()
    monkeypatch.setattr(translate, "local_available", lambda: True)
    ctl.settings.translate_engine = "local"
    assert ctl.translation_mode() == "local" and ctl.can_translate()
