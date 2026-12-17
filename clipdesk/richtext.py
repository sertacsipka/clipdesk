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
import re
import html as _html
from typing import List

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QUrl
from PySide6.QtGui import (QColor, QFont, QImage, QTextBlock, QTextCharFormat, QTextDocument, QTextFormat,
                           QTextFrameFormat, QTextLength, QTextListFormat, QTextTable)

_ALIGN = {Qt.AlignLeft: "left", Qt.AlignRight: "right", Qt.AlignHCenter: "center", Qt.AlignJustify: "justify"}
_VALIGN = {QTextCharFormat.AlignTop: "top", QTextCharFormat.AlignMiddle: "middle",
           QTextCharFormat.AlignBottom: "bottom"}
_LIST_STYLE = {QTextListFormat.ListDisc: ("ul", "disc"), QTextListFormat.ListCircle: ("ul", "circle"),
               QTextListFormat.ListSquare: ("ul", "square"), QTextListFormat.ListDecimal: ("ol", "decimal"),
               QTextListFormat.ListLowerAlpha: ("ol", "lower-alpha"), QTextListFormat.ListUpperAlpha: ("ol", "upper-alpha"),
               QTextListFormat.ListLowerRoman: ("ol", "lower-roman"), QTextListFormat.ListUpperRoman: ("ol", "upper-roman")}


def _esc(text: str) -> str:
    # Qt paragraf içi satır sonunu U+2028 olarak tutar
    return _html.escape(text, quote=False).replace("\u2028", "<br>").replace(" ", "<br>").replace("\t", "&#9;")


_BORDER_CSS = {QTextFrameFormat.BorderStyle_Solid: "solid", QTextFrameFormat.BorderStyle_Dashed: "dashed",
               QTextFrameFormat.BorderStyle_Dotted: "dotted", QTextFrameFormat.BorderStyle_Double: "double"}


def _cell_borders(cf) -> List[str]:
    """Hücrenin kendi kenarlıkları (Qt 5.14+): border-top/right/bottom/left."""
    out = []
    for side, width, style, brush in (
            ("top", cf.topBorder(), cf.topBorderStyle(), cf.topBorderBrush()),
            ("right", cf.rightBorder(), cf.rightBorderStyle(), cf.rightBorderBrush()),
            ("bottom", cf.bottomBorder(), cf.bottomBorderStyle(), cf.bottomBorderBrush()),
            ("left", cf.leftBorder(), cf.leftBorderStyle(), cf.leftBorderBrush())):
        kind = _BORDER_CSS.get(style)
        if kind and width > 0:
            color = _color(brush.color()) if brush.style() != Qt.NoBrush else "#000000"
            out.append(f"border-{side}:{width:g}px {kind} {color}")
    return out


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
                sides = _cell_borders(cf)
                if sides:
                    css += sides                                 # Excel'deki gibi hücre hücre çizgiler
                elif border > 0:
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


def tsv_to_html(text: str, family: str = "Arial", pt: float = 11.0) -> str:
    """Excel'den kopyalanmış, sekmelerle ayrılmış düz metni tabloya çevirir; tablo değilse "" döndürür.

    Biçimi olmadan gelen tablolar (ör. eski dışa aktarımlar) düzenleyicide sütunları kaymadan görünsün ve
    Word/Outlook'a tablo olarak yapıştırılsın diye. Excel'in tırnak içindeki çok satırlı hücreleri desteklenir.
    Başlık satırlarındaki (ilk dolu satırdan önce) boş hücreler, Excel'deki birleştirilmiş hücreler gibi
    soldaki dolu hücreye katılır.
    """
    import csv
    import io
    if "\t" not in text:
        return ""
    body = text.rstrip("\n")
    try:
        rows = list(csv.reader(io.StringIO(body), delimiter="\t", quotechar='"'))
    except csv.Error:
        rows = [ln.split("\t") for ln in body.split("\n")]
    while rows and not any(c.strip() for c in rows[0]):
        rows.pop(0)
    while rows and not any(c.strip() for c in rows[-1]):
        rows.pop()
    if sum(1 for r in rows if sum(1 for c in r if c.strip()) >= 2) < 2:
        return ""
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    while ncol > 1 and all(not r[ncol - 1].strip() for r in rows):     # sondaki boş sütunlar
        ncol -= 1
        rows = [r[:ncol] for r in rows]
    first_full = next((i for i, r in enumerate(rows) if all(c.strip() for c in r)), len(rows))
    font = f"font-family:'{family}',sans-serif;font-size:{pt:g}pt"
    cell = f"border:1px solid #BFBFBF;padding:2px 6px;vertical-align:top;{font}"
    out = [f'<table border="1" cellspacing="0" cellpadding="0" style="border-collapse:collapse;{font}">']
    plain = f"padding:2px 6px;vertical-align:top;{font}"
    for i, r in enumerate(rows):
        out.append("<tr>")
        filled = [c for c in r if c.strip()]
        if i > first_full and (not filled or (len(filled) == 1 and r[0].strip())):
            # tablonun altındaki not ve boş satırlar: tüm genişlikte, kenarlıksız
            content = "<br>".join(_html.escape(x) for x in r[0].strip().split("\n")) or "&nbsp;"
            out.append(f'<td colspan="{ncol}" style="{plain}">{content}</td></tr>')
            continue
        j = 0
        while j < ncol:
            span = 1
            if i < first_full and r[j].strip():
                while j + span < ncol and not r[j + span].strip():
                    span += 1
            content = "<br>".join(_html.escape(x) for x in r[j].strip().split("\n")) or "&nbsp;"
            weight = ";font-weight:bold" if i < first_full or i == first_full and first_full < len(rows) - 1 \
                and not any(ch.isdigit() for ch in "".join(r)) else ""
            attr = f' colspan="{span}"' if span > 1 else ""
            nowrap = ";white-space:nowrap" if i >= first_full else ""     # veri hücreleri bölünmesin
            out.append(f'<td{attr} style="{cell}{weight}{nowrap}">{content}</td>')
            j += span
        out.append("</tr>")
    out.append("</table>")
    return "<html><body><!--StartFragment-->" + "".join(out) + "<!--EndFragment--></body></html>"


