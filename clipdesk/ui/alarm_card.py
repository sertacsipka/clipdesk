"""Alarm zamanı gelince ekranın sağ altında öne çıkan uyarı kartı.

Kart odak çalmaz (yazmaya devam edilebilir); kapatılana ya da bir işlem seçilene kadar durur.
Ertele: 5 dk · 15 dk · 1 saat · özel süre · Notu aç · ✓ Tamamlandı.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QInputDialog, QLabel, QMenu, QPushButton, QToolButton, QWidget

from ..models import NOTE_COLORS, Note
from .widgets import add_shadow, hbox, vbox

SNOOZES = [("5 dk", 5 * 60), ("15 dk", 15 * 60), ("1 saat", 3600)]


class AlarmCard(QWidget):
    closed = Signal(int)

    def __init__(self, ctl, note: Note):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.ctl = ctl
        self.note = note
        self.setAttribute(Qt.WA_TranslucentBackground)
        # macOS: araç pencereleri uygulama arka plana geçince gizlenir; panel kapanınca da masaüstünde kalsın
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFixedWidth(360)
        bg, fg = NOTE_COLORS.get(note.color, NOTE_COLORS["sun"])
        self._bg = QColor(bg)
        self.setStyleSheet(
            f"QLabel {{ color: {fg}; background: transparent; }}"
            f" QPushButton {{ color: {fg}; background: rgba(0,0,0,0.07); border: none; border-radius: 8px;"
            f" padding: 6px 10px; font-weight: 600; }} QPushButton:hover {{ background: rgba(0,0,0,0.14); }}"
            f" QPushButton#Done {{ background: #2F9E44; color: #FFFFFF; }}"
            f" QToolButton {{ color: {fg}; border: none; font-size: 15px; }}")
        head = QLabel("⏰  Hatırlatma · " + time.strftime("%H:%M", time.localtime()))
        hf = head.font()
        hf.setPointSizeF(max(8.0, hf.pointSizeF() - 1))
        head.setFont(hf)
        title = QLabel(note.title or note.body.strip().split("\n", 1)[0][:80] or "Hatırlatma")
        tf = title.font()
        tf.setBold(True)
        tf.setPointSizeF(tf.pointSizeF() + 2)
        title.setFont(tf)
        title.setWordWrap(True)
        rows = [hbox(head, None, self._close_button(), spacing=4), title]
        body = note.body.strip()
        if note.title and body:
            b = QLabel(body[:220] + ("…" if len(body) > 220 else ""))
            b.setWordWrap(True)
            rows.append(b)
        self.btn_snooze = QPushButton("Ertele ▾")
        self.btn_snooze.clicked.connect(self._snooze_menu)
        btn_open = QPushButton("Notu aç")
        btn_open.clicked.connect(self._open)
        btn_done = QPushButton("✓ Tamamlandı")
        btn_done.setObjectName("Done")
        btn_done.clicked.connect(self._done)
        quick = [QPushButton(text) for text, _ in SNOOZES]
        for b, (_, secs) in zip(quick, SNOOZES):
            b.setToolTip(f"{b.text()} ertele")
            b.clicked.connect(lambda _=False, s=secs: self._snooze(s))
        rows.append(hbox(*quick, self.btn_snooze, None, spacing=4))
        rows.append(hbox(btn_open, None, btn_done, spacing=6))
        self.setLayout(vbox(*rows, spacing=8, margins=(24, 20, 24, 22)))
        add_shadow(self, blur=34, alpha=90, dy=8)
        self.setAccessibleName("Hatırlatma: " + title.text())

    def _close_button(self):
        b = QToolButton()
        b.setText("✕")
        b.setToolTip("Kapat")
        b.setAccessibleName("Kapat")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self.close)
        return b

    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(QColor(0, 0, 0, 30))
        qp.setBrush(self._bg)
        qp.drawRoundedRect(QRectF(self.rect()).adjusted(10.5, 8.5, -10.5, -12.5), 16, 16)

    def _snooze_menu(self):
        m = QMenu(self)
        for text, secs in SNOOZES:
            m.addAction(text, lambda s=secs: self._snooze(s))
        m.addSeparator()
        m.addAction("Özel süre…", self._custom)
        m.exec(self.btn_snooze.mapToGlobal(self.btn_snooze.rect().bottomLeft()))

    def _custom(self):
        mins, ok = QInputDialog.getInt(self, "Ertele", "Kaç dakika sonra yeniden hatırlatılsın?", 30, 1, 7 * 24 * 60)
        if ok:
            self._snooze(mins * 60)

    def _snooze(self, seconds: int):
        self.ctl.snooze_note(self.note.id, seconds)
        self.close()

    def _open(self):
        self.ctl.open_note(self.note.id)
        self.close()

    def _done(self):
        self.ctl.complete_note(self.note.id)
        self.close()

    def closeEvent(self, e):
        self.closed.emit(self.note.id)
        super().closeEvent(e)
