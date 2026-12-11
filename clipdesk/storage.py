"""SQLite veri katmanı.

Güvenlik önlemleri:
- Tüm sorgular parametrelidir (SQL enjeksiyonu yok).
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
from pathlib import Path
from typing import Iterable, List, Optional

from . import paths
from .models import ClipContent, ClipItem, Note, Slot, Snippet

SCHEMA_VERSION = 2
_IMAGE_NAME = re.compile(r"^[0-9a-f]{32}\.png$")


def content_hash(c: ClipContent, image_bytes: bytes = b"") -> str:
    h = hashlib.sha256()
    h.update(c.kind.encode())
    h.update(b"\0" + c.text.encode("utf-8", "replace"))
    h.update(b"\0" + "\n".join(c.files).encode("utf-8", "replace"))
    if image_bytes:
        h.update(b"\0" + hashlib.sha256(image_bytes).digest())
    return h.hexdigest()


class Storage:
    def __init__(self, db_file: Optional[Path] = None, image_dir: Optional[Path] = None):
        self.db_file = Path(db_file or paths.db_path())
        self.image_dir = Path(image_dir or paths.images_dir())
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

    def close(self) -> None:
        try:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.db.close()
        except sqlite3.Error:
            pass

    # --------------------------------------------------------------- görseller
    def save_image(self, png_bytes: bytes) -> str:
        name = uuid.uuid4().hex + ".png"
        p = self.image_dir / name
        with open(p, "wb") as fh:
            fh.write(png_bytes)
        paths.restrict_file(p)
        return name

    def image_file(self, name: str) -> Optional[Path]:
        """Yalnızca kendi ürettiğimiz biçimdeki dosya adlarını çözer (yol geçişi yok)."""
        if not name or not _IMAGE_NAME.match(name):
            return None
        p = self.image_dir / name
        return p if p.is_file() else None

    def _delete_image_if_unused(self, name: str) -> None:
        if not name or not _IMAGE_NAME.match(name):
            return
        used = self.db.execute(
            "SELECT (SELECT COUNT(*) FROM clips WHERE image_path=?) + (SELECT COUNT(*) FROM slots WHERE image_path=?)",
            (name, name),
        ).fetchone()[0]
        if not used:
            try:
                os.unlink(self.image_dir / name)
            except OSError:
                pass

    def cleanup_orphan_images(self) -> int:
        used = {r[0] for r in self.db.execute("SELECT image_path FROM clips UNION SELECT image_path FROM slots")}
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
    @staticmethod
    def _row_content(r: sqlite3.Row) -> ClipContent:
        try:
            files = json.loads(r["files_json"]) or []
        except ValueError:
            files = []
        return ClipContent(kind=r["kind"], text=r["text"], html=r["html"], image_path=r["image_path"],
                           files=[str(f) for f in files])

    def _row_clip(self, r: sqlite3.Row) -> ClipItem:
        return ClipItem(id=r["id"], content=self._row_content(r), source_app=r["source_app"],
                        created_at=r["created_at"], last_used_at=r["last_used_at"],
                        pinned=bool(r["pinned"]), use_count=r["use_count"])

    def add_clip(self, c: ClipContent, source_app: str = "", digest: str = "") -> int:
        now = time.time()
        digest = digest or content_hash(c)
        row = self.db.execute("SELECT id, image_path FROM clips WHERE hash=?", (digest,)).fetchone()
        if row:
            self.db.execute("UPDATE clips SET last_used_at=?, source_app=? WHERE id=?", (now, source_app, row["id"]))
            self.db.commit()
            if c.image_path and c.image_path != row["image_path"]:
                self._delete_image_if_unused(c.image_path)
            return row["id"]
        cur = self.db.execute(
            "INSERT INTO clips (kind, text, html, image_path, files_json, source_app, hash, created_at, last_used_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (c.kind, c.text, c.html, c.image_path, json.dumps(c.files, ensure_ascii=False), source_app, digest, now, now),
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
        """kind: '' (hepsi) | text | image | files | pinned"""
        where, params = [], []
        if query:
            like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(text LIKE ? ESCAPE '\\' OR files_json LIKE ? ESCAPE '\\' OR source_app LIKE ? ESCAPE '\\')")
            params += [like, like, like]
        if kind:
            where.append(self.KIND_FILTERS[kind])   # sabit sözlükten; kullanıcı metni SQL'e girmez
        sql = "SELECT * FROM clips" + (" WHERE " + " AND ".join(where) if where else "")
        sql += " ORDER BY pinned DESC, last_used_at DESC LIMIT ?"
        rows = self.db.execute(sql, (*params, limit))
        return [self._row_clip(r) for r in rows]

    def get_clip(self, clip_id: int) -> Optional[ClipItem]:
        r = self.db.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
        return self._row_clip(r) if r else None

    def touch_clip(self, clip_id: int) -> None:
        self.db.execute("UPDATE clips SET last_used_at=?, use_count=use_count+1 WHERE id=?", (time.time(), clip_id))
        self.db.commit()

    def set_pinned(self, clip_id: int, pinned: bool) -> None:
        self.db.execute("UPDATE clips SET pinned=? WHERE id=?", (int(pinned), clip_id))
        self.db.commit()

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
        if not r:
            return Slot(number=number)
        return Slot(number=number, content=self._row_content(r), label=r["label"], updated_at=r["updated_at"])

    def list_slots(self) -> List[Slot]:
        return [self.get_slot(i) for i in range(1, 10)]

    def set_slot(self, number: int, c: ClipContent, label: Optional[str] = None) -> None:
        if not 1 <= number <= 9:
            raise ValueError("Yuva numarası 1-9 arasında olmalı")
        old = self.get_slot(number)
        if label is None:
            label = old.label
        self.db.execute(
            "INSERT INTO slots (number, kind, text, html, image_path, files_json, label, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(number) DO UPDATE SET kind=excluded.kind, text=excluded.text, html=excluded.html,"
            " image_path=excluded.image_path, files_json=excluded.files_json, label=excluded.label,"
            " updated_at=excluded.updated_at",
            (number, c.kind, c.text, c.html, c.image_path, json.dumps(c.files, ensure_ascii=False), label, time.time()),
        )
        self.db.commit()
        if old.content.image_path and old.content.image_path != c.image_path:
            self._delete_image_if_unused(old.content.image_path)

    def set_slot_label(self, number: int, label: str) -> None:
        self.set_slot(number, self.get_slot(number).content, label=label[:60])

    def clear_slot(self, number: int) -> None:
        old = self.get_slot(number)
        self.db.execute("DELETE FROM slots WHERE number=?", (number,))
        self.db.commit()
        self._delete_image_if_unused(old.content.image_path)

    # ----------------------------------------------------------- hazır metinler
    def list_snippets(self, query: str = "") -> List[Snippet]:
        rows = self.db.execute("SELECT * FROM snippets ORDER BY folder, sort_order, title COLLATE NOCASE").fetchall()
        out = [Snippet(id=r["id"], title=r["title"], text=r["text"], abbreviation=r["abbreviation"],
                       folder=r["folder"], sort_order=r["sort_order"], updated_at=r["updated_at"]) for r in rows]
        if query:
            q = query.casefold()
            out = [s for s in out if q in s.title.casefold() or q in s.text.casefold() or q in s.abbreviation.casefold()]
        return out

    def save_snippet(self, s: Snippet) -> int:
        now = time.time()
        if s.id:
            self.db.execute(
                "UPDATE snippets SET title=?, text=?, abbreviation=?, folder=?, sort_order=?, updated_at=? WHERE id=?",
                (s.title, s.text, s.abbreviation, s.folder, s.sort_order, now, s.id),
            )
            self.db.commit()
            return s.id
        cur = self.db.execute(
            "INSERT INTO snippets (title, text, abbreviation, folder, sort_order, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (s.title, s.text, s.abbreviation, s.folder, s.sort_order, now),
        )
        self.db.commit()
        return cur.lastrowid

    def delete_snippet(self, snippet_id: int) -> None:
        self.db.execute("DELETE FROM snippets WHERE id=?", (snippet_id,))
        self.db.commit()

    def snippet_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM snippets").fetchone()[0]

    # ------------------------------------------------------------------ notlar
    _NOTE_COLS = ("title", "body", "color", "x", "y", "w", "h", "on_top", "is_open",
                  "remind_at", "reminded", "archived", "repeat")

    @staticmethod
    def _row_note(r: sqlite3.Row) -> Note:
        return Note(id=r["id"], title=r["title"], body=r["body"], color=r["color"], x=r["x"], y=r["y"],
                    w=r["w"], h=r["h"], on_top=bool(r["on_top"]), is_open=bool(r["is_open"]),
                    remind_at=r["remind_at"], reminded=bool(r["reminded"]), archived=bool(r["archived"]),
                    repeat=r["repeat"] if "repeat" in r.keys() else "",
                    created_at=r["created_at"], updated_at=r["updated_at"])

    def list_notes(self, archived: bool = False, query: str = "") -> List[Note]:
        rows = self.db.execute("SELECT * FROM notes WHERE archived=? ORDER BY updated_at DESC", (int(archived),))
        notes = [self._row_note(r) for r in rows]
        if query:
            q = query.casefold()
            notes = [n for n in notes if q in n.title.casefold() or q in n.body.casefold()]
        return notes

    def get_note(self, note_id: int) -> Optional[Note]:
        r = self.db.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        return self._row_note(r) if r else None

    def save_note(self, n: Note) -> int:
        now = time.time()
        n.updated_at = now
        values = [getattr(n, c) for c in self._NOTE_COLS]
        values = [int(v) if isinstance(v, bool) else v for v in values]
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
