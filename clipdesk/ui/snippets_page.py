"""Hazır metinler (şablonlar ve kısaltmalar)."""
from __future__ import annotations

import re

from PySide6.QtCore import QRegularExpression, QSize, Qt
from PySide6.QtGui import QColor, QRegularExpressionValidator
from PySide6.QtWidgets import (QAbstractItemView, QLineEdit, QListView, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSplitter, QStyle, QStyledItemDelegate, QWidget)

from ..models import ClipContent, Snippet, normalize_tags
from ..richtext import document_to_email_html, has_rich_content
from . import icons, theme
from .rich_editor import RichEditor
from .widgets import Card, hbox, label, vbox

ABBR_RE = r"^[^\s.,;:!?)\]}\"']{2,24}$"


SUBTITLE_ROLE = Qt.UserRole + 1


class SnippetDelegate(QStyledItemDelegate):
    """Listede iki satır: kalın konu, altında soluk etiketler ve kısaltma."""

    def sizeHint(self, option, index):
        fm = option.fontMetrics
        sub = index.data(SUBTITLE_ROLE)
        return QSize(option.rect.width(), fm.height() * (2 if sub else 1) + 18)

    def paint(self, painter, option, index):
        from PySide6.QtGui import QFont, QPalette
        opt = option
        self.initStyleOption(opt, index)
        text, sub = opt.text, index.data(SUBTITLE_ROLE) or ""
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        r = opt.rect.adjusted(10, 7, -8, -6)
        icon_w = 0
        if not opt.icon.isNull():
            icon_w = 22
        painter.save()
        col = opt.palette.color(QPalette.Text)          # seçim zemini açık renk: yazı her zaman okunur kalsın
        f = QFont(opt.font)
        f.setBold(True)
        painter.setFont(f)
        painter.setPen(col)
        fm = painter.fontMetrics()
        painter.drawText(r.adjusted(icon_w, 0, 0, 0), Qt.AlignLeft | Qt.AlignTop,
                         fm.elidedText(text, Qt.ElideRight, r.width() - icon_w))
        if sub:
            f2 = QFont(opt.font)
            f2.setPointSizeF(max(7.5, f2.pointSizeF() - 1.5))
            painter.setFont(f2)
            c2 = QColor(col)
            c2.setAlpha(150)
            painter.setPen(c2)
            painter.drawText(r.adjusted(icon_w, fm.height() + 1, 0, 0), Qt.AlignLeft | Qt.AlignTop,
                             painter.fontMetrics().elidedText(sub, Qt.ElideRight, r.width() - icon_w))
        painter.restore()


