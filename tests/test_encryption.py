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
    st.add_clip(ClipContent(text=SECRET), source_app="GizliUygulama")
    st.set_slot(1, ClipContent(text=SECRET + "-yuva"), "Yuva etiketi")
    st.save_snippet(Snippet(id=None, title="İmza", text=SECRET + "-imza", abbreviation="/imza"))
    st.save_note(Note(id=None, title="Not", body=SECRET + "-not"))
    name = st.save_image(b"\x89PNG gizli gorsel verisi")
    st.close()
    raw = raw_db_bytes(tmp_path / "e.db")
    for needle in (SECRET, "GizliUygulama", "Yuva etiketi", "/imza", "gizli gorsel"):
        assert needle.encode() not in raw
    assert b"gizli gorsel" not in (tmp_path / "img" / name).read_bytes()
    st = Storage(tmp_path / "e.db", tmp_path / "img", vault=v)
    assert st.list_clips()[0].content.text == SECRET
    assert st.list_clips()[0].source_app == "GizliUygulama"
    assert st.get_slot(1).label == "Yuva etiketi"
    assert st.list_snippets()[0].abbreviation == "/imza"
    assert st.list_notes()[0].body.endswith("-not")
    assert st.image_bytes(name) == b"\x89PNG gizli gorsel verisi"
    st.close()


def test_search_and_dedupe_work_when_encrypted(tmp_path):
    v = Vault(os.urandom(32))
    st = Storage(tmp_path / "e.db", tmp_path / "img", vault=v)
    a = st.add_clip(ClipContent(text="Toplantı Perşembe"))
    st.add_clip(ClipContent(text="başka bir şey"))
    assert st.add_clip(ClipContent(text="Toplantı Perşembe")) == a
    assert [c.content.text for c in st.list_clips("perşembe")] == ["Toplantı Perşembe"]
    st.set_ocr_text(a, "görseldeki yazı")
    assert len(st.list_clips("görseldeki")) == 1
    st.close()


def test_existing_plaintext_is_migrated(tmp_path):
    st = Storage(tmp_path / "p.db", tmp_path / "img")              # şifresiz başla
    st.add_clip(ClipContent(text=SECRET))
    name = st.save_image(b"\x89PNG duz gorsel")
    st.close()
    assert SECRET.encode() in raw_db_bytes(tmp_path / "p.db")
    v = Vault(os.urandom(32))
    st = Storage(tmp_path / "p.db", tmp_path / "img", vault=v)      # anahtar gelince şifrelenir
    assert st.encrypted
    assert st.list_clips()[0].content.text == SECRET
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
    st.add_clip(ClipContent(text=SECRET))
    target = tmp_path / "y.clipdesk"
    backup.create_backup(st, target, "yedek-parolasi")
    st.close()
    assert SECRET.encode() not in target.read_bytes() and v.key not in target.read_bytes()
    backup.restore_backup(target, "yedek-parolasi", paths.data_dir())
    assert stored["key"] == v.key
    st2 = Storage(paths.db_path(), paths.images_dir(), vault=Vault(stored["key"]))
    assert st2.list_clips()[0].content.text == SECRET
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
