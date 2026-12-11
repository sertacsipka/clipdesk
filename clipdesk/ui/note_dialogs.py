"""Not kartı düzenleme penceresi ve hızlı alarm seçimi."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QLineEdit,
                               QPlainTextEdit, QPushButton, QToolButton)

from ..actions import REPEATS
from ..models import NOTE_COLOR_NAMES, NOTE_COLORS, PRIORITIES, Note
from .widgets import SpellHighlighter, hbox, label, vbox


def quick_times() -> list:
    """(etiket, zaman damgası) — +15 dk, +1 saat, Yarın 09:00."""
    now = datetime.now()
    tomorrow = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    return [("+15 dk", (now + timedelta(minutes=15)).timestamp()),
            ("+1 saat", (now + timedelta(hours=1)).timestamp()),
            ("Yarın 09:00", tomorrow.timestamp())]


def color_icon(key: str, size: int = 16) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(QColor(NOTE_COLORS[key][0]))
    return QIcon(pm)


class ReminderPicker(QDialog):
    """Hızlı düğmeler (+15 dk, +1 saat, Yarın 09:00) + tarih/saat + tekrar."""

    def __init__(self, current: float, parent=None, repeat: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Alarm")
        self.remove = False
        self.edit = QDateTimeEdit()
        self.edit.setCalendarPopup(True)
        self.edit.setDisplayFormat("dd.MM.yyyy  HH:mm")
        start = QDateTime.fromSecsSinceEpoch(int(current)) if current and current > time.time() \
            else QDateTime.currentDateTime().addSecs(3600)
        self.edit.setDateTime(start)
        self.edit.setMinimumDateTime(QDateTime.currentDateTime())
        quick = []
        for text, ts in quick_times():
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, t=ts: self._quick(t))
            quick.append(b)
        self.repeat = QComboBox()
        for key, name in REPEATS.items():
            self.repeat.addItem(name, key)
        self.repeat.setCurrentIndex(max(0, self.repeat.findData(repeat)))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Kur")
        buttons.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        clear = buttons.addButton("Kaldır", QDialogButtonBox.DestructiveRole)
        clear.clicked.connect(self._remove)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.setLayout(vbox(label("Ne zaman hatırlatılsın?"), hbox(*quick, spacing=6), self.edit,
                            label("Tekrar"), self.repeat, buttons, spacing=10, margins=(18, 18, 18, 18)))

    def _quick(self, ts: float):
        self.edit.setDateTime(QDateTime.fromSecsSinceEpoch(int(ts)))
        self.accept()

    def _remove(self):
        self.remove = True
        self.accept()

    def value(self) -> float:
        return 0.0 if self.remove else float(self.edit.dateTime().toSecsSinceEpoch())


class NoteEditDialog(QDialog):
    """Kartın tüm alanları: başlık, metin, renk, öncelik, kategori, #etiketler, alarm."""

    def __init__(self, note: Note, categories, parent=None, new: bool = False):
        super().__init__(parent)
        self.note = note
        self.setWindowTitle("Yeni not" if new else "Notu düzenle")
        self.resize(460, 480)
        self.popout = False
        self.title = QLineEdit(note.title)
        self.title.setPlaceholderText("Başlık")
        self.body = QPlainTextEdit(note.body)
        self.body.setPlaceholderText("Not…")
        SpellHighlighter(self.body.document())
        self.colors = QButtonGroup(self)
        swatches = []
        for key in NOTE_COLORS:
            b = QToolButton()
            b.setCheckable(True)
            b.setIcon(color_icon(key, 18))
            b.setToolTip(NOTE_COLOR_NAMES.get(key, key))
            b.setAccessibleName(NOTE_COLOR_NAMES.get(key, key))
            b.setProperty("color_key", key)
            b.setChecked(key == note.color)
            self.colors.addButton(b)
            swatches.append(b)
        self.priority = QComboBox()
        for k, name in PRIORITIES.items():
            self.priority.addItem(name, k)
        self.priority.setCurrentIndex(max(0, self.priority.findData(note.priority)))
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems([""] + sorted(set(categories), key=str.casefold))
        self.category.setCurrentText(note.category)
        self.category.lineEdit().setPlaceholderText("Kategori")
        self.tags = QLineEdit(note.tags)
        self.tags.setPlaceholderText("#etiket #başka")
        self.remind_at, self.repeat = note.remind_at, note.repeat
        self.alarm_label = label("", "Muted")
        btn_alarm = QPushButton("Alarm…")
        btn_alarm.clicked.connect(self._alarm)
        quick = []
        for text, ts in quick_times():
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, t=ts: self._set_alarm(t, ""))
            quick.append(b)
        self._update_alarm()
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Kaydet")
        buttons.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        pop = buttons.addButton("Masaüstüne çıkar", QDialogButtonBox.ActionRole)
        pop.clicked.connect(self._popout)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.setLayout(vbox(
            self.title, self.body,
            hbox(label("Renk"), *swatches, None, spacing=2),
            hbox(label("Öncelik"), self.priority, label("Kategori"), self.category, spacing=8),
            self.tags,
            hbox(label("Alarm"), self.alarm_label, None, spacing=8),
            hbox(*quick, btn_alarm, None, spacing=6),
            buttons, spacing=10, margins=(18, 18, 18, 18)))
        (self.title if not note.title else self.body).setFocus()

    def _popout(self):
        self.popout = True
        self.accept()

    def _alarm(self):
        d = ReminderPicker(self.remind_at, self, self.repeat)
        if d.exec():
            self._set_alarm(d.value(), "" if d.remove else d.repeat.currentData())

    def _set_alarm(self, ts: float, repeat: str):
        self.remind_at, self.repeat = ts, repeat
        self._update_alarm()

    def _update_alarm(self):
        if self.remind_at:
            rep = f" · {REPEATS[self.repeat].lower()}" if self.repeat in REPEATS and self.repeat else ""
            self.alarm_label.setText("⏰ " + time.strftime("%d.%m.%Y %H:%M", time.localtime(self.remind_at)) + rep)
        else:
            self.alarm_label.setText("Yok")

    def apply(self) -> Note:
        n = self.note
        n.title = self.title.text().strip()[:200]
        n.body = self.body.toPlainText()
        checked = self.colors.checkedButton()
        if checked is not None:
            n.color = checked.property("color_key")
        n.priority = int(self.priority.currentData())
        n.category = self.category.currentText().strip()[:40]
        n.tags = " ".join(t if t.startswith("#") else "#" + t
                          for t in self.tags.text().replace(",", " ").split() if t.strip("#"))[:200]
        if (self.remind_at, self.repeat) != (n.remind_at, n.repeat):
            n.remind_at, n.repeat = self.remind_at, self.repeat
            n.reminded = False
        return n
