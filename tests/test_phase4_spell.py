"""4. aşama: canlı yazımda 3 katmanlı denetim, öneri kartı, yerinde düzeltme, seçim balonu ve denetim penceresi."""
import pytest

from clipdesk import turkish
from clipdesk.live_engine import LiveEngine


def typed(engine, text, screen):
    """Klavyeden yazılıyormuş gibi besler; motorun yaptığı değişiklikleri 'ekrana' uygular."""
    for ch in text:
        screen.append(ch)
        rep = engine.feed(ch)
        if rep:
            del screen[len(screen) - rep.backspaces:]
            screen.extend(rep.text)


def apply(rep, screen):
    del screen[len(screen) - rep.backspaces:]
    screen.extend(rep.text)


@pytest.fixture
def engine():
    e = LiveEngine(autocorrect=False, expand=False)
    e.checker = lambda line: turkish.check_text(line, use_system=False)
    return e


def test_three_layers_detected_and_old_errors_kept(engine):
    screen = []
    typed(engine, "bugün hiç bir şey olmadı ,neden ", screen)
    kinds = {(engine.line[i.start:i.end], i.kind) for i in engine.issues}
    assert ("hiç bir", "rule") in kinds                   # TDK bitişik/ayrı
    assert any(k == "punct" for _, k in kinds)             # noktalama/boşluk
    assert engine.line == "".join(screen)


def test_fix_latest_and_all_in_place(engine):
    screen = []
    typed(engine, "hiç bir şey yok ,tamam mı ", screen)
    n = len(engine.issues)
    assert n >= 2
    rep = engine.fix()                                      # en sondaki hata
    apply(rep, screen)
    assert len(engine.issues) == n - 1 and "".join(screen) == engine.line
    rep = engine.fix(list(engine.issues))                   # kalanların tümü (satır başındaki eski hata dahil)
    apply(rep, screen)
    assert "".join(screen) == engine.line == "hiçbir şey yok, tamam mı "
    assert not engine.issues


def test_backspace_reset_enter_and_ignore(engine):
    screen = []
    typed(engine, "bir kaç ", screen)
    assert engine.issues
    engine.ignore(engine.issues[0])
    assert not engine.issues
    typed(engine, "bir kaç ", screen)
    assert not engine.issues                                # yok sayılan bu oturumda yeniden önerilmez
    engine.backspace()
    assert engine.line == "bir kaç bir kaç"
    engine.feed("\n")
    assert engine.line == "" and not engine.issues


def test_sentence_start_not_flagged_at_unknown_line_start(engine):
    typed(engine, "devam ediyoruz. sonra ", [])
    msgs = [(i.start, i.message) for i in engine.issues]
    assert all(not (s == 0 and m.startswith("Cümle")) for s, m in msgs)
    assert any(m.startswith("Cümle") for _, m in msgs)     # noktadan sonraki küçük harf yine yakalanır


@pytest.fixture
def ctl(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPDESK_DATA_DIR", str(tmp_path / "c"))
    from clipdesk.settings import Settings
    s = Settings()
    s.show_welcome = False
    s.selection_bubble_enabled = False
    s.middle_click_menu_enabled = False
    s.save()
    import clipdesk.app as appmod
    c = appmod.Controller(qapp)
    c.toasts = []
    monkeypatch.setattr(c, "toast", lambda msg, kind="info", msec=0: c.toasts.append(msg))
    # önceki testlerden kalan pencereler "etkin pencere" sayılmasın
    monkeypatch.setattr(appmod.QApplication, "activeWindow", staticmethod(lambda: None))
    yield c
    for w in (c.suggestion_card, c.selection_bubble):
        if w is not None:
            w.close()
    c.shutdown()
    for t in (c._maint, c._reminders, c._update_timer, getattr(c.watcher, "_timer", None)):
        if t is not None:
            t.stop()
    c.toaster.close()
    qapp.processEvents()


class FakeHook:
    def __init__(self):
        self.typed = []

    def type_replacement(self, backspaces, text):
        self.typed.append((backspaces, text))

    def stop(self):
        pass


def test_card_shortcut_fixes_without_clipboard(ctl, qapp, monkeypatch):
    hook = FakeHook()
    ctl.live_hook, ctl.live_active = hook, True
    ctl._excluded, ctl._browsers = set(), set()
    ctl.engine.autocorrect = False
    ctl.engine.checker = lambda line: turkish.check_text(line, use_system=False)
    regs = []
    monkeypatch.setattr(ctl.platform, "register_hotkey", lambda hid, hk, cb: regs.append((hid, cb)) or True)
    unregs = []
    monkeypatch.setattr(ctl.platform, "unregister_hotkey", lambda hid: unregs.append(hid))
    monkeypatch.setattr(ctl.platform, "modifiers_down", lambda: False)
    monkeypatch.setattr(ctl.platform, "frontmost_app_name", lambda: "Notepad")
    monkeypatch.setattr(ctl.platform, "focused_is_password", lambda: False)
    clip_before = ctl.clipboard_text()
    for ch in "hiç bir ":
        ctl._live_char(ch)
    assert ctl.suggestion_card.isVisible() and regs and regs[0][0] == 900
    regs[0][1]()                                            # Ctrl+Space
    from PySide6.QtCore import QElapsedTimer
    t = QElapsedTimer()
    t.start()
    while not hook.typed and t.elapsed() < 2000:
        qapp.processEvents()
    assert hook.typed == [(len("hiç bir "), "hiçbir ")]
    assert ctl.clipboard_text() == clip_before               # pano bozulmadı
    qapp.processEvents()
    assert not ctl.suggestion_card.isVisible() and 900 in unregs


def test_spell_dialog_colors_and_fixes(qapp):
    from clipdesk.ui.spell_ui import KIND_COLORS, SpellCheckDialog
    text = "Bugün hiç bir şey olmadı ,neden?"
    issues = turkish.check_text(text, use_system=False)
    d = SpellCheckDialog(text, issues)
    assert {KIND_COLORS["rule"], KIND_COLORS["punct"]} <= {cb.styleSheet().split("color: ")[1].split(";")[0]
                                                         for cb in d.checks}
    assert d.fixed_text() == "Bugün hiçbir şey olmadı, neden?"
    d.checks[0].setChecked(False)
    assert d.fixed_text().startswith("Bugün hiç bir")
    d.deleteLater()


def test_check_selection_pastes_fixed_text(ctl, monkeypatch):
    from clipdesk.models import ClipContent
    monkeypatch.setattr(ctl, "copy_selection", lambda cb: cb(ClipContent(text="bir kaç kelime"), None, None))
    from clipdesk.ui import spell_ui
    monkeypatch.setattr(spell_ui.SpellCheckDialog, "exec", lambda self: 1)
    pasted = []
    monkeypatch.setattr(ctl, "paste_content", lambda c, **kw: pasted.append(c.text))
    ctl.check_selection()
    assert pasted == ["birkaç kelime"]


def test_selection_bubble_respects_excluded_apps(ctl, monkeypatch):
    from PySide6.QtCore import QPoint
    ctl.settings.selection_bubble_enabled = True
    monkeypatch.setattr(ctl.platform, "frontmost_app_name", lambda: "KeePassXC")
    monkeypatch.setattr(ctl.platform, "focused_is_password", lambda: False)
    ctl._on_selection_gesture(QPoint(100, 100))
    assert ctl.selection_bubble is None
    monkeypatch.setattr(ctl.platform, "frontmost_app_name", lambda: "WINWORD")
    ctl._on_selection_gesture(QPoint(100, 100))
    assert ctl.selection_bubble is not None and ctl.selection_bubble.isVisible()
