import json

import pytest

from clipdesk import actions, translate
from clipdesk.settings import Settings, default_hotkeys


def test_settings_validation_rejects_bad_values(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"history_max_items": "çok", "history_retention_days": -5, "theme": "neon",
                             "translate_enabled": "evet", "excluded_apps": [1, 2], "hotkeys": {"panel": "Ctrl+B",
                                                                                               "bilinmeyen": "x"},
                             "unknown": 1}), encoding="utf-8")
    s = Settings.load(p)
    assert s.history_max_items == 500 and s.history_retention_days == 30 and s.theme == "system"
    assert s.translate_enabled is False and isinstance(s.excluded_apps, list) and s.excluded_apps
    assert s.hotkeys["panel"] == "Ctrl+B" and "bilinmeyen" not in s.hotkeys
    assert set(default_hotkeys()) == set(s.hotkeys)


def test_settings_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = Settings()
    s.history_max_items = 900
    s.save(p)
    assert Settings.load(p).history_max_items == 900


def test_settings_corrupt_file(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{bozuk", encoding="utf-8")
    assert Settings.load(p).history_enabled is True


def test_default_hotkeys_unique():
    values = list(default_hotkeys().values())
    assert len(values) == len(set(values))


def test_translate_parse():
    raw = json.dumps([[["Hello ", "Merhaba ", None], ["world", "dünya", None]], None, "tr"]).encode()
    assert translate.parse_response(raw) == ("Hello world", "tr")
    with pytest.raises(translate.TranslateError):
        translate.parse_response(b"<html>")


def test_translate_limits():
    with pytest.raises(translate.TranslateError):
        translate.translate("a" * (translate.MAX_CHARS + 1), "en")
    with pytest.raises(translate.TranslateError):
        translate.translate("merhaba", "en&x=1")


def test_actions():
    A = actions.ACTIONS_BY_ID
    assert A["join"].func("a\n  b\nc") == "a b c"
    assert A["unique"].func("a\nb\na") == "a\nb"
    assert A["emails"].func("yaz: ali@ornek.org, veli@x.com.tr.") == "ali@ornek.org\nveli@x.com.tr"
    assert A["urls"].func("bak https://a.org/x, www.b.com") == "https://a.org/x\nwww.b.com"
    assert "0532" in A["phones"].func("Ara: 0532 123 45 67")
    out = actions.expand_placeholders("{pano} - {yıl}", "metin")
    assert out.startswith("metin - 20")


def test_hotkey_parsing(qapp):
    from clipdesk.platform import parse_hotkey
    hk = parse_hotkey("Ctrl+Shift+V")
    assert hk.ctrl and hk.shift and not hk.alt and hk.key == ord("V")
    assert parse_hotkey("Shift+A") is None       # değiştiricisiz kısayol yazmayı bozar
    assert parse_hotkey("") is None
    assert parse_hotkey("Meta+Alt+1").meta


def test_mac_keycodes_cover_defaults(qapp):
    import sys
    if sys.platform != "darwin":
        pytest.skip("macOS")
    from clipdesk.platform import parse_hotkey
    from clipdesk.platform.macos import KEYCODES
    for text in default_hotkeys().values():
        assert parse_hotkey(text).key in KEYCODES, text
