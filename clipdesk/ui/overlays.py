"""Ekran bölgesi seçimi, çeviri sonucu ve karşılama penceresi."""
from __future__ import annotations

from typing import Callable, List

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QDialog, QFormLayout, QLineEdit, QPlainTextEdit, QPushButton, QWidget

from ..platform import hotkey_label
from . import icons, theme
from .widgets import Card, IconLabel, hbox, label, vbox


class SnipOverlay(QWidget):
    """Tek bir ekranı kaplayan, fareyle dikdörtgen seçtiren katman."""
    selected = Signal(QImage)
    cancelled = Signal()

    def __init__(self, screen):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.screen_obj = screen
        self.shot = screen.grabWindow(0)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self.origin = None
        self.current = None
        self.setMouseTracking(True)

    def paintEvent(self, _):
        qp = QPainter(self)
        qp.drawPixmap(self.rect(), self.shot)
        qp.fillRect(self.rect(), QColor(10, 12, 20, 120))
        sel = self._sel()
        if sel and sel.width() > 1 and sel.height() > 1:
            dpr = self.shot.devicePixelRatio()
            src = QRect(int(sel.x() * dpr), int(sel.y() * dpr), int(sel.width() * dpr), int(sel.height() * dpr))
            qp.drawPixmap(sel, self.shot, src)
            qp.setPen(QPen(QColor(theme.current().accent), 2))
            qp.drawRect(sel.adjusted(0, 0, -1, -1))
        else:
            qp.setPen(QColor(255, 255, 255, 230))
            f = qp.font()
            f.setPointSizeF(f.pointSizeF() + 3)
            f.setBold(True)
            qp.setFont(f)
            qp.drawText(self.rect(), Qt.AlignCenter, "Okunacak alanı fareyle seç  ·  Esc ile vazgeç")

    def _sel(self):
        if self.origin is None or self.current is None:
            return None
        return QRect(self.origin, self.current).normalized()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.origin = e.position().toPoint()
            self.current = self.origin
            self.update()
        elif e.button() == Qt.RightButton:
            self._cancel()

    def mouseMoveEvent(self, e):
        if self.origin is not None:
            self.current = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self.origin is None:
            return
        sel = self._sel()
        self.origin = None
        if not sel or sel.width() < 6 or sel.height() < 6:
            self.update()
            return
        dpr = self.shot.devicePixelRatio()
        img = self.shot.copy(QRect(int(sel.x() * dpr), int(sel.y() * dpr),
                                   int(sel.width() * dpr), int(sel.height() * dpr))).toImage()
        self.selected.emit(img)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._cancel()

    def _cancel(self):
        self.cancelled.emit()


class SnipSession:
    """Her ekrana bir katman açar; ilk seçim ya da iptal hepsini kapatır."""

    def __init__(self, on_image: Callable[[QImage], None]):
        self.on_image = on_image
        self.overlays: List[SnipOverlay] = []
        for screen in QGuiApplication.screens():
            ov = SnipOverlay(screen)
            ov.selected.connect(self._done)
            ov.cancelled.connect(self.close)
            self.overlays.append(ov)
        for ov in self.overlays:
            ov.show()
            ov.raise_()
            ov.activateWindow()

    def _done(self, img: QImage):
        self.close()
        self.on_image(img)

    def close(self):
        for ov in self.overlays:
            ov.close()
        self.overlays = []


class ResultDialog(QDialog):
    """Çeviri / OCR sonucu: kopyala ya da yerine yapıştır."""

    def __init__(self, ctl, title: str, text: str, subtitle: str = "", allow_replace: bool = True):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.ctl = ctl
        self.setWindowTitle(title)
        self.resize(520, 340)
        p = theme.current()
        self.edit = QPlainTextEdit(text)
        btn_copy = QPushButton(icons.icon("copy", p.text), "  Kopyala")
        btn_copy.clicked.connect(self._copy)
        btn_replace = QPushButton(icons.icon("paste", "#FFFFFF"), "  Yerine yapıştır")
        btn_replace.setObjectName("Primary")
        btn_replace.clicked.connect(self._replace)
        btn_replace.setVisible(allow_replace)
        btn_close = QPushButton("Kapat")
        btn_close.clicked.connect(self.close)
        self.setLayout(vbox(hbox(IconLabel("translate" if "Çeviri" in title else "scan", p.accent, 20),
                                 label(title, "SectionTitle"), None, spacing=8),
                            label(subtitle, "Faint", wrap=True) if subtitle else 0,
                            self.edit, hbox(btn_close, None, btn_copy, btn_replace, spacing=8),
                            spacing=10, margins=(18, 16, 18, 16)))

    def _copy(self):
        from ..models import KIND_TEXT, ClipContent
        self.ctl.copy_content(ClipContent(kind=KIND_TEXT, text=self.edit.toPlainText()))
        self.ctl.toast("Panoya kopyalandı")

    def _replace(self):
        from ..models import KIND_TEXT, ClipContent
        text = self.edit.toPlainText()
        self.close()
        self.ctl.paste_content(ClipContent(kind=KIND_TEXT, text=text))


