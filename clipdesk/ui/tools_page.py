"""Metin araçları: dönüştür, yazım denetimi, çeviri, ekrandan metin okuma."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QGridLayout, QListView, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QSplitter, QWidget)

from .. import turkish
from ..actions import ACTIONS
from ..models import KIND_TEXT, ClipContent
from ..settings import LANGUAGES
from . import icons, theme
from .widgets import Card, SpellHighlighter, hbox, label, vbox


class ToolsPage(QWidget):
    title = "Yazım Aracı"
    hint = "Metni dönüştür, yazımını denetle, çevir ya da ekrandan oku"

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        p = theme.current()
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Metni buraya yaz ya da son kopyaladığını “Kopyalananı al” ile getir…")
        self.highlighter = SpellHighlighter(self.input.document())
        self.input.textChanged.connect(self._refresh_issues)
        btn_from_cb = QPushButton(icons.icon("paste", p.text), "  Kopyalananı al")
        btn_from_cb.setToolTip("Son kopyaladığın metni buraya getirir")
        btn_from_cb.clicked.connect(lambda: self.set_text(self.ctl.clipboard_text()))
        btn_ocr = QPushButton(icons.icon("scan", p.text), "  Ekrandan oku")
        btn_ocr.setToolTip("Ekranın bir bölümünü seç; içindeki yazı buraya gelir")
        btn_ocr.clicked.connect(self.ctl.start_ocr)
        btn_ocr.setEnabled(self.ctl.platform.supports_ocr)

        grid = QGridLayout()
        grid.setSpacing(6)
        for i, act in enumerate(ACTIONS):
            b = QPushButton(act.title)
            b.setObjectName("Tool")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, a=act: self.apply(a.func))
            grid.addWidget(b, i // 2, i % 2)

        self.lang = QComboBox()
        for code, name in LANGUAGES.items():
            self.lang.addItem(name, code)
        idx = self.lang.findData(self.ctl.settings.translate_target)
        self.lang.setCurrentIndex(max(0, idx))
        self.btn_translate = QPushButton(icons.icon("translate", p.text), "  Çevir")
        self.btn_translate.clicked.connect(self.translate)
        self.translate_note = label("", "Faint", wrap=True)

        # Öneriler kısa etiketler hâlinde ("herkez → herkes"); tek tık uygular, sağ tık diğer seçenekler
        self.issues = QListWidget()
        self.issues.setFlow(QListView.LeftToRight)
        self.issues.setWrapping(True)
        self.issues.setResizeMode(QListView.Adjust)
        self.issues.setSpacing(3)
        self.issues.setMaximumHeight(96)
        self.issues.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.issues.setCursor(Qt.PointingHandCursor)
        self.issues.setStyleSheet(
            "QListWidget { background: transparent; border: none; }"
            " QListWidget::item { border-radius: 9px; padding: 3px 9px; background: rgba(127,127,127,0.13); }"
            " QListWidget::item:hover { background: rgba(76,111,255,0.22); }")
        self.issues.itemClicked.connect(self._apply_issue)
        self.issues.setContextMenuPolicy(Qt.CustomContextMenu)
        self.issues.customContextMenuRequested.connect(self._issue_menu)
        self.btn_fix_all = QPushButton(icons.icon("check", p.text), "  Tümü")
        self.btn_fix_all.clicked.connect(lambda: self.apply(lambda t: turkish.fix_text(t, include_questions=True)))
        self.btn_fix_all.setToolTip("TDK, soru eki ve noktalama hatalarını birlikte düzeltir. Sözlükte olmayan kelimeler "
                                    "(özel adlar bozulmasın diye) tek tek, etiketine tıklayarak düzeltilir.")
        self.issue_title = label("Yazım önerileri", "SectionTitle")

        btn_copy = QPushButton(icons.icon("copy", p.text), "  Kopyala")
        btn_copy.setToolTip("Metni kopyala")
        btn_copy.clicked.connect(self.copy)
        btn_paste = QPushButton(icons.icon("paste", "#FFFFFF"), "  Yapıştır")
        btn_paste.setObjectName("Primary")
        btn_paste.clicked.connect(self.paste)

        left = Card()
        left.setLayout(vbox(hbox(btn_from_cb, btn_ocr, None, spacing=6), self.input,
                            hbox(self.issue_title, None, self.btn_fix_all, spacing=6), self.issues,
                            hbox(None, btn_copy, btn_paste, spacing=6),
                            spacing=8, margins=(12, 12, 12, 12)))
        right = Card()
        right.setLayout(vbox(label("Dönüştür", "SectionTitle"), grid, 6,
                             label("Çeviri", "SectionTitle"), hbox(self.lang, self.btn_translate, spacing=6),
                             self.translate_note, None, spacing=8, margins=(12, 12, 12, 12)))
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([440, 320])
        self.setLayout(vbox(splitter))
        ctl.signals.settings_changed.connect(self._update_translate_state)
        self._update_translate_state()
        self._refresh_issues()

    def set_query(self, q: str):
        pass

    def set_text(self, text: str):
        self.input.setPlainText(text)

    def text(self) -> str:
        cur = self.input.textCursor()
        return cur.selectedText().replace(" ", "\n") if cur.hasSelection() else self.input.toPlainText()

    def apply(self, func):
        cur = self.input.textCursor()
        if cur.hasSelection():
            new = func(cur.selectedText().replace(" ", "\n"))
            cur.insertText(new)
        else:
            text = self.input.toPlainText()
            if text:
                self.input.setPlainText(func(text))

    def _update_translate_state(self):
        on = self.ctl.can_translate()
        self.btn_translate.setText("  Çevir" if on else "  Çeviriyi aç…")
        if self.ctl.translation_mode() == "local":
            note = "Bu Mac'te çevrilir; metin internete gönderilmez."
        elif on:
            note = "Metin Google Çeviri'ye HTTPS ile gönderilir; ClipDesk saklamaz."
        else:
            note = "Çeviri kapalı. Açarsan çevirdiğin metin Google'a gönderilir."
        self.translate_note.setText(note)

    def translate(self):
        if not self.ctl.can_translate():
            if not self.ctl.ask_translate_consent():
                return
        text = self.text()
        if not text.strip():
            return
        target = self.lang.currentData()
        self.btn_translate.setEnabled(False)
        self.btn_translate.setText("  Çevriliyor…")

        def done(result):
            self.btn_translate.setEnabled(True)
            self._update_translate_state()
            self.input.setPlainText(result)

        def fail(msg):
            self.btn_translate.setEnabled(True)
            self._update_translate_state()
            self.ctl.toast(msg, "error")

        self.ctl.translate_text(text, target, done, fail)

    def _refresh_issues(self):
        text = self.input.toPlainText()
        issues = turkish.check_text(text) if len(text) < 50000 else []
        self.issues.clear()
        from .spell_ui import _vis, kind_color
        from PySide6.QtGui import QColor
        shown = 0
        for i in issues[:200]:
            original = text[i.start:i.end]
            if i.kind == "spell" and not i.alternatives:
                continue                          # uygulanacak öneri yok; metinde altı çizili kalır
            it = QListWidgetItem(f"{_vis(original)} → {_vis(i.suggestion)}")
            it.setForeground(QColor(kind_color(i.kind)))
            tip = i.message + "\nTıkla: uygula"
            if len(i.alternatives) > 1:
                tip += " · Sağ tık: diğer öneriler (" + ", ".join(i.alternatives[1:5]) + ")"
            it.setToolTip(tip)
            it.setData(Qt.UserRole, (i.start, i.end, i.suggestion, original, tuple(i.alternatives)))
            self.issues.addItem(it)
            shown += 1
        self.issue_title.setText(f"Öneriler ({shown})" if shown else "Yazım sorunu yok")
        self.issue_title.setToolTip("Bir öneriye tıkla: metinde hemen uygulanır (Ctrl+Z geri alır)")
        self.btn_fix_all.setEnabled(any(i.kind != "spell" for i in issues))
        self.issues.setVisible(shown > 0)

    def _apply_issue(self, item, chosen: str = None):
        """Öneriyi metinde yerinde uygular (Ctrl+Z ile geri alınabilir, imleç yerinde kalır)."""
        from PySide6.QtGui import QTextCursor
        start, end, suggestion, original, _alts = item.data(Qt.UserRole)
        if self.input.toPlainText()[start:end] != original:
            return
        cur = QTextCursor(self.input.document())
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        cur.insertText(chosen or suggestion)

    def _issue_menu(self, pos):
        item = self.issues.itemAt(pos)
        if not item:
            return
        from PySide6.QtWidgets import QMenu
        _s, _e, suggestion, original, alts = item.data(Qt.UserRole)
        m = QMenu(self)
        for alt in (alts or (suggestion,)):
            m.addAction(f"“{alt}” ile değiştir", lambda a=alt: self._apply_issue(item, a))
        m.exec(self.issues.viewport().mapToGlobal(pos))

    def copy(self):
        t = self.input.toPlainText()
        if t:
            self.ctl.copy_content(ClipContent(kind=KIND_TEXT, text=t))
            self.ctl.toast("Kopyalandı")

    def paste(self):
        t = self.input.toPlainText()
        if t:
            self.ctl.paste_content(ClipContent(kind=KIND_TEXT, text=t))
