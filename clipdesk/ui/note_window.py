"""Masaüstünde açık kalan yapışkan not penceresi."""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QLineEdit, QMenu, QPlainTextEdit, QSizeGrip, QToolButton, QWidget

from ..models import NOTE_COLORS, Note
from . import icons
from .widgets import SpellHighlighter, add_shadow, hbox, label, vbox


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
        # macOS: araç pencereleri uygulama arka plana geçince gizlenir; panel kapanınca da masaüstünde kalsın
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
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
        self.btn_check.setText("☐")
        self.btn_more = self._tool("archive", "Arşivle", self.archive)
        self.btn_done = self._tool("check", "Tamamlandı (Tamamlandı sütununa taşı)",
                                   lambda: self.ctl.complete_note(self.note.id))
        self.btn_done.setText("✓")
        self.btn_shade = QToolButton()
        self.btn_shade.setText("▴")
        self.btn_shade.setToolTip("Tek satıra katla / aç (başlığa çift tıklamak da olur)")
        self.btn_shade.setAccessibleName("Katla")
        self.btn_shade.setCursor(Qt.PointingHandCursor)
        self.btn_shade.clicked.connect(lambda: self.set_shaded(not self.note.shaded, save=True))
        self.btn_delete = self._tool("trash", "Kalıcı olarak sil", lambda: self.ctl.delete_note(self.note.id, self))
        self.deleted = False
        self.btn_close = self._tool("close", "Kapat (not saklanır)", self.close)
        self.grip = QSizeGrip(self)
        self.reminder_label = label("")
        self.body_box = QWidget()
        self.body_box.setLayout(vbox(self.body, margins=(10, 0, 10, 0)))
        self.foot_box = QWidget()
        self.foot_box.setLayout(hbox(self.reminder_label, None, self.btn_done, self.btn_check, self.btn_more,
                                     self.btn_delete, self.grip, spacing=0, margins=(16, 0, 4, 4)))
        self.setLayout(vbox(
            hbox(self.title, self.btn_shade, self.btn_pin, self.btn_color, self.btn_bell, self.btn_close,
                 spacing=0, margins=(14, 10, 8, 0)),
            self.body_box, self.foot_box,
            spacing=4, margins=(10, 10, 10, 12)))
        self.title.installEventFilter(self)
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
        self._normal_h = note.h
        if note.shaded:
            self.set_shaded(True)
        ctl.signals.notes_changed.connect(self.refresh_from_storage)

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
        for b in (self.btn_shade, self.btn_done, self.btn_check):
            b.setStyleSheet(f"QToolButton {{ color: {self._muted(fg, bg)}; font-size: 14px; font-weight: 700; }}"
                            f" QToolButton:hover {{ color: {fg}; }}")
        for b in (self.btn_pin, self.btn_color, self.btn_bell, self.btn_more, self.btn_delete, self.btn_close):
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
        """Yalnız bu pencerenin sahip olduğu alanları yazar (sütun, öncelik vb. tahtada değişebilir)."""
        if self.deleted:
            return
        n = self.note
        n.title = self.title.text()[:200]
        n.body = self.body.toPlainText()
        n.x, n.y = self.x(), self.y()
        n.w = self.width()
        n.h = self._normal_h if n.shaded else self.height()
        self._saving = True
        try:
            self.ctl.storage.update_note(n.id, title=n.title, body=n.body, x=n.x, y=n.y, w=n.w, h=n.h,
                                         shaded=n.shaded)
            self.ctl.signals.notes_changed.emit()
        finally:
            self._saving = False

    def refresh_from_storage(self):
        """Tahtada yapılan değişiklikleri (renk, alarm, başlık…) açık pencereye yansıtır."""
        if self.deleted or getattr(self, "_saving", False):
            return
        fresh = self.ctl.storage.get_note(self.note.id)
        if fresh is None or fresh.archived:
            self.deleted = fresh is None
            self.close()
            return
        changed_look = (fresh.color, fresh.on_top, fresh.remind_at, fresh.reminded, fresh.repeat) != \
            (self.note.color, self.note.on_top, self.note.remind_at, self.note.reminded, self.note.repeat)
        for attr in ("color", "remind_at", "reminded", "repeat", "priority", "category", "tags", "column_id"):
            setattr(self.note, attr, getattr(fresh, attr))
        if not self.title.hasFocus() and fresh.title != self.title.text():
            self.title.blockSignals(True)
            self.title.setText(fresh.title)
            self.title.blockSignals(False)
            self.note.title = fresh.title
        if not self.body.hasFocus() and fresh.body != self.body.toPlainText():
            self.body.blockSignals(True)
            self.body.setPlainText(fresh.body)
            self.body.blockSignals(False)
            self.note.body = fresh.body
        if fresh.on_top != self.note.on_top:
            self.note.on_top = fresh.on_top
            self.setWindowFlag(Qt.WindowStaysOnTopHint, fresh.on_top)
            self.show()
        if changed_look:
            self.apply_color()

    def set_shaded(self, on: bool, save: bool = False):
        """Notu yalnız başlık çubuğu kalacak şekilde katlar (perde) ya da açar."""
        if on == self.note.shaded and (on == (not self.body_box.isVisible())):
            return
        if on:
            if not self.note.shaded:
                self._normal_h = self.height()
            self.body_box.hide()
            self.foot_box.hide()
            self.setMinimumSize(220, 0)
            self.resize(self.width(), 74)
            self.btn_shade.setText("▾")
        else:
            self.body_box.show()
            self.foot_box.show()
            self.setMinimumSize(220, 180)
            self.resize(self.width(), max(180, self._normal_h))
            self.btn_shade.setText("▴")
        self.note.shaded = on
        if save:
            self.save()

    def toggle_on_top(self):
        self.note.on_top = not self.note.on_top
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.note.on_top)
        self.show()
        self.apply_color()
        self.ctl.storage.update_note(self.note.id, on_top=self.note.on_top)

    def choose_color(self):
        m = QMenu(self)
        from ..models import NOTE_COLOR_NAMES as names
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
        self.ctl.storage.update_note(self.note.id, color=key)
        self.ctl.signals.notes_changed.emit()

    def set_reminder(self):
        from .note_dialogs import ReminderPicker
        dlg = ReminderPicker(self.note.remind_at, self, self.note.repeat)
        if dlg.exec():
            self.note.remind_at = dlg.value()
            self.note.repeat = "" if dlg.remove else dlg.repeat.currentData()
            self.note.reminded = False
            self.apply_color()
            self.ctl.storage.update_note(self.note.id, remind_at=self.note.remind_at, repeat=self.note.repeat,
                                         reminded=False)
            self.ctl.signals.notes_changed.emit()
            if self.note.remind_at:
                self.ctl.toast("Alarm kuruldu")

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
        if obj is self.title and ev.type() == QEvent.MouseButtonDblClick:
            self.set_shaded(not self.note.shaded, save=True)
            return True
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
        self.save()
        self.deleted = True               # kapanırken yeniden yazma
        self.ctl.storage.update_note(self.note.id, archived=True, is_open=False)
        self.ctl.toast("Not arşivlendi")
        self.close()
        self.ctl.signals.notes_changed.emit()

    def closeEvent(self, e):
        if self._save_timer.isActive():
            self._save_timer.stop()
        try:
            self.ctl.signals.notes_changed.disconnect(self.refresh_from_storage)
        except (RuntimeError, TypeError):
            pass
        if not self.deleted:
            self.save()
            if self.ctl.storage.note_is_empty(self.note.id):
                # İçine hiçbir şey yazılmamış not iz bırakmaz (çıkışta da açık sayılıp geri gelmesin)
                self.ctl.storage.delete_note(self.note.id)
                self.deleted = True
                if not getattr(self.ctl, "quitting", False):
                    self.ctl.signals.notes_changed.emit()
            elif not getattr(self.ctl, "quitting", False):
                self.ctl.storage.update_note(self.note.id, is_open=False)
                self.ctl.signals.notes_changed.emit()
        self.closed.emit(self.note.id)
        super().closeEvent(e)