class SnippetsPage(QWidget):
    title = "Hazır metinler"
    hint = "Tek tıkla yapıştır · sürükleyerek sırala · kısaltma + boşlukla aç"

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.query = ""
        self.current_id = None
        self._raw = None            # (html, formats): panodan alınan özgün biçim; düzenlenince bırakılır
        p = theme.current()

        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.model().rowsMoved.connect(self._rows_moved)
        self.list.currentItemChanged.connect(lambda cur, _prev: self._load(cur))
        self.list.itemClicked.connect(self._item_clicked)
        self.list.itemDoubleClicked.connect(self._paste_item)     # her iki kipte: çift tık yapıştırır
        self.list.itemActivated.connect(lambda it: self._paste_item(it))     # Enter
        self.btn_mode = QPushButton(icons.icon("edit", p.text), "")
        self.btn_mode.setCheckable(True)
        self.btn_mode.setToolTip("Düzenleme modu: açıkken tıklamak metni düzenlemek için açar, kapalıyken yapıştırır")
        self.btn_mode.toggled.connect(self._mode_changed)
        self.btn_mode.clicked.connect(self._remember_mode)          # yalnız kullanıcı tıklayınca kalıcı
        self.btn_new = QPushButton(icons.icon("plus", p.text), "")
        self.btn_new.setToolTip("Yeni hazır metin")
        self.btn_new.clicked.connect(self.new)
        self.btn_io = QPushButton(icons.icon("folder", p.text), "")
        self.btn_io.setToolTip("Dışa / içe aktar")
        self.btn_io.clicked.connect(self._io_menu)
        self.list.setItemDelegate(SnippetDelegate(self.list))
        # etiket süzgeci: "Tümü" + kullanılan etiketler (tek tıkla süzer)
        self.tag_filter = ""
        self.tags_bar = QListWidget()
        self.tags_bar.setFlow(QListView.LeftToRight)
        self.tags_bar.setWrapping(True)
        self.tags_bar.setResizeMode(QListView.Adjust)
        self.tags_bar.setSpacing(2)
        self.tags_bar.setMaximumHeight(58)
        self.tags_bar.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tags_bar.setStyleSheet(
            "QListWidget { background: transparent; border: none; }"
            " QListWidget::item { border-radius: 9px; padding: 2px 8px; background: rgba(127,127,127,0.12); }"
            f" QListWidget::item:selected {{ background: {p.accent}; color: #FFFFFF; }}")
        self.tags_bar.setToolTip("Etikete göre süz")
        self.tags_bar.itemClicked.connect(self._tag_clicked)
        left = QWidget()
        self.mode_hint = label("", "Faint", wrap=True)
        left.setLayout(vbox(hbox(label("Metinler", "SectionTitle"), None, self.btn_mode, self.btn_io,
                                 self.btn_new, spacing=6),
                            self.tags_bar, self.list, self.mode_hint, spacing=8))

        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("Konu — soldaki listede görünür (örn. Çelenk bağış talebi yanıtı)")
        self.ed_title.setToolTip("Bu hazır metnin neyle ilgili olduğu. E-postaya eklenmez; yalnız listede görünür.")
        self.ed_title.setAccessibleName("Konu")
        self.ed_abbr = QLineEdit()
        self.ed_abbr.setPlaceholderText("Kısaltma (örn. /imza)")
        self.ed_abbr.setValidator(QRegularExpressionValidator(QRegularExpression(ABBR_RE)))
        self.ed_tags = QLineEdit()
        self.ed_tags.setPlaceholderText("Etiketler (örn. #bağış #çelenk)")
        self.ed_tags.setToolTip("Boşlukla ayır; soldaki etiket düğmeleriyle süzersin")
        self.ed_tags.setAccessibleName("Etiketler")
        self.ed_text = RichEditor()
        self.ed_text.setPlaceholderText("Metin…\n\nYer tutucular: {tarih} {saat} {gün} {yıl} {pano}\n"
                                        "Doldurmalı alan: {?Ad} — yapıştırırken sorulur")
        self.ed_text.edited.connect(self._edited)
        self.btn_from_clip = QPushButton(icons.icon("copy", p.text), "")
        self.btn_from_clip.setToolTip("Word, Outlook, Excel ya da tarayıcıdan kopyaladığın içeriği biçimi, tabloları, "
                                      "bağlantıları ve görselleriyle birlikte olduğu gibi al (Kopyaladığını biçimli al)")
        self.btn_from_clip.clicked.connect(self.take_from_clipboard)
        self.raw_note = label("", "Faint", wrap=True)
        self.btn_save = QPushButton(icons.icon("check", "#FFFFFF"), "  Kaydet")
        self.btn_save.setObjectName("Primary")
        self.btn_save.clicked.connect(self.save)
        self.btn_paste = QPushButton(icons.icon("paste", p.text), "")
        self.btn_paste.setToolTip("Yapıştır")
        self.btn_paste.clicked.connect(self.paste)
        self.btn_delete = QPushButton(icons.icon("trash", p.danger), "")
        self.btn_delete.setToolTip("Sil")
        self.btn_delete.clicked.connect(self.delete)
        editor = Card()
        editor.setLayout(vbox(hbox(self.ed_title, spacing=8), hbox(self.ed_abbr, self.ed_tags, spacing=8),
                              self.ed_text, self.raw_note,
                              label("Kısaltmada boşluk ve noktalama olamaz. Önüne “/” koymak (örn. /adres) yanlışlıkla "
                                    "açılmayı önler.", "Faint", wrap=True),
                              hbox(self.btn_save, self.btn_paste, self.btn_from_clip, None, self.btn_delete, spacing=8),
                              spacing=10, margins=(14, 14, 14, 14)))
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(editor)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setChildrenCollapsible(False)
        self.setLayout(vbox(splitter))
        ctl.signals.snippets_changed.connect(self.reload)
        self.btn_mode.setChecked(not ctl.settings.snippet_single_click_paste)
        self._mode_changed(self.btn_mode.isChecked())
        self.reload()

    # ------------------------------------------------------------------ tek tık / sıralama
    def _mode_changed(self, editing: bool):
        self.mode_hint.setText("Tek tık: metni sağda açar · çift tık: yapıştırır · sürükle: sırala" if editing else
                               "Tek tık: yapıştırır · sürükle: sırala · düzenlemek için kalem düğmesi")

    def _remember_mode(self, editing: bool):
        if self.ctl.settings.snippet_single_click_paste == editing:     # kalem düğmesi seçimi kalıcı olsun
            self.ctl.settings.snippet_single_click_paste = not editing
            self.ctl.save_settings()

    def _item_clicked(self, item):
        if not self.btn_mode.isChecked():
            self._paste_item(item)

    def _paste_item(self, item):
        s: Snippet = item.data(Qt.UserRole) if item else None
        if s:
            self.ctl.paste_snippet(s)

    def _rows_moved(self, *_):
        ids = []
        for i in range(self.list.count()):
            s = self.list.item(i).data(Qt.UserRole)
            if s and s.id:
                ids.append(s.id)
        self.ctl.storage.reorder_snippets(ids)
        self.ctl._rebuild_snippet_index()

    def set_query(self, q: str):
        self.query = q
        self.reload()

    def reload(self):
        keep = self.current_id
        self.list.blockSignals(True)
        self.list.clear()
        select = None
        all_snips = self.ctl.storage.list_snippets(self.query)
        self._refresh_tags(self.ctl.storage.list_snippets())
        for s in all_snips:
            if self.tag_filter and self.tag_filter.casefold() not in (t.casefold() for t in s.tag_list()):
                continue
            title = s.title or s.text.strip().lstrip('"').split("\n", 1)[0].strip()[:60] or "(konusuz)"
            sub = " · ".join(x for x in (" ".join(s.tag_list()), s.abbreviation) if x)
            if not s.title:
                sub = ("konu yok · " + sub) if sub else "konu yok"
            it = QListWidgetItem(title)
            it.setData(SUBTITLE_ROLE, sub)
            if s.html or s.formats:
                it.setToolTip("Biçimli metin")
                it.setIcon(icons.icon("palette", theme.current().muted))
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
        self.ed_tags.setText(" ".join(s.tag_list()))
        from ..richtext import tsv_to_html
        table = "" if s.html else tsv_to_html(s.text)
        if s.html:
            self.ed_text.set_html(s.html)
            self._raw = (s.html, dict(s.formats))
        elif table:
            self.ed_text.set_html(table)                # biçimsiz Excel tablosu sütunları kaymadan görünsün
            self._raw = None
        else:
            self.ed_text.set_plain(s.text)
            self._raw = None
        self._update_raw_note()
        self.btn_delete.setEnabled(True)

    def new(self):
        self.current_id = None
        self.list.clearSelection()
        for w in (self.ed_title, self.ed_abbr, self.ed_tags):
            w.clear()
        self.ed_text.clear()
        self._raw = None
        self._update_raw_note()
        self.btn_delete.setEnabled(False)
        self.ed_title.setFocus()

    def prefill(self, content):
        """content: düz metin ya da ClipContent (biçimli içerik olduğu gibi alınır)."""
        self.new()
        self.btn_mode.setChecked(True)
        if isinstance(content, ClipContent):
            self._take_content(content)
            text = content.text
        else:
            text = content
            self.ed_text.set_plain(text)
        self.ed_title.setText(text.strip().split("\n", 1)[0][:40])

    def _take_content(self, c: ClipContent):
        if c.html:
            self.ed_text.set_html(c.html)
            self._raw = (c.html, dict(c.formats))
        else:
            self.ed_text.set_plain(c.text)
            self._raw = (None, dict(c.formats)) if c.formats else None
        self._update_raw_note()

    def take_from_clipboard(self):
        if self.ctl._clipboard_is_concealed():
            self.ctl._concealed_toast()
            return
        c = self.ctl.current_clipboard_content()
        if c is None or c.kind not in ("text", "html"):
            self.ctl.toast("Sistem panosunda metin ya da biçimli içerik yok", "warn")
            return
        if not self.ctl.confirm_sensitive_save(c, self):
            return
        self.btn_mode.setChecked(True)
        self._take_content(c)
        if not self.ed_title.text().strip():
            self.ed_title.setText(c.text.strip().split("\n", 1)[0][:40])
        self.ctl.toast("Kopyaladığın içerik biçimiyle alındı; kaydetmeyi unutma")

    def _edited(self):
        if self._raw is not None:
            self._raw = None          # düzenlendi: biçim düzenleyiciden yeniden üretilecek
            self._update_raw_note()

    def _update_raw_note(self):
        if self._raw and self._raw[1]:
            names = ", ".join(sorted({_format_label(k) for k in self._raw[1]}))
            self.raw_note.setText(f"Özgün biçim birebir korunuyor ({names}). Metni düzenlersen biçim yeniden üretilir.")
        elif self._raw:
            self.raw_note.setText("Özgün biçim birebir korunuyor. Metni düzenlersen biçim yeniden üretilir.")
        else:
            self.raw_note.setText("")
        self.raw_note.setVisible(bool(self._raw))

    def save(self):
        text = self.ed_text.plain_text()
        if not text.strip():
            self.ctl.toast("Metin boş olamaz", "warn")
            return
        if not self.ed_title.text().strip():
            self.ctl.toast("Bir konu yaz: listede bu metni ondan tanıyacaksın", "warn", 3500)
            self.ed_title.setFocus()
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
        html, formats = "", {}
        if self._raw is not None:
            html, formats = self._raw[0] or "", self._raw[1]
        elif has_rich_content(self.ed_text.document()):
            html = document_to_email_html(self.ed_text.document())
        old = next((x for x in self.ctl.storage.list_snippets() if x.id == self.current_id), None)
        s = Snippet(id=self.current_id, title=self.ed_title.text().strip()[:120], text=text,
                    abbreviation=abbr, tags=" ".join(normalize_tags(self.ed_tags.text())), html=html, formats=formats,
                    sort_order=old.sort_order if old else 0)
        self.current_id = self.ctl.storage.save_snippet(s)
        self.ctl.signals.snippets_changed.emit()
        self.ctl.toast("Hazır metin kaydedildi")

    def paste(self):
        text = self.ed_text.plain_text()
        if not text.strip():
            return
        html, formats = "", {}
        if self._raw is not None:
            html, formats = self._raw[0] or "", self._raw[1]
        elif has_rich_content(self.ed_text.document()):
            html = document_to_email_html(self.ed_text.document())
        self.ctl.paste_snippet(Snippet(id=None, text=text, html=html, formats=formats))

    def _io_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction("Dışa aktar (JSON)…", self.export_json)
        m.addAction("İçe aktar (JSON)…", self.import_json)
        m.exec(self.btn_io.mapToGlobal(self.btn_io.rect().bottomLeft()))

    def export_json(self):
        """Önce hangi hazır metinlerin aktarılacağı seçilir (tek tek ya da etikete göre)."""
        from pathlib import Path
        from PySide6.QtWidgets import QFileDialog
        from .. import actions, paths
        from .snippet_export import ExportDialog
        snippets = self.ctl.storage.list_snippets()
        if not snippets:
            self.ctl.toast("Dışa aktarılacak hazır metin yok", "warn")
            return
        dlg = ExportDialog(snippets, self, preselect_tag=self.tag_filter)
        if not dlg.exec():
            return
        chosen = dlg.selected()
        if not chosen:
            return
        with self.ctl.file_dialog():
            path, _ = QFileDialog.getSaveFileName(self, "Hazır metinleri dışa aktar",
                                                  str(Path.home() / "ClipDesk-hazir-metinler.json"), "JSON (*.json)")
        if not path:
            return
        Path(path).write_text(actions.snippets_to_json(chosen), encoding="utf-8")
        paths.restrict_file(Path(path))
        self.ctl.toast(f"{len(chosen)} hazır metin dışa aktarıldı (dosya şifresizdir)")

    # ------------------------------------------------------------------ etiket süzgeci
    def _refresh_tags(self, snippets):
        tags = {}
        for sn in snippets:
            for t in sn.tag_list():
                tags.setdefault(t.casefold(), t)
        names = sorted(tags.values(), key=str.casefold)
        if self.tag_filter and self.tag_filter.casefold() not in tags:
            self.tag_filter = ""
        self.tags_bar.blockSignals(True)
        self.tags_bar.clear()
        for name in ["Tümü"] + names:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, "" if name == "Tümü" else name)
            self.tags_bar.addItem(it)
            if (it.data(Qt.UserRole) or "") == self.tag_filter:
                it.setSelected(True)
        self.tags_bar.blockSignals(False)
        self.tags_bar.setVisible(bool(names))

    def _tag_clicked(self, item):
        self.tag_filter = item.data(Qt.UserRole) or ""
        self.reload()

    def import_json(self):
        from pathlib import Path
        from PySide6.QtWidgets import QFileDialog
        from .. import actions
        with self.ctl.file_dialog():
            path, _ = QFileDialog.getOpenFileName(self, "Hazır metinleri içe aktar", str(Path.home()),
                                                  "JSON (*.json)")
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


def _format_label(name: str) -> str:
    """'application/x-qt-windows-mime;value="Biff12"' → 'Biff12'"""
    if "value=" in name:
        return name.split("value=", 1)[1].strip('"')
    return name.rsplit("/", 1)[-1]
