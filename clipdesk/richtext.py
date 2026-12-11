"""Biçimli metni e-posta / Word / E-Tablo uyumlu HTML'e çevirir.

Outlook, Gmail ve Word yapıştırılan HTML'deki <head><style> bölümünü çoğu zaman atar. Bu yüzden
yazı tipi, punto, renk, kalınlık ve paragraf boşlukları her <p> ve <span> etiketine satır içi
(style="…") yazılır; paragraflar Word'ün "MsoNormal" sınıfını taşır. Tablolarda gerçek sütun
genişlikleri, kenarlıklar, zemin rengi (bgcolor) ve yatay/dikey hizalama (align/valign) korunur.

Windows'ta CF_HTML başlığı (StartHTML/StartFragment ofsetleri) Qt tarafından, buradaki
<!--StartFragment--> işaretlerine göre hesaplanır.
"""
from __future__ import annotations

import base64
import html as _html
from typing import List

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QUrl
from PySide6.QtGui import (QColor, QFont, QImage, QTextBlock, QTextCharFormat, QTextDocument, QTextFormat,
                           QTextLength, QTextListFormat, QTextTable)

_ALIGN = {Qt.AlignLeft: "left", Qt.AlignRight: "right", Qt.AlignHCenter: "center", Qt.AlignJustify: "justify"}
_VALIGN = {QTextCharFormat.AlignTop: "top", QTextCharFormat.AlignMiddle: "middle",
           QTextCharFormat.AlignBottom: "bottom"}
_LIST_STYLE = {QTextListFormat.ListDisc: ("ul", "disc"), QTextListFormat.ListCircle: ("ul", "circle"),
               QTextListFormat.ListSquare: ("ul", "square"), QTextListFormat.ListDecimal: ("ol", "decimal"),
               QTextListFormat.ListLowerAlpha: ("ol", "lower-alpha"), QTextListFormat.ListUpperAlpha: ("ol", "upper-alpha"),
               QTextListFormat.ListLowerRoman: ("ol", "lower-roman"), QTextListFormat.ListUpperRoman: ("ol", "upper-roman")}


def _esc(text: str) -> str:
    # Qt paragraf içi satır sonunu U+2028 olarak tutar
    return _html.escape(text, quote=False).replace(" ", "<br>").replace(" ", "<br>").replace("\t", "&#9;")


def _color(c: QColor) -> str:
    return c.name(QColor.HexRgb)


def _font_css(fam: str, pt: float, color: str = "") -> List[str]:
    out = []
    if fam:
        out.append(f"font-family:'{fam}',sans-serif")
    if pt > 0:
        out.append(f"font-size:{pt:g}pt")
    if color:
        out.append(f"color:{color}")
    return out


def _char_css(fmt: QTextCharFormat, base: QFont) -> List[str]:
    css = []
    fams = fmt.fontFamilies()
    fam = (fams[0] if isinstance(fams, (list, tuple)) and fams else "") or base.family()
    pt = fmt.fontPointSize() or base.pointSizeF()
    fg = fmt.foreground()
    color = _color(fg.color()) if fg.style() != Qt.NoBrush else ""
    css += _font_css(fam, pt, color)
    bg = fmt.background()
    if bg.style() != Qt.NoBrush:
        css.append(f"background:{_color(bg.color())}")
    if fmt.fontWeight() >= QFont.DemiBold:
        css.append("font-weight:bold")
    if fmt.fontItalic():
        css.append("font-style:italic")
    deco = []
    if fmt.fontUnderline():
        deco.append("underline")
    if fmt.fontStrikeOut():
        deco.append("line-through")
    if deco:
        css.append("text-decoration:" + " ".join(deco))
    va = fmt.verticalAlignment()
    if va == QTextCharFormat.AlignSuperScript:
        css.append("vertical-align:super")
    elif va == QTextCharFormat.AlignSubScript:
        css.append("vertical-align:sub")
    return css


