"""Masaüstünde açık kalan yapışkan not penceresi."""
from __future__ import annotations

import time

from PySide6.QtCore import QDateTime, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (QDateTimeEdit, QDialog, QDialogButtonBox, QLineEdit, QMenu, QPlainTextEdit,
                               QSizeGrip, QToolButton, QWidget)

from ..models import NOTE_COLORS, Note
from . import icons
from .widgets import SpellHighlighter, add_shadow, hbox, label, vbox


class ReminderDialog(QDialog):
    def __init__(self, current: float, parent=None, repeat: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Hatırlatıcı")
        self.edit = QDateTimeEdit()
        self.edit.setCalendarPopup(True)
        self.edit.setDisplayFormat("dd.MM.yyyy  HH:mm")
        start = QDateTime.fromSecsSinceEpoch(int(current)) if current else QDateTime.currentDateTime().addSecs(3600)
        self.edit.setDateTime(start)
        self.edit.setMinimumDateTime(QDateTime.currentDateTime())
        from PySide6.QtWidgets import QComboBox
        from ..actions import REPEATS
        self.repeat = QComboBox()
        for key, name in REPEATS.items():
            self.repeat.addItem(name, key)
        self.repeat.setCurrentIndex(max(0, self.repeat.findData(repeat)))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Kur")
        buttons.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        self.remove = False
        clear = buttons.addButton("Kaldır", QDialogButtonBox.DestructiveRole)
        clear.clicked.connect(self._remove)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.setLayout(vbox(label("Ne zaman hatırlatılsın?"), self.edit, label("Tekrar"), self.repeat, buttons,
                            spacing=10, margins=(18, 18, 18, 18)))

    def _remove(self):
        self.remove = True
        self.accept()


class NoteWindow(QWidget):
    closed = Signal(int)

    def __init__(self, ctl, note: Note):
        flags = Qt.Window | Qt.FramelessWindowHint | Qt.Tool
        if note.on_top:
            flags |= Qt.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.ctl = ctl
        self.note = note
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(220, 180)
        self._drag = None
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self.save)

        self.title = QLineEdit(note.title)
        self.title.setPlaceholderText("Başlık")
        self.title.setFrame(False)
        self.title.textChanged.connect(self._changed)
        self.body = QPlainTextEdit(note.body)
        self.body.setPlaceholderText("Not al…")
        self.body.setFrameStyle(0)
        self.body.textChanged.connect(self._changed)
        SpellHighlighter(self.body.document())
        self.body.viewport().installEventFilter(self)

        self.btn_pin = self._tool("pin", "Her zaman üstte", self.toggle_on_top)
        self.btn_color = self._tool("palette", "Renk", self.choose_color)
        self.btn_bell = self._tool("bell", "Hatırlatıcı", self.set_reminder)
        self.btn_check = self._tool("check", "Yapılacak kutusu ekle (satır başına ☐; tıklayınca işaretlenir)",
                                    self.toggle_checkbox)
        self.btn_more = self._tool("archive", "Arşivle", self.archive)
        self.btn_delete = self._tool("trash", "Kalıcı olarak sil", lambda: self.ctl.delete_note(self.note.id, self))
        self.deleted = False
        self.btn_close = self._tool("close", "Kapat (not saklanır)", self.close)
        self.grip = QSizeGrip(self)
        self.reminder_label = label("")
        self.setLayout(vbox(
            hbox(self.title, self.btn_check, self.btn_pin, self.btn_color, self.btn_bell, self.btn_more, self.btn_delete,
                 self.btn_close,
                 spacing=0, margins=(14, 10, 8, 0)),
            vbox(self.body, margins=(10, 0, 10, 0)),
            hbox(self.reminder_label, None, self.grip, margins=(16, 0, 4, 4)),
            spacing=4, margins=(10, 10, 10, 12)))
        self.apply_color()
        from .widgets import label_icon_buttons
        label_icon_buttons(self)
        self.title.setAccessibleName("Not başlığı")
        self.body.setAccessibleName("Not metni")
        self.resize(note.w, note.h)
        if note.x >= 0 and note.y >= 0 and self._on_screen(note.x, note.y):
            self.move(note.x, note.y)
        else:
            geo = QGuiApplication.primaryScreen().availableGeometry()
            self.move(geo.center() - QPoint(note.w // 2, note.h // 2))
        add_shadow(self, blur=30, alpha=70, dy=8)

    @staticmethod
    def _on_screen(x: int, y: int) -> bool:
        return any(s.availableGeometry().contains(QPoint(x + 40, y + 20)) for s in QGuiApplication.screens())

    def _tool(self, name, tip, fn) -> QToolButton:
        b = QToolButton()
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(fn)
        b.setProperty("icon_name", name)
        return b

    def apply_color(self):
        bg, fg = NOTE_COLORS.get(self.note.color, NOTE_COLORS["sun"])
        self._bg = QColor(bg)
        self.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; color: {fg}; font-weight: 700; font-size: 14px; padding: 2px; }}"
            f" QPlainTextEdit {{ background: transparent; border: none; color: {fg}; font-size: 13px;"
            f" selection-background-color: rgba(0,0,0,0.18); selection-color: {fg}; }}"
            f" QToolButton {{ border-radius: 7px; padding: 4px; }} QToolButton:hover {{ background: rgba(0,0,0,0.08); }}"
            f" QLabel {{ color: {fg}; font-size: 11px; }}")
        for b in (self.btn_check, self.btn_pin, self.btn_color, self.btn_bell, self.btn_more, self.btn_delete,
                  self.btn_close):
            name = b.property("icon_name")
            active = (name == "pin" and self.note.on_top) or (name == "bell" and self.note.remind_at and not self.note.reminded)
            b.setIcon(icons.icon(name, fg if active else self._muted(fg, bg), 16))
        if self.note.remind_at and not self.note.reminded:
            from ..actions import REPEATS
            rep = f" · {REPEATS[self.note.repeat].lower()}" if self.note.repeat in REPEATS and self.note.repeat else ""
            self.reminder_label.setText("⏰ " + time.strftime("%d.%m.%Y %H:%M", time.localtime(self.note.remind_at)) + rep)
        else:
            self.reminder_label.setText("")
        self.update()

    @staticmethod
    def _muted(fg: str, bg: str) -> str:
        a, b = QColor(fg), QColor(bg)
        mix = lambda x, y: int(x * 0.55 + y * 0.45)
        return QColor(mix(a.red(), b.red()), mix(a.green(), b.green()), mix(a.blue(), b.blue())).name()

    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(QColor(0, 0, 0, 22))
        qp.setBrush(self._bg)
        qp.drawRoundedRect(QRectF(self.rect()).adjusted(10.5, 10.5, -10.5, -12.5), 14, 14)

    # sürükleme
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 52:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self._changed()
        super().mouseReleaseEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._changed()

    def _changed(self):
        self._save_timer.start()

    def save(self):
        if self.deleted:
            return
        n = self.note
        n.title = self.title.text()[:200]
        n.body = self.body.toPlainText()
        n.x, n.y = self.x(), self.y()
        n.w, n.h = self.width(), self.height()
        self.ctl.storage.save_note(n)
        self.ctl.signals.notes_changed.emit()

    def toggle_on_top(self):
        self.note.on_top = not self.note.on_top
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.note.on_top)
        self.show()
        self.apply_color()
        self.save()

    def choose_color(self):
        m = QMenu(self)
        names = {"sun": "Sarı", "peach": "Şeftali", "rose": "Pembe", "lilac": "Lila", "sky": "Mavi",
                 "mint": "Nane", "slate": "Gri"}
        from PySide6.QtGui import QIcon, QPixmap
        for key, (bg, _fg) in NOTE_COLORS.items():
            pm = QPixmap(16, 16)
            pm.fill(QColor(bg))
            act = m.addAction(QIcon(pm), names.get(key, key))
            act.triggered.connect(lambda _=False, k=key: self._set_color(k))
        m.exec(self.btn_color.mapToGlobal(self.btn_color.rect().bottomLeft()))

    def _set_color(self, key: str):
        self.note.color = key
        self.apply_color()
        self.save()

    def set_reminder(self):
        dlg = ReminderDialog(self.note.remind_at, self, self.note.repeat)
        if dlg.exec():
            if dlg.remove:
                self.note.remind_at = 0
                self.note.repeat = ""
            else:
                self.note.remind_at = float(dlg.edit.dateTime().toSecsSinceEpoch())
                self.note.repeat = dlg.repeat.currentData()
            self.note.reminded = False
            self.apply_color()
            self.save()
            if self.note.remind_at:
                self.ctl.toast("Hatırlatıcı kuruldu")

    # yapılacaklar kutuları: "☐ " / "☑ " satır başında
    BOX_OPEN, BOX_DONE = "☐ ", "☑ "

    def toggle_checkbox(self):
        """İmlecin olduğu satıra kutu ekler; kutu varsa işaretler/işareti kaldırır."""
        from PySide6.QtGui import QTextCursor
        cur = self.body.textCursor()
        cur.movePosition(QTextCursor.StartOfBlock)
        line = cur.block().text()
        cur.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 2)
        if line.startswith(self.BOX_OPEN):
            cur.insertText(self.BOX_DONE)
        elif line.startswith(self.BOX_DONE):
            cur.insertText(self.BOX_OPEN)
        else:
            cur.clearSelection()
            cur.insertText(self.BOX_OPEN)
        self.body.setFocus()

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.body.viewport() and ev.type() == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
            cur = self.body.cursorForPosition(ev.position().toPoint())
            line = cur.block().text()
            col = cur.positionInBlock()
            if col <= 1 and (line.startswith(self.BOX_OPEN) or line.startswith(self.BOX_DONE)):
                self.body.setTextCursor(cur)
                self.toggle_checkbox()
                return True
        return super().eventFilter(obj, ev)

    def archive(self):
        self.note.archived = True
        self.note.is_open = False
        self.save()
        self.ctl.toast("Not arşivlendi")
        self.close()

    def closeEvent(self, e):
        if self._save_timer.isActive():
            self._save_timer.stop()
        if not self.deleted:
            self.note.is_open = False if not getattr(self.ctl, "quitting", False) else self.note.is_open
            self.save()
        self.closed.emit(self.note.id)
        super().closeEvent(e)
