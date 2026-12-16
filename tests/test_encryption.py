"""Diskte şifreleme: alanlar, görseller, arama, eski veriyi taşıma, yanlış anahtar, yedek."""
import os
import sys

import pytest

from clipdesk.models import ClipContent, Note, Snippet
from clipdesk.storage import Storage
from clipdesk.vault import Vault, VaultError

SECRET = "çok-gizli-pano-metni-12345"


def raw_db_bytes(path):
    data = path.read_bytes()
    for suffix in ("-wal",):
        p = path.with_name(path.name + suffix)
        if p.exists():
            data += p.read_bytes()
    return data


def test_vault_roundtrip_and_tamper():
    v = Vault(os.urandom(32))
    assert v.dec(v.enc("merhaba")) == "merhaba"
    assert v.enc("a") != v.enc("a")                 # her seferinde farklı nonce
    assert v.dec("eski düz metin") == "eski düz metin"
    tampered = v.enc("x")[:-2] + "AA"
    with pytest.raises(VaultError):
        v.dec(tampered)
    with pytest.raises(VaultError):
        Vault(os.urandom(32)).dec(v.enc("x"))
    assert v.dec_bytes(v.enc_bytes(b"\x89PNG")) == b"\x89PNG"


def test_fields_and_images_encrypted_at_rest(tmp_path):
    v = Vault(os.urandom(32))
    st = Storage(tmp_path / "e.db", tmp_path / "img", vault=v)
    st.set_slot(2, ClipContent(text=SECRET), "GizliUygulama")
    st.set_slot(1, ClipContent(text=SECRET + "-pano"), "Pano etiketi")
    st.save_snippet(Snippet(id=None, title="İmza", text=SECRET + "-imza", abbreviation="/imza"))
    st.save_note(Note(id=None, title="Not", body=SECRET + "-not"))
    name = st.save_image(b"\x89PNG gizli gorsel verisi")
    st.close()
    raw = raw_db_bytes(tmp_path / "e.db")
    for needle in (SECRET, "GizliUygulama", "Pano etiketi", "/imza", "gizli gorsel"):
        assert needle.encode() not in raw
    assert b"gizli gorsel" not in (tmp_path / "img" / name).read_bytes()
    st = Storage(tmp_path / "e.db", tmp_path / "img", vault=v)
    assert st.get_slot(2).content.text == SECRET and st.get_slot(2).label == "GizliUygulama"
    assert st.get_slot(1).label == "Pano etiketi"
    assert st.list_snippets()[0].abbreviation == "/imza"
    assert st.list_notes()[0].body.endswith("-not")
    assert st.image_bytes(name) == b"\x89PNG gizli gorsel verisi"
    st.close()


def test_existing_plaintext_is_migrated(tmp_path):
    st = Storage(tmp_path / "p.db", tmp_path / "img")              # şifresiz başla
    st.set_slot(4, ClipContent(text=SECRET))
    name = st.save_image(b"\x89PNG duz gorsel")
    st.close()
    assert SECRET.encode() in raw_db_bytes(tmp_path / "p.db")
    v = Vault(os.urandom(32))
    st = Storage(tmp_path / "p.db", tmp_path / "img", vault=v)      # anahtar gelince şifrelenir
    assert st.encrypted
    assert st.get_slot(4).content.text == SECRET
    st.close()
    assert SECRET.encode() not in raw_db_bytes(tmp_path / "p.db")   # VACUUM ile kalıntı da gitti
    assert b"duz gorsel" not in (tmp_path / "img" / name).read_bytes()


def test_wrong_or_missing_key_is_detected(tmp_path):
    v = Vault(os.urandom(32))
    Storage(tmp_path / "k.db", tmp_path / "img", vault=v).close()
    other = Storage(tmp_path / "k.db", tmp_path / "img", vault=Vault(os.urandom(32)))
    assert other.key_mismatch
    other.close()
    none = Storage(tmp_path / "k.db", tmp_path / "img", vault=None)
    assert none.key_mismatch
    none.close()


def test_encrypted_backup_carries_key(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "data"))
    from clipdesk import backup, paths, vault
    stored = {}
    monkeypatch.setattr(vault, "store_key", lambda k: stored.setdefault("key", k))
    v = Vault(os.urandom(32))
    st = Storage(paths.db_path(), paths.images_dir(), vault=v)
    st.set_slot(1, ClipContent(text=SECRET))
    target = tmp_path / "y.clipdesk"
    backup.create_backup(st, target, "yedek-parolasi")
    st.close()
    assert SECRET.encode() not in target.read_bytes() and v.key not in target.read_bytes()
    backup.restore_backup(target, "yedek-parolasi", paths.data_dir())
    assert stored["key"] == v.key
    st2 = Storage(paths.db_path(), paths.images_dir(), vault=Vault(stored["key"]))
    assert st2.get_slot(1).content.text == SECRET
    st2.close()