class EmailHtmlWriter:
    def __init__(self, doc: QTextDocument):
        self.doc = doc
        self.base = doc.defaultFont()
        if self.base.pointSizeF() <= 0:
            self.base.setPointSizeF(11)

    # ------------------------------------------------------------------ satır içi
    def _image(self, fmt) -> str:
        imf = fmt.toImageFormat()
        name = imf.name()
        src = name
        if not name.startswith("data:"):
            res = self.doc.resource(QTextDocument.ImageResource, QUrl(name))
            img = res if isinstance(res, QImage) else QImage()
            if img.isNull() and hasattr(res, "toImage"):
                img = res.toImage()
            if img.isNull():
                return ""
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            img.save(buf, "PNG")
            buf.close()
            src = "data:image/png;base64," + base64.b64encode(bytes(ba)).decode("ascii")
        attrs = [f'src="{_html.escape(src)}"']
        if imf.width() > 0:
            attrs.append(f'width="{int(imf.width())}"')
        if imf.height() > 0:
            attrs.append(f'height="{int(imf.height())}"')
        return f"<img {' '.join(attrs)} style=\"border:0\">"

    def _block_inner(self, block: QTextBlock) -> str:
        parts = []
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            it += 1
            if not frag.isValid():
                continue
            fmt = frag.charFormat()
            if fmt.isImageFormat():
                parts.append(self._image(fmt))
                continue
            text = _esc(frag.text().replace("￼", ""))
            css = ";".join(_char_css(fmt, self.base))
            span = f'<span style="{css}">{text}</span>' if css else text
            if fmt.isAnchor() and fmt.anchorHref():
                href = _html.escape(fmt.anchorHref())
                span = f'<a href="{href}" style="color:#0563C1;text-decoration:underline">{span}</a>'
            parts.append(span)
        return "".join(parts)

    def _p_style(self, block: QTextBlock, in_cell: bool = False) -> str:
        bf = block.blockFormat()
        top = bf.topMargin() if bf.topMargin() > 0 else 0
        bottom = bf.bottomMargin() if bf.bottomMargin() > 0 else 0
        css = [f"margin-top:{top:g}pt", f"margin-bottom:{bottom:g}pt", "margin-left:0", "margin-right:0"]
        if bf.leftMargin() > 0 or bf.indent() > 0:
            css[2] = f"margin-left:{bf.leftMargin() + bf.indent() * 36:g}pt"
        al = _ALIGN.get(bf.alignment() & Qt.AlignHorizontal_Mask)
        if al and al != "left":
            css.append(f"text-align:{al}")
        lh = bf.lineHeight()
        if bf.lineHeightType() == 1 and lh > 0:          # ProportionalHeight
            css.append(f"line-height:{lh:g}%")
        css += _font_css(self.base.family(), self.base.pointSizeF())
        return ";".join(css)

    def _paragraph(self, block: QTextBlock, in_cell: bool = False) -> str:
        inner = self._block_inner(block) or "&nbsp;"
        bf = block.blockFormat()
        al = _ALIGN.get(bf.alignment() & Qt.AlignHorizontal_Mask)
        align = f' align="{al}"' if al and al != "left" else ""
        return f'<p class="MsoNormal"{align} style="{self._p_style(block, in_cell)}">{inner}</p>'

    # ------------------------------------------------------------------ tablolar
    def _table(self, table: QTextTable) -> str:
        tf = table.format()
        rows, cols = table.rows(), table.columns()
        border = tf.border()
        bcolor = _color(tf.borderBrush().color()) if tf.borderBrush().style() != Qt.NoBrush else "#000000"
        pad = tf.cellPadding() if tf.cellPadding() > 0 else 4
        widths = []
        total_px = 0
        constraints = tf.columnWidthConstraints()
        for c in range(cols):
            w = constraints[c] if c < len(constraints) else QTextLength()
            if w.type() == QTextLength.FixedLength:
                widths.append(f"{int(w.rawValue())}")
                total_px += int(w.rawValue())
            elif w.type() == QTextLength.PercentageLength:
                widths.append(f"{w.rawValue():g}%")
            else:
                widths.append("")
        tw = tf.width()
        table_css = ["border-collapse:collapse", "mso-table-lspace:0", "mso-table-rspace:0"]
        width_attr = ""
        if tw.type() == QTextLength.PercentageLength:
            width_attr = f' width="{tw.rawValue():g}%"'
        elif tw.type() == QTextLength.FixedLength:
            width_attr = f' width="{int(tw.rawValue())}"'
        elif total_px:
            width_attr = f' width="{total_px}"'
        al = _ALIGN.get(tf.alignment() & Qt.AlignHorizontal_Mask)
        talign = f' align="{al}"' if al in ("center", "right") else ""
        out = [f'<table class="MsoTableGrid" border="{1 if border > 0 else 0}" cellspacing="0" '
               f'cellpadding="{int(pad)}"{width_attr}{talign} style="{";".join(table_css)}">']
        if any(widths):
            out.append("<colgroup>" + "".join(f'<col width="{w}">' if w else "<col>" for w in widths) + "</colgroup>")
        for r in range(rows):
            out.append("<tr>")
            for c in range(cols):
                cell = table.cellAt(r, c)
                if cell.row() != r or cell.column() != c:
                    continue                                    # birleştirilmiş hücrenin kapsadığı alan
                cf = cell.format().toTableCellFormat()
                attrs = []
                if cell.rowSpan() > 1:
                    attrs.append(f'rowspan="{cell.rowSpan()}"')
                if cell.columnSpan() > 1:
                    attrs.append(f'colspan="{cell.columnSpan()}"')
                if widths[c] and cell.columnSpan() == 1:
                    attrs.append(f'width="{widths[c]}"')
                css = [f"padding:{pad:g}px"]
                if border > 0:
                    css.append(f"border:{border:g}px solid {bcolor}")
                bg = cf.background()
                if bg.style() != Qt.NoBrush:
                    attrs.append(f'bgcolor="{_color(bg.color())}"')
                    css.append(f"background:{_color(bg.color())}")
                va = _VALIGN.get(cf.verticalAlignment(), "")
                if va:
                    attrs.append(f'valign="{va}"')
                    css.append(f"vertical-align:{va}")
                first = cell.firstCursorPosition().block()
                h = _ALIGN.get(first.blockFormat().alignment() & Qt.AlignHorizontal_Mask)
                if h and h != "left":
                    attrs.append(f'align="{h}"')
                    css.append(f"text-align:{h}")
                body = self._frame_children(cell.begin(), in_cell=True)
                out.append(f"<td {' '.join(attrs)} style=\"{';'.join(css)}\">{body}</td>".replace("<td  ", "<td "))
            out.append("</tr>")
        out.append("</table>")
        return "".join(out)

    # ------------------------------------------------------------------ çerçeve gezintisi
    def _frame_children(self, it, in_cell: bool = False) -> str:
        out: List[str] = []
        open_list = None                 # (QTextList, tag)
        while not it.atEnd():
            frame = it.currentFrame()
            block = it.currentBlock()
            it += 1
            if frame is not None:
                if open_list:
                    out.append(f"</{open_list[1]}>")
                    open_list = None
                if isinstance(frame, QTextTable):
                    out.append(self._table(frame))
                else:
                    out.append(self._frame_children(frame.begin(), in_cell))
                continue
            if not block.isValid():
                continue
            lst = block.textList()
            if lst is not None:
                if open_list is None or open_list[0] != lst:
                    if open_list:
                        out.append(f"</{open_list[1]}>")
                    tag, style = _LIST_STYLE.get(lst.format().style(), ("ul", "disc"))
                    out.append(f'<{tag} style="margin-top:0;margin-bottom:0;list-style-type:{style}">')
                    open_list = (lst, tag)
                out.append(f'<li class="MsoNormal" style="{self._p_style(block, in_cell)}">'
                           f'{self._block_inner(block) or "&nbsp;"}</li>')
                continue
            if open_list:
                out.append(f"</{open_list[1]}>")
                open_list = None
            out.append(self._paragraph(block, in_cell))
        if open_list:
            out.append(f"</{open_list[1]}>")
        return "".join(out)

    def fragment(self) -> str:
        out = self._frame_children(self.doc.rootFrame().begin())
        # Qt her tablodan sonra boş bir paragraf tutar; belge tabloyla bitiyorsa onu atla
        tail = out.rfind("<p ")
        if tail > 0 and out.endswith(">&nbsp;</p>") and out[:tail].endswith("</table>"):
            out = out[:tail]
        return out

    def document(self) -> str:
        frag = self.fragment()
        return ('<html xmlns:o="urn:schemas-microsoft-com:office:office" '
                'xmlns:w="urn:schemas-microsoft-com:office:word">'
                '<head><meta http-equiv="Content-Type" content="text/html; charset=utf-8">'
                '<meta name="Generator" content="ClipDesk"></head>'
                f'<body lang="TR"><!--StartFragment-->{frag}<!--EndFragment--></body></html>')


