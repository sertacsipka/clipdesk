"""2.6.4: Excel'den kopyalanmış biçimsiz tablolar tablo olarak görünür ve yapıştırılır."""
import json

from PySide6.QtGui import QTextDocument

from clipdesk import actions
from clipdesk.models import Snippet
from clipdesk.richtext import document_to_plain, tsv_to_html

TSV = ('"BAŞLIK SATIRI\nİKİNCİ SATIR"\t\t\t\n'
       'ALAN\t\tTÜR\t\n'
       'İL\tİLÇE\tCENAZE\tKART\n'
       'Bursa\tNilüfer\t2.000₺\t500₺\n'
       'Bursa\tGemlik\t4.000₺\t500₺\n'
       '\t\t\t\n'
       '(*) Not satırı\t\t\t\n')


def test_tab_separated_text_becomes_table():
    h = tsv_to_html(TSV)
    assert h.count("<tr>") == 7 and 'colspan="4"' in h and 'colspan="2"' in h
    assert "BAŞLIK SATIRI<br>İKİNCİ SATIR" in h and "Nilüfer" in h and "&lt;" not in h
    assert tsv_to_html("düz metin\nikinci satır") == "" and tsv_to_html("a\tb") == ""


def test_html_is_escaped():
    h = tsv_to_html("<b>x</b>\ty\n1\t2\n")
    assert "<b>x" not in h and "&lt;b&gt;x" in h


def test_table_round_trips_to_excel_text(qapp):
    doc = QTextDocument()
    doc.setHtml(tsv_to_html(TSV))
    plain = document_to_plain(doc)
    assert "Bursa\tNilüfer\t2.000₺\t500₺" in plain
    assert tsv_to_html(plain) == tsv_to_html(TSV)
    d2 = QTextDocument()
    d2.setPlainText("a\nb")
    assert document_to_plain(d2) == "a\nb"


def test_import_adds_table_html_only_when_missing():
    raw = json.dumps({"clipdesk_snippets": 1, "items": [
        {"title": "", "text": TSV},
        {"title": "B", "text": "x\ty\n1\t2", "html": "<p>özgün</p>"},
        {"title": "C", "text": "düz"}]})
    a, b, c = actions.snippets_from_json(raw)
    assert "<table" in a["html"] and "özgün" in b["html"] and "<table" not in b["html"] and "html" not in c


def test_paste_uses_table_for_plain_tabular_snippet(qapp, monkeypatch):
    import clipdesk.app as appmod
    fake = type("C", (), {"clipboard_text": lambda self: ""})()
    content = appmod.Controller.snippet_content(fake, Snippet(id=None, title="t", text=TSV))
    assert content.kind == "html" and "<table" in content.html and content.text == TSV
