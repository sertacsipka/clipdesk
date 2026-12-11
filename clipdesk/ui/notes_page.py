"""Yapışkan notlar panosu."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QPushButton, QScrollArea, QWidget

from ..models import NOTE_COLORS, Note
from . import icons, theme
from .widgets import hbox, label, relative_time, vbox


class NoteCard(QFrame):
    clicked = Signal(int)
    menu_requested = Signal(int, object)

    def __init__(self, note: Note, parent=None):
        super().__init__(parent)
        self.note = note
        bg, fg = NOTE_COLORS.get(note.color, NOTE_COLORS["sun"])
        if theme.current().dark:
            self.setStyleSheet(f"NoteCard {{ background: {bg}; border-radius: 14px; }} QLabel {{ color: {fg}; }}")
        else:
            self.setStyleSheet(f"NoteCard {{ background: {bg}; border-radius: 14px; border: 1px solid rgba(0,0,0,0.06); }}"
                               f" QLabel {{ color: {fg}; }}")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(140)
        title = QLabel(note.title or "Adsız not")
        title.setStyleSheet(f"font-weight: 700; color: {fg};")
        body = QLabel(note.body.strip()[:240] or "Boş not")
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        body.setStyleSheet(f"color: {fg}; opacity: 0.85;")
        meta_bits = [relative_time(note.updated_at)]
        if note.remind_at and not note.reminded:
            meta_bits.insert(0, "⏰ " + time.strftime("%d.%m %H:%M", time.localtime(note.remind_at)))
        meta = QLabel("  ·  ".join(meta_bits))
        meta.setStyleSheet(f"color: {fg}; font-size: 11px;")
        self.setLayout(vbox(title, body, None, meta, spacing=6, margins=(14, 12, 14, 10)))

    def contextMenuEvent(self, e):
        self.menu_requested.emit(self.note.id, e.globalPos())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.note.id)
        super().mouseReleaseEvent(e)


class NotesPage(QWidget):
    title = "Notlar"
    hint = "Masaüstünde açık kalabilen notlar · sağ tıkla: arşivle ya da sil"

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.query = ""
        self.show_archived = False
        p = theme.current()
        self.btn_new = QPushButton(icons.icon("plus", "#FFFFFF"), "  Yeni not")
        self.btn_new.setObjectName("Primary")
        self.btn_new.clicked.connect(lambda: self.ctl.new_note())
        self.btn_archive = QPushButton(icons.icon("archive", p.text), "  Arşiv")
        self.btn_archive.setCheckable(True)
        self.btn_archive.toggled.connect(self._toggle_archive)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(12)
        self.grid.setContentsMargins(0, 0, 6, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.grid_host)
        self.empty = label("Henüz not yok. “Yeni not” ile başla; notlar masaüstünde açık kalabilir.", "Muted", wrap=True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.setLayout(vbox(hbox(self.btn_new, self.btn_archive, None, spacing=8), scroll, self.empty, spacing=12))
        ctl.signals.notes_changed.connect(self.reload)
        self.reload()

    def _card_menu(self, note_id: int, pos):
        from PySide6.QtWidgets import QMenu
        p = theme.current()
        m = QMenu(self)
        m.addAction(icons.icon("external", p.text), "Aç", lambda: self.ctl.open_note(note_id))
        if self.show_archived:
            m.addAction(icons.icon("archive", p.text), "Arşivden çıkar",
                        lambda: self.ctl.set_note_archived(note_id, False))
        else:
            m.addAction(icons.icon("archive", p.text), "Arşivle", lambda: self.ctl.set_note_archived(note_id, True))
        m.addSeparator()
        m.addAction(icons.icon("trash", p.danger), "Kalıcı olarak sil", lambda: self.ctl.delete_note(note_id, self))
        m.exec(pos)

    def _toggle_archive(self, on: bool):
        self.show_archived = on
        self.reload()

    def set_query(self, q: str):
        self.query = q
        self.reload()

    def reload(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        notes = self.ctl.storage.list_notes(archived=self.show_archived, query=self.query)
        cols = 3
        for i, n in enumerate(notes):
            card = NoteCard(n)
            card.clicked.connect(self.ctl.open_note)
            card.menu_requested.connect(self._card_menu)
            self.grid.addWidget(card, i // cols, i % cols)
        for c in range(cols):
            self.grid.setColumnStretch(c, 1)
        self.grid.setRowStretch(len(notes) // cols + 1, 1)
        self.empty.setVisible(not notes)
        if not notes and self.show_archived:
            self.empty.setText("Arşivde not yok.")
        elif not notes:
            self.empty.setText("Henüz not yok. “Yeni not” ile başla; notlar masaüstünde açık kalabilir.")
