"""Numaralı pano yuvaları (1-9)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QGridLayout, QInputDialog, QLabel, QPushButton, QWidget

from ..models import KIND_IMAGE
from ..platform import hotkey_label
from . import icons, theme
from .widgets import Card, KeyCap, hbox, label, vbox


class SlotCard(Card):
    def __init__(self, ctl, number: int, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.number = number
        self.setMinimumHeight(150)
        p = theme.current()
        self.badge = label(str(number), "Badge")
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setFixedSize(28, 24)
        self.title = label("", "SectionTitle")
        self.title.setMinimumWidth(10)
        from PySide6.QtWidgets import QSizePolicy
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.keys = KeyCap("")
        self.preview = QLabel()
        self.preview.setObjectName("Muted")
        self.preview.setWordWrap(True)
        self.preview.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.preview.setMinimumHeight(54)
        self.btn_paste = QPushButton(icons.icon("paste", p.text), "")
        self.btn_paste.setToolTip("Yapıştır")
        self.btn_fill = QPushButton(icons.icon("copy", p.text), "")
        self.btn_fill.setToolTip("Panodaki içeriği bu yuvaya al")
        self.btn_label = QPushButton(icons.icon("edit", p.text), "")
        self.btn_label.setToolTip("Ad ver")
        self.btn_clear = QPushButton(icons.icon("trash", p.danger), "")
        self.btn_clear.setToolTip("Boşalt")
        for b in (self.btn_paste, self.btn_fill, self.btn_label, self.btn_clear):
            b.setObjectName("Ghost")
            b.setCursor(Qt.PointingHandCursor)
        self.btn_paste.clicked.connect(self.paste)
        self.btn_fill.clicked.connect(self.fill)
        self.btn_label.clicked.connect(self.rename)
        self.btn_clear.clicked.connect(self.clear)
        head = hbox(self.badge, self.title, self.keys, spacing=8)
        head.setStretch(1, 1)
        self.setLayout(vbox(head, self.preview, None,
                            hbox(self.btn_paste, self.btn_fill, self.btn_label, None, self.btn_clear, spacing=2),
                            spacing=8, margins=(14, 12, 10, 8)))

    def refresh(self):
        slot = self.ctl.storage.get_slot(self.number)
        empty = slot.content.is_empty()
        self.title.setText(slot.label or ("Yuva " + str(self.number)))
        self.title.setToolTip(slot.label)
        self.keys.setText(hotkey_label(self.ctl.settings.hotkeys.get(f"slot_paste_{self.number}", "")))
        if empty:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Boş — metni seçip kaydetme kısayoluna bas.")
        elif slot.content.kind == KIND_IMAGE:
            path = self.ctl.storage.image_file(slot.content.image_path)
            pm = QPixmap(str(path)) if path else QPixmap()
            self.preview.setPixmap(pm.scaled(220, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation) if not pm.isNull()
                                   else QPixmap())
        else:
            self.preview.setPixmap(QPixmap())
            self.preview.setText(slot.content.preview(140))
        for b in (self.btn_paste, self.btn_clear, self.btn_label):
            b.setEnabled(not empty)

    def paste(self):
        slot = self.ctl.storage.get_slot(self.number)
        if not slot.content.is_empty():
            self.ctl.paste_content(slot.content)

    def fill(self):
        c = self.ctl.current_clipboard_content()
        if c is None:
            self.ctl.toast("Panoda kaydedilebilecek bir içerik yok", "warn")
            return
        self.ctl.storage.set_slot(self.number, c)
        self.ctl.signals.slots_changed.emit()
        self.ctl.toast(f"{self.number}. yuvaya kaydedildi")

    def rename(self):
        slot = self.ctl.storage.get_slot(self.number)
        text, ok = QInputDialog.getText(self, "Yuvaya ad ver", f"{self.number}. yuvanın adı:", text=slot.label)
        if ok:
            self.ctl.storage.set_slot_label(self.number, text.strip())
            self.refresh()

    def clear(self):
        self.ctl.storage.clear_slot(self.number)
        self.ctl.signals.slots_changed.emit()


class SlotsPage(QWidget):
    title = "Yuvalar"
    hint = "Dokuz kalıcı yuva: kısayolla kaydet, kısayolla yapıştır"

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        grid = QGridLayout()
        grid.setSpacing(12)
        grid.setContentsMargins(0, 0, 0, 0)
        self.cards = []
        for i in range(9):
            card = SlotCard(ctl, i + 1)
            grid.addWidget(card, i // 3, i % 3)
            self.cards.append(card)
        save_example = hotkey_label(ctl.settings.hotkeys.get("slot_save_1", ""))
        paste_example = hotkey_label(ctl.settings.hotkeys.get("slot_paste_1", ""))
        self.help = label(f"Örnek: bir metni seç, {save_example} ile 1. yuvaya kaydet; "
                          f"istediğin yerde {paste_example} ile yapıştır. Yuvalar geçmiş temizlense de kalır.",
                          "Faint", wrap=True)
        self.setLayout(vbox(grid, self.help, None, spacing=12))
        ctl.signals.slots_changed.connect(self.refresh)
        ctl.signals.settings_changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        for c in self.cards:
            c.refresh()

    def set_query(self, q: str):
        pass