def test_backup_zip_bomb_rejected(tmp_path):
    import io
    import zipfile
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from clipdesk import backup
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("clipdesk.db", b"x")
        info = zipfile.ZipInfo("images/" + "a" * 32 + ".png")
        zf.writestr(info, b"\0" * (1024 * 1024))
    data = bytearray(buf.getvalue())
    blob_zip = zipfile.ZipFile(io.BytesIO(bytes(data)))
    blob_zip.close()
    monkey_limit = backup.MAX_UNPACKED
    backup.MAX_UNPACKED = 512 * 1024          # sınırı küçült: 1 MB'lık girdi reddedilmeli
    try:
        salt, nonce = os.urandom(16), os.urandom(12)
        blob = backup.MAGIC + salt + nonce + AESGCM(backup._derive("parola123", salt)).encrypt(
            nonce, bytes(data), backup.MAGIC)
        p = tmp_path / "bomba.clipdesk"
        p.write_bytes(blob)
        with pytest.raises(backup.BackupError):
            backup.read_backup(p, "parola123")
    finally:
        backup.MAX_UNPACKED = monkey_limit


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI")
def test_windows_dpapi_roundtrip():
    from clipdesk.vault import _dpapi
    key = os.urandom(32)
    protected = _dpapi(key, protect=True)
    assert protected != key and _dpapi(protected, protect=False) == key


def test_old_history_is_purged_on_upgrade(tmp_path):
    """Eski sürümlerin otomatik pano geçmişi (parola içerebilir) güncellemede iz bırakmadan silinir."""
    import sqlite3
    db, img = tmp_path / "old.db", tmp_path / "img"
    img.mkdir()
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE clips (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, text TEXT NOT NULL DEFAULT '',
          html TEXT NOT NULL DEFAULT '', image_path TEXT NOT NULL DEFAULT '', files_json TEXT NOT NULL DEFAULT '[]',
          source_app TEXT NOT NULL DEFAULT '', hash TEXT NOT NULL UNIQUE, pinned INTEGER NOT NULL DEFAULT 0,
          use_count INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, last_used_at REAL NOT NULL);
        CREATE TABLE slots (number INTEGER PRIMARY KEY CHECK (number BETWEEN 1 AND 9), kind TEXT NOT NULL DEFAULT 'text',
          text TEXT NOT NULL DEFAULT '', html TEXT NOT NULL DEFAULT '', image_path TEXT NOT NULL DEFAULT '',
          files_json TEXT NOT NULL DEFAULT '[]', label TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL DEFAULT 0);
        CREATE TABLE snippets (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT '',
          text TEXT NOT NULL DEFAULT '', abbreviation TEXT NOT NULL DEFAULT '', folder TEXT NOT NULL DEFAULT '',
          sort_order INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL);
        CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
          color TEXT NOT NULL DEFAULT 'sun', x INTEGER NOT NULL DEFAULT -1, y INTEGER NOT NULL DEFAULT -1,
          w INTEGER NOT NULL DEFAULT 300, h INTEGER NOT NULL DEFAULT 300, on_top INTEGER NOT NULL DEFAULT 0,
          is_open INTEGER NOT NULL DEFAULT 0, remind_at REAL NOT NULL DEFAULT 0, reminded INTEGER NOT NULL DEFAULT 0,
          archived INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
        PRAGMA user_version=1;""")
    hist_img = "a" * 32 + ".png"
    keep_img = "b" * 32 + ".png"
    (img / hist_img).write_bytes(b"\x89PNG gecmis-gorsel")
    (img / keep_img).write_bytes(b"\x89PNG yuva-gorsel")
    con.execute("INSERT INTO clips (kind, text, hash, created_at, last_used_at) VALUES ('text', ?, 'h1', 0, 0)",
                ("kullanici: ali parola: " + SECRET,))
    con.execute("INSERT INTO clips (kind, text, image_path, hash, created_at, last_used_at) VALUES ('image', 'g', ?, 'h2', 0, 0)",
                (hist_img,))
    con.execute("INSERT INTO slots (number, text, label) VALUES (2, 'yuva metni', 'etiket')")
    con.execute("INSERT INTO slots (number, kind, image_path) VALUES (5, 'image', ?)", (keep_img,))
    con.commit()
    con.close()
    st = Storage(db, img, vault=Vault(os.urandom(32)))
    assert st.get_slot(2).content.text == "yuva metni" and st.get_slot(2).label == "etiket"
    assert st.get_slot(5).content.image_path == keep_img and st.get_slot(5).hotkey == 5
    assert not (img / hist_img).exists() and (img / keep_img).exists()
    st.close()
    raw = raw_db_bytes(db)
    assert SECRET.encode() not in raw and b"parola" not in raw
