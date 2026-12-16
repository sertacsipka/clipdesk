"""Not takvimi: masaüstünde kart gibi açık kalabilen pencere. Notlu günler vurgulanır; seçilen günün ve
yaklaşan 30 günün notları listelenir. Notlar Outlook / Apple Takvim (.ics) ya da Google Takvim'e eklenebilir."""
from __future__ import annotations

import time

from PySide6.QtCore import QDate, QLocale, Qt
from PySide6.QtGui import QColor, QFont, QTextCharFormat
from PySide6.QtWidgets import (QCalendarWidget, QListWidget, QListWidgetItem, QPushButton, QToolButton,
                               QWidget)

from .. import calendar_export as cal
from ..models import NOTE_COLORS
from . import icons, theme
from .widgets import hbox, label, vbox


class CalendarWindow(QWidget):
    def __init__(self, ctl):
        super().__init__(None, Qt.Window | Qt.Tool)
        self.ctl = ctl
        self.setWindowTitle("ClipDesk · Not takvimi")
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)        # panel kapanınca da masaüstünde kalsın
        self.resize(380, 620)
        p = theme.current()
        self.cal = QCalendarWidget()
        self.cal.setLocale(QLocale(QLocale.Turkish, QLocale.Turkey))
        self.cal.setFirstDayOfWeek(Qt.Monday)
        self.cal.setGridVisible(False)
        self.cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.cal.selectionChanged.connect(self.refresh_list)
        self.cal.currentPageChanged.connect(lambda *_: self.refresh_marks())
        self.day_title = label("", "SectionTitle")
        self.list = QListWidget()
        self.list.setToolTip("Tıkla: notu Notlar ekranında aç · çift tıkla: masaüstünde göster · sağ tık: takvime ekle")
        self.list.itemClicked.connect(lambda it: self.ctl.open_note_in_panel(it.data(Qt.UserRole)))
        self.list.itemDoubleClicked.connect(lambda it: self.ctl.open_note(it.data(Qt.UserRole)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._item_menu)
        self.btn_pin = QToolButton()
        self.btn_pin.setCheckable(True)
        self.btn_pin.setIcon(icons.icon("pin", p.muted, 16))
        self.btn_pin.setToolTip("Her zaman üstte")
        self.btn_pin.setAccessibleName("Her zaman üstte")
        self.btn_pin.toggled.connect(self._pin)
        btn_today = QPushButton("Bugün")
        btn_today.clicked.connect(lambda: self.cal.setSelectedDate(QDate.currentDate()))
        btn_export = QPushButton(icons.icon("calendar", p.text), "  Takvime aktar…")
        btn_export.setToolTip("Tarihli bütün notları tek bir .ics dosyası olarak kaydet "
                              "(Outlook, Apple Takvim, Google Takvim'e içe aktarılır)")
        btn_export.clicked.connect(lambda: self.ctl.export_calendar_ics(self))
        self.upcoming = label("", "Muted", wrap=True)
        self.setLayout(vbox(hbox(label("Not takvimi", "SectionTitle"), None, btn_today, self.btn_pin, spacing=4),
                            self.cal, self.day_title, self.list, self.upcoming, btn_export,
                            spacing=8, margins=(14, 12, 14, 14)))
        ctl.signals.notes_changed.connect(self.refresh)
        self.refresh()

    def _pin(self, on: bool):
        self.ctl.platform.set_topmost(self, on)
        self.btn_pin.setIcon(icons.icon("pin", theme.current().accent if on else theme.current().muted, 16))

    # ------------------------------------------------------------------ veri
    def _dated(self):
        return [n for n in self.ctl.storage.list_notes() if cal.has_date(n)]

    def refresh(self):
        self.refresh_marks()
        self.refresh_list()

    def refresh_marks(self):
        self.cal.setDateTextFormat(QDate(), QTextCharFormat())          # önceki vurguları temizle
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold)
        fmt.setBackground(QColor(theme.current().accent).lighter(185))
        late = QTextCharFormat(fmt)
        late.setForeground(QColor("#E03131"))
        today = time.strftime("%Y-%m-%d")
        for n in self._dated():
            key = cal.day_key(n)
            if key:
                d = QDate.fromString(key, "yyyy-MM-dd")
                self.cal.setDateTextFormat(d, late if key < today and n.due_at and not n.remind_at else fmt)

    def refresh_list(self):
        sel = self.cal.selectedDate().toString("yyyy-MM-dd")
        notes = sorted(self._dated(), key=lambda n: (cal.day_key(n) or "", n.remind_at or n.due_at))
        today_notes = [n for n in notes if cal.day_key(n) == sel]
        loc = QLocale(QLocale.Turkish, QLocale.Turkey)
        self.day_title.setText(loc.toString(self.cal.selectedDate(), "d MMMM yyyy, dddd"))
        self.list.clear()
        for n in today_notes:
            when = time.strftime("%H:%M", time.localtime(n.remind_at)) if n.remind_at and not n.reminded else "Tüm gün"
            it = QListWidgetItem(f"{when}   {n.title or n.body.strip().split(chr(10), 1)[0][:60] or 'Adsız not'}")
            it.setData(Qt.UserRole, n.id)
            it.setBackground(QColor(NOTE_COLORS.get(n.color, NOTE_COLORS['sun'])[0]))
            it.setForeground(QColor(NOTE_COLORS.get(n.color, NOTE_COLORS['sun'])[1]))
            self.list.addItem(it)
        if not today_notes:
            it = QListWidgetItem("Bu gün için not yok")
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)
        today = time.strftime("%Y-%m-%d")
        limit = time.strftime("%Y-%m-%d", time.localtime(time.time() + 30 * 86400))
        soon = [n for n in notes if today <= (cal.day_key(n) or "") <= limit]
        self.upcoming.setText(f"Önümüzdeki 30 günde {len(soon)} tarihli not" if soon else "Önümüzdeki 30 günde tarihli not yok")

    def _item_menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None or not it.data(Qt.UserRole):
            return
        self.ctl.calendar_menu(it.data(Qt.UserRole), self.list.viewport().mapToGlobal(pos), self)

    def closeEvent(self, e):
        try:
            self.ctl.signals.notes_changed.disconnect(self.refresh)
        except (RuntimeError, TypeError):
            pass
        self.ctl.calendar_window = None
        super().closeEvent(e)
