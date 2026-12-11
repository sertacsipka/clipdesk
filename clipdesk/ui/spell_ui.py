"""Yazım denetimi arayüzü: canlı öneri kartı, seçim balonu ve üç renkli denetim penceresi.

Renkler: kırmızı = yazım (sözlük), turuncu = TDK yazım kuralı / soru eki, mavi = noktalama ve boşluk.
Kart ve balon odak çalmaz; yazdığın uygulama önde kalır.
"""
from __future__ import annotations

from typing import List

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QDialog, QLabel, QPushButton, QScrollArea, QTextEdit, QToolButton,
                               QWidget)

from ..turkish import Issue
from . import icons
from .widgets import add_shadow, hbox, label, vbox

KIND_COLORS = {"spell": "#E03131", "rule": "#F08C00", "question": "#F08C00", "punct": "#1C7ED6"}
KIND_NAMES = {"spell": "Yazım", "rule": "TDK kuralı", "question": "TDK kuralı", "punct": "Noktalama"}


def kind_color(kind: str) -> str:
    return KIND_COLORS.get(kind, "#F08C00")


def _place_near(widget: QWidget, anchor: QPoint, below: int = 6):
    screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
    g = screen.availableGeometry()
    widget.adjustSize()
    x = min(max(anchor.x(), g.left() + 4), g.right() - widget.width() - 4)
    y = anchor.y() + below
    if y + widget.height() > g.bottom():
        y = anchor.y() - widget.height() - 24
    widget.move(x, max(g.top(), y))


class _Floating(QWidget):
    """Odak almayan, çerçevesiz, üstte duran küçük pencere."""

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(QColor(0, 0, 0, 40))
        qp.setBrush(QColor("#FFFFFF"))
        qp.drawRoundedRect(QRectF(self.rect()).adjusted(8.5, 6.5, -8.5, -10.5), 12, 12)


class SuggestionCard(_Floating):
    """Canlı yazımda imlecin yanında açılan mini öneri kartı."""
    fix_requested = Signal(object, object)     # issues listesi (None = en son), seçilen öneri (None = varsayılan)
    ignore_requested = Signal(object)
    dismissed = Signal()

    def __init__(self, shortcut_label: str):
        super().__init__()
        self.shortcut_label = shortcut_label
        self.issues: List[Issue] = []
        self.line = ""
        self.setStyleSheet("QLabel { color: #1F2330; background: transparent; }"
                           " QPushButton { color: #1F2330; background: #F1F3F7; border: none; border-radius: 7px;"
                           " padding: 4px 9px; font-weight: 600; } QPushButton:hover { background: #E3E7EF; }"
                           " QPushButton#Main { background: #4C6FFF; color: #FFFFFF; }"
                           " QToolButton { border: none; color: #6B7280; }")
        self.body = QWidget()
        self.setLayout(vbox(self.body, margins=(18, 14, 18, 18)))
        add_shadow(self, blur=24, alpha=70, dy=6)
        self._hide_timer = QTimer(self, singleShot=True, interval=12000, timeout=self.hide)
        self.setAccessibleName("Yazım önerisi")

    def show_for(self, issues: List[Issue], line: str, anchor: QPoint):
        self.issues, self.line = list(issues), line
        old = self.body.layout()
        if old is not None:
            QWidget().setLayout(old)          # eski düzeni at
        latest = issues[-1]
        word = line[latest.start:latest.end]
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {kind_color(latest.kind)}; font-size: 12px;")
        head = QLabel(f"<b>{_esc(word)}</b> → <b>{_esc(latest.suggestion)}</b>")
        kind = label(f"{KIND_NAMES.get(latest.kind, 'Kural')} · {latest.message}", "Faint", wrap=True)
        kind.setStyleSheet("color: #6B7280; font-size: 11px;")
        close = QToolButton()
        close.setText("✕")
        close.setToolTip("Yok say (bu oturumda bu kelime için bir daha önerilmez)")
        close.clicked.connect(lambda: self.ignore_requested.emit(latest))
        rows = [hbox(dot, head, None, close, spacing=6), kind]
        alts = [a for a in (latest.alternatives or ()) if a][:4] or [latest.suggestion]
        buttons = []
        for i, alt in enumerate(alts):
            b = QPushButton(_vis(alt) if not alt.strip() or alt != alt.strip() else alt)
            if i == 0:
                b.setObjectName("Main")
                b.setToolTip(f"Düzelt ({self.shortcut_label})")
            b.clicked.connect(lambda _=False, a=alt: self.fix_requested.emit([latest], a))
            buttons.append(b)
        rows.append(hbox(*buttons, None, spacing=4))
        if len(issues) > 1:
            more = QPushButton(f"Satırdaki {len(issues)} hatanın tümünü düzelt")
            more.clicked.connect(lambda: self.fix_requested.emit(list(self.issues), None))
            older = label("Önceki: " + ", ".join(f"{_esc(line[i.start:i.end])}→{_esc(i.suggestion)}"
                                                 for i in issues[:-1][-3:]), "Faint", wrap=True)
            older.setStyleSheet("color: #6B7280; font-size: 11px;")
            rows += [older, more]
        hint = QLabel(f"{self.shortcut_label} ile düzelt · tıklamak da olur")
        hint.setStyleSheet("color: #9AA1AE; font-size: 10px;")
        rows.append(hint)
        self.body.setLayout(vbox(*rows, spacing=6))
        self.setFixedWidth(330)
        _place_near(self, anchor, below=8)
        self.show()
        self.raise_()
        self._hide_timer.start()

    def hideEvent(self, e):
        self.dismissed.emit()
        super().hideEvent(e)


