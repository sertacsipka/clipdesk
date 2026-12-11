"""Ana panel: kenar çubuğu + arama + sayfalar."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QFrame, QLabel, QLineEdit, QPushButton, QStackedWidget, QVBoxLayout,
                               QWidget)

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
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.ctl = ctl
        self.setWindowTitle("ClipDesk")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(980 + 2 * self.MARGIN, 640 + 2 * self.MARGIN)
        self.setMinimumSize(820, 520)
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
        side.setFixedWidth(206)
        logo = QLabel()
        logo.setPixmap(icons.app_icon().pixmap(30, 30))
        brand = vbox(label("ClipDesk", "Brand"), label("Pano ve not masası", "BrandSub"), spacing=0)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = {}
        nav = vbox(spacing=3)
        for key, title, _cls in PAGES:
            b = QPushButton(title)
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
        side.setLayout(vbox(hbox(logo, brand, spacing=10), 14, nav, None, self.status,
                            spacing=6, margins=(14, 18, 14, 14)))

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
        btn_close.setToolTip("Kapat (Esc)")
        btn_close.clicked.connect(self.hide_panel)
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

        self.header = hbox(vbox(self.page_title, self.page_hint, spacing=2), None, btn_close, spacing=10)
        content = QWidget()
        content.setLayout(vbox(self.header, self.search, self.stack, spacing=12, margins=(22, 18, 22, 20)))

        shell.setLayout(hbox(side, content, spacing=0))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.MARGIN, self.MARGIN, self.MARGIN, self.MARGIN)
        outer.addWidget(shell)
        self.shell = shell
        self.refresh_icons()
        self.show_page("history")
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
        self.ctl.platform.set_no_activate(self, True)
        self.ctl.platform.activate_window(self)
        if self.search.isVisible():
            self.search.setFocus()
            self.search.selectAll()

    def hide_panel(self):
        self.hide()
        self.ctl.platform.restore_foreground()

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
