"""2.6.6: Excel'den alınan tablonun hücre çizgileri ve renkleri kayıtta korunur."""
import re
from pathlib import Path

from PySide6.QtGui import QTextDocument

from clipdesk.richtext import document_to_email_html, normalize_office_html

SAMPLE = (Path(__file__).parent / "excel_clipboard_sample.html").read_text(encoding="utf-8")


def _cells(html):
    d = QTextDocument()
    d.setHtml(html)
    t = d.rootFrame().childFrames()[0]
    out = []
    for r in range(t.rows()):
        for c in range(t.columns()):
            f = t.cellAt(r, c).format().toTableCellFormat()
            out.append((f.topBorder(), f.rightBorder(), f.bottomBorder(), f.leftBorder(),
                        f.background().color().name() if f.background().style() else "-"))
    return out


def test_excel_borders_and_colours_are_read(qapp):
    cells = _cells(normalize_office_html(SAMPLE))
    assert cells[0] == (1, 1, 1, 1, "#ffe699") and cells[1][:4] == (1, 1, 1, 1)   # inline border-left:none
    assert cells[2][1:4] == (1, 1, 1) and cells[3][1:3] == (1, 1)


def test_borders_survive_save_and_reload(qapp):
    d = QTextDocument()
    d.setHtml(normalize_office_html(SAMPLE))
    saved = document_to_email_html(d)
    assert "border-right:1px solid #000000" in saved and 'bgcolor="#ffe699"' in saved
    again = _cells(normalize_office_html(saved))
    assert [c[1] for c in again] == [1, 1, 1, 1] and again[0][4] == "#ffe699"


def test_normalizer_only_cleans():
    out = normalize_office_html(SAMPLE)
    assert "<!--" not in out and "windowtext" not in out and "mso-" not in out and ".5pt" not in out
    assert re.search(r"İL</td>", out) and normalize_office_html("") == ""
    assert normalize_office_html("<p>düz</p>") == "<p>düz</p>"
