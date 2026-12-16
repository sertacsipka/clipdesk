"""Notlar: Kanban not tahtası (sütunlar, sürükle-bırak kartlar, filtreler) ve masaüstü notlarına çıkış."""
from __future__ import annotations

import time

from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QColorDialog, QComboBox, QFrame, QInputDialog, QLabel, QMenu,
                               QMessageBox, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ..models import NOTE_COLOR_NAMES, NOTE_COLORS, PRIORITIES, PRIORITY_COLORS, Note, NoteColumn
from . import icons, theme
from .note_dialogs import color_icon
from .widgets import hbox, label, relative_time, vbox

NOTE_MIME = "application/x-clipdesk-note"
COLUMN_WIDTH = 236


def _chip(text: str, fg: str, bg: str = "rgba(0,0,0,0.07)") -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet(f"QLabel {{ color: {fg}; background: {bg}; border-radius: 6px; padding: 1px 6px;"
                      f" font-size: 10px; font-weight: 600; }}")
    return lab


class NoteCard(QFrame):
    clicked = Signal(int)
    double_clicked = Signal(int)
    menu_requested = Signal(int, object)

    def __init__(self, note: Note, done: bool = False, parent=None, selected: bool = False):
        super().__init__(parent)
        self.note = note
        self.done = done
        self._press = None
        bg, fg = NOTE_COLORS.get(note.color, NOTE_COLORS["sun"])
        border = "" if theme.current().dark else " border: 1px solid rgba(0,0,0,0.07);"
        if selected:
            border = f" border: 2px solid {theme.current().accent};"
        self.setStyleSheet(f"NoteCard {{ background: {bg}; border-radius: 12px;{border} }}"
                           f" QLabel {{ color: {fg}; background: transparent; }}")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        title = QLabel(note.title or note.body.strip().split("\n", 1)[0][:60] or "Adsız not")
        tf = title.font()
        tf.setBold(True)
        tf.setStrikeOut(done)
        title.setFont(tf)
        title.setWordWrap(True)
        rows = [title]
        body_text = note.body.strip()
        if note.title and body_text:
            body = QLabel(body_text[:180] + ("…" if len(body_text) > 180 else ""))
            body.setWordWrap(True)
            body.setMaximumHeight(52)
            bf = body.font()
            bf.setPointSizeF(max(8.0, bf.pointSizeF() - 1))
            bf.setStrikeOut(done)
            body.setFont(bf)
            rows.append(body)
        chips = []
        if note.priority != 1:
            chips.append(_chip(PRIORITIES.get(note.priority, ""), "#FFFFFF", PRIORITY_COLORS.get(note.priority, fg)))
        if note.category:
            chips.append(_chip(note.category, fg))
        for t in note.tag_list()[:3]:
            chips.append(_chip(t, fg))
        if note.due_at:
            overdue = not done and time.localtime(note.due_at)[:3] < time.localtime()[:3]
            chips.append(_chip("📅 " + time.strftime("%d.%m", time.localtime(note.due_at)),
                               "#FFFFFF" if overdue else fg, "#E03131" if overdue else "rgba(0,0,0,0.07)"))
            chips[-1].setToolTip("Tarihi geçti" if overdue else "Notun tarihi")
        if note.remind_at and not note.reminded:
            chips.append(_chip("⏰ " + time.strftime("%d.%m %H:%M", time.localtime(note.remind_at)), fg))
        if note.is_open:
            chips.append(_chip("▣", fg))
            chips[-1].setToolTip("Masaüstünde açık")
        if chips:
            rows.append(hbox(*chips, None, spacing=4))
        meta = QLabel(relative_time(note.updated_at))
        mf = meta.font()
        mf.setPointSizeF(max(7.5, mf.pointSizeF() - 2))
        meta.setFont(mf)
        rows.append(meta)
        self.setLayout(vbox(*rows, spacing=5, margins=(12, 10, 12, 8)))
        if done:
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.55)
            self.setGraphicsEffect(eff)
        self.setToolTip("Tıkla: düzenle · çift tıkla: masaüstünde göster · sürükle: taşı · sağ tık: diğer işlemler")
        self.setAccessibleName(f"Not: {title.text()}")

    def contextMenuEvent(self, e):
        self.menu_requested.emit(self.note.id, e.globalPos())

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press is not None and e.buttons() & Qt.LeftButton and \
                (e.position().toPoint() - self._press).manhattanLength() >= QApplication.startDragDistance():
            hot = self._press
            self._press = None
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData(NOTE_MIME, str(self.note.id).encode())
            drag.setMimeData(mime)
            pm = self.grab()
            if pm.width() > 0:
                faded = QPixmap(pm.size())
                faded.fill(Qt.transparent)
                qp = QPainter(faded)
                qp.setOpacity(0.85)
                qp.drawPixmap(0, 0, pm)
                qp.end()
                drag.setPixmap(faded)
                drag.setHotSpot(hot)
            drag.exec(Qt.MoveAction)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._press is not None:
            self._press = None
            self.clicked.emit(self.note.id)
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = None
            self.double_clicked.emit(self.note.id)