def _vis(t: str) -> str:
    """Boşlukları görünür yap (noktalama önerilerinde fark ancak böyle görülür)."""
    return t.replace(" ", "␣").replace("\t", "⇥") or "∅"


def _esc(t: str) -> str:
    import html
    return html.escape(_vis(t))


class SelectionBubble(_Floating):
    """Dış uygulamada metin seçilince imlecin altında beliren küçük düğme."""
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.btn = QToolButton()
        self.btn.setIcon(icons.icon("wand", "#4C6FFF", 18))
        self.btn.setToolTip("Seçili metni denetle (yazım, TDK, noktalama) · araçlar")
        self.btn.setAccessibleName("Seçili metni denetle")
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setStyleSheet("QToolButton { border: none; padding: 4px; }")
        self.btn.clicked.connect(self._click)
        self.setLayout(hbox(self.btn, margins=(12, 9, 12, 13)))
        add_shadow(self, blur=16, alpha=60, dy=4)
        self._timer = QTimer(self, singleShot=True, interval=2600, timeout=self.hide)

    def popup(self, at: QPoint):
        _place_near(self, at + QPoint(8, 4), below=10)
        self.show()
        self.raise_()
        self._timer.start()

    def enterEvent(self, e):
        self._timer.stop()

    def leaveEvent(self, e):
        self._timer.start(1500)

    def _click(self):
        self.hide()
        self.clicked.emit()


class SpellCheckDialog(QDialog):
    """Seçili metindeki hataları üç renkte gösterir; işaretlenenler düzeltilip geri yapıştırılır."""

    def __init__(self, text: str, issues: List[Issue], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Yazım denetle")
        self.resize(620, 520)
        self.text = text
        self.issues = issues
        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.setPlainText(text)
        self._paint()
        legend = hbox(*[self._legend(c, n) for c, n in (("#E03131", "Yazım"), ("#F08C00", "TDK kuralı"),
                                                          ("#1C7ED6", "Noktalama"))], None, spacing=14)
        self.checks = []
        host = QWidget()
        rows = []
        for i in issues:
            cb = QCheckBox(f"{_vis(text[i.start:i.end])}  →  {_vis(i.suggestion)}   ·  {i.message}")
            cb.setChecked(i.kind != "spell" or bool(i.alternatives))
            cb.setStyleSheet(f"QCheckBox {{ color: {kind_color(i.kind)}; }}")
            cb.toggled.connect(self._update_count)
            self.checks.append(cb)
            rows.append(cb)
        if not issues:
            rows.append(label("Hata bulunamadı. 👍", "Muted"))
        host.setLayout(vbox(*rows, None, spacing=4))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(host)
        scroll.setMaximumHeight(190)
        self.btn_apply = QPushButton(icons.icon("check", "#FFFFFF"), "  Tümünü düzelt ve yapıştır")
        self.btn_apply.setObjectName("Primary")
        self.btn_apply.setDefault(True)
        self.btn_apply.clicked.connect(self.accept)
        self.btn_copy = QPushButton(icons.icon("copy", "#1F2330"), "  Düzelt ve kopyala")
        self.btn_copy.clicked.connect(self._copy)
        btn_cancel = QPushButton("Vazgeç")
        btn_cancel.clicked.connect(self.reject)
        self.copy_only = False
        self.count = label("", "Muted")
        self.setLayout(vbox(legend, self.view, label("Düzeltmeler (istemediklerinin işaretini kaldır):", "Muted"),
                            scroll, hbox(self.count, None, btn_cancel, self.btn_copy, self.btn_apply, spacing=8),
                            spacing=10, margins=(16, 16, 16, 16)))
        self._update_count()

    @staticmethod
    def _legend(color: str, name: str) -> QLabel:
        lab = QLabel(f"<span style='color:{color}'>●</span> {name}")
        return lab

    def _paint(self):
        doc = self.view.document()
        for i in self.issues:
            cur = QTextCursor(doc)
            cur.setPosition(i.start)
            cur.setPosition(max(i.end, i.start + 1), QTextCursor.KeepAnchor)
            fmt = QTextCharFormat()
            c = QColor(kind_color(i.kind))
            fmt.setUnderlineStyle(QTextCharFormat.WaveUnderline)
            fmt.setUnderlineColor(c)
            bg = QColor(c)
            bg.setAlpha(40)
            fmt.setBackground(bg)
            fmt.setToolTip(i.message)
            cur.mergeCharFormat(fmt)

    def _update_count(self):
        n = sum(cb.isChecked() for cb in self.checks)
        self.count.setText(f"{n} düzeltme uygulanacak" if self.checks else "")
        self.btn_apply.setEnabled(n > 0)
        self.btn_copy.setEnabled(n > 0)

    def _copy(self):
        self.copy_only = True
        self.accept()

    def fixed_text(self) -> str:
        t = self.text
        chosen = [i for i, cb in zip(self.issues, self.checks) if cb.isChecked()]
        for i in sorted(chosen, key=lambda i: i.start, reverse=True):
            t = t[:i.start] + i.suggestion + t[i.end:]
        return t
