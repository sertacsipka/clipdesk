from clipdesk import security as sec


def test_card_numbers():
    assert sec.sensitive_reason("Kart: 4111 1111 1111 1111") == "kart numarası"
    assert sec.sensitive_reason("Sipariş no 1234 5678 9012 3456") is None  # Luhn tutmaz


def test_iban():
    assert sec.sensitive_reason("IBAN: TR33 0006 1005 1978 6457 8413 26") == "IBAN"
    assert sec.sensitive_reason("TR00 0000 0000 0000 0000 0000 00") is None


def test_tckn():
    assert sec.tckn_ok("10000000146")
    assert sec.sensitive_reason("TC 10000000146") == "T.C. kimlik numarası"
    assert sec.sensitive_reason("Telefon 05321234567") is None


def test_tokens_and_keys():
    assert sec.sensitive_reason("-----BEGIN OPENSSH PRIVATE KEY-----\nabc")
    assert sec.sensitive_reason("ghp_" + "a" * 36)
    assert sec.sensitive_reason("AKIAABCDEFGHIJKLMNOP")
    assert sec.sensitive_reason("sk-ant-" + "x" * 40)
    assert sec.sensitive_reason("Merhaba, toplantı saat 14:00'te.") is None


def test_concealed_markers():
    assert sec.has_concealed_marker(["public.utf8-plain-text", "org.nspasteboard.ConcealedType"])
    assert sec.has_concealed_marker(['application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"'])
    assert not sec.has_concealed_marker(["text/plain", "text/html"])


def test_sanitize_html_removes_active_content():
    dirty = ('<p onclick="x()">Merhaba <b>dünya</b></p><script>alert(1)</script>'
             '<a href="javascript:evil()">a</a><a href="https://ok.example">b</a>'
             '<img src="https://tracker.example/p.gif"><style>body{}</style>'
             '<span style="background:url(https://x)">s</span>')
    clean = sec.sanitize_html(dirty)
    assert "script" not in clean and "alert" not in clean and "onclick" not in clean
    assert "javascript" not in clean and "<img" not in clean and "tracker" not in clean
    assert "url(" not in clean
    assert '<a href="https://ok.example">' in clean and "<b>dünya</b>" in clean