class WelcomeDialog(QDialog):
    def __init__(self, ctl):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("ClipDesk'e hoş geldin")
        self.setMinimumWidth(560)
        p = theme.current()
        hk = ctl.settings.hotkeys
        logo = label("")
        logo.setPixmap(icons.app_icon().pixmap(64, 64))

        def item(icon_name, title, text):
            return hbox(IconLabel(icon_name, p.accent, 20),
                        vbox(label(title, "SectionTitle"), label(text, "Muted", wrap=True), spacing=2),
                        spacing=12)

        steps = Card()
        steps.setLayout(vbox(
            item("history", f"Pano geçmişi  —  {hotkey_label(hk['panel'])}",
                 "Kopyaladığın her şey burada. Ara, seç, Enter ile yapıştır."),
            item("slots", f"Yuvalar  —  kaydet {hotkey_label(hk['slot_save_1'])}, yapıştır {hotkey_label(hk['slot_paste_1'])}",
                 "Sık kullandığın dokuz içeriği numaralı yuvalarda tut."),
            item("wand", f"Seçili metin işlemleri  —  {hotkey_label(hk['selection_actions'])}",
                 "Seçtiğin metni düzelt, çevir, büyük/küçük harfe çevir."),
            item("scan", f"Ekrandan metin oku  —  {hotkey_label(hk['ocr'])}",
                 "Resimdeki, PDF'teki, videodaki yazıyı panoya al. Cihaz üzerinde çalışır."),
            item("notes", f"Yapışkan notlar  —  {hotkey_label(hk['new_note'])}", "Masaüstünde not tut, hatırlatıcı kur."),
            spacing=14, margins=(16, 16, 16, 16)))
        privacy = label("Verilerin yalnızca bu bilgisayarda kalır. Çeviri ve canlı yazım kapalı gelir; "
                        "istersen Ayarlar'dan açabilirsin.", "Faint", wrap=True)
        extra = ""
        if ctl.platform.name == "macos":
            extra = ("macOS otomatik yapıştırma için “Erişilebilirlik” izni ister. İzin vermezsen içerik panoya "
                     "kopyalanır, ⌘V ile yapıştırırsın.")
        btn = QPushButton("Başlayalım")
        btn.setObjectName("Primary")
        btn.clicked.connect(self.accept)
        self.setLayout(vbox(hbox(logo, vbox(label("ClipDesk'e hoş geldin", "PageTitle"),
                                            label("Pano, yuvalar, hazır metinler ve notlar tek yerde.", "Muted"),
                                            spacing=2), None, spacing=14),
                            steps, privacy, label(extra, "Faint", wrap=True) if extra else 0,
                            hbox(None, btn), spacing=14, margins=(22, 22, 22, 20)))


class FieldsDialog(QDialog):
    """Hazır metindeki {?Alan} yerlerini doldurtur."""

    def __init__(self, fields):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Alanları doldur")
        self.setMinimumWidth(380)
        self.edits = {}
        form = QFormLayout()
        form.setSpacing(10)
        for name in fields:
            ed = QLineEdit()
            ed.setPlaceholderText(name)
            self.edits[name] = ed
            form.addRow(name, ed)
        btn_ok = QPushButton("Yapıştır")
        btn_ok.setObjectName("Primary")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_cancel = QPushButton("Vazgeç")
        btn_cancel.clicked.connect(self.reject)
        self.setLayout(vbox(label("Hazır metindeki alanları doldur:", "SectionTitle"), form,
                            hbox(None, btn_cancel, btn_ok, spacing=8), spacing=12, margins=(18, 16, 18, 16)))
        if fields:
            QWidget.setFocus(self.edits[fields[0]])

    def values(self):
        return {k: e.text() for k, e in self.edits.items()}
