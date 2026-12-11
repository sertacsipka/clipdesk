"""Pano geçmişi sayfası."""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QLabel, QListView, QMenu, QPushButton, QSplitter, QStackedWidget,
                               QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTextBrowser, QWidget)

from .. import security
from ..models import KIND_FILES, KIND_HTML, KIND_IMAGE, ClipContent, ClipItem
from . import icons, theme
from .widgets import Card, hbox, label, relative_time, vbox

KIND_META = {
    "text": ("text", "Metin"),
    "html": ("html", "Biçimli metin"),
    "image": ("image", "Görsel"),
    "files": ("file", "Dosya"),
}


class ClipModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: List[ClipItem] = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        item = self.items[index.row()]
        if role == Qt.UserRole:
            return item
        if role == Qt.DisplayRole:
            return item.content.preview()
        return None

    def set_items(self, items: List[ClipItem]):
        self.beginResetModel()
        self.items = items
        self.endResetModel()


class ClipDelegate(QStyledItemDelegate):
    ROW_H = 62

    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._thumbs = {}

    def sizeHint(self, option, index):
        return QSize(0, self.ROW_H)

    def _thumb(self, name: str) -> Optional[QPixmap]:
        if name in self._thumbs:
            return self._thumbs[name]
        pm = None
        raw = QPixmap()
        if raw.loadFromData(self.storage.image_bytes(name)):
            pm = raw.scaled(88, 88, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        self._thumbs[name] = pm
        return pm

    def paint(self, qp: QPainter, option: QStyleOptionViewItem, index):
        p = theme.current()
        item: ClipItem = index.data(Qt.UserRole)
        r = option.rect.adjusted(4, 2, -6, -2)
        qp.save()
        qp.setRenderHint(QPainter.Antialiasing)
        selected = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)
        if selected:
            qp.setPen(QColor(p.accent))
            qp.setBrush(QColor(p.accent_soft))
            qp.drawRoundedRect(QRectF(r).adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)
        elif hovered:
            qp.setPen(Qt.NoPen)
            qp.setBrush(QColor(p.hover))
            qp.drawRoundedRect(QRectF(r), 11, 11)

        # sol simge / küçük resim
        ic_rect = QRect(r.left() + 10, r.top() + (r.height() - 38) // 2, 38, 38)
        kind = item.content.kind
        thumb = self._thumb(item.content.image_path) if kind == KIND_IMAGE else None
        if thumb:
            path_rect = QRectF(ic_rect)
            qp.setPen(Qt.NoPen)
            qp.setBrush(Qt.NoBrush)
            from PySide6.QtGui import QPainterPath
            clip = QPainterPath()
            clip.addRoundedRect(path_rect, 9, 9)
            qp.setClipPath(clip)
            qp.drawPixmap(ic_rect, thumb, QRect(0, 0, 88, 88))
            qp.setClipping(False)
        else:
            qp.setPen(Qt.NoPen)
            qp.setBrush(QColor(p.surface if selected else p.surface2))
            qp.drawRoundedRect(QRectF(ic_rect), 10, 10)
            name, _ = KIND_META.get(kind, ("text", ""))
            pm = icons.pixmap(name, p.accent if selected else p.muted, 18)
            qp.drawPixmap(ic_rect.left() + 10, ic_rect.top() + 10, pm)

        # metin
        text_left = ic_rect.right() + 12
        right_pad = 34 if item.pinned else 12
        title_rect = QRect(text_left, r.top() + 11, r.right() - text_left - right_pad, 20)
        meta_rect = QRect(text_left, r.top() + 32, r.right() - text_left - right_pad, 18)
        f = QFont(option.font)
        f.setWeight(QFont.Medium)
        qp.setFont(f)
        qp.setPen(QColor(p.text))
        fm = QFontMetrics(f)
        qp.drawText(title_rect, Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(item.content.preview(220), Qt.ElideRight,
                                                                              title_rect.width()))
        f2 = QFont(option.font)
        f2.setPointSizeF(max(8.0, option.font.pointSizeF() - 2))
        qp.setFont(f2)
        qp.setPen(QColor(p.faint))
        _, kind_label = KIND_META.get(kind, ("text", "Metin"))
        bits = [kind_label]
        if kind not in (KIND_IMAGE, KIND_FILES):
            bits.append(f"{len(item.content.text)} karakter")
        if item.source_app:
            bits.append(item.source_app)
        bits.append(relative_time(item.last_used_at))
        qp.drawText(meta_rect, Qt.AlignLeft | Qt.AlignVCenter,
                    QFontMetrics(f2).elidedText("  ·  ".join(bits), Qt.ElideRight, meta_rect.width()))
        if item.pinned:
            qp.drawPixmap(r.right() - 26, r.top() + (r.height() - 16) // 2, icons.pixmap("pin", p.accent, 16))
        qp.restore()


class HistoryPage(QWidget):
    title = "Pano geçmişi"
    hint = "Enter yapıştırır · ⇧Enter düz metin · Sil kaldırır · çoklu seçim: Ctrl/⌘ ya da ⇧ ile tıkla"

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.query = ""
        self.kind = ""
        self.model = ClipModel(self)
        self.view = QListView()
        self.view.setSelectionMode(QListView.ExtendedSelection)
        self.view.setModel(self.model)
        self.delegate = ClipDelegate(ctl.storage, self.view)
        self.view.setItemDelegate(self.delegate)
        self.view.setMouseTracking(True)
        self.view.setUniformItemSizes(True)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setResizeMode(QListView.Adjust)
        self.view.setTextElideMode(Qt.ElideRight)
        self.view.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._context_menu)
        self.view.doubleClicked.connect(lambda _: self.paste_selected())
        self.view.selectionModel().currentChanged.connect(lambda *_: self._update_preview())

        self.empty = label("Henüz bir şey kopyalanmadı.\nKopyaladığın metinler, görseller ve dosyalar burada görünür.",
                           "Muted", wrap=True)
        self.empty.setAlignment(Qt.AlignCenter)

        list_stack = QStackedWidget()
        list_stack.addWidget(self.view)
        list_stack.addWidget(self.empty)
        self.list_stack = list_stack

        # önizleme
        self.preview_text = QTextBrowser()
        self.preview_text.setOpenLinks(False)
        self.preview_text.setOpenExternalLinks(False)
        self.preview_image = QLabel()
        self.preview_image.setAlignment(Qt.AlignCenter)
        self.preview_stack = QStackedWidget()
        self.preview_stack.addWidget(self.preview_text)
        self.preview_stack.addWidget(self.preview_image)
        self.meta = label("", "Faint")
        p = theme.current()
        self.btn_paste = QPushButton(icons.icon("paste", "#FFFFFF"), "  Yapıştır")
        self.btn_paste.setObjectName("Primary")
        self.btn_paste.clicked.connect(lambda: self.paste_selected())
        self.btn_copy = QPushButton(icons.icon("copy", p.text), "")
        self.btn_copy.setToolTip("Panoya kopyala")
        self.btn_copy.clicked.connect(self.copy_selected)
        self.btn_pin = QPushButton(icons.icon("pin", p.text), "")
        self.btn_pin.setToolTip("Sabitle / sabitlemeyi kaldır")
        self.btn_pin.clicked.connect(self.toggle_pin)
        self.btn_slot = QPushButton(icons.icon("slots", p.text), "")
        self.btn_slot.setToolTip("Yuvaya ata")
        self.btn_slot.clicked.connect(lambda: self._slot_menu().exec(self.btn_slot.mapToGlobal(self.btn_slot.rect().bottomLeft())))
        self.btn_del = QPushButton(icons.icon("trash", p.danger), "")
        self.btn_del.setToolTip("Sil")
        self.btn_del.clicked.connect(self.delete_selected)
        preview_card = Card()
        preview_card.setLayout(vbox(self.preview_stack, self.meta,
                                    hbox(self.btn_paste, None, self.btn_copy, self.btn_pin, self.btn_slot, self.btn_del,
                                         spacing=6),
                                    spacing=10, margins=(12, 12, 12, 12)))
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(list_stack)
        splitter.addWidget(preview_card)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 4)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([480, 300])
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        filters = hbox(spacing=6)
        for key, title in (("", "Tümü"), ("text", "Metin"), ("image", "Görsel"), ("files", "Dosya"), ("pinned", "Sabitlenen")):
            b = QPushButton(title)
            b.setObjectName("Filter")
            b.setCheckable(True)
            b.setChecked(key == "")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.set_kind(k))
            self.filter_group.addButton(b)
            filters.addWidget(b)
        filters.addStretch(1)
        self.setLayout(vbox(filters, splitter, spacing=10, margins=(0, 0, 0, 0)))

        for seq, fn in ((QKeySequence.Delete, self.delete_selected), (QKeySequence("Backspace"), self.delete_selected),
                        (QKeySequence("Ctrl+P"), self.toggle_pin), (QKeySequence("Ctrl+C"), self.copy_selected)):
            sc = QShortcut(seq, self.view)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        ctl.signals.history_changed.connect(self.reload)
        self.reload()

    # ------------------------------------------------------------------
    def set_query(self, q: str):
        self.query = q.strip()
        self.reload()

    def set_kind(self, kind: str):
        self.kind = kind
        self.reload()

    def reload(self):
        current = self.selected()
        items = self.ctl.storage.list_clips(self.query, limit=self.ctl.settings.history_max_items, kind=self.kind)
        self.model.set_items(items)
        self.list_stack.setCurrentIndex(0 if items else 1)
        if items:
            row = 0
            if current:
                for i, it in enumerate(items):
                    if it.id == current.id:
                        row = i
                        break
            self.view.setCurrentIndex(self.model.index(row))
        self._update_preview()

    def selected(self) -> Optional[ClipItem]:
        idx = self.view.currentIndex()
        return idx.data(Qt.UserRole) if idx.isValid() else None

    def _full(self, item):
        """Listede ham pano biçimleri (RTF, Excel…) yüklenmez; yapıştırmadan önce eklenir."""
        c = item.content
        if c.kind in ("text", "html") and not c.formats:
            c.formats = self.ctl.storage.clip_formats(item.id)
        return c

    def selected_items(self) -> List[ClipItem]:
        """Seçili öğeler, eskiden yeniye (kopyalanma sırasıyla)."""
        rows = sorted((i.row() for i in self.view.selectionModel().selectedIndexes()), reverse=True)
        return [self.model.items[r] for r in rows]

    def move_selection(self, delta: int):
        n = self.model.rowCount()
        if not n:
            return
        row = max(0, min(n - 1, self.view.currentIndex().row() + delta))
        self.view.setCurrentIndex(self.model.index(row))

    def _update_preview(self):
        item = self.selected()
        enabled = item is not None
        for b in (self.btn_paste, self.btn_copy, self.btn_pin, self.btn_slot, self.btn_del):
            b.setEnabled(enabled)
        if not item:
            self.preview_text.setPlainText("")
            self.meta.setText("")
            return
        c = item.content
        if c.kind == KIND_IMAGE:
            pm = QPixmap()
            pm.loadFromData(self.ctl.storage.image_bytes(c.image_path))
            if not pm.isNull():
                pm = pm.scaled(self.preview_stack.size() * 0.95, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview_image.setPixmap(pm)
            self.preview_stack.setCurrentIndex(1)
        elif c.kind == KIND_HTML and c.html:
            self.preview_text.setHtml(security.sanitize_html(c.html))
            self.preview_stack.setCurrentIndex(0)
        else:
            self.preview_text.setPlainText(c.text)
            self.preview_stack.setCurrentIndex(0)
        when = relative_time(item.created_at)
        self.meta.setText(f"{item.source_app + ' · ' if item.source_app else ''}İlk kopyalama {when}"
                          f"{' · ' + str(item.use_count) + ' kez kullanıldı' if item.use_count else ''}")
        self.btn_pin.setToolTip("Sabitlemeyi kaldır" if item.pinned else "Sabitle (geçmiş temizlenince silinmez)")

    # ------------------------------------------------------------------ eylemler
    def paste_selected(self, plain: bool = False):
        item = self.selected()
        if item:
            self.ctl.storage.touch_clip(item.id)
            self.ctl.paste_content(self._full(item), plain=plain)

    def copy_selected(self):
        item = self.selected()
        if item:
            self.ctl.storage.touch_clip(item.id)
            self.ctl.copy_content(self._full(item))
            self.ctl.toast("Panoya kopyalandı")

    def toggle_pin(self):
        item = self.selected()
        if item:
            self.ctl.storage.set_pinned(item.id, not item.pinned)
            self.reload()

    def delete_selected(self):
        items = self.selected_items() or ([self.selected()] if self.selected() else [])
        if items:
            row = self.view.currentIndex().row()
            for it in items:
                self.ctl.storage.delete_clip(it.id)
            self.reload()
            if self.model.rowCount():
                self.view.setCurrentIndex(self.model.index(min(row, self.model.rowCount() - 1)))

    def assign_slot(self, n: int):
        item = self.selected()
        if item:
            if self.ctl.storage.get_slot(n).pinned:
                self.ctl.toast(f"{n}. yuva sabitlenmiş; önce ★ işaretini kaldır", "warn")
                return
            self.ctl.storage.set_slot(n, self._full(item))
            self.ctl.signals.slots_changed.emit()
            self.ctl.toast(f"{n}. yuvaya atandı")

    def _slot_menu(self) -> QMenu:
        m = QMenu(self)
        for i in range(1, 10):
            slot = self.ctl.storage.get_slot(i)
            name = slot.label or (slot.content.preview(30) if not slot.content.is_empty() else "boş")
            act = m.addAction(f"{i}. yuva — {name}")
            act.triggered.connect(lambda _=False, n=i: self.assign_slot(n))
        return m

    def paste_queue(self):
        items = self.selected_items()
        if len(items) > 1:
            self.ctl.start_paste_queue([self._full(it) for it in items])

    def merge_copy(self):
        items = [it for it in self.selected_items() if it.content.kind not in (KIND_IMAGE, KIND_FILES)]
        if items:
            text = "\n".join(it.content.text for it in items)
            self.ctl.copy_content(ClipContent(kind="text", text=text))
            self.ctl.toast(f"{len(items)} öğe birleştirilip panoya kopyalandı")

    def _context_menu(self, pos):
        idx = self.view.indexAt(pos)
        if not idx.isValid():
            return
        p = theme.current()
        multi = self.selected_items()
        if len(multi) > 1 and self.view.selectionModel().isSelected(idx):
            m = QMenu(self)
            m.addAction(icons.icon("paste", p.text), f"Sırayla yapıştır ({len(multi)})", self.paste_queue)
            m.addAction(icons.icon("copy", p.text), f"Birleştirip kopyala ({len(multi)})", self.merge_copy)
            m.addSeparator()
            m.addAction(icons.icon("trash", p.danger), f"Seçilenleri sil ({len(multi)})", self.delete_selected)
            m.exec(self.view.viewport().mapToGlobal(pos))
            return
        self.view.setCurrentIndex(idx)
        item = self.selected()
        m = QMenu(self)
        m.addAction(icons.icon("paste", p.text), "Yapıştır", lambda: self.paste_selected())
        if item.content.kind == KIND_HTML:
            m.addAction(icons.icon("text", p.text), "Düz metin olarak yapıştır", lambda: self.paste_selected(True))
        m.addAction(icons.icon("copy", p.text), "Kopyala", self.copy_selected)
        m.addAction(icons.icon("pin", p.text), "Sabitlemeyi kaldır" if item.pinned else "Sabitle", self.toggle_pin)
        sub = self._slot_menu()
        sub.setTitle("Yuvaya ata")
        sub.setIcon(icons.icon("slots", p.text))
        m.addMenu(sub)
        if item.content.kind == KIND_IMAGE and self.ctl.platform.supports_ocr:
            m.addAction(icons.icon("scan", p.text), "Görseldeki metni oku",
                        lambda: self.ctl.ocr_stored_image(item.content.image_path))
        if item.content.kind not in (KIND_IMAGE, KIND_FILES):
            m.addAction(icons.icon("snippets", p.text), "Hazır metin olarak kaydet",
                        lambda: self.ctl.save_as_snippet(self._full(item)))
            m.addAction(icons.icon("tools", p.text), "Araçlarda aç", lambda: self.ctl.open_in_tools(item.content.text))
        m.addSeparator()
        m.addAction(icons.icon("trash", p.danger), "Sil", self.delete_selected)
        m.exec(self.view.viewport().mapToGlobal(pos))
