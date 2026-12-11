"""Ortak arayüz bileşenleri."""
from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import (Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt,
                            QTimer)
from PySide6.QtGui import (QColor, QGuiApplication, QPainter, QSyntaxHighlighter,
                           QTextCharFormat)
from PySide6.QtWidgets import (QAbstractButton, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QVBoxLayout, QWidget)

from .. import turkish
from . import icons, theme


def relative_time(ts: float) -> str:
    d = max(0, time.time() - ts)
    if d < 45:
        return "az önce"
    if d < 3600:
        return f"{int(d // 60) or 1} dk önce"
    if d < 86400:
        return f"{int(d // 3600)} sa önce"
    if d < 86400 * 7:
        return f"{int(d // 86400)} gün önce"
    return time.strftime("%d.%m.%Y", time.localtime(ts))


def hbox(*items, spacing=8, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addSpacing(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it)
        else:
            lay.addLayout(it)
    return lay


def vbox(*items, spacing=8, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addSpacing(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it)
        else:
            lay.addLayout(it)
    return lay


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def add_shadow(w: QWidget, blur: int = 28, alpha: int = 60, dy: int = 8) -> None:
    eff = QGraphicsDropShadowEffect(w)
    eff.setBlurRadius(blur)
    c = QColor(theme.current().shadow)
    c.setAlpha(alpha)
    eff.setColor(c)
    eff.setOffset(0, dy)
    w.setGraphicsEffect(eff)


class Card(QFrame):
    def __init__(self, parent=None, flat: bool = False):
        super().__init__(parent)
        self.setObjectName("CardFlat" if flat else "Card")


class Toggle(QAbstractButton):
    """iOS tarzı açma/kapama anahtarı."""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:
        return QSize(40, 24)

    def _animate(self, on: bool):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def get_knob(self) -> float:
        return self._pos

    def set_knob(self, v: float):
        self._pos = v
        self.update()

    knob = Property(float, get_knob, set_knob)

    def paintEvent(self, _):
        p = theme.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 2, 38, 20)
        off, on = QColor(p.border), QColor(p.accent)
        t = self._pos
        col = QColor(int(off.red() + (on.red() - off.red()) * t), int(off.green() + (on.green() - off.green()) * t),
                     int(off.blue() + (on.blue() - off.blue()) * t))
        if not self.isEnabled():
            col.setAlpha(110)
        qp.setPen(Qt.NoPen)
        qp.setBrush(col)
        qp.drawRoundedRect(r, 10, 10)
        qp.setBrush(QColor("#FFFFFF"))
        x = 3 + t * 18
        qp.drawEllipse(QRectF(x, 4, 16, 16))


class IconLabel(QLabel):
    def __init__(self, name: str, color: Optional[str] = None, size: int = 18, parent=None):
        super().__init__(parent)
        self.setPixmap(icons.pixmap(name, color or theme.current().muted, size))
        self.setFixedSize(size, size)


class Toast(QWidget):
    """Ekranın sağ altında kısa süre görünen bildirim balonu."""

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._icon = QLabel()
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._text.setMaximumWidth(340)
        lay = hbox(self._icon, self._text, spacing=10, margins=(16, 12, 18, 12))
        self.setLayout(lay)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade)
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.finished.connect(self._after_anim)

    def show_message(self, text: str, kind: str = "info", msec: int = 2600):
        p = theme.current()
        name, color = {"info": ("check", p.success), "warn": ("shield", p.warning),
                       "error": ("close", p.danger)}.get(kind, ("spark", p.accent))
        self._icon.setPixmap(icons.pixmap(name, color, 18))
        self._text.setText(text)
        self._text.setStyleSheet("color: #F4F5FA; font-weight: 500;")
        self.adjustSize()
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 24, screen.bottom() - self.height() - 24)
        self._anim.stop()
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self._anim.setDuration(140)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._fading = False
        self._anim.start()
        self._timer.start(msec)

    def _fade(self):
        self._fading = True
        self._anim.setDuration(260)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _after_anim(self):
        if getattr(self, "_fading", False):
            self.hide()

    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(Qt.NoPen)
        qp.setBrush(QColor(24, 26, 36, 240))
        qp.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)


class SpellHighlighter(QSyntaxHighlighter):
    """Türkçe yazım önerilerini dalgalı alt çizgiyle gösterir."""

    def __init__(self, document):
        super().__init__(document)
        self.enabled = True

    def highlightBlock(self, text: str):
        if not self.enabled or not text:
            return
        rule = QTextCharFormat()
        rule.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)
        rule.setUnderlineColor(QColor(theme.current().danger))
        dictionary = QTextCharFormat()
        dictionary.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)
        dictionary.setUnderlineColor(QColor(theme.current().warning))
        for issue in turkish.check_text(text):
            if issue.message.startswith("Cümle büyük"):
                continue  # satır bazlı denetimde yanıltıcı olabilir
            self.setFormat(issue.start, issue.length, dictionary if issue.kind == "spell" else rule)


class KeyCap(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("KeyCap")


def label_icon_buttons(root: QWidget) -> None:
    """Yalnızca simgesi olan düğmelere ekran okuyucular için ad verir (ipucu metninden)."""
    from PySide6.QtWidgets import QAbstractButton
    for b in root.findChildren(QAbstractButton):
        if not b.text().strip() and b.toolTip() and not b.accessibleName():
            b.setAccessibleName(b.toolTip())