class ColumnWidget(QFrame):
    dropped = Signal(int, int, int)          # note_id, column_id, index
    add_requested = Signal(int)
    menu_requested = Signal(int, object)

    def __init__(self, col: NoteColumn, notes, parent=None, selected_id=None):
        super().__init__(parent)
        self.col = col
        self.setObjectName("KanbanColumn")
        p = theme.current()
        self.setStyleSheet("#KanbanColumn { background: rgba(127,127,127,0.09); border-radius: 14px; }")
        self.setFixedWidth(COLUMN_WIDTH)
        self.setAcceptDrops(True)
        dot = QLabel()
        pm = QPixmap(10, 10)
        pm.fill(Qt.transparent)
        qp = QPainter(pm)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setBrush(QColor(col.color))
        qp.setPen(Qt.NoPen)
        qp.drawEllipse(0, 0, 10, 10)
        qp.end()
        dot.setPixmap(pm)
        title = label(col.title, "SectionTitle")
        title.setToolTip(col.title)
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        count = len(notes)
        over = col.wip_limit and count > col.wip_limit
        self.count = _chip(f"{count}/{col.wip_limit}" if col.wip_limit else str(count),
                           "#FFFFFF" if over else p.muted, "#E03131" if over else "rgba(127,127,127,0.15)")
        if over:
            self.count.setToolTip(f"Çalışmada sınırı ({col.wip_limit}) aşıldı")
        add = QToolButton()
        add.setIcon(icons.icon("plus", p.text, 16))
        add.setToolTip(f"“{col.title}” sütununa not ekle")
        add.setAccessibleName(add.toolTip())
        add.setAutoRaise(True)
        add.clicked.connect(lambda: self.add_requested.emit(col.id))
        more = QToolButton()
        more.setText("⋯")
        more.setToolTip("Sütun: ad, renk, çalışmada sınırı, taşı, sil")
        more.setAccessibleName("Sütun menüsü")
        more.setAutoRaise(True)
        more.clicked.connect(lambda: self.menu_requested.emit(col.id, more.mapToGlobal(more.rect().bottomLeft())))
        head = hbox(dot, title, self.count, add, more, spacing=6)
        head.setStretch(1, 1)
        self.host = QWidget()
        self.host.setObjectName("KanbanHost")
        self.host.setStyleSheet("#KanbanHost { background: transparent; }")
        self.cards_layout = QVBoxLayout(self.host)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_layout.setSpacing(8)
        self.cards = []
        for n in notes:
            card = NoteCard(n, done=col.is_done, selected=n.id == selected_id)
            self.cards.append(card)
            self.cards_layout.addWidget(card)
        self.indicator = QFrame()
        self.indicator.setFixedHeight(3)
        self.indicator.setStyleSheet(f"background: {col.color}; border-radius: 1px;")
        self.indicator.hide()
        self.empty = label("Kart yok · buraya sürükle ya da + ile ekle", "Faint", wrap=True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setVisible(not notes)
        self.cards_layout.addWidget(self.empty)
        self.cards_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.setWidget(self.host)
        self.scroll = scroll
        self.setLayout(vbox(head, scroll, spacing=8, margins=(10, 10, 6, 10)))

    # ---- sürükle-bırak
    def _drop_index(self, pos: QPoint, dragged_id: int) -> int:
        y = self.host.mapFrom(self, pos).y()
        index = 0
        for card in self.cards:
            if card.note.id == dragged_id:
                continue
            if y < card.geometry().center().y():
                return index
            index += 1
        return index

    def _show_indicator(self, index: int, dragged_id: int):
        self.cards_layout.removeWidget(self.indicator)
        layout_pos, seen = None, 0
        for card in self.cards:
            if card.note.id == dragged_id:
                continue
            if seen == index:
                layout_pos = self.cards_layout.indexOf(card)
                break
            seen += 1
        if layout_pos is None:
            layout_pos = self.cards_layout.indexOf(self.empty)
        self.cards_layout.insertWidget(max(0, layout_pos), self.indicator)
        self.indicator.show()

    @staticmethod
    def _note_id(e) -> int:
        try:
            return int(bytes(e.mimeData().data(NOTE_MIME)).decode() or 0)
        except ValueError:
            return 0

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(NOTE_MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(NOTE_MIME):
            nid = self._note_id(e)
            self._show_indicator(self._drop_index(e.position().toPoint(), nid), nid)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.indicator.hide()

    def dropEvent(self, e):
        self.indicator.hide()
        if not e.mimeData().hasFormat(NOTE_MIME):
            return
        nid = self._note_id(e)
        if not nid:
            return
        e.acceptProposedAction()
        self.dropped.emit(nid, self.col.id, self._drop_index(e.position().toPoint(), nid))


class NotesPage(QWidget):
    title = "Notlar"
    hint = "Not tahtası · tıkla: düzenle · çift tıkla: masaüstünde göster · sürükle: taşı"

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.query = ""
        self.show_archived = False
        p = theme.current()
        self.btn_new = QPushButton(icons.icon("plus", "#FFFFFF"), "  Not")
        self.btn_new.setObjectName("Primary")
        self.btn_new.setToolTip("İlk sütuna yeni not ekle")
        self.btn_new.clicked.connect(lambda: self.add_note(0))
        self.f_category = QComboBox()
        self.f_category.setToolTip("Kategoriye göre süz")
        self.f_category.addItem("Tüm kategoriler", "")
        self.f_color = QComboBox()
        self.f_color.setToolTip("Renge göre süz")
        self.f_color.addItem("Tüm renkler", "")
        for key in NOTE_COLORS:
            self.f_color.addItem(color_icon(key), NOTE_COLOR_NAMES.get(key, key), key)
        self.f_priority = QComboBox()
        self.f_priority.setToolTip("Önceliğe göre süz")
        self.f_priority.addItem("Tüm öncelikler", -1)
        for k, name in PRIORITIES.items():
            self.f_priority.addItem(name, k)
        self.f_alarm = QPushButton("⏰ Alarmlı")
        self.f_alarm.setCheckable(True)
        self.f_alarm.setToolTip("Yalnız alarmı kurulu notlar")
        for w in (self.f_category, self.f_color, self.f_priority):
            w.currentIndexChanged.connect(self.reload)
        self.f_alarm.toggled.connect(self.reload)
        self.btn_archive = QPushButton(icons.icon("archive", p.text), "")
        self.btn_archive.setCheckable(True)
        self.btn_archive.setToolTip("Arşivdeki notları göster")
        self.btn_archive.toggled.connect(self._toggle_archive)
        self.btn_col = QPushButton(icons.icon("plus", p.text), "  Sütun")
        self.btn_col.setToolTip("Yeni sütun ekle")
        self.btn_col.clicked.connect(self.add_column)
        self.btn_calendar = QPushButton(icons.icon("calendar", p.text), "  Takvim")
        self.btn_calendar.setToolTip("Not takvimi: masaüstünde açık kalabilen takvim; Outlook / Google'a aktarma")
        self.btn_calendar.clicked.connect(self.ctl.show_calendar)
        self.btn_windows = QPushButton(icons.icon("external", p.text), "")
        self.btn_windows.setToolTip("Masaüstü notları: basamakla, sağ kenara diz, tahtaya topla")
        self.btn_windows.clicked.connect(self._windows_menu)
        self.btn_bubble = QPushButton(icons.icon("minus", p.text), "")
        self.btn_bubble.setToolTip("Notları küçült: alarm sayaçlı ayrı baloncuk (✕ ile yeşil Notlar tepsi simgesi)")
        self.btn_bubble.setAccessibleName("Notları baloncuğa küçült")
        self.btn_bubble.clicked.connect(self.ctl.minimize_notes)
        self.board_host = QWidget()
        self.board = hbox(spacing=12)
        self.board_host.setLayout(self.board)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.board_host)
        from .note_editor import NoteEditorPane
        self.editor = NoteEditorPane(ctl)
        self.editor.closed.connect(self.reload)
        for w in (self.f_category, self.f_color, self.f_priority):
            w.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.setLayout(vbox(hbox(self.btn_new, self.btn_col, self.btn_calendar, None, self.btn_archive, self.btn_windows, self.btn_bubble,
                                 spacing=6),
                            hbox(self.f_category, self.f_color, self.f_priority, self.f_alarm, None, spacing=6),
                            hbox(scroll, self.editor, spacing=10), spacing=8))
        ctl.signals.notes_changed.connect(self.reload)
        self.reload()

    # ------------------------------------------------------------------ süzme
    def set_query(self, q: str):
        self.query = q
        self.reload()

    def _toggle_archive(self, on: bool):
        self.show_archived = on
        self.reload()

    def _filtered(self, notes):
        cat = self.f_category.currentData()
        color = self.f_color.currentData()
        prio = self.f_priority.currentData()
        out = []
        for n in notes:
            if cat and n.category != cat:
                continue
            if color and n.color != color:
                continue
            if prio is not None and prio >= 0 and n.priority != prio:
                continue
            if self.f_alarm.isChecked() and not (n.remind_at and not n.reminded):
                continue
            out.append(n)
        return out

    def _refresh_categories(self, notes):
        cur = self.f_category.currentData()
        cats = sorted({n.category for n in notes if n.category}, key=str.casefold)
        self.f_category.blockSignals(True)
        self.f_category.clear()
        self.f_category.addItem("Tüm kategoriler", "")
        for c in cats:
            self.f_category.addItem(c, c)
        self.f_category.setCurrentIndex(max(0, self.f_category.findData(cur)))
        self.f_category.blockSignals(False)

    def reload(self):
        while self.board.count():
            it = self.board.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        everything = self.ctl.storage.list_notes(archived=self.show_archived)
        self._refresh_categories(everything)
        notes = self._filtered(self.ctl.storage.list_notes(archived=self.show_archived, query=self.query)
                               if self.query else everything)
        cols = self.ctl.storage.list_columns()
        ids = {c.id for c in cols}
        for i, col in enumerate(cols):
            own = [n for n in notes if n.column_id == col.id or (i == 0 and n.column_id not in ids)]
            w = ColumnWidget(col, own, selected_id=self.editor.note_id if self.editor.isVisible() else None)
            w.dropped.connect(self._dropped)
            w.add_requested.connect(self.add_note)
            w.menu_requested.connect(self._column_menu)
            for card in w.cards:
                card.clicked.connect(self.edit_in_app)
                card.double_clicked.connect(self.ctl.open_note)
                card.menu_requested.connect(self._card_menu)
            self.board.addWidget(w)
        self.board.addStretch(1)

    # ------------------------------------------------------------------ kartlar
    def add_note(self, column_id: int):
        """Yeni notu hemen oluşturup sağdaki alanda açar (boş bırakılırsa kapatınca silinir)."""
        from ..models import Note
        nid = self.ctl.storage.save_note(Note(id=None, column_id=column_id))
        self.editor.open_note(nid, focus_title=True)
        self.reload()

    def edit_in_app(self, note_id: int):
        self.editor.open_note(note_id)
        self.reload()

    def _dropped(self, note_id: int, column_id: int, index: int):
        self.ctl.move_note(note_id, column_id, index)

    def _card_menu(self, note_id: int, pos):
        p = theme.current()
        note = self.ctl.storage.get_note(note_id)
        if note is None:
            return
        m = QMenu(self)
        m.addAction(icons.icon("edit", p.text), "Düzenle", lambda: self.edit_in_app(note_id))
        m.addAction(icons.icon("external", p.text), "Masaüstünde göster", lambda: self.ctl.open_note(note_id))
        m.addAction(icons.icon("bell", p.text), "Alarm…", lambda: self.ctl.set_note_alarm(note_id, self))
        cal_menu = m.addMenu(icons.icon("calendar", p.text), "Takvime ekle")
        cal_menu.addAction("Outlook / Apple Takvim (.ics)", lambda: self.ctl.add_note_to_calendar(note_id, "ics"))
        cal_menu.addAction("Google Takvim (tarayıcıda)", lambda: self.ctl.add_note_to_calendar(note_id, "google"))
        colors = m.addMenu(icons.icon("palette", p.text), "Renk")
        for key in NOTE_COLORS:
            colors.addAction(color_icon(key), NOTE_COLOR_NAMES.get(key, key),
                             lambda k=key: self.ctl.update_note(note_id, color=k))
        prio = m.addMenu("Öncelik")
        for k, name in PRIORITIES.items():
            act = prio.addAction(name, lambda v=k: self.ctl.update_note(note_id, priority=v))
            act.setCheckable(True)
            act.setChecked(note.priority == k)
        move = m.addMenu("Taşı")
        for col in self.ctl.storage.list_columns():
            if col.id != note.column_id:
                move.addAction(col.title, lambda c=col.id: self.ctl.move_note(note_id, c, 0))
        done = self.ctl.storage.done_column()
        if done and note.column_id != done.id:
            m.addAction(icons.icon("check", p.text), "Tamamlandı", lambda: self.ctl.complete_note(note_id))
        m.addSeparator()
        if self.show_archived:
            m.addAction(icons.icon("archive", p.text), "Arşivden çıkar",
                        lambda: self.ctl.set_note_archived(note_id, False))
        else:
            m.addAction(icons.icon("archive", p.text), "Arşivle", lambda: self.ctl.set_note_archived(note_id, True))
        m.addAction(icons.icon("trash", p.danger), "Kalıcı olarak sil", lambda: self.ctl.delete_note(note_id, self))
        m.exec(pos)

    # ------------------------------------------------------------------ sütunlar
    def add_column(self):
        title, ok = QInputDialog.getText(self, "Yeni sütun", "Sütun adı:")
        if ok and title.strip():
            palette = ["#7048E8", "#1098AD", "#D6336C", "#5C940D", "#E8590C", "#495057"]
            n = len(self.ctl.storage.list_columns())
            self.ctl.storage.save_column(NoteColumn(id=None, title=title.strip()[:40], color=palette[n % len(palette)]))
            self.ctl.signals.notes_changed.emit()

    def _column_menu(self, column_id: int, pos):
        cols = self.ctl.storage.list_columns()
        col = next((c for c in cols if c.id == column_id), None)
        if col is None:
            return
        idx = cols.index(col)
        m = QMenu(self)
        m.addAction("Yeniden adlandır…", lambda: self._rename_column(col))
        m.addAction("Renk…", lambda: self._color_column(col))
        m.addAction("Çalışmada sınırı (WIP)…", lambda: self._wip_column(col))
        act = m.addAction("Tamamlananlar sütunu", lambda: self._done_column(col))
        act.setCheckable(True)
        act.setChecked(col.is_done)
        m.addSeparator()
        left = m.addAction("◀ Sola taşı", lambda: self._shift_column(cols, idx, -1))
        left.setEnabled(idx > 0)
        right = m.addAction("Sağa taşı ▶", lambda: self._shift_column(cols, idx, 1))
        right.setEnabled(idx < len(cols) - 1)
        m.addSeparator()
        rm = m.addAction(icons.icon("trash", theme.current().danger), "Sütunu sil…", lambda: self._delete_column(col))
        rm.setEnabled(len(cols) > 1)
        m.exec(pos)

    def _save_col(self, col):
        self.ctl.storage.save_column(col)
        self.ctl.signals.notes_changed.emit()

    def _rename_column(self, col):
        title, ok = QInputDialog.getText(self, "Sütun adı", "Ad:", text=col.title)
        if ok and title.strip():
            col.title = title.strip()[:40]
            self._save_col(col)

    def _color_column(self, col):
        c = QColorDialog.getColor(QColor(col.color), self, "Sütun rengi")
        if c.isValid():
            col.color = c.name()
            self._save_col(col)

    def _wip_column(self, col):
        n, ok = QInputDialog.getInt(self, "Çalışmada sınırı",
                                    "Bu sütunda en çok kaç kart olsun? (0 = sınırsız)", col.wip_limit, 0, 99)
        if ok:
            col.wip_limit = n
            self._save_col(col)

    def _done_column(self, col):
        for c in self.ctl.storage.list_columns():          # tek bir "tamamlandı" sütunu olur
            if c.is_done and c.id != col.id:
                c.is_done = False
                self.ctl.storage.save_column(c)
        col.is_done = not col.is_done
        self._save_col(col)

    def _shift_column(self, cols, idx, delta):
        ids = [c.id for c in cols]
        ids[idx], ids[idx + delta] = ids[idx + delta], ids[idx]
        self.ctl.storage.reorder_columns(ids)
        self.ctl.signals.notes_changed.emit()

    def _delete_column(self, col):
        if QMessageBox.question(self, "Sütunu sil",
                                f"“{col.title}” silinsin mi? İçindeki notlar ilk sütuna taşınır.") != QMessageBox.Yes:
            return
        if self.ctl.storage.delete_column(col.id):
            self.ctl.signals.notes_changed.emit()

    # ------------------------------------------------------------------ masaüstü notları
    def _windows_menu(self):
        m = QMenu(self)
        m.addAction("Basamakla", self.ctl.cascade_notes)
        m.addAction("Sağ kenara diz", self.ctl.tile_notes_right)
        m.addAction("Tahtaya topla (masaüstü notlarını kapat)", self.ctl.collect_notes)
        m.exec(self.btn_windows.mapToGlobal(self.btn_windows.rect().bottomLeft()))
