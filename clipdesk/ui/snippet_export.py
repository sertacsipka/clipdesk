"""Hazır metinleri dışa aktarmadan önce hangilerinin aktarılacağını seçme penceresi."""
from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QListWidget, QListWidgetItem, QPushButton

from ..models import Snippet
from .widgets import hbox, label, vbox


class ExportDialog(QDialog):
    def __init__(self, snippets: List[Snippet], parent=None, preselect_tag: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Dışa aktarılacak hazır metinler")
        self.resize(460, 480)
        self.snippets = snippets
        self.list = QListWidget()
        for s in snippets:
            title = s.title or s.text.strip().split("\n", 1)[0][:60] or "(konusuz)"
            tags = " ".join(s.tag_list())
            it = QListWidgetItem(f"{title}    {tags}".rstrip())
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if not preselect_tag else Qt.Unchecked)
            it.setData(Qt.UserRole, s)
            self.list.addItem(it)
        self.list.itemChanged.connect(lambda _it: self._update())
        tags = {}
        for s in snippets:
            for t in s.tag_list():
                tags.setdefault(t.casefold(), t)
        self.tag = QComboBox()
        self.tag.addItem("Etikete göre seç…", "")
        for t in sorted(tags.values(), key=str.casefold):
            self.tag.addItem(t, t)
        self.tag.setVisible(bool(tags))
        self.tag.activated.connect(lambda i: self.select_tag(self.tag.itemData(i)))
        b_all = QPushButton("Tümünü seç")
        b_all.clicked.connect(lambda: self._set_all(True))
        b_none = QPushButton("Hiçbirini")
        b_none.clicked.connect(lambda: self._set_all(False))
        self.count = label("", "Muted")
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok)
        bb.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.setLayout(vbox(label("Aktarmak istediklerini işaretle. Dosya şifresizdir; içinde hassas bilgi olan "
                                  "metinleri seçme.", "Muted", wrap=True),
                            hbox(b_all, b_none, None, self.tag, spacing=6), self.list,
                            hbox(self.count, None, bb, spacing=8), spacing=10, margins=(16, 16, 16, 16)))
        if preselect_tag:
            self.select_tag(preselect_tag)
        self._update()

    def _set_all(self, on: bool):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def select_tag(self, tag: str):
        """Yalnız bu etiketi taşıyan metinleri işaretler."""
        if not tag:
            return
        for i in range(self.list.count()):
            it = self.list.item(i)
            has = tag.casefold() in (t.casefold() for t in it.data(Qt.UserRole).tag_list())
            it.setCheckState(Qt.Checked if has else Qt.Unchecked)
        self.tag.setCurrentIndex(max(0, self.tag.findData(tag)))

    def selected(self) -> List[Snippet]:
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]

    def _update(self):
        n = len(self.selected())
        self.count.setText(f"{n} / {self.list.count()} seçili")
        self.ok.setText(f"{n} metni aktar" if n else "Aktar")
        self.ok.setEnabled(n > 0)
