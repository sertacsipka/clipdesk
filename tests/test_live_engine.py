from clipdesk.live_engine import LiveEngine


def feed(engine, text):
    out = None
    for ch in text:
        r = engine.feed(ch)
        if r:
            out = r
    return out


def test_autocorrect_on_space():
    e = LiveEngine()
    r = feed(e, "herkez ")
    assert r.backspaces == 7 and r.text == "herkes "


def test_no_correction_for_correct_words():
    e = LiveEngine()
    assert feed(e, "merhaba dünya ") is None


def test_snippet_expansion():
    e = LiveEngine(snippet_lookup=lambda w: "Saygılarımla" if w == "/imza" else None)
    r = feed(e, "/imza ")
    assert r.backspaces == 6 and r.text == "Saygılarımla"


def test_backspace_and_reset():
    e = LiveEngine()
    feed(e, "herkezz")
    e.backspace()
    assert feed(e, " ").text == "herkes "
    feed(e, "herk")
    e.reset()
    assert feed(e, "ez ") is None


def test_long_words_are_not_tracked():
    e = LiveEngine()
    feed(e, "x" * 60)
    assert e.buffer_length < 48


def test_disabled_features():
    e = LiveEngine(autocorrect=False, expand=False, snippet_lookup=lambda w: "X")
    assert feed(e, "herkez ") is None
