"""Panolar: istediğin kadar kalıcı pano; dilediğin dokuzuna kısayol rakamı (1-9) verilir."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QInputDialog, QLabel, QMessageBox, QPushButton,
                               QScrollArea, QWidget)

from .. import actions
from ..storage import MAX_SLOTS, fold
from ..turkish import pano_dat
from ..models import KIND_FILES, KIND_IMAGE, ClipContent
from ..platform import hotkey_label
from . import icons, theme
from .widgets import Card, hbox, label, vbox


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
        self.keys = QComboBox()
        self.keys.setToolTip("Bu panonun kısayol rakamı (yok ya da 1–9). Bir rakam aynı anda tek panoda olur.")
        self.keys.setAccessibleName("Kısayol rakamı")
        self.keys.addItem("Kısayol yok", 0)
        hk = ctl.settings.hotkeys
        for d in range(1, 10):
            self.keys.addItem(hotkey_label(hk.get(f"slot_paste_{d}", "")) or str(d), d)
        self.keys.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.keys.activated.connect(self._hotkey_chosen)
        self.preview = QLabel()
        self.preview.setObjectName("Muted")
        self.preview.setWordWrap(True)
        self.preview.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.preview.setMinimumHeight(54)
        self.btn_paste = QPushButton(icons.icon("paste", p.text), "")
        self.btn_paste.setToolTip("Yapıştır")
        self.btn_fill = QPushButton(icons.icon("copy", p.text), "")
        self.btn_fill.setToolTip("Sistem panosundaki (son kopyaladığın) içeriği bu panoya al")
        self.btn_label = QPushButton(icons.icon("edit", p.text), "")
        self.btn_label.setToolTip("Ad ver")
        self.btn_clear = QPushButton(icons.icon("trash", p.danger), "")
        self.btn_clear.setToolTip("Boşalt ya da panoyu kaldır")
        self.btn_plain = QPushButton("T")
        self.btn_plain.setToolTip("Düz metin olarak yapıştır (biçimsiz)")
        self.btn_pin = QPushButton("☆")
        self.btn_pin.setCheckable(True)
        self.btn_pin.setToolTip("Sabitle: kısayolla ya da panodan üzerine yazılmasın")
        self.btn_undo = QPushButton("↩")
        self.btn_undo.setToolTip("Geri al: panonun önceki içeriğine dön")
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
        self.btn_clear.clicked.connect(self.clear_menu)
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
        self.slot = slot
        self.title.setText(slot.label or f"Pano {self.number}")
        self.title.setToolTip(slot.label)
        self.keys.blockSignals(True)
        self.keys.setCurrentIndex(max(0, self.keys.findData(slot.hotkey)))
        self.keys.blockSignals(False)
        hk = self.ctl.settings.hotkeys
        self.keys.setToolTip(
            f"Kısayol: yapıştır {hotkey_label(hk.get(f'slot_paste_{slot.hotkey}', ''))}, kaydet "
            f"{hotkey_label(hk.get(f'slot_save_{slot.hotkey}', ''))}" if slot.hotkey else
            "Kısayol rakamı yok; vermek için 1–9 seç (rakam başka bir panodaysa ondan alınır)")
        if empty:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Boş — metni seçip kaydetme kısayoluna bas ya da ⧉ ile sistem panosundakini al.")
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
        for b in (self.btn_paste, self.btn_pin):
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
            self.ctl.toast(f"Pano {self.number} geri alındı")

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
        if self.ctl._clipboard_is_concealed():
            self.ctl._concealed_toast()
            return
        c = self.ctl.current_clipboard_content()
        if c is None:
            self.ctl.toast("Sistem panosunda kaydedilebilecek bir içerik yok", "warn")
            return
        if not self.ctl.confirm_sensitive_save(c, self):
            return
        self.ctl.storage.set_slot(self.number, c)
        self.ctl.signals.slots_changed.emit()
        self.ctl.toast(f"{pano_dat(self.number)} kaydedildi")

    def _hotkey_chosen(self, _index: int):
        digit = int(self.keys.currentData())
        other = self.ctl.storage.slot_for_hotkey(digit) if digit else None
        self.ctl.storage.set_slot_hotkey(self.number, digit)
        self.ctl.signals.slots_changed.emit()
        if other and other != self.number:
            self.ctl.toast(f"Kısayol {digit} taşındı: Pano {other} → Pano {self.number}")

    def rename(self):
        slot = self.ctl.storage.get_slot(self.number)
        text, ok = QInputDialog.getText(self, "Panoya ad ver", f"Pano {self.number} adı:", text=slot.label)
        if ok:
            self.ctl.storage.set_slot_label(self.number, text.strip())
            self.refresh()

    def clear_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        a = m.addAction("İçeriği boşalt (↩ ile geri alınır)", self.clear)
        a.setEnabled(not self.slot.content.is_empty() and not self.slot.pinned)
        rm = m.addAction(icons.icon("trash", theme.current().danger), "Panoyu kaldır…", self.remove)
        rm.setEnabled(not self.slot.pinned)
        m.exec(self.btn_clear.mapToGlobal(self.btn_clear.rect().bottomLeft()))

    def clear(self):
        self.ctl.storage.clear_slot(self.number)
        self.ctl.signals.slots_changed.emit()
        self.ctl.toast(f"Pano {self.number} boşaltıldı · ↩ ile geri alabilirsin")

    def remove(self):
        if not self.slot.content.is_empty() and QMessageBox.question(
                self, "Panoyu kaldır", f"Pano {self.number} içeriğiyle birlikte kaldırılsın mı? Geri alınamaz.") \
                != QMessageBox.Yes:
            return
        self.ctl.storage.delete_slot(self.number)
        self.ctl.signals.slots_changed.emit()
        self.ctl.toast(f"Pano {self.number} kaldırıldı")


class SlotsPage(QWidget):
    title = "Panolar"
    hint = "İstediğin kadar kalıcı pano · kısayol rakamını (1–9) dilediğin panoya ver"
    CARD_W = 250          # bir kartın rahat sığdığı genişlik; sütun sayısı pencereye göre hesaplanır

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.query = ""
        self.btn_add = QPushButton(icons.icon("plus", "#FFFFFF"), "  Pano")
        self.btn_add.setObjectName("Primary")
        self.btn_add.setToolTip("Yeni boş pano aç")
        self.btn_add.clicked.connect(self.add_slot)
        self.count = label("", "Muted")
        self.host = QWidget()
        self.grid = QGridLayout(self.host)
        self.grid.setSpacing(12)
        self.grid.setContentsMargins(0, 0, 6, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.host)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll = scroll
        self.cols = 2
        self.cards = {}
        self.help = label("", "Faint", wrap=True)
        self.setLayout(vbox(hbox(self.btn_add, self.count, None, spacing=10), scroll, self.help, spacing=10))
        ctl.signals.slots_changed.connect(self.refresh)
        ctl.signals.settings_changed.connect(self.refresh)
        self.refresh()

    def add_slot(self):
        n = self.ctl.storage.add_slot()
        if n is None:
            self.ctl.toast(f"En çok {MAX_SLOTS} pano açılabilir", "warn")
            return
        self.ctl.signals.slots_changed.emit()
        self.ctl.toast(f"Pano {n} açıldı · kısayol vermek için kartındaki rakamı seç")

    def _matches(self, slot) -> bool:
        if not self.query:
            return True
        q = fold(self.query)
        return q in fold(f"pano {slot.number} {slot.label} {slot.content.text} {' '.join(slot.content.files)}")

    def refresh(self):
        if getattr(self.ctl, "quitting", False):
            return                                     # kapanırken (veritabanı kapalı) yeniden çizme
        slots = self.ctl.storage.list_slots()
        numbers = {sl.number for sl in slots}
        for n in list(self.cards):
            if n not in numbers:
                self.cards.pop(n).deleteLater()
        while self.grid.count():
            self.grid.takeAt(0)
        shown = [sl for sl in slots if self._matches(sl)]
        for i, sl in enumerate(shown):
            card = self.cards.get(sl.number)
            if card is None:
                card = SlotCard(self.ctl, sl.number)
                self.cards[sl.number] = card
            card.refresh()
            card.show()
            self.grid.addWidget(card, i // self.cols, i % self.cols)
        for n, card in self.cards.items():
            if all(sl.number != n for sl in shown):
                card.hide()
        for c in range(6):
            self.grid.setColumnStretch(c, 1 if c < self.cols else 0)
        self.grid.setRowStretch(len(shown) // self.cols + 1, 1)
        with_key = sum(1 for sl in slots if sl.hotkey)
        self.count.setText(f"{len(slots)} pano · {with_key}/9 kısayol")
        self.btn_add.setEnabled(len(slots) < MAX_SLOTS)
        hk = self.ctl.settings.hotkeys
        self.help.setText(f"Bir metni seç, {hotkey_label(hk.get('slot_save_1', ''))} ile 1 rakamlı panoya kaydet; "
                          f"istediğin yerde {hotkey_label(hk.get('slot_paste_1', ''))} ile yapıştır. Kısayolu olmayan "
                          "panoları buradan tıklayarak yapıştırırsın. ClipDesk kopyaladıklarını kendiliğinden kaydetmez.")

    def set_query(self, q: str):
        self.query = q
        self.refresh()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cols = max(1, min(4, (self.scroll.viewport().width() + 12) // (self.CARD_W + 12)))
        if cols != self.cols:
            self.cols = cols
            QTimer.singleShot(0, self.refresh)        # boyut olayının içinde kartları yeniden dizme
