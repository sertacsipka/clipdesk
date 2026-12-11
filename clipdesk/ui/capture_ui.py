"""Kırpılan ekran görüntüsü için hedef seçimi: panoya kopyala, ilk boş yuvaya kaydet, masaüstüne PNG, metni oku."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QPushButton, QWidget

from . import icons
from .widgets import add_shadow, hbox

TARGETS = [("copy", "copy", "Panoya kopyala", "1"), ("slot", "slots", "İlk boş yuvaya", "2"),
           ("desktop", "folder", "Masaüstüne PNG", "3"), ("ocr", "scan", "Metni oku (OCR)", "4")]


class CaptureActions(QWidget):
    """Kırpmadan sonra imlecin yanında açılan küçük eylem çubuğu (1-4 tuşları, Esc iptal)."""
    chosen = Signal(str)
    cancelled = Signal()

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet("QPushButton { color: #1F2330; background: #F1F3F7; border: none; border-radius: 8px;"
                           " padding: 7px 11px; font-weight: 600; } QPushButton:hover { background: #E3E7EF; }"
                           " QPushButton:focus { background: #DCE3FF; }")
        buttons = []
        for key, icon, text, num in TARGETS:
            b = QPushButton(icons.icon(icon, "#1F2330", 16), f" {text}")
            b.setToolTip(f"{text} ({num})")
            b.clicked.connect(lambda _=False, k=key: self._choose(k))
            QShortcut(QKeySequence(num), self, activated=lambda k=key: self._choose(k))
            buttons.append(b)
        QShortcut(QKeySequence("Escape"), self, activated=self._cancel)
        self.setLayout(hbox(*buttons, spacing=6, margins=(16, 12, 16, 16)))
        add_shadow(self, blur=26, alpha=80, dy=6)
        self._done = False

    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(QColor(0, 0, 0, 40))
        qp.setBrush(QColor("#FFFFFF"))
        qp.drawRoundedRect(QRectF(self.rect()).adjusted(8.5, 6.5, -8.5, -10.5), 12, 12)

    def popup(self, at: QPoint):
        self.adjustSize()
        screen = QGuiApplication.screenAt(at) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        x = min(max(at.x() - self.width() // 2, g.left()), g.right() - self.width())
        y = min(at.y() + 14, g.bottom() - self.height())
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()

    def _choose(self, key: str):
        if self._done:
            return
        self._done = True
        self.close()
        self.chosen.emit(key)

    def _cancel(self):
        if not self._done:
            self._done = True
            self.close()
            self.cancelled.emit()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)

    def closeEvent(self, e):
        if not self._done:
            self._done = True
            self.cancelled.emit()
        super().closeEvent(e)
