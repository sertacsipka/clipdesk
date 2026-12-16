"""Masaüstünde yüzen, sürüklenebilir baloncuk (küçültülmüş panel ya da Notlar).

- Tıklayınca geri açılır; sürüklenince yeri kaydedilir.
- Üzerine gelince köşede ✕ belirir; ✕ baloncuğu gizleyip sistem tepsisine indirir.
- Odak çalmaz; isteğe bağlı sayaç rozeti (aktif not / alarm sayısı) gösterir.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

SIZE = 58          # baloncuğun çapı
PAD = 10           # gölge ve ✕ için kenar payı


class Bubble(QWidget):
    activated = Signal()
    dismissed = Signal()          # ✕: tepsiye in
    moved = Signal(int, int)
    menu_requested = Signal(object)

    def __init__(self, icon: QIcon, color: str, tooltip: str, accessible: str):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        # macOS: araç pencereleri uygulama arka plana geçince gizlenir; panel kapanınca da masaüstünde kalsın
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE + 2 * PAD, SIZE + 2 * PAD)
        self.setMouseTracking(True)
        self.setToolTip(tooltip)
        self.setAccessibleName(accessible)
        self.icon = icon
        self.color = QColor(color)
        self.badge = ""
        self._hover = False
        self._press = None
        self._dragging = False

    # ------------------------------------------------------------------ görünüm
    def set_badge(self, text: str):
        self.badge = text
        self.update()

    def _circle(self) -> QRect:
        return QRect(PAD, PAD, SIZE, SIZE)

    def _close_rect(self) -> QRect:
        return QRect(PAD + SIZE - 16, PAD - 6, 22, 22)

    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        c = self._circle()
        qp.setPen(Qt.NoPen)
        qp.setBrush(QColor(0, 0, 0, 50))
        qp.drawEllipse(QRectF(c).translated(0, 3))
        qp.setBrush(self.color)
        qp.setPen(QPen(QColor(255, 255, 255, 220), 2))
        qp.drawEllipse(QRectF(c).adjusted(1, 1, -1, -1))
        icon_rect = c.adjusted(14, 14, -14, -14)
        self.icon.paint(qp, icon_rect)
        if self.badge:
            f = QFont(self.font())
            f.setBold(True)
            f.setPointSizeF(8.5)
            qp.setFont(f)
            w = max(20, qp.fontMetrics().horizontalAdvance(self.badge) + 10)
            r = QRectF(c.left() - 4, c.bottom() - 18, w, 20)
            qp.setPen(QPen(QColor("#FFFFFF"), 1.5))
            qp.setBrush(QColor("#E03131"))
            qp.drawRoundedRect(r, 10, 10)
            qp.setPen(QColor("#FFFFFF"))
            qp.drawText(r, Qt.AlignCenter, self.badge)
        if self._hover:
            r = QRectF(self._close_rect()).adjusted(2, 2, -2, -2)
            qp.setPen(QPen(QColor("#FFFFFF"), 1.5))
            qp.setBrush(QColor(40, 40, 48, 235))
            qp.drawEllipse(r)
            qp.setPen(QPen(QColor("#FFFFFF"), 1.8))
            m = r.adjusted(6, 6, -6, -6)
            qp.drawLine(m.topLeft(), m.bottomRight())
            qp.drawLine(m.topRight(), m.bottomLeft())

    # ------------------------------------------------------------------ fare
    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._origin = self.pos()
            self._dragging = False

    def mouseMoveEvent(self, e):
        if self._press is not None and e.buttons() & Qt.LeftButton:
            delta = e.globalPosition().toPoint() - self._press
            if self._dragging or delta.manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
                self.move(self._clamp(self._origin + delta))

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self._press is None:
            return
        self._press = None
        if self._dragging:
            self._dragging = False
            self.moved.emit(self.x(), self.y())
            return
        if self._hover and self._close_rect().contains(e.position().toPoint()):
            self.dismissed.emit()
        else:
            self.activated.emit()

    def contextMenuEvent(self, e):
        self.menu_requested.emit(e.globalPos())

    def _clamp(self, p: QPoint) -> QPoint:
        screen = QGuiApplication.screenAt(p + QPoint(self.width() // 2, self.height() // 2)) or \
            QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        return QPoint(min(max(p.x(), g.left() - PAD), g.right() - self.width() + PAD),
                      min(max(p.y(), g.top() - PAD), g.bottom() - self.height() + PAD))

    def place(self, x: int, y: int, default_corner: str = "right"):
        """Kayıtlı konuma (ekrandaysa) ya da sağ kenarın ortasına yerleştirir."""
        if x >= -PAD and y >= -PAD and any(s.availableGeometry().contains(QPoint(x + self.width() // 2,
                                                                                 y + self.height() // 2))
                                           for s in QGuiApplication.screens()):
            self.move(x, y)
            return
        g = QGuiApplication.primaryScreen().availableGeometry()
        dy = 0 if default_corner == "right" else SIZE + 2 * PAD + 6
        self.move(g.right() - self.width() - 8, g.center().y() - self.height() // 2 + dy)