def document_to_email_html(doc: QTextDocument) -> str:
    """QTextDocument → tam HTML belgesi (StartFragment/EndFragment işaretli, biçimler satır içi)."""
    return EmailHtmlWriter(doc).document()


def html_to_email_html(source_html: str, default_family: str = "Calibri", default_pt: float = 11.0) -> str:
    doc = QTextDocument()
    f = QFont(default_family)
    f.setPointSizeF(default_pt)
    doc.setDefaultFont(f)
    doc.setHtml(source_html)
    return document_to_email_html(doc)


def has_rich_content(doc: QTextDocument) -> bool:
    """Belgede düz metinde kaybolacak bir biçim var mı? (Yoksa düz metin olarak saklanır.)"""
    it = doc.rootFrame().begin()
    while not it.atEnd():
        if it.currentFrame() is not None:
            return True
        block = it.currentBlock()
        it += 1
        if block.textList() is not None:
            return True
        if block.blockFormat().alignment() & Qt.AlignHorizontal_Mask not in (Qt.AlignLeft, Qt.AlignLeading, 0):
            return True
        bi = block.begin()
        while not bi.atEnd():
            fmt = bi.fragment().charFormat()
            bi += 1
            if (fmt.isImageFormat() or fmt.isAnchor() or fmt.fontWeight() >= QFont.DemiBold or fmt.fontItalic()
                    or fmt.fontUnderline() or fmt.fontStrikeOut() or fmt.hasProperty(QTextFormat.ForegroundBrush)
                    or fmt.hasProperty(QTextFormat.BackgroundBrush) or fmt.hasProperty(QTextFormat.FontPointSize)
                    or fmt.hasProperty(QTextFormat.FontFamilies)):
                return True
    return False
