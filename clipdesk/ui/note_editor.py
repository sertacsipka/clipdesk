"""Not tahtasının sağında açılan düzenleme alanı: not uygulama içinde düzenlenir, yazdıkça kaydedilir."""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QDate, QLocale, QRegularExpression, Qt, QTimer, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDateEdit, QFrame, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QWidget)

from ..actions import REPEATS
from ..models import NOTE_COLOR_NAMES, NOTE_COLORS, PRIORITIES
from . import icons, theme
from .note_dialogs import color_icon, quick_times
from .widgets import SpellHighlighter, hbox, label, vbox

PANE_WIDTH = 300
TIME_SLOTS = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)]


def parse_time(text: str):
    """'14:30', '14.30', '1430', '9:05' → (saat, dakika); geçersizse None."""
    t = text.strip().replace(".", ":")
    if ":" not in t and t.isdigit() and len(t) in (3, 4):
        t = t[:-2] + ":" + t[-2:]
    try:
        h, m = (int(x) for x in t.split(":"))
    except ValueError:
        return None
    return (h, m) if 0 <= h <= 23 and 0 <= m <= 59 else None


class NoteEditorPane(QFrame):
    closed = Signal()

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.note_id = None
        self._loading = False
        self._saving = False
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

        # saat (hatırlatıcı): tarih satırının hemen altında, açılır pencere yok
        self.has_time = QCheckBox("⏰ Saat")
        self.has_time.setToolTip("İşaretlersen seçilen gün ve saatte hatırlatılır")
        self.time = QComboBox()
        self.time.setEditable(True)
        self.time.addItems(TIME_SLOTS)
        self.time.setMaxVisibleItems(12)
        self.time.lineEdit().setValidator(QRegularExpressionValidator(
            QRegularExpression(r"^([01]?\d|2[0-3])([:.]?[0-5]\d)?$")))
        self.time.setCurrentText("09:00")
        self.time.setAccessibleName("Hatırlatma saati")
        self.time.setToolTip("Listeden seç ya da yaz (örn. 14:20)")
        self.repeat = QComboBox()
        for key, name in REPEATS.items():
            self.repeat.addItem(name, key)
        self.repeat.setAccessibleName("Tekrar")
        self.time.setEnabled(False)
        self.repeat.setEnabled(False)
        for cb in (self.has_date, self.has_time):
            cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)     # yazısı sıkışıp kaybolmasın
        self.time.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.repeat.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.repeat_label = label("🔁 Tekrar", "")
        self.repeat_row = QWidget()
        self.repeat_row.setVisible(False)
        self.alarm_hint = label("", "Muted", wrap=True)
        quick = []
        for text, _ts in quick_times():
            b = QPushButton(text)
            b.setProperty("quick", True)
            b.clicked.connect(lambda _=False, tx=text: self._quick_alarm(tx))
            quick.append(b)
        self._quick_buttons = quick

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
        w = max(self.has_date.sizeHint().width(), self.has_time.sizeHint().width(),
                self.repeat_label.sizeHint().width())
        for x in (self.has_date, self.has_time, self.repeat_label):
            x.setFixedWidth(w)                         # üç satır hizalı dursun
        self.repeat_row.setLayout(hbox(self.repeat_label, self.repeat, spacing=6, margins=(0, 0, 0, 0)))
        form.setLayout(vbox(
            self.title,
            hbox(self.has_date, self.date, spacing=6),
            hbox(self.has_time, self.time, spacing=6),
            self.repeat_row,
            self.alarm_hint,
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
        self.has_date.toggled.connect(self._date_toggled)
        self.has_time.toggled.connect(self._time_toggled)
        self.date.dateChanged.connect(self._schedule_changed)
        self.time.currentTextChanged.connect(self._schedule_changed)
        self.repeat.currentIndexChanged.connect(self._schedule_changed)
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
            self._load_schedule(n)
            self.btn_desktop.setText("  Masaüstünde öne getir" if n.is_open else "  Masaüstünde göster")
        finally:
            self._loading = False

    def _load_schedule(self, n):
        """Tarih, saat ve tekrar alanlarını nottan doldurur (sinyaller kapalı)."""
        widgets = (self.has_date, self.date, self.has_time, self.time, self.repeat)
        for w in widgets:
            w.blockSignals(True)
        try:
            alarm = bool(n.remind_at and not n.reminded)
            ts = n.remind_at if alarm else n.due_at
            self.has_date.setChecked(bool(ts))
            if ts:
                self.date.setDate(QDate.fromString(time.strftime("%Y-%m-%d", time.localtime(ts)), "yyyy-MM-dd"))
            self.has_time.setChecked(alarm)
            if alarm:
                self.time.setCurrentText(time.strftime("%H:%M", time.localtime(n.remind_at)))
            self.repeat.setCurrentIndex(max(0, self.repeat.findData(n.repeat if alarm else "")))
        finally:
            for w in widgets:
                w.blockSignals(False)
        self._sync_enabled()
        self._update_hint()

    def _sync_enabled(self):
        self.date.setEnabled(self.has_date.isChecked())
        self.time.setEnabled(self.has_time.isChecked())
        self.repeat.setEnabled(self.has_time.isChecked())
        self.repeat_row.setVisible(self.has_time.isChecked())

    def _date_toggled(self, on: bool):
        if not on and self.has_time.isChecked():
            self.has_time.blockSignals(True)
            self.has_time.setChecked(False)           # tarihsiz saat olmaz
            self.has_time.blockSignals(False)
        self._schedule_changed()

    def _time_toggled(self, on: bool):
        if on and not self.has_date.isChecked():
            self.has_date.blockSignals(True)
            self.has_date.setChecked(True)            # saat seçilince gün bugün (saat geçtiyse yarın)
            self.has_date.blockSignals(False)
            hm = parse_time(self.time.currentText()) or (9, 0)
            today = datetime.now()
            when = today.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
            self.date.blockSignals(True)
            self.date.setDate(QDate.currentDate().addDays(1 if when <= today else 0))
            self.date.blockSignals(False)
        self._schedule_changed()

    def _schedule_changed(self, *_):
        self._sync_enabled()
        self._update_hint()
        self._changed()

    def reminder_ts(self) -> float:
        """Seçili gün ve saatin zaman damgası; saat kapalı ya da geçersizse 0."""
        if not (self.has_time.isChecked() and self.has_date.isChecked()):
            return 0.0
        hm = parse_time(self.time.currentText())
        if hm is None:
            return 0.0
        d = self.date.date()
        return datetime(d.year(), d.month(), d.day(), hm[0], hm[1]).timestamp()

    def _update_hint(self):
        if not self.has_time.isChecked():
            self.alarm_hint.setText("Saat seçersen o gün ve saatte hatırlatılır." if self.has_date.isChecked()
                                    else "")
            self.alarm_hint.setVisible(self.has_date.isChecked())
            return
        ts = self.reminder_ts()
        self.alarm_hint.setVisible(True)
        if not ts:
            self.alarm_hint.setText("Saati 14:30 gibi yaz.")
        elif ts <= time.time() and not self.repeat.currentData():
            self.alarm_hint.setText("⚠️ Bu saat geçti; hatırlatma çalmaz.")
        else:
            rep = self.repeat.currentData()
            self.alarm_hint.setText("Hatırlatma: " + QLocale(QLocale.Turkish, QLocale.Turkey).toString(
                self.date.date(), "d MMMM ddd") + time.strftime(" %H:%M", time.localtime(ts))
                + (f" · {REPEATS[rep].lower()}" if rep else ""))

    def _external_change(self):
        """Masaüstü penceresinden ya da kart menüsünden yapılan değişiklikleri yansıt (yazarken dokunma)."""
        if self.note_id is None or not self.isVisible() or self._timer.isActive() or self._saving:
            return
        n = self.ctl.storage.get_note(self.note_id)
        if n is None or n.archived:
            self.note_id = None
            self.hide()
            self.closed.emit()
            return
        if self.title.hasFocus() or self.body.hasFocus() or self.tags.hasFocus():
            if not (self.time.hasFocus() or self._timer.isActive()):
                self._load_schedule(n)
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
        n = self.ctl.storage.get_note(self.note_id)
        if n is not None:
            remind, rep = self.reminder_ts(), (self.repeat.currentData() or "")
            if remind and remind <= time.time() and not rep:
                remind = 0.0                                 # geçmiş saat: kurulmaz (ipucu uyarır)
            active = bool(n.remind_at and not n.reminded)
            if remind and (remind != n.remind_at or rep != n.repeat or not active):
                self.ctl.storage.update_note(self.note_id, remind_at=remind, repeat=rep, reminded=False)
            elif not remind and active and not self.has_time.isChecked():
                self.ctl.storage.update_note(self.note_id, remind_at=0, repeat="", reminded=False)
        self.ctl.storage.update_note(
            self.note_id, title=self.title.text().strip()[:200], body=self.body.toPlainText(),
            color=checked.property("color_key") if checked else "sun", priority=int(self.priority.currentData()),
            category=self.category.currentText().strip()[:40], tags=tags, due_at=due)
        self.header.setText("Not")
        self._saving = True                      # kendi kaydımız alanları yeniden doldurmasın
        try:
            self.ctl.signals.notes_changed.emit()
        finally:
            self._saving = False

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
        lt = time.localtime(ts)
        for w in (self.has_date, self.date, self.has_time, self.time, self.repeat):
            w.blockSignals(True)
        self.has_date.setChecked(True)
        self.date.setDate(QDate(lt.tm_year, lt.tm_mon, lt.tm_mday))
        self.has_time.setChecked(True)
        self.time.setCurrentText(time.strftime("%H:%M", lt))
        self.repeat.setCurrentIndex(0)
        for w in (self.has_date, self.date, self.has_time, self.time, self.repeat):
            w.blockSignals(False)
        self._sync_enabled()
        self._update_hint()
        self.save()
        self.ctl.toast("Hatırlatıcı kuruldu: " + time.strftime("%d.%m %H:%M", lt))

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
