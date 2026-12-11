"""Hazır metinler (şablonlar ve kısaltmalar)."""
from __future__ import annotations

import re

from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QSplitter, QWidget)

from ..actions import expand_placeholders
from ..models import Snippet
from . import icons, theme
from .widgets import Card, SpellHighlighter, hbox, label, vbox

ABBR_RE = r"^[^\s.,;:!?)\]}\"']{2,24}$"


class SnippetsPage(QWidget):
    title = "Hazır metinler"
    hint = "Sık yazdığın metinler; kısaltma yazıp boşluğa basınca açılır (canlı yazım açıksa)"

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.query = ""
        self.current_id = None
        p = theme.current()

        self.list = QListWidget()
        self.list.currentItemChanged.connect(lambda cur, _prev: self._load(cur))
        self.list.itemDoubleClicked.connect(lambda _: self.paste())
        self.btn_new = QPushButton(icons.icon("plus", p.text), "  Yeni")
        self.btn_new.clicked.connect(self.new)
        self.btn_io = QPushButton(icons.icon("folder", p.text), "")
        self.btn_io.setToolTip("Dışa / içe aktar")
        self.btn_io.clicked.connect(self._io_menu)
        left = QWidget()
        left.setLayout(vbox(hbox(label("Kayıtlı metinler", "SectionTitle"), None, self.btn_io, self.btn_new, spacing=6),
                            self.list, spacing=8))

        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("Başlık (örn. E-posta imzası)")
        self.ed_abbr = QLineEdit()
        self.ed_abbr.setPlaceholderText("Kısaltma (örn. /imza)")
        self.ed_abbr.setValidator(QRegularExpressionValidator(QRegularExpression(ABBR_RE)))
        self.ed_folder = QLineEdit()
        self.ed_folder.setPlaceholderText("Klasör (isteğe bağlı)")
        self.ed_text = QPlainTextEdit()
        self.ed_text.setPlaceholderText("Metin…\n\nYer tutucular: {tarih} {saat} {gün} {yıl} {pano}\n"
                                        "Doldurmalı alan: {?Ad} — yapıştırırken sorulur")
        SpellHighlighter(self.ed_text.document())
        self.btn_save = QPushButton(icons.icon("check", "#FFFFFF"), "  Kaydet")
        self.btn_save.setObjectName("Primary")
        self.btn_save.clicked.connect(self.save)
        self.btn_paste = QPushButton(icons.icon("paste", p.text), "  Yapıştır")
        self.btn_paste.clicked.connect(self.paste)
        self.btn_delete = QPushButton(icons.icon("trash", p.danger), "")
        self.btn_delete.setToolTip("Sil")
        self.btn_delete.clicked.connect(self.delete)
        editor = Card()
        editor.setLayout(vbox(hbox(self.ed_title, spacing=8), hbox(self.ed_abbr, self.ed_folder, spacing=8),
                              self.ed_text,
                              label("Kısaltmada boşluk ve noktalama olamaz. Önüne “/” koymak (örn. /adres) yanlışlıkla "
                                    "açılmayı önler.", "Faint", wrap=True),
                              hbox(self.btn_save, self.btn_paste, None, self.btn_delete, spacing=8),
                              spacing=10, margins=(14, 14, 14, 14)))
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(editor)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setChildrenCollapsible(False)
        self.setLayout(vbox(splitter))
        ctl.signals.snippets_changed.connect(self.reload)
        self.reload()

    def set_query(self, q: str):
        self.query = q
        self.reload()

    def reload(self):
        keep = self.current_id
        self.list.blockSignals(True)
        self.list.clear()
        select = None
        for s in self.ctl.storage.list_snippets(self.query):
            text = s.title or s.text.split("\n", 1)[0][:40] or "(adsız)"
            if s.abbreviation:
                text += f"    {s.abbreviation}"
            if s.folder:
                text = f"{s.folder} › {text}"
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, s)
            self.list.addItem(it)
            if s.id == keep:
                select = it
        self.list.blockSignals(False)
        if select:
            self.list.setCurrentItem(select)
        elif self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.new()

    def _load(self, item):
        s: Snippet = item.data(Qt.UserRole) if item else None
        if not s:
            return
        self.current_id = s.id
        self.ed_title.setText(s.title)
        self.ed_abbr.setText(s.abbreviation)
        self.ed_folder.setText(s.folder)
        self.ed_text.setPlainText(s.text)
        self.btn_delete.setEnabled(True)

    def new(self):
        self.current_id = None
        self.list.clearSelection()
        for w in (self.ed_title, self.ed_abbr, self.ed_folder):
            w.clear()
        self.ed_text.clear()
        self.btn_delete.setEnabled(False)
        self.ed_title.setFocus()

    def prefill(self, text: str):
        self.new()
        self.ed_text.setPlainText(text)
        self.ed_title.setText(text.strip().split("\n", 1)[0][:40])

    def save(self):
        text = self.ed_text.toPlainText()
        if not text.strip():
            self.ctl.toast("Metin boş olamaz", "warn")
            return
        abbr = self.ed_abbr.text().strip()
        if abbr and not re.match(ABBR_RE, abbr):
            self.ctl.toast("Kısaltma geçersiz", "warn")
            return
        if abbr:
            for other in self.ctl.storage.list_snippets():
                if other.abbreviation == abbr and other.id != self.current_id:
                    self.ctl.toast(f"“{abbr}” kısaltması başka bir metinde kullanılıyor", "warn")
                    return
        s = Snippet(id=self.current_id, title=self.ed_title.text().strip()[:120], text=text,
                    abbreviation=abbr, folder=self.ed_folder.text().strip()[:60])
        self.current_id = self.ctl.storage.save_snippet(s)
        self.ctl.signals.snippets_changed.emit()
        self.ctl.toast("Hazır metin kaydedildi")

    def paste(self):
        text = self.ed_text.toPlainText()
        if text.strip():
            final = expand_placeholders(text, self.ctl.clipboard_text())
            self.ctl.paste_with_fields(final)

    def _io_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction("Dışa aktar (JSON)…", self.export_json)
        m.addAction("İçe aktar (JSON)…", self.import_json)
        m.exec(self.btn_io.mapToGlobal(self.btn_io.rect().bottomLeft()))

    def export_json(self):
        from pathlib import Path
        from PySide6.QtWidgets import QFileDialog
        from .. import actions, paths
        path, _ = QFileDialog.getSaveFileName(self, "Hazır metinleri dışa aktar", str(Path.home() / "ClipDesk-hazir-metinler.json"),
                                              "JSON (*.json)")
        if not path:
            return
        Path(path).write_text(actions.snippets_to_json(self.ctl.storage.list_snippets()), encoding="utf-8")
        paths.restrict_file(Path(path))
        self.ctl.toast("Hazır metinler dışa aktarıldı (dosya şifresizdir)")

    def import_json(self):
        from pathlib import Path
        from PySide6.QtWidgets import QFileDialog
        from .. import actions
        path, _ = QFileDialog.getOpenFileName(self, "Hazır metinleri içe aktar", str(Path.home()), "JSON (*.json)")
        if not path:
            return
        try:
            items = actions.snippets_from_json(Path(path).read_text(encoding="utf-8"))
        except (ValueError, OSError, UnicodeDecodeError) as exc:
            self.ctl.toast(f"İçe aktarılamadı: {exc}", "error", 4000)
            return
        existing = {s.abbreviation for s in self.ctl.storage.list_snippets() if s.abbreviation}
        added = 0
        for it in items:
            if it["abbreviation"] in existing:
                it["abbreviation"] = ""          # çakışan kısaltma alınmaz, metin yine eklenir
            self.ctl.storage.save_snippet(Snippet(id=None, **it))
            if it["abbreviation"]:
                existing.add(it["abbreviation"])
            added += 1
        self.ctl.signals.snippets_changed.emit()
        self.ctl.toast(f"{added} hazır metin içe aktarıldı")

    def delete(self):
        if not self.current_id:
            return
        if QMessageBox.question(self, "Sil", "Bu hazır metin silinsin mi?") != QMessageBox.Yes:
            return
        self.ctl.storage.delete_snippet(self.current_id)
        self.current_id = None
        self.ctl.signals.snippets_changed.emit()
