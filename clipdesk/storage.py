"""SQLite veri katmanı.

Güvenlik önlemleri:
- Tüm sorgular parametrelidir (SQL enjeksiyonu yok).
- Anahtar deposu varsa (macOS Anahtar Zinciri / Windows DPAPI) metin alanları ve görsel
  dosyaları AES-256-GCM ile şifrelenir; tekrar algılama özetleri anahtarlıdır (HMAC).
- PRAGMA secure_delete: silinen kayıtların içeriği diskte üzerine yazılır.
- Veritabanı ve görseller yalnızca kullanıcıya açık klasördedir (0600/0700).
- Görsel dosya adları rastgeledir; dışarıdan gelen bir yol asla açılmaz.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
import zlib
from base64 import b64decode, b64encode
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from . import paths
from .models import DEFAULT_COLUMNS, ClipContent, ClipItem, Note, NoteColumn, Slot, Snippet
from .vault import Vault, VaultError

SCHEMA_VERSION = 5
MAX_FORMATS_BYTES = 24 * 1024 * 1024     # bir kayıttaki ham biçimlerin toplam üst sınırı
SLOT_UNDO_DEPTH = 10
_IMAGE_NAME = re.compile(r"^[0-9a-f]{32}\.png$")

# Şifrelenen sütunlar
_ENC = {
    "clips": ("text", "html", "files_json", "source_app", "ocr_text"),
    "slots": ("text", "html", "files_json", "label"),
    "snippets": ("title", "text", "abbreviation", "folder", "html"),
    "notes": ("title", "body", "category", "tags"),
    "note_columns": ("title",),
}


_I_FOLD = str.maketrans({"İ": "i", "I": "i", "ı": "i"})


def fold(text: str) -> str:
    """Aramada büyük/küçük harf ve Türkçe I/İ/ı/i farkını yok sayar ("iş" → "İŞ"yi de bulur)."""
    return (text or "").translate(_I_FOLD).casefold()


def _hash_payload(c: ClipContent, image_bytes: bytes = b"") -> bytes:
    parts = [c.kind.encode(), c.text.encode("utf-8", "replace"), "\n".join(c.files).encode("utf-8", "replace")]
    if image_bytes:
        parts.append(hashlib.sha256(image_bytes).digest())
    return b"\0".join(parts)


def content_hash(c: ClipContent, image_bytes: bytes = b"", vault: Optional[Vault] = None) -> str:
    payload = _hash_payload(c, image_bytes)
    return vault.mac(payload) if vault else hashlib.sha256(payload).hexdigest()


class Storage:
    def __init__(self, db_file: Optional[Path] = None, image_dir: Optional[Path] = None,
                 vault: Optional[Vault] = None):
        self.db_file = Path(db_file or paths.db_path())
        self.image_dir = Path(image_dir or paths.images_dir())
        self.v = vault
        paths.ensure_private_dir(self.image_dir)
        self.db = sqlite3.connect(str(self.db_file))
        self.db.row_factory = sqlite3.Row
        paths.restrict_file(self.db_file)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute("PRAGMA foreign_keys=ON")
        self._migrate()
        for suffix in ("-wal", "-shm"):
            paths.restrict_file(Path(str(self.db_file) + suffix))
        self.key_mismatch = self._check_key()
        if self.v and not self.key_mismatch and self.get_meta("encrypted") != "1":
            self.encrypt_existing()
        if not self.key_mismatch:
            self.ensure_default_columns()

    # ------------------------------------------------------------------ şema
    def _migrate(self) -> None:
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            self.db.executescript(
                """
                CREATE TABLE IF NOT EXISTS clips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    text TEXT NOT NULL DEFAULT '',
                    html TEXT NOT NULL DEFAULT '',
                    image_path TEXT NOT NULL DEFAULT '',
                    files_json TEXT NOT NULL DEFAULT '[]',
                    source_app TEXT NOT NULL DEFAULT '',
                    hash TEXT NOT NULL UNIQUE,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    use_count INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    last_used_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_clips_used ON clips(pinned DESC, last_used_at DESC);
                CREATE TABLE IF NOT EXISTS slots (
                    number INTEGER PRIMARY KEY CHECK (number BETWEEN 1 AND 9),
                    kind TEXT NOT NULL DEFAULT 'text',
                    text TEXT NOT NULL DEFAULT '',
                    html TEXT NOT NULL DEFAULT '',
                    image_path TEXT NOT NULL DEFAULT '',
                    files_json TEXT NOT NULL DEFAULT '[]',
                    label TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS snippets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL DEFAULT '',
                    text TEXT NOT NULL DEFAULT '',
                    abbreviation TEXT NOT NULL DEFAULT '',
                    folder TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    color TEXT NOT NULL DEFAULT 'sun',
                    x INTEGER NOT NULL DEFAULT -1,
                    y INTEGER NOT NULL DEFAULT -1,
                    w INTEGER NOT NULL DEFAULT 300,
                    h INTEGER NOT NULL DEFAULT 300,
                    on_top INTEGER NOT NULL DEFAULT 0,
                    is_open INTEGER NOT NULL DEFAULT 0,
                    remind_at REAL NOT NULL DEFAULT 0,
                    reminded INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )
            self.db.execute("PRAGMA user_version=1")
            self.db.commit()
            version = 1
        if version < 2:
            # 2: tekrarlayan hatırlatıcılar
            cols = {r[1] for r in self.db.execute("PRAGMA table_info(notes)")}
            if "repeat" not in cols:
                self.db.execute("ALTER TABLE notes ADD COLUMN repeat TEXT NOT NULL DEFAULT ''")
            self.db.execute("PRAGMA user_version=2")
            self.db.commit()
        if version < 3:
            # 3: görsellerdeki yazı (aramada kullanılır), şifreleme bilgisi
            cols = {r[1] for r in self.db.execute("PRAGMA table_info(clips)")}
            if cols and "ocr_text" not in cols:
                self.db.execute("ALTER TABLE clips ADD COLUMN ocr_text TEXT NOT NULL DEFAULT ''")
            if cols and "ocr_done" not in cols:
                self.db.execute("ALTER TABLE clips ADD COLUMN ocr_done INTEGER NOT NULL DEFAULT 0")
            self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            self.db.execute("PRAGMA user_version=3")
            self.db.commit()
        if version < 4:
            # 4: ham pano biçimleri (RTF, Excel…), biçimli hazır metinler, sabit yuva ve yuva geri alma
            def add(table, col, decl):
                cols = {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
                if cols and col not in cols:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            add("clips", "formats", "BLOB")
            add("slots", "formats", "BLOB")
            add("slots", "pinned", "INTEGER NOT NULL DEFAULT 0")
            add("snippets", "html", "TEXT NOT NULL DEFAULT ''")
            add("snippets", "formats", "BLOB")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS slot_history (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " number INTEGER NOT NULL, payload BLOB NOT NULL, image_path TEXT NOT NULL DEFAULT '',"
                " created_at REAL NOT NULL)")
            self.db.execute("CREATE INDEX IF NOT EXISTS idx_slot_history ON slot_history(number, id)")
            self.db.execute("PRAGMA user_version=4")
            self.db.commit()
        if version < 5:
            # 5: Kanban not panosu (sütunlar, sıra, öncelik, kategori, etiket, katlanmış not)
            def add5(col, decl):
                cols = {r[1] for r in self.db.execute("PRAGMA table_info(notes)")}
                if cols and col not in cols:
                    self.db.execute(f"ALTER TABLE notes ADD COLUMN {col} {decl}")
            add5("column_id", "INTEGER NOT NULL DEFAULT 0")
            add5("sort_order", "INTEGER NOT NULL DEFAULT 0")
            add5("priority", "INTEGER NOT NULL DEFAULT 1")
            add5("category", "TEXT NOT NULL DEFAULT ''")
            add5("tags", "TEXT NOT NULL DEFAULT ''")
            add5("shaded", "INTEGER NOT NULL DEFAULT 0")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS note_columns (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " title TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '#4C6FFF',"
                " wip_limit INTEGER NOT NULL DEFAULT 0, sort_order INTEGER NOT NULL DEFAULT 0,"
                " is_done INTEGER NOT NULL DEFAULT 0)")
            self.db.execute("PRAGMA user_version=5")
            self.db.commit()

    def get_meta(self, key: str) -> str:
        r = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return r[0] if r else ""

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (key, value))
        self.db.commit()

    def close(self) -> None:
        try:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.db.close()
        except sqlite3.Error:
            pass

    # ------------------------------------------------------------------ şifreleme
    @property
    def encrypted(self) -> bool:
        return self.v is not None and self.get_meta("encrypted") == "1"

    def _check_key(self) -> bool:
        """Veritabanı başka bir anahtarla şifrelendiyse True (veriler açılamaz)."""
        fp = self.get_meta("key_fp")
        if not fp:
            return False
        return self.v is None or self.v.fingerprint() != fp

    def _e(self, text: str) -> str:
        return self.v.enc(text) if self.v else text

    def _d(self, text: str) -> str:
        if not self.v:
            return text
        try:
            return self.v.dec(text)
        except VaultError:
            return "🔒"

    def _eb(self, data: bytes) -> bytes:
        return self.v.enc_bytes(data) if self.v else data

    def _db(self, data) -> bytes:
        data = bytes(data or b"")
        if self.v and data:
            try:
                return self.v.dec_bytes(data)
            except VaultError:
                return b""
        return data

    def _pack_formats(self, formats: Dict[str, bytes]):
        """Ham biçimleri sıkıştırıp (şifreleyerek) tek blob yapar; boşsa NULL."""
        if not formats:
            return None
        doc = {k: b64encode(v).decode("ascii") for k, v in formats.items()}
        return self._eb(zlib.compress(json.dumps(doc).encode("utf-8"), 6))

    def _unpack_formats(self, blob) -> Dict[str, bytes]:
        if not blob:
            return {}
        try:
            doc = json.loads(zlib.decompress(self._db(blob)).decode("utf-8"))
            return {str(k): b64decode(v) for k, v in doc.items()}
        except (ValueError, zlib.error, TypeError):
            return {}

    def _pack_content(self, c: ClipContent) -> bytes:
        doc = {"kind": c.kind, "text": c.text, "html": c.html, "image_path": c.image_path, "files": c.files,
               "formats": {k: b64encode(v).decode("ascii") for k, v in c.formats.items()}}
        return self._eb(zlib.compress(json.dumps(doc, ensure_ascii=False).encode("utf-8"), 6))

    def _unpack_content(self, blob) -> Optional[ClipContent]:
        try:
            doc = json.loads(zlib.decompress(self._db(blob)).decode("utf-8"))
        except (ValueError, zlib.error, TypeError):
            return None
        return ClipContent(kind=doc.get("kind", "text"), text=doc.get("text", ""), html=doc.get("html", ""),
                           image_path=doc.get("image_path", ""), files=list(doc.get("files", [])),
                           formats={k: b64decode(v) for k, v in (doc.get("formats") or {}).items()})

    def encrypt_existing(self) -> None:
        """Şifrelenmemiş eski verileri şifreler ve düz metin kalıntılarını diskten temizler."""
        assert self.v is not None
        for table, cols in _ENC.items():
            key = "id" if table != "slots" else "number"
            for r in self.db.execute(f"SELECT * FROM {table}").fetchall():
                values = [self.v.enc(self.v.dec(r[c])) if r[c] and not str(r[c]).startswith("e1:") else r[c]
                          for c in cols]
                sets = ", ".join(f"{c}=?" for c in cols)
                self.db.execute(f"UPDATE {table} SET {sets} WHERE {key}=?", (*values, r[key]))
        # ham biçim blobları ve yuva geçmişi
        for table, key in (("clips", "id"), ("slots", "number"), ("snippets", "id")):
            for r in self.db.execute(f"SELECT {key}, formats FROM {table} WHERE formats IS NOT NULL").fetchall():
                blob = bytes(r["formats"])
                if not blob.startswith(b"CDE1"):
                    self.db.execute(f"UPDATE {table} SET formats=? WHERE {key}=?", (self.v.enc_bytes(blob), r[key]))
        for r in self.db.execute("SELECT id, payload FROM slot_history").fetchall():
            blob = bytes(r["payload"])
            if not blob.startswith(b"CDE1"):
                self.db.execute("UPDATE slot_history SET payload=? WHERE id=?", (self.v.enc_bytes(blob), r["id"]))
        # tekrar algılama özetlerini anahtarlı hale getir
        for r in self.db.execute("SELECT id FROM clips").fetchall():
            item = self.get_clip(r["id"])
            img = self.image_bytes(item.content.image_path) if item.content.image_path else b""
            self.db.execute("UPDATE clips SET hash=? WHERE id=?", (content_hash(item.content, img, self.v), r["id"]))
        self.db.commit()
        for p in self.image_dir.glob("*.png"):
            data = p.read_bytes()
            if not data.startswith(b"CDE1"):
                self._write_private(p, self.v.enc_bytes(data))
        self.set_meta("key_fp", self.v.fingerprint())
        self.set_meta("encrypted", "1")
        self.db.execute("VACUUM")                       # boş sayfalardaki eski düz metni de at
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    @staticmethod
    def _write_private(path: Path, data: bytes) -> None:
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
        paths.restrict_file(tmp)
        os.replace(tmp, path)

    # --------------------------------------------------------------- görseller
    def save_image(self, png_bytes: bytes) -> str:
        name = uuid.uuid4().hex + ".png"
        self._write_private(self.image_dir / name, self.v.enc_bytes(png_bytes) if self.v else png_bytes)
        return name

    def image_file(self, name: str) -> Optional[Path]:
        """Yalnızca kendi ürettiğimiz biçimdeki dosya adlarını çözer (yol geçişi yok). Dosya şifreli olabilir."""
        if not name or not _IMAGE_NAME.match(name):
            return None
        p = self.image_dir / name
        return p if p.is_file() else None

    def image_bytes(self, name: str) -> bytes:
        p = self.image_file(name)
        if p is None:
            return b""
        data = p.read_bytes()
        if self.v:
            try:
                return self.v.dec_bytes(data)
            except VaultError:
                return b""
        return data

    def image_temp_copy(self, name: str) -> Optional[Path]:
        """Dış bir araca (OCR) vermek için görselin şifresiz geçici kopyası. Kullanan siler."""
        data = self.image_bytes(name)
        if not data:
            return None
        p = paths.temp_dir() / f"{uuid.uuid4().hex}.png"
        self._write_private(p, data)
        return p

    def _delete_image_if_unused(self, name: str) -> None:
        if not name or not _IMAGE_NAME.match(name):
            return
        used = self.db.execute(
            "SELECT (SELECT COUNT(*) FROM clips WHERE image_path=?) + (SELECT COUNT(*) FROM slots WHERE image_path=?)"
            " + (SELECT COUNT(*) FROM slot_history WHERE image_path=?)",
            (name, name, name),
        ).fetchone()[0]
        if not used:
            try:
                os.unlink(self.image_dir / name)
            except OSError:
                pass

    def cleanup_orphan_images(self) -> int:
        used = {r[0] for r in self.db.execute(
            "SELECT image_path FROM clips UNION SELECT image_path FROM slots UNION SELECT image_path FROM slot_history")}
        removed = 0
        for p in self.image_dir.glob("*.png"):
            if p.name not in used:
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    pass
        return removed

    # ----------------------------------------------------------------- geçmiş
    def _row_content(self, r: sqlite3.Row) -> ClipContent:
        try:
            files = json.loads(self._d(r["files_json"]) or "[]") or []
        except ValueError:
            files = []
        formats = self._unpack_formats(r["formats"]) if "formats" in r.keys() else {}
        return ClipContent(kind=r["kind"], text=self._d(r["text"]), html=self._d(r["html"]),
                           image_path=r["image_path"], files=[str(f) for f in files], formats=formats)

    def _row_clip(self, r: sqlite3.Row) -> ClipItem:
        item = ClipItem(id=r["id"], content=self._row_content(r), source_app=self._d(r["source_app"]),
                        created_at=r["created_at"], last_used_at=r["last_used_at"],
                        pinned=bool(r["pinned"]), use_count=r["use_count"])
        item.ocr_text = self._d(r["ocr_text"]) if "ocr_text" in r.keys() else ""
        return item

    def add_clip(self, c: ClipContent, source_app: str = "", digest: str = "") -> int:
        now = time.time()
        digest = digest or content_hash(c, vault=self.v)
        row = self.db.execute("SELECT id, image_path FROM clips WHERE hash=?", (digest,)).fetchone()
        if row:
            self.db.execute("UPDATE clips SET last_used_at=?, source_app=?, html=?, formats=? WHERE id=?",
                            (now, self._e(source_app), self._e(c.html), self._pack_formats(c.formats), row["id"]))
            self.db.commit()
            if c.image_path and c.image_path != row["image_path"]:
                self._delete_image_if_unused(c.image_path)
            return row["id"]
        cur = self.db.execute(
            "INSERT INTO clips (kind, text, html, image_path, files_json, source_app, hash, created_at, last_used_at,"
            " formats) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (c.kind, self._e(c.text), self._e(c.html), c.image_path,
             self._e(json.dumps(c.files, ensure_ascii=False)), self._e(source_app), digest, now, now,
             self._pack_formats(c.formats)),
        )
        self.db.commit()
        return cur.lastrowid

    KIND_FILTERS = {
        "text": "kind IN ('text', 'html')",
        "image": "kind = 'image'",
        "files": "kind = 'files'",
        "pinned": "pinned = 1",
    }

    def list_clips(self, query: str = "", limit: int = 500, kind: str = "") -> List[ClipItem]:
        """kind: '' (hepsi) | text | image | files | pinned. Arama, şifre çözüldükten sonra bellekte yapılır."""
        where = []
        if kind:
            where.append(self.KIND_FILTERS[kind])   # sabit sözlükten; kullanıcı metni SQL'e girmez
        # Ham biçimler (büyük olabilir) listede çözülmez; yapıştırırken get_clip/clip_formats ile alınır.
        sql = ("SELECT id, kind, text, html, image_path, files_json, source_app, hash, pinned, use_count, created_at,"
               " last_used_at, ocr_text FROM clips") + (" WHERE " + " AND ".join(where) if where else "")
        sql += " ORDER BY pinned DESC, last_used_at DESC"
        if not query:
            return [self._row_clip(r) for r in self.db.execute(sql + " LIMIT ?", (limit,))]
        q = fold(query)
        out = []
        for r in self.db.execute(sql):
            item = self._row_clip(r)
            hay = "\n".join((item.content.text, "\n".join(item.content.files), item.source_app, item.ocr_text))
            if q in fold(hay):
                out.append(item)
                if len(out) >= limit:
                    break
        return out

    def clip_formats(self, clip_id: int) -> Dict[str, bytes]:
        r = self.db.execute("SELECT formats FROM clips WHERE id=?", (clip_id,)).fetchone()
        return self._unpack_formats(r["formats"]) if r else {}

    def get_clip(self, clip_id: int) -> Optional[ClipItem]:
        r = self.db.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
        return self._row_clip(r) if r else None

    def touch_clip(self, clip_id: int) -> None:
        self.db.execute("UPDATE clips SET last_used_at=?, use_count=use_count+1 WHERE id=?", (time.time(), clip_id))
        self.db.commit()

    def set_pinned(self, clip_id: int, pinned: bool) -> None:
        self.db.execute("UPDATE clips SET pinned=? WHERE id=?", (int(pinned), clip_id))
        self.db.commit()

    def set_ocr_text(self, clip_id: int, text: str) -> None:
        self.db.execute("UPDATE clips SET ocr_text=?, ocr_done=1 WHERE id=?", (self._e(text[:20000]), clip_id))
        self.db.commit()

    def images_without_ocr(self, limit: int = 20) -> List[ClipItem]:
        rows = self.db.execute("SELECT * FROM clips WHERE kind='image' AND ocr_done=0 ORDER BY last_used_at DESC LIMIT ?",
                               (limit,))
        return [self._row_clip(r) for r in rows]

    def delete_clip(self, clip_id: int) -> None:
        r = self.db.execute("SELECT image_path FROM clips WHERE id=?", (clip_id,)).fetchone()
        self.db.execute("DELETE FROM clips WHERE id=?", (clip_id,))
        self.db.commit()
        if r:
            self._delete_image_if_unused(r["image_path"])

    def clear_history(self, keep_pinned: bool = True) -> None:
        q = "SELECT id FROM clips" + (" WHERE pinned=0" if keep_pinned else "")
        for (cid,) in self.db.execute(q).fetchall():
            self.delete_clip(cid)
        self.db.execute("VACUUM")

    def prune(self, max_items: int, retention_days: int) -> int:
        removed = 0
        if retention_days > 0:
            cutoff = time.time() - retention_days * 86400
            for (cid,) in self.db.execute("SELECT id FROM clips WHERE pinned=0 AND last_used_at<?", (cutoff,)).fetchall():
                self.delete_clip(cid)
                removed += 1
        rows = self.db.execute(
            "SELECT id FROM clips WHERE pinned=0 ORDER BY last_used_at DESC LIMIT -1 OFFSET ?", (max_items,)
        ).fetchall()
        for (cid,) in rows:
            self.delete_clip(cid)
            removed += 1
        return removed

    # ------------------------------------------------------------------ yuvalar
    def get_slot(self, number: int) -> Slot:
        r = self.db.execute("SELECT * FROM slots WHERE number=?", (number,)).fetchone()
        can_undo = self.db.execute("SELECT 1 FROM slot_history WHERE number=? LIMIT 1", (number,)).fetchone() is not None
        if not r:
            return Slot(number=number, can_undo=can_undo)
        return Slot(number=number, content=self._row_content(r), label=self._d(r["label"]), updated_at=r["updated_at"],
                    pinned=bool(r["pinned"]) if "pinned" in r.keys() else False, can_undo=can_undo)

    def list_slots(self) -> List[Slot]:
        return [self.get_slot(i) for i in range(1, 10)]

    def set_slot(self, number: int, c: ClipContent, label: Optional[str] = None, remember: bool = True,
                 pinned: Optional[bool] = None) -> None:
        """Yuvaya yazar. remember=True ise önceki içerik geri alınabilsin diye yuva geçmişine konur."""
        if not 1 <= number <= 9:
            raise ValueError("Yuva numarası 1-9 arasında olmalı")
        old = self.get_slot(number)
        if label is None:
            label = old.label
        if pinned is None:
            pinned = old.pinned
        if remember and not old.content.is_empty() and (old.content.text, old.content.image_path, old.content.files,
                                                        old.content.html) != (c.text, c.image_path, c.files, c.html):
            self._push_slot_history(number, old.content)
        self.db.execute(
            "INSERT INTO slots (number, kind, text, html, image_path, files_json, label, updated_at, formats, pinned)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(number) DO UPDATE SET kind=excluded.kind, text=excluded.text, html=excluded.html,"
            " image_path=excluded.image_path, files_json=excluded.files_json, label=excluded.label,"
            " updated_at=excluded.updated_at, formats=excluded.formats, pinned=excluded.pinned",
            (number, c.kind, self._e(c.text), self._e(c.html), c.image_path,
             self._e(json.dumps(c.files, ensure_ascii=False)), self._e(label), time.time(),
             self._pack_formats(c.formats), int(bool(pinned))),
        )
        self.db.commit()
        if old.content.image_path and old.content.image_path != c.image_path:
            self._delete_image_if_unused(old.content.image_path)

    def _push_slot_history(self, number: int, c: ClipContent) -> None:
        self.db.execute("INSERT INTO slot_history (number, payload, image_path, created_at) VALUES (?, ?, ?, ?)",
                        (number, self._pack_content(c), c.image_path, time.time()))
        stale = self.db.execute("SELECT id, image_path FROM slot_history WHERE number=? ORDER BY id DESC LIMIT -1 OFFSET ?",
                                (number, SLOT_UNDO_DEPTH)).fetchall()
        for r in stale:
            self.db.execute("DELETE FROM slot_history WHERE id=?", (r["id"],))
        self.db.commit()
        for r in stale:
            self._delete_image_if_unused(r["image_path"])

    def undo_slot(self, number: int) -> bool:
        """Yuvanın bir önceki içeriğine döner (dönüştürme ya da üzerine yazma geri alınır)."""
        r = self.db.execute("SELECT id, payload, image_path FROM slot_history WHERE number=? ORDER BY id DESC LIMIT 1",
                            (number,)).fetchone()
        if not r:
            return False
        content = self._unpack_content(r["payload"])
        self.db.execute("DELETE FROM slot_history WHERE id=?", (r["id"],))
        self.db.commit()
        if content is None:
            return False
        self.set_slot(number, content, remember=False)
        return True

    def set_slot_pinned(self, number: int, pinned: bool) -> None:
        self.db.execute("UPDATE slots SET pinned=? WHERE number=?", (int(pinned), number))
        self.db.commit()

    def set_slot_label(self, number: int, label: str) -> None:
        self.set_slot(number, self.get_slot(number).content, label=label[:60], remember=False)

    def clear_slot(self, number: int) -> None:
        old = self.get_slot(number)
        if not old.content.is_empty():
            self._push_slot_history(number, old.content)      # boşaltma da geri alınabilir
        self.db.execute("DELETE FROM slots WHERE number=?", (number,))
        self.db.commit()
        self._delete_image_if_unused(old.content.image_path)

    # ----------------------------------------------------------- hazır metinler
    def list_snippets(self, query: str = "") -> List[Snippet]:
        rows = self.db.execute("SELECT * FROM snippets").fetchall()
        out = [Snippet(id=r["id"], title=self._d(r["title"]), text=self._d(r["text"]),
                       abbreviation=self._d(r["abbreviation"]), folder=self._d(r["folder"]),
                       sort_order=r["sort_order"], updated_at=r["updated_at"],
                       html=self._d(r["html"]) if "html" in r.keys() else "",
                       formats=self._unpack_formats(r["formats"]) if "formats" in r.keys() else {}) for r in rows]
        out.sort(key=lambda s: (s.sort_order, s.title.casefold()))
        if query:
            q = fold(query)
            out = [s for s in out if q in fold(s.title) or q in fold(s.text) or q in fold(s.abbreviation)]
        return out

    def save_snippet(self, s: Snippet) -> int:
        now = time.time()
        if not s.id and not s.sort_order:
            s.sort_order = (self.db.execute("SELECT COALESCE(MAX(sort_order), 0) FROM snippets").fetchone()[0] or 0) + 1
        vals = (self._e(s.title), self._e(s.text), self._e(s.abbreviation), self._e(s.folder), s.sort_order, now,
                self._e(s.html), self._pack_formats(s.formats))
        if s.id:
            self.db.execute(
                "UPDATE snippets SET title=?, text=?, abbreviation=?, folder=?, sort_order=?, updated_at=?, html=?,"
                " formats=? WHERE id=?",
                (*vals, s.id))
            self.db.commit()
            return s.id
        cur = self.db.execute(
            "INSERT INTO snippets (title, text, abbreviation, folder, sort_order, updated_at, html, formats)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            vals)
        self.db.commit()
        return cur.lastrowid

    def reorder_snippets(self, ids: List[int]) -> None:
        """Sürükle-bırak sonrası sırayı kaydeder (verilen sıra 1, 2, 3… olur)."""
        for i, sid in enumerate(ids, start=1):
            self.db.execute("UPDATE snippets SET sort_order=? WHERE id=?", (i, sid))
        self.db.commit()

    def delete_snippet(self, snippet_id: int) -> None:
        self.db.execute("DELETE FROM snippets WHERE id=?", (snippet_id,))
        self.db.commit()

    def snippet_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM snippets").fetchone()[0]

    # ------------------------------------------------------------------ notlar
    _NOTE_COLS = ("title", "body", "color", "x", "y", "w", "h", "on_top", "is_open",
                  "remind_at", "reminded", "archived", "repeat", "column_id", "sort_order", "priority",
                  "category", "tags", "shaded")
    _NOTE_ENC = ("title", "body", "category", "tags")

    def _row_note(self, r: sqlite3.Row) -> Note:
        k = r.keys()
        return Note(id=r["id"], title=self._d(r["title"]), body=self._d(r["body"]), color=r["color"], x=r["x"],
                    y=r["y"], w=r["w"], h=r["h"], on_top=bool(r["on_top"]), is_open=bool(r["is_open"]),
                    remind_at=r["remind_at"], reminded=bool(r["reminded"]), archived=bool(r["archived"]),
                    repeat=r["repeat"] if "repeat" in k else "",
                    created_at=r["created_at"], updated_at=r["updated_at"],
                    column_id=r["column_id"] if "column_id" in k else 0,
                    sort_order=r["sort_order"] if "sort_order" in k else 0,
                    priority=r["priority"] if "priority" in k else 1,
                    category=self._d(r["category"]) if "category" in k else "",
                    tags=self._d(r["tags"]) if "tags" in k else "",
                    shaded=bool(r["shaded"]) if "shaded" in k else False)

    def list_notes(self, archived: bool = False, query: str = "") -> List[Note]:
        rows = self.db.execute("SELECT * FROM notes WHERE archived=? ORDER BY sort_order, updated_at DESC",
                               (int(archived),))
        notes = [self._row_note(r) for r in rows]
        if query:
            q = fold(query)
            notes = [n for n in notes if q in fold(n.title) or q in fold(n.body)
                     or q in fold(n.category) or q in fold(n.tags)]
        return notes

    def update_note(self, note_id: int, **fields) -> None:
        """Yalnız verilen alanları yazar (açık not penceresi ile pano birbirinin değişikliğini ezmesin)."""
        cols = [c for c in fields if c in self._NOTE_COLS]
        if not cols:
            return
        vals = []
        for c in cols:
            v = fields[c]
            if isinstance(v, bool):
                v = int(v)
            if c in self._NOTE_ENC:
                v = self._e(v or "")
            vals.append(v)
        sets = ", ".join(f"{c}=?" for c in cols)
        self.db.execute(f"UPDATE notes SET {sets}, updated_at=? WHERE id=?", (*vals, time.time(), note_id))
        self.db.commit()

    # ------------------------------------------------------------- Kanban sütunları
    def ensure_default_columns(self) -> None:
        if self.db.execute("SELECT COUNT(*) FROM note_columns").fetchone()[0]:
            return
        for i, (title, color, done) in enumerate(DEFAULT_COLUMNS, start=1):
            self.db.execute("INSERT INTO note_columns (title, color, sort_order, is_done) VALUES (?, ?, ?, ?)",
                            (self._e(title), color, i, int(done)))
        first = self.db.execute("SELECT MIN(id) FROM note_columns").fetchone()[0]
        self.db.execute("UPDATE notes SET column_id=? WHERE column_id=0", (first,))
        self.db.commit()

    def list_columns(self) -> List[NoteColumn]:
        rows = self.db.execute("SELECT * FROM note_columns ORDER BY sort_order, id").fetchall()
        return [NoteColumn(id=r["id"], title=self._d(r["title"]), color=r["color"], wip_limit=r["wip_limit"],
                           sort_order=r["sort_order"], is_done=bool(r["is_done"])) for r in rows]

    def save_column(self, c: NoteColumn) -> int:
        if c.id:
            self.db.execute("UPDATE note_columns SET title=?, color=?, wip_limit=?, sort_order=?, is_done=? WHERE id=?",
                            (self._e(c.title), c.color, max(0, c.wip_limit), c.sort_order, int(c.is_done), c.id))
            self.db.commit()
            return c.id
        if not c.sort_order:
            c.sort_order = (self.db.execute("SELECT COALESCE(MAX(sort_order), 0) FROM note_columns").fetchone()[0]) + 1
        cur = self.db.execute("INSERT INTO note_columns (title, color, wip_limit, sort_order, is_done)"
                              " VALUES (?, ?, ?, ?, ?)",
                              (self._e(c.title), c.color, max(0, c.wip_limit), c.sort_order, int(c.is_done)))
        self.db.commit()
        c.id = cur.lastrowid
        return c.id

    def delete_column(self, column_id: int) -> bool:
        """Sütunu siler; içindeki notlar ilk sütuna taşınır. Son sütun silinemez."""
        cols = self.list_columns()
        if len(cols) <= 1:
            return False
        target = next(c.id for c in cols if c.id != column_id)
        self.db.execute("UPDATE notes SET column_id=? WHERE column_id=?", (target, column_id))
        self.db.execute("DELETE FROM note_columns WHERE id=?", (column_id,))
        self.db.commit()
        return True

    def reorder_columns(self, ids: List[int]) -> None:
        for i, cid in enumerate(ids, start=1):
            self.db.execute("UPDATE note_columns SET sort_order=? WHERE id=?", (i, cid))
        self.db.commit()

    def column_of(self, note: Note) -> Optional[NoteColumn]:
        cols = self.list_columns()
        return next((c for c in cols if c.id == note.column_id), cols[0] if cols else None)

    def done_column(self) -> Optional[NoteColumn]:
        return next((c for c in self.list_columns() if c.is_done), None)

    def move_note(self, note_id: int, column_id: int, index: int = -1) -> None:
        """Notu sütuna taşır ve sütun içinde index sırasına koyar (-1 = sona)."""
        ids = [r[0] for r in self.db.execute(
            "SELECT id FROM notes WHERE column_id=? AND archived=0 AND id<>? ORDER BY sort_order, updated_at DESC",
            (column_id, note_id))]
        if index < 0 or index > len(ids):
            index = len(ids)
        ids.insert(index, note_id)
        self.db.execute("UPDATE notes SET column_id=? WHERE id=?", (column_id, note_id))
        for i, nid in enumerate(ids, start=1):
            self.db.execute("UPDATE notes SET sort_order=? WHERE id=?", (i, nid))
        self.db.commit()

    def get_note(self, note_id: int) -> Optional[Note]:
        r = self.db.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        return self._row_note(r) if r else None

    def save_note(self, n: Note) -> int:
        now = time.time()
        n.updated_at = now
        if not n.id:
            cols = self.list_columns()
            if cols and not any(c.id == n.column_id for c in cols):
                n.column_id = cols[0].id
            if not n.sort_order:      # yeni kart sütunun en üstüne
                n.sort_order = (self.db.execute("SELECT COALESCE(MIN(sort_order), 1) FROM notes WHERE column_id=?",
                                                (n.column_id,)).fetchone()[0]) - 1
        values = [getattr(n, c) for c in self._NOTE_COLS]
        values = [int(v) if isinstance(v, bool) else v for v in values]
        for i, c in enumerate(self._NOTE_COLS):
            if c in self._NOTE_ENC:
                values[i] = self._e(values[i] or "")
        if n.id:
            sets = ", ".join(f"{c}=?" for c in self._NOTE_COLS)
            self.db.execute(f"UPDATE notes SET {sets}, updated_at=? WHERE id=?", (*values, now, n.id))
            self.db.commit()
            return n.id
        cols = ", ".join(self._NOTE_COLS)
        marks = ", ".join("?" for _ in self._NOTE_COLS)
        cur = self.db.execute(f"INSERT INTO notes ({cols}, created_at, updated_at) VALUES ({marks}, ?, ?)",
                              (*values, now, now))
        self.db.commit()
        n.id = cur.lastrowid
        return n.id

    def delete_note(self, note_id: int) -> None:
        self.db.execute("DELETE FROM notes WHERE id=?", (note_id,))
        self.db.commit()

    def due_reminders(self, now: Optional[float] = None) -> List[Note]:
        now = now or time.time()
        rows = self.db.execute(
            "SELECT * FROM notes WHERE remind_at>0 AND reminded=0 AND remind_at<=? AND archived=0", (now,))
        return [self._row_note(r) for r in rows]

    def snapshot_to(self, target: Path) -> None:
        """Tutarlı bir veritabanı kopyası (yedek için)."""
        dst = sqlite3.connect(str(target))
        try:
            self.db.backup(dst)
        finally:
            dst.close()

    def open_notes(self) -> Iterable[Note]:
        return [self._row_note(r) for r in self.db.execute("SELECT * FROM notes WHERE is_open=1 AND archived=0")]
