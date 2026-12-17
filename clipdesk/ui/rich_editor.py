"""Hazır metinler için küçük biçimli metin düzenleyici (kalın, renk, punto, bağlantı, tablo, hizalama)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QTextCharFormat, QTextCursor, QTextLength, QTextListFormat, \
    QTextTableFormat
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QInputDialog, QSpinBox, QTextEdit, QToolButton, QWidget)

from .widgets import SpellHighlighter, hbox, vbox

SIZES = ["8", "9", "10", "10.5", "11", "12", "14", "16", "18", "20", "24", "28", "36"]


# E-postada alıcının bilgisayarında da bulunma olasılığı yüksek yazı tipleri (önce bunlar listelenir)
EMAIL_SAFE_FONTS = ["Arial", "Calibri", "Aptos", "Helvetica", "Helvetica Neue", "Segoe UI", "Verdana", "Tahoma",
                    "Trebuchet MS", "Georgia", "Times New Roman", "Cambria", "Garamond", "Palatino Linotype",
                    "Book Antiqua", "Courier New", "Consolas"]


class FontPicker(QComboBox):
    """Açılır yazı tipi listesi: önce e-postaya uygun yazı tipleri (kendi görünümleriyle), sonra diğerleri."""
    family_chosen = Signal(str)

    def __init__(self, current: str, parent=None):
        super().__init__(parent)
        from PySide6.QtGui import QFontDatabase
        self.setEditable(False)
        self.setMaxVisibleItems(18)
        self.setToolTip("Yazı tipi — üstteki e-posta için güvenli olanlar, alıcıda da aynı görünür")
        self.setAccessibleName("Yazı tipi")
        families = QFontDatabase.families()
        installed = {f.casefold(): f for f in families}
        safe = [installed[n.casefold()] for n in EMAIL_SAFE_FONTS if n.casefold() in installed]
        for fam in safe:
            self.addItem(fam, fam)
            self.setItemData(self.count() - 1, QFont(fam, 12), Qt.FontRole)
        others = [fam for fam in families if fam not in safe and not fam.startswith((".", "@"))
                  and not QFontDatabase.isPrivateFamily(fam)]
        if others:
            self.insertSeparator(self.count())
            for fam in others:
                self.addItem(fam, fam)
        self.set_family(current)
        self.activated.connect(lambda i: self.family_chosen.emit(self.itemData(i)))

    def set_family(self, family: str):
        i = self.findData(family)
        if i < 0 and family:
            self.insertItem(0, family, family)
            i = 0
        self.blockSignals(True)
        self.setCurrentIndex(max(0, i))
        self.blockSignals(False)


class _TableDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tablo ekle")
        self.rows = QSpinBox()
        self.rows.setRange(1, 50)
        self.rows.setValue(3)
        self.cols = QSpinBox()
        self.cols.setRange(1, 20)
        self.cols.setValue(3)
        self.width = QSpinBox()
        self.width.setRange(30, 400)
        self.width.setValue(120)
        self.width.setSuffix(" px")
        form = QFormLayout(self)
        form.addRow("Satır", self.rows)
        form.addRow("Sütun", self.cols)
        form.addRow("Sütun genişliği", self.width)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Ekle")
        bb.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)


class RichEditor(QWidget):
    edited = Signal()           # kullanıcı içeriği değiştirdi (programla yüklemede yayılmaz)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False
        self.edit = QTextEdit()
        # İçerik e-postaya/Word'e gidecek: koyu temada da beyaz "kâğıt" üzerinde, gerçek renkleriyle görünsün
        self.edit.setObjectName("RichPaper")
        self.edit.setStyleSheet("#RichPaper { background: #FFFFFF; color: #1F2330; border-radius: 8px; "
                                "selection-background-color: #C9D3FF; selection-color: #1F2330; }")
        self.edit.setAcceptRichText(True)
        self.edit.setTabChangesFocus(False)
        from PySide6.QtGui import QFontDatabase
        fam = next((x for x in ("Calibri", "Aptos", "Arial", "Helvetica Neue") if QFontDatabase.hasFamily(x)),
                   QFont().family())
        f = QFont(fam)
        f.setPointSizeF(11)
        self.edit.document().setDefaultFont(f)
        SpellHighlighter(self.edit.document())
        self.edit.textChanged.connect(self._changed)
        self.edit.currentCharFormatChanged.connect(self._sync_toolbar)

        self.font_box = FontPicker(f.family())
        self.font_box.family_chosen.connect(lambda fam: self._merge(family=fam))
        self.size_box = QComboBox()
        self.size_box.setEditable(True)
        self.size_box.addItems(SIZES)
        self.size_box.setCurrentText("11")
        self.size_box.setMinimumWidth(78)
        self.size_box.setMaximumWidth(90)
        self.size_box.textActivated.connect(self._set_size)

        self.b_bold = self._btn("B", "Kalın (Ctrl+B)", self._toggle_bold, checkable=True, bold=True)
        self.b_bold.setShortcut(QKeySequence.Bold)
        self.b_italic = self._btn("I", "İtalik (Ctrl+I)", lambda: self._merge(italic=self.b_italic.isChecked()),
                                  checkable=True)
        self.b_italic.setShortcut(QKeySequence.Italic)
        self.b_under = self._btn("U", "Altı çizili (Ctrl+U)", lambda: self._merge(underline=self.b_under.isChecked()),
                                 checkable=True)
        self.b_under.setShortcut(QKeySequence.Underline)
        self.b_color = self._btn("A", "Yazı rengi", self._pick_color)
        self.b_bg = self._btn("▇", "Vurgu rengi", self._pick_bg)
        self.b_left = self._btn("⯇", "Sola hizala", lambda: self.edit.setAlignment(Qt.AlignLeft))
        self.b_center = self._btn("≡", "Ortala", lambda: self.edit.setAlignment(Qt.AlignHCenter))
        self.b_right = self._btn("⯈", "Sağa hizala", lambda: self.edit.setAlignment(Qt.AlignRight))
        self.b_list = self._btn("•", "Madde işaretli liste", self._bullets)
        self.b_link = self._btn("🔗", "Bağlantı ekle", self._link)
        self.b_table = self._btn("▦", "Tablo ekle", self._table)
        self.b_clear = self._btn("⌫", "Biçimi temizle", self._clear_format)
        self.font_box.setMaximumWidth(16777215)
        self.font_box.setMinimumWidth(90)
        row1 = hbox(self.font_box, self.size_box, spacing=4)
        row1.setStretch(0, 1)
        row2 = hbox(self.b_bold, self.b_italic, self.b_under, self.b_color, self.b_bg, self.b_left, self.b_center,
                    self.b_right, self.b_list, self.b_link, self.b_table, self.b_clear, None, spacing=0)
        self.setLayout(vbox(row1, row2, self.edit, spacing=4))

    def _btn(self, text, tip, fn, checkable=False, bold=False) -> QToolButton:
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setCheckable(checkable)
        b.setAutoRaise(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedSize(26, 24)
        if bold:
            f = b.font()
            f.setBold(True)
            b.setFont(f)
        b.clicked.connect(fn)
        return b

    # ------------------------------------------------------------------ içerik
    def set_html(self, html: str):
        from ..richtext import normalize_office_html
        self._loading = True
        self.edit.setHtml(normalize_office_html(html))      # Excel/Word çizgileri ve renkleri doğru okunsun
        self._loading = False

    def set_plain(self, text: str):
        self._loading = True
        self.edit.setPlainText(text)
        self._loading = False

    def clear(self):
        self.set_plain("")

    def document(self):
        return self.edit.document()

    def plain_text(self) -> str:
        from ..richtext import document_to_plain
        return document_to_plain(self.edit.document())     # tablolar sekmeyle: Excel'e sütun sütun gider

    def setPlaceholderText(self, text: str):
        self.edit.setPlaceholderText(text)

    def _changed(self):
        if not self._loading:
            self.edited.emit()

    # ------------------------------------------------------------------ biçimlendirme
    def _merge(self, family=None, size=None, bold=None, italic=None, underline=None, color=None, bg=None):
        fmt = QTextCharFormat()
        if family is not None:
            fmt.setFontFamilies([family])
        if size is not None:
            fmt.setFontPointSize(size)
        if bold is not None:
            fmt.setFontWeight(QFont.Bold if bold else QFont.Normal)
        if italic is not None:
            fmt.setFontItalic(italic)
        if underline is not None:
            fmt.setFontUnderline(underline)
        if color is not None:
            fmt.setForeground(color)
        if bg is not None:
            fmt.setBackground(bg)
        cur = self.edit.textCursor()
        if not cur.hasSelection():
            cur.select(QTextCursor.WordUnderCursor)
        cur.mergeCharFormat(fmt)
        self.edit.mergeCurrentCharFormat(fmt)
        self.edit.setFocus()

    def _toggle_bold(self):
        self._merge(bold=self.b_bold.isChecked())

    def _set_size(self, text: str):
        try:
            pt = float(text.replace(",", "."))
        except ValueError:
            return
        if 4 <= pt <= 96:
            self._merge(size=pt)

    def _pick_color(self):
        c = QColorDialog.getColor(self.edit.textColor(), self, "Yazı rengi")
        if c.isValid():
            self._merge(color=c)

    def _pick_bg(self):
        c = QColorDialog.getColor(QColor("#FFF59D"), self, "Vurgu rengi")
        if c.isValid():
            self._merge(bg=c)

    def _bullets(self):
        cur = self.edit.textCursor()
        if cur.currentList():
            fmt = cur.blockFormat()
            fmt.setObjectIndex(-1)
            cur.currentList().remove(cur.block())
            return
        cur.createList(QTextListFormat.ListDisc)

    def _link(self):
        cur = self.edit.textCursor()
        url, ok = QInputDialog.getText(self, "Bağlantı ekle", "Adres (https://…):",
                                       text=cur.charFormat().anchorHref() or "https://")
        if not ok:
            return
        url = url.strip()
        if url and not url.lower().startswith(("http://", "https://", "mailto:", "tel:")):
            url = "https://" + url
        if not cur.hasSelection():
            cur.insertText(url)
            cur.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(url))
        fmt = QTextCharFormat()
        fmt.setAnchor(bool(url))
        fmt.setAnchorHref(url)
        fmt.setForeground(QColor("#0563C1") if url else self.edit.palette().text().color())
        fmt.setFontUnderline(bool(url))
        cur.mergeCharFormat(fmt)

    def _table(self):
        d = _TableDialog(self)
        if not d.exec():
            return
        tf = QTextTableFormat()
        tf.setCellPadding(4)
        tf.setCellSpacing(0)
        tf.setBorder(1)
        tf.setBorderCollapse(True)
        tf.setBorderBrush(QColor("#A6A6A6"))
        tf.setColumnWidthConstraints([QTextLength(QTextLength.FixedLength, d.width.value())] * d.cols.value())
        self.edit.textCursor().insertTable(d.rows.value(), d.cols.value(), tf)

    def _clear_format(self):
        cur = self.edit.textCursor()
        if not cur.hasSelection():
            cur.select(QTextCursor.BlockUnderCursor)
        cur.setCharFormat(QTextCharFormat())

    def _sync_toolbar(self, fmt: QTextCharFormat):
        for b, on in ((self.b_bold, fmt.fontWeight() >= QFont.DemiBold), (self.b_italic, fmt.fontItalic()),
                      (self.b_under, fmt.fontUnderline())):
            b.blockSignals(True)
            b.setChecked(on)
            b.blockSignals(False)
        pt = fmt.fontPointSize()
        if pt <= 0 and fmt.font().pixelSize() > 0:
            pt = round(fmt.font().pixelSize() * 0.75 * 2) / 2      # px → punto (yarım puntoya yuvarla)
        if pt <= 0:
            pt = self.edit.document().defaultFont().pointSizeF() or 11
        self.size_box.setCurrentText(f"{pt:g}")
        fams = fmt.fontFamilies()
        if isinstance(fams, (list, tuple)) and fams:
            self.font_box.set_family(fams[0])