def document_to_plain(doc: QTextDocument) -> str:
    """Belgenin düz metni; tablolar Excel'in anladığı gibi sekme ve satır sonlarıyla yazılır.

    (QTextDocument.toPlainText tablo hücrelerini alt alta dizer; Excel'e yapıştırınca sütunlar kaybolurdu.)
    """
    lines: List[str] = []

    def cell_text(cell) -> str:
        parts, it = [], cell.begin()
        while not it.atEnd():
            if it.currentBlock().isValid():
                parts.append(it.currentBlock().text())
            it += 1
        t = "\n".join(parts).replace("\u2028", "\n").strip()
        return f'"{t.replace(chr(34), chr(34) * 2)}"' if "\n" in t else t

    def walk(frame):
        it = frame.begin()
        while not it.atEnd():
            child = it.currentFrame()
            if isinstance(child, QTextTable):
                for r in range(child.rows()):
                    row = []
                    for c in range(child.columns()):
                        cell = child.cellAt(r, c)
                        row.append(cell_text(cell) if cell.row() == r and cell.column() == c else "")
                    lines.append("\t".join(row))
            elif child is not None:
                walk(child)
            else:
                lines.append(it.currentBlock().text())
            it += 1

    if not any(isinstance(f, QTextTable) for f in doc.rootFrame().childFrames()):
        return doc.toPlainText()                    # tablosuz belgede Qt'nin kendi çıktısı
    walk(doc.rootFrame())
    return "\n".join(lines).replace("\u2028", "\n").strip("\n")   # tablonun önündeki/arkasındaki boş blok


_BORDER_PT = re.compile(r"(border(?:-(?:top|right|bottom|left))?\s*:\s*)(\d*\.?\d+)pt", re.I)


def _fix_css(css: str) -> str:
    """Qt'nin anlamadığı Office CSS'ini düzeltir: .5pt çizgi → 1px, windowtext → siyah, mso-* atılır."""
    css = re.sub(r"\bwindowtext\b", "#000000", css, flags=re.I)
    # Tek kenar "none" (Excel komşu hücrede yazar) satır içi stilde Qt'de hücrenin tüm çizgilerini siliyordu;
    # birleşik kenarlıkta çizgiyi komşu hücre zaten çizer.
    css = re.sub(r"border-(?:top|right|bottom|left)\s*:\s*none\s*;?", "", css, flags=re.I)
    css = _BORDER_PT.sub(lambda m: f"{m.group(1)}{max(1, round(float(m.group(2)) * 4 / 3))}px", css)
    return re.sub(r"mso-[\w-]+\s*:[^;}\"']*;?", "", css, flags=re.I)


def normalize_office_html(source: str) -> str:
    """Excel/Word panosundaki HTML'i Qt'nin doğru göstereceği hale getirir (hücre çizgileri, renkler).

    Excel'in <style> bloğu <!-- --> içinde gelir, "\\," gibi kaçışlı kurallar içerir, çizgileri .5pt ile yazar
    ve <!--StartFragment--> işaretini tablonun içine koyar; Qt bunlarda stilleri ya da çizgileri yok sayıyordu.
    """
    if not source:
        return source

    def style_block(m):
        css = re.sub(r"<!--|-->", " ", m.group(2))
        css = re.sub(r"[^{}]*\{[^{}]*\\[^{}]*\}", " ", css)          # kaçışlı (\,) kurallar ayrıştırıcıyı bozuyor
        return m.group(1) + _fix_css(css) + m.group(3)

    out = re.sub(r"(<style[^>]*>)(.*?)(</style>)", style_block, source, flags=re.I | re.S)
    # Excel <!--StartFragment--> işaretini tablonun içine koyar; Qt o zaman ilk hücrelerin biçimini atıyordu.
    out = re.sub(r"<!--.*?-->", "", out, flags=re.S)
    return re.sub(r"(style\s*=\s*)(\"[^\"]*\"|'[^']*')", lambda m: m.group(1) + _fix_css(m.group(2)), out, flags=re.I)
