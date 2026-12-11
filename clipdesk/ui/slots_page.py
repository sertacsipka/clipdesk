"""Numaralı pano yuvaları (1-9)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QGridLayout, QInputDialog, QLabel, QPushButton, QWidget

from .. import actions
from ..models import KIND_FILES, KIND_IMAGE, ClipContent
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
        self.btn_plain = QPushButton("T")
        self.btn_plain.setToolTip("Düz metin olarak yapıştır (biçimsiz)")
        self.btn_pin = QPushButton("☆")
        self.btn_pin.setCheckable(True)
        self.btn_pin.setToolTip("Sabitle: kısayolla ya da panodan üzerine yazılmasın")
        self.btn_undo = QPushButton("↩")
        self.btn_undo.setToolTip("Geri al: yuvanın önceki içeriğine dön")
        self.btn_more = QPushButton("⋯")
        self.btn_more.setToolTip("Dönüştür (BÜYÜK HARF, yazımı düzelt, boşlukları temizle…)")
        for b in (self.btn_plain, self.btn_pin, self.btn_undo, self.btn_more):
            b.setFixedWidth(26)
        for b in (self.btn_paste, self.btn_plain, self.btn_fill, self.btn_label, self.btn_clear, self.btn_pin,
                  self.btn_undo, self.btn_more):
            b.setObjectName("Ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedWidth(25)
        self.btn_paste.clicked.connect(self.paste)
        self.btn_fill.clicked.connect(self.fill)
        self.btn_label.clicked.connect(self.rename)
        self.btn_clear.clicked.connect(self.clear)
        self.btn_plain.clicked.connect(lambda: self.paste(plain=True))
        self.btn_pin.toggled.connect(self.toggle_pin)
        self.btn_undo.clicked.connect(self.undo)
        self.btn_more.clicked.connect(self.transform_menu)
        head = hbox(self.badge, self.title, self.keys, spacing=8)
        head.setStretch(1, 1)
        self.setLayout(vbox(head, self.preview, None,
                            hbox(self.btn_paste, self.btn_plain, self.btn_fill, self.btn_label, self.btn_more,
                                 self.btn_undo, self.btn_pin, None, self.btn_clear, spacing=0),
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
        elif slot.content.kind == KIND_FILES:
            self.preview.setPixmap(QPixmap())
            n = len(slot.content.files)
            self.preview.setText(("📄 " if n == 1 else f"📁 {n} dosya · ") + slot.content.preview(120))
        elif slot.content.kind == KIND_IMAGE:
            pm = QPixmap()
            pm.loadFromData(self.ctl.storage.image_bytes(slot.content.image_path))
            self.preview.setPixmap(pm.scaled(220, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation) if not pm.isNull()
                                   else QPixmap())
        else:
            self.preview.setPixmap(QPixmap())
            self.preview.setText(slot.content.preview(140))
        for b in (self.btn_paste, self.btn_clear, self.btn_label, self.btn_pin):
            b.setEnabled(not empty)
        is_text = not empty and slot.content.kind not in (KIND_IMAGE, KIND_FILES)
        self.btn_plain.setEnabled(is_text)
        self.btn_more.setEnabled(is_text or (not empty and slot.content.kind == KIND_IMAGE))
        self.btn_more.setToolTip("Dönüştür (BÜYÜK HARF, yazımı düzelt, boşlukları temizle…)" if is_text
                                 else "Görsel: metni oku (OCR), masaüstüne PNG kaydet")
        self.btn_undo.setEnabled(slot.can_undo)
        self.btn_pin.blockSignals(True)
        self.btn_pin.setChecked(slot.pinned)
        self.btn_pin.setText("★" if slot.pinned else "☆")
        self.btn_pin.blockSignals(False)
        self.btn_fill.setEnabled(not slot.pinned)

    def paste(self, plain: bool = False):
        slot = self.ctl.storage.get_slot(self.number)
        if not slot.content.is_empty():
            self.ctl.paste_content(slot.content, plain=plain)

    def toggle_pin(self, on: bool):
        self.ctl.storage.set_slot_pinned(self.number, on)
        self.ctl.signals.slots_changed.emit()

    def undo(self):
        if self.ctl.storage.undo_slot(self.number):
            self.ctl.signals.slots_changed.emit()
            self.ctl.toast(f"{self.number}. yuva geri alındı")

    def transform_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        slot = self.ctl.storage.get_slot(self.number)
        if slot.content.kind == KIND_IMAGE:
            if self.ctl.platform.supports_ocr:
                m.addAction("Metni oku (OCR)", lambda: self.ctl.ocr_stored_image(slot.content.image_path))
            m.addAction("Masaüstüne PNG kaydet", lambda: self._to_desktop(slot))
            m.exec(self.btn_more.mapToGlobal(self.btn_more.rect().bottomLeft()))
            return
        group = None
        for a in actions.ACTIONS:
            if a.group != group and group is not None:
                m.addSeparator()
            group = a.group
            m.addAction(a.title, lambda act=a: self.transform(act))
        m.exec(self.btn_more.mapToGlobal(self.btn_more.rect().bottomLeft()))

    def _to_desktop(self, slot):
        png = self.ctl.storage.image_bytes(slot.content.image_path)
        if png:
            path = self.ctl.save_png_to_desktop(png)
            self.ctl.toast(f"Masaüstüne kaydedildi: {path.name}")

    def transform(self, act):
        slot = self.ctl.storage.get_slot(self.number)
        new = act.func(slot.content.text)
        if not new or new == slot.content.text:
            self.ctl.toast("Değişecek bir şey yok")
            return
        # Dönüştürülen metin düz metindir; önceki biçimli hâli ↩ ile geri gelir
        self.ctl.storage.set_slot(self.number, ClipContent(kind="text", text=new))
        self.ctl.signals.slots_changed.emit()
        self.ctl.toast(f"{act.title} uygulandı · ↩ ile geri alabilirsin")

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
        self.ctl.toast(f"{self.number}. yuva boşaltıldı · ↩ ile geri alabilirsin")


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
