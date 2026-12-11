"""Ana panel: kenar çubuğu + arama + sayfalar."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QFrame, QLabel, QLineEdit, QPushButton, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..platform import hotkey_label
from . import icons, theme
from .history_page import HistoryPage
from .notes_page import NotesPage
from .settings_page import SettingsPage
from .slots_page import SlotsPage
from .snippets_page import SnippetsPage
from .tools_page import ToolsPage
from .widgets import add_shadow, hbox, label, vbox

PAGES = [
    ("history", "Geçmiş", HistoryPage),
    ("slots", "Yuvalar", SlotsPage),
    ("snippets", "Hazır metinler", SnippetsPage),
    ("notes", "Notlar", NotesPage),
    ("tools", "Araçlar", ToolsPage),
    ("settings", "Ayarlar", SettingsPage),
]


class Panel(QWidget):
    MARGIN = 18   # gölge için saydam kenar

    def __init__(self, ctl):
        flags = Qt.Window | Qt.FramelessWindowHint
        if ctl.settings.panel_on_top:
            flags |= Qt.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.ctl = ctl
        self.setWindowTitle("ClipDesk")
        self.setAttribute(Qt.WA_TranslucentBackground)
        s = ctl.settings
        self.resize((s.panel_w or 860) + 2 * self.MARGIN, (s.panel_h or 590) + 2 * self.MARGIN)
        self.setMinimumSize(620 + 2 * self.MARGIN, 440 + 2 * self.MARGIN)
        self._drag = None
        self._build()
        QShortcut(QKeySequence("Escape"), self, activated=self.hide_panel)
        for i in range(len(PAGES)):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda n=i: self.show_page(PAGES[n][0]))
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: (self.search.setFocus(), self.search.selectAll()))
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.ctl.new_note)

    # ------------------------------------------------------------------ yapı
    def _build(self):
        p = theme.current()
        shell = QFrame()
        shell.setObjectName("Shell")
        add_shadow(shell, blur=40, alpha=90 if p.dark else 55, dy=10)

        # kenar çubuğu
        side = QFrame()
        side.setObjectName("Sidebar")
        self.side = side
        logo = QLabel()
        logo.setPixmap(icons.app_icon().pixmap(30, 30))
        self.brand = QWidget()
        self.brand.setLayout(vbox(label("ClipDesk", "Brand"), label("Pano ve not masası", "BrandSub"), spacing=0))
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = {}
        nav = vbox(spacing=3)
        for key, title, _cls in PAGES:
            b = QPushButton(title)
            b.setProperty("full_text", title)
            b.setToolTip(title)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIconSize(QSize(17, 17))
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            self.nav_group.addButton(b)
            self.nav_buttons[key] = b
            nav.addWidget(b)
        self.status = label("", "StatusChip", wrap=True)
        self.status.setCursor(Qt.PointingHandCursor)
        self.status.mousePressEvent = lambda e: self.show_page("settings")
        self.btn_compact = QPushButton()
        self.btn_compact.setObjectName("NavButton")
        self.btn_compact.setCursor(Qt.PointingHandCursor)
        self.btn_compact.clicked.connect(lambda: self.set_compact(not self.ctl.settings.sidebar_compact, save=True))
        self.side_layout = vbox(hbox(logo, self.brand, spacing=10), 14, nav, None, self.status, self.btn_compact,
                                spacing=6, margins=(14, 18, 14, 14))
        side.setLayout(self.side_layout)

        # içerik
        self.page_title = label("", "PageTitle")
        self.page_hint = label("", "PageHint")
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("Ara…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._search_changed)
        self.search.installEventFilter(self)
        self.search_icon = QLabel(self.search)
        self.search_icon.setPixmap(icons.pixmap("search", p.faint, 17))
        self.search_icon.move(12, 11)
        self.search_icon.setAttribute(Qt.WA_TransparentForMouseEvents)
        btn_close = QPushButton(icons.icon("close", p.muted), "")
        btn_close.setObjectName("Ghost")
        btn_close.setToolTip("Kapat (Esc) · ClipDesk tepside çalışmaya devam eder")
        btn_close.setAccessibleName("Kapat")
        btn_close.clicked.connect(self.hide_panel)
        self.btn_pin = QPushButton()
        self.btn_pin.setObjectName("Ghost")
        self.btn_pin.setCheckable(True)
        self.btn_pin.setAccessibleName("Her zaman üstte")
        self.btn_pin.clicked.connect(lambda on: self.ctl.set_panel_on_top(on))
        self.btn_min = QPushButton(icons.icon("minus", p.muted), "")
        self.btn_min.setObjectName("Ghost")
        self.btn_min.setToolTip("Küçült: masaüstünde baloncuk olur (ayarlardan tepsi seçilebilir)")
        self.btn_min.setAccessibleName("Küçült")
        self.btn_min.clicked.connect(self.ctl.minimize_panel)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(150)
        self.search_timer.timeout.connect(self._apply_search)

        self.stack = QStackedWidget()
        self.pages = {}
        for key, _title, cls in PAGES:
            page = cls(self.ctl)
            self.pages[key] = page
            self.stack.addWidget(page)

        titles = vbox(self.page_title, self.page_hint, spacing=2)
        self.page_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.header = hbox(titles, self.btn_pin, self.btn_min, btn_close, spacing=4)
        self.header.setStretch(0, 1)
        content = QWidget()
        content.setLayout(vbox(self.header, self.search, self.stack, spacing=12, margins=(22, 18, 22, 20)))

        shell.setLayout(hbox(side, content, spacing=0))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.MARGIN, self.MARGIN, self.MARGIN, self.MARGIN)
        outer.addWidget(shell)
        self.shell = shell
        self.refresh_icons()
        self.update_pin()
        self.set_compact(self.ctl.settings.sidebar_compact)
        self.show_page("history")

    def set_compact(self, on: bool, save: bool = False):
        """Dar kenar çubuğu: yalnız simgeler (adlar araç ipucunda)."""
        self.side.setFixedWidth(68 if on else 206)
        self.brand.setVisible(not on)
        self.status.setVisible(not on)
        for b in self.nav_buttons.values():
            b.setText("" if on else b.property("full_text"))
        self.btn_compact.setText("»" if on else "«  Daralt")
        self.btn_compact.setToolTip("Kenar çubuğunu genişlet" if on else "Kenar çubuğunu daralt")
        m = (10, 18, 10, 14) if on else (14, 18, 14, 14)
        self.side_layout.setContentsMargins(*m)
        if save:
            self.ctl.settings.sidebar_compact = on
            self.ctl.save_settings()

    def update_pin(self):
        on = self.ctl.settings.panel_on_top
        p = theme.current()
        self.btn_pin.setChecked(on)
        self.btn_pin.setIcon(icons.icon("pin", p.accent if on else p.muted))
        self.btn_pin.setToolTip("Her zaman üstte: açık (kapatmak için tıkla)" if on
                                else "Her zaman üstte: kapalı (açmak için tıkla)")
        self.update_status()
        from .widgets import label_icon_buttons
        label_icon_buttons(self)
        self.search.setAccessibleName("Ara")

    def refresh_icons(self):
        p = theme.current()
        names = {"history": "history", "slots": "slots", "snippets": "snippets", "notes": "notes",
                 "tools": "tools", "settings": "settings"}
        for key, b in self.nav_buttons.items():
            b.setIcon(icons.icon(names[key], p.accent if b.isChecked() else p.muted, 17))

    # ------------------------------------------------------------------ davranış
    def show_page(self, key: str):
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.nav_buttons[key].setChecked(True)
        self.page_title.setText(page.title)
        self.page_hint.setText(page.hint)
        searchable = key in ("history", "snippets", "notes")
        self.search.setVisible(searchable)
        if searchable:
            self.search.blockSignals(True)
            self.search.setText(getattr(page, "query", ""))
            self.search.blockSignals(False)
            self.search.setPlaceholderText({"history": "Geçmişte ara…", "snippets": "Hazır metinlerde ara…",
                                            "notes": "Notlarda ara…"}[key])
        if key == "settings":
            page.sync_from_settings()
        self.refresh_icons()

    def current_key(self) -> str:
        for k, pg in self.pages.items():
            if pg is self.stack.currentWidget():
                return k
        return "history"

    def _search_changed(self, _):
        self.search_timer.start()

    def _apply_search(self):
        self.stack.currentWidget().set_query(self.search.text())

    def eventFilter(self, obj, ev):
        if obj is self.search and ev.type() == QEvent.KeyPress and self.current_key() == "history":
            hp: HistoryPage = self.pages["history"]
            k = ev.key()
            if k in (Qt.Key_Down, Qt.Key_Up):
                hp.move_selection(1 if k == Qt.Key_Down else -1)
                return True
            if k in (Qt.Key_PageDown, Qt.Key_PageUp):
                hp.move_selection(8 if k == Qt.Key_PageDown else -8)
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                hp.paste_selected(plain=bool(ev.modifiers() & Qt.ShiftModifier))
                return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, e):
        if self.current_key() == "history" and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.pages["history"].paste_selected(plain=bool(e.modifiers() & Qt.ShiftModifier))
            return
        super().keyPressEvent(e)

    def update_status(self):
        s = self.ctl.settings
        lines = []
        if self.ctl.watcher and self.ctl.watcher.paused:
            lines.append("⏸  Geçmiş duraklatıldı")
        elif not s.history_enabled:
            lines.append("○  Geçmiş kapalı")
        else:
            lines.append("●  Geçmiş kaydediliyor")
        lines.append("✎  Canlı yazım açık" if self.ctl.live_active else "✎  Canlı yazım kapalı")
        lines.append(f"Panel: {hotkey_label(s.hotkeys.get('panel', ''))}")
        self.status.setText("\n".join(lines))

    def open_centered(self, page: str = None):
        if page:
            self.show_page(page)
        screen = QGuiApplication.screenAt(self.cursor().pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        w = min(self.width(), geo.width() - 40)
        h = min(self.height(), geo.height() - 40)
        self.resize(w, h)
        self.move(geo.center() - QPoint(w // 2, h // 2))
        self.update_status()
        self.show()
        self.ctl.platform.set_topmost(self, self.ctl.settings.panel_on_top)
        self.ctl.platform.set_no_activate(self, True)
        self.ctl.platform.activate_window(self)
        if self.search.isVisible():
            self.search.setFocus()
            self.search.selectAll()

    def hide_panel(self):
        self.remember_size()
        self.hide()
        self.ctl.platform.restore_foreground()

    def remember_size(self):
        s = self.ctl.settings
        w, h = self.width() - 2 * self.MARGIN, self.height() - 2 * self.MARGIN
        if (w, h) != (s.panel_w, s.panel_h):
            s.panel_w, s.panel_h = w, h
            self.ctl.save_settings()

    # sürükleme (başlık alanından)
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            local = self.shell.mapFrom(self, e.position().toPoint())
            if local.y() < 70:
                self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None
        super().mouseReleaseEvent(e)
