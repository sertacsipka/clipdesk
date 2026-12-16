"""Not tahtasının sağında açılan düzenleme alanı: not uygulama içinde düzenlenir, yazdıkça kaydedilir."""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QDate, QLocale, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDateEdit, QFrame, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QWidget)

from ..actions import REPEATS
from ..models import NOTE_COLOR_NAMES, NOTE_COLORS, PRIORITIES
from . import icons, theme
from .note_dialogs import ReminderPicker, color_icon, quick_times
from .widgets import SpellHighlighter, hbox, label, vbox

PANE_WIDTH = 300


class NoteEditorPane(QFrame):
    closed = Signal()

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.note_id = None
        self._loading = False
        self.setObjectName("NoteEditor")
        self.setFixedWidth(PANE_WIDTH)
        self.setStyleSheet("#NoteEditor { background: rgba(127,127,127,0.07); border-radius: 14px; }")
        p = theme.current()
        self._timer = QTimer(self, singleShot=True, interval=500, timeout=self.save)

        self.header = label("Not", "SectionTitle")
        btn_close = QToolButton()
        btn_close.setIcon(icons.icon("close", p.muted, 16))
        btn_close.setToolTip("Kapat (değişiklikler kaydedildi)")
        btn_close.setAccessibleName("Düzenlemeyi kapat")
        btn_close.setAutoRaise(True)
        btn_close.clicked.connect(self.close_editor)

        self.title = QLineEdit()
        self.title.setPlaceholderText("Başlık")
        self.title.setAccessibleName("Not başlığı")
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText("Not al…")
        self.body.setAccessibleName("Not metni")
        self.body.setMinimumHeight(90)
        self.body.setMaximumHeight(140)
        SpellHighlighter(self.body.document())

        self.colors = QButtonGroup(self)
        swatches = []
        for key in NOTE_COLORS:
            b = QToolButton()
            b.setCheckable(True)
            b.setIcon(color_icon(key, 16))
            b.setToolTip(NOTE_COLOR_NAMES.get(key, key))
            b.setAccessibleName(NOTE_COLOR_NAMES.get(key, key))
            b.setProperty("color_key", key)
            b.setAutoRaise(True)
            self.colors.addButton(b)
            swatches.append(b)
        self.colors.buttonClicked.connect(lambda _b: self._changed())

        self.priority = QComboBox()
        for k, name in PRIORITIES.items():
            self.priority.addItem(name, k)
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.lineEdit().setPlaceholderText("Kategori")
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("#etiket #başka")

        # takvim: notun tarihi (alarmdan bağımsız; kartta 📅 olarak görünür, geçince kırmızı)
        self.has_date = QCheckBox("Tarih")
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setLocale(QLocale(QLocale.Turkish, QLocale.Turkey))      # "Pzt", Türkçe takvim
        self.date.setDisplayFormat("dd.MM.yyyy  ddd")
        self.date.setDate(QDate.currentDate())
        self.date.setAccessibleName("Notun tarihi")
        self.date.setEnabled(False)
        self.has_date.toggled.connect(self.date.setEnabled)

        # hatırlatıcı
        self.alarm_label = label("", "Muted", wrap=True)
        quick = []
        for text, ts in quick_times():
            b = QPushButton(text)
            b.setProperty("quick", True)
            b.clicked.connect(lambda _=False, t=ts, tx=text: self._quick_alarm(tx))
            quick.append(b)
        self._quick_buttons = quick
        self.btn_alarm = QPushButton(icons.icon("bell", p.text), "")
        self.btn_alarm.setToolTip("Hatırlatıcı: takvimden tarih, saat ve tekrar seç")
        self.btn_alarm.setAccessibleName("Hatırlatıcıyı takvimden kur")
        self.btn_alarm.clicked.connect(self._pick_alarm)
        self.btn_alarm_off = QToolButton()
        self.btn_alarm_off.setIcon(icons.icon("close", p.muted, 14))
        self.btn_alarm_off.setToolTip("Hatırlatıcıyı kaldır")
        self.btn_alarm_off.setAccessibleName("Hatırlatıcıyı kaldır")
        self.btn_alarm_off.setAutoRaise(True)
        self.btn_alarm_off.clicked.connect(self._clear_alarm)

        self.btn_to_cal = QPushButton(icons.icon("calendar", p.text), "")
        self.btn_to_cal.setToolTip("Takvime ekle: Outlook / Apple Takvim (.ics) ya da Google Takvim")
        self.btn_to_cal.setAccessibleName("Takvime ekle")
        self.btn_to_cal.clicked.connect(lambda: (self.save(), self.ctl.calendar_menu(
            self.note_id, self.btn_to_cal.mapToGlobal(self.btn_to_cal.rect().bottomLeft()), self)))
        self.btn_desktop = QPushButton(icons.icon("external", p.text), "  Masaüstünde göster")
        self.btn_desktop.clicked.connect(self._to_desktop)
        self.btn_done = QPushButton(icons.icon("check", p.text), "")
        self.btn_done.setToolTip("Tamamlandı (Tamamlandı sütununa taşı)")
        self.btn_done.clicked.connect(lambda: self.ctl.complete_note(self.note_id))
        self.btn_archive = QPushButton(icons.icon("archive", p.text), "")
        self.btn_archive.setToolTip("Arşivle")
        self.btn_archive.clicked.connect(self._archive)
        self.btn_delete = QPushButton(icons.icon("trash", p.danger), "")
        self.btn_delete.setToolTip("Kalıcı olarak sil")
        self.btn_delete.clicked.connect(self._delete)

        form = QWidget()
        self.has_date.setText("📅 Tarih")
        bell = label("⏰", "")
        form.setLayout(vbox(
            self.title,
            hbox(self.has_date, self.date, spacing=6),
            hbox(bell, self.alarm_label, None, self.btn_alarm_off, self.btn_alarm, spacing=4),
            hbox(*quick, spacing=4),
            self.body,
            hbox(*swatches, None, spacing=0),
            hbox(self.priority, self.category, spacing=6),
            self.tags,
            spacing=8, margins=(0, 0, 4, 0)))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(form)
        scroll.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.setLayout(vbox(hbox(self.header, None, btn_close, spacing=4), scroll,
                            self.btn_desktop,
                            hbox(self.btn_done, self.btn_archive, self.btn_to_cal, None, self.btn_delete, spacing=4),
                            spacing=8, margins=(12, 10, 12, 12)))

        for w in (self.title,):
            w.textChanged.connect(self._changed)
        self.body.textChanged.connect(self._changed)
        self.tags.textChanged.connect(self._changed)
        self.priority.currentIndexChanged.connect(self._changed)
        self.category.currentTextChanged.connect(self._changed)
        self.has_date.toggled.connect(self._changed)
        self.date.dateChanged.connect(self._changed)
        ctl.signals.notes_changed.connect(self._external_change)
        self.hide()

    # ------------------------------------------------------------------ yükleme
    def open_note(self, note_id: int, focus_title: bool = False):
        if self.note_id and self.note_id != note_id:
            self.close_editor(silent=True)
        n = self.ctl.storage.get_note(note_id)
        if n is None:
            return
        self.note_id = note_id
        self._load(n)
        self.show()
        (self.title if focus_title or not (n.title or n.body) else self.body).setFocus()

    def _load(self, n):
        self._loading = True
        try:
            self.header.setText("Yeni not" if not (n.title or n.body) else "Not")
            if self.title.text() != n.title:
                self.title.setText(n.title)
            if self.body.toPlainText() != n.body:
                self.body.setPlainText(n.body)
            for b in self.colors.buttons():
                b.setChecked(b.property("color_key") == n.color)
            self.priority.setCurrentIndex(max(0, self.priority.findData(n.priority)))
            cats = sorted({x.category for x in self.ctl.storage.list_notes() if x.category}, key=str.casefold)
            self.category.blockSignals(True)
            self.category.clear()
            self.category.addItems([""] + cats)
            self.category.setCurrentText(n.category)
            self.category.blockSignals(False)
            if self.tags.text() != n.tags:
                self.tags.setText(n.tags)
            self.has_date.setChecked(bool(n.due_at))
            self.date.setEnabled(bool(n.due_at))
            if n.due_at:
                self.date.setDate(QDate.fromString(time.strftime("%Y-%m-%d", time.localtime(n.due_at)), "yyyy-MM-dd"))
            self._show_alarm(n)
            self.btn_desktop.setText("  Masaüstünde öne getir" if n.is_open else "  Masaüstünde göster")
        finally:
            self._loading = False

    def _show_alarm(self, n):
        if n.remind_at and not n.reminded:
            rep = f" · {REPEATS[n.repeat].lower()}" if n.repeat in REPEATS and n.repeat else ""
            self.alarm_label.setText("⏰ " + time.strftime("%d.%m.%Y %H:%M", time.localtime(n.remind_at)) + rep)
            self.btn_alarm_off.setVisible(True)
        else:
            self.alarm_label.setText("Hatırlatıcı yok")
            self.btn_alarm_off.setVisible(False)

    def _external_change(self):
        """Masaüstü penceresinden ya da kart menüsünden yapılan değişiklikleri yansıt (yazarken dokunma)."""
        if self.note_id is None or not self.isVisible() or self._timer.isActive():
            return
        n = self.ctl.storage.get_note(self.note_id)
        if n is None or n.archived:
            self.note_id = None
            self.hide()
            self.closed.emit()
            return
        if self.title.hasFocus() or self.body.hasFocus() or self.tags.hasFocus():
            self._show_alarm(n)
            return
        self._load(n)

    # ------------------------------------------------------------------ kaydetme
    def _changed(self, *_):
        if not self._loading and self.note_id:
            self._timer.start()

    def save(self):
        if not self.note_id:
            return
        self._timer.stop()
        checked = self.colors.checkedButton()
        tags = " ".join(t if t.startswith("#") else "#" + t
                        for t in self.tags.text().replace(",", " ").split() if t.strip("#"))[:200]
        due = 0.0
        if self.has_date.isChecked():
            d = self.date.date()
            due = datetime(d.year(), d.month(), d.day(), 12, 0).timestamp()
        self.ctl.storage.update_note(
            self.note_id, title=self.title.text().strip()[:200], body=self.body.toPlainText(),
            color=checked.property("color_key") if checked else "sun", priority=int(self.priority.currentData()),
            category=self.category.currentText().strip()[:40], tags=tags, due_at=due)
        self.header.setText("Not")
        self.ctl.signals.notes_changed.emit()

    def close_editor(self, silent: bool = False):
        if self.note_id:
            self.save()
            if self.ctl.storage.note_is_empty(self.note_id) and self.note_id not in self.ctl.note_windows:
                self.ctl.storage.delete_note(self.note_id)       # hiçbir şey yazılmadıysa iz bırakma
                self.ctl.signals.notes_changed.emit()
        self.note_id = None
        if not silent:
            self.hide()
            self.closed.emit()

    # ------------------------------------------------------------------ alarm
    def _quick_alarm(self, text: str):
        ts = dict(quick_times())[text]          # tıklandığı ana göre yeniden hesapla
        self.save()
        self.ctl.storage.update_note(self.note_id, remind_at=ts, repeat="", reminded=False)
        self.ctl.signals.notes_changed.emit()
        self._show_alarm(self.ctl.storage.get_note(self.note_id))
        self.ctl.toast("Hatırlatıcı kuruldu: " + time.strftime("%d.%m %H:%M", time.localtime(ts)))

    def _pick_alarm(self):
        n = self.ctl.storage.get_note(self.note_id)
        if n is None:
            return
        start = n.remind_at
        if not start and self.has_date.isChecked():       # takvim tarihi varsa o günün 09:00'u önerilir
            d = self.date.date()
            start = datetime(d.year(), d.month(), d.day(), 9, 0).timestamp()
        d = ReminderPicker(start, self, n.repeat)
        if d.exec():
            self.save()
            self.ctl.storage.update_note(self.note_id, remind_at=d.value(),
                                         repeat="" if d.remove else d.repeat.currentData(), reminded=False)
            self.ctl.signals.notes_changed.emit()
            self._show_alarm(self.ctl.storage.get_note(self.note_id))

    def _clear_alarm(self):
        self.ctl.storage.update_note(self.note_id, remind_at=0, repeat="", reminded=False)
        self.ctl.signals.notes_changed.emit()
        self._show_alarm(self.ctl.storage.get_note(self.note_id))

    # ------------------------------------------------------------------ eylemler
    def _to_desktop(self):
        self.save()
        self.ctl.open_note(self.note_id)

    def _archive(self):
        nid = self.note_id
        self.save()
        self.note_id = None
        self.hide()
        self.ctl.set_note_archived(nid, True)

    def _delete(self):
        nid = self.note_id
        if self.ctl.delete_note(nid, self):
            self.note_id = None
            self.hide()
            self.closed.emit()

    def hideEvent(self, e):
        if self._timer.isActive():
            self.save()
        super().hideEvent(e)
