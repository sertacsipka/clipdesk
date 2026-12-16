"""Renk paleti ve Qt stil sayfası (açık/koyu)."""
from __future__ import annotations

import sys
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette


@dataclass(frozen=True)
class Palette:
    dark: bool
    bg: str
    sidebar: str
    surface: str
    surface2: str
    hover: str
    border: str
    text: str
    muted: str
    faint: str
    accent: str
    accent_hover: str
    accent_soft: str
    accent_text: str
    danger: str
    success: str
    warning: str
    shadow: str


LIGHT = Palette(
    dark=False, bg="#F7F8FC", sidebar="#EEF0F7", surface="#FFFFFF", surface2="#F2F4FA", hover="#E8EBF5",
    border="#E1E5EF", text="#161A25", muted="#5F6779", faint="#9AA1B2", accent="#5B5BD6",
    accent_hover="#4B4BC2", accent_soft="#EBEBFC", accent_text="#3E3EAF", danger="#DC3E42",
    success="#2B9A66", warning="#D98B00", shadow="#1A1F3A",
)
DARK = Palette(
    dark=True, bg="#14161D", sidebar="#101218", surface="#1B1E27", surface2="#232733", hover="#2A2F3D",
    border="#2C3140", text="#ECEEF5", muted="#A0A7B8", faint="#6B7285", accent="#7B7BF2",
    accent_hover="#9090F7", accent_soft="#262849", accent_text="#B4B4FF", danger="#F2555A",
    success="#3DD68C", warning="#FFC53D", shadow="#000000",
)

_current = LIGHT


def current() -> Palette:
    return _current


def system_is_dark() -> bool:
    hints = QGuiApplication.styleHints()
    try:
        return hints.colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return QGuiApplication.palette().color(QPalette.Window).lightness() < 128


def resolve(theme: str) -> Palette:
    if theme == "dark":
        return DARK
    if theme == "light":
        return LIGHT
    return DARK if system_is_dark() else LIGHT


def base_font() -> QFont:
    f = QGuiApplication.font()
    if sys.platform == "win32":
        f = QFont("Segoe UI Variable Text")
        if not f.exactMatch():
            f = QFont("Segoe UI")
        f.setPointSizeF(9.5)
    elif sys.platform == "darwin":
        f.setPointSizeF(13)
    return f


def apply(app, theme: str) -> Palette:
    global _current
    p = resolve(theme)
    _current = p
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(p.bg))
    pal.setColor(QPalette.WindowText, QColor(p.text))
    pal.setColor(QPalette.Base, QColor(p.surface))
    pal.setColor(QPalette.AlternateBase, QColor(p.surface2))
    pal.setColor(QPalette.Text, QColor(p.text))
    pal.setColor(QPalette.Button, QColor(p.surface))
    pal.setColor(QPalette.ButtonText, QColor(p.text))
    pal.setColor(QPalette.Highlight, QColor(p.accent))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.PlaceholderText, QColor(p.faint))
    pal.setColor(QPalette.ToolTipBase, QColor(p.surface2))
    pal.setColor(QPalette.ToolTipText, QColor(p.text))
    pal.setColor(QPalette.Link, QColor(p.accent))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(p))
    return p


def _chevron(color: str, name: str = "chevron") -> str:
    """Açılır kutuların ok işareti (QSS yalnız dosyadan resim yükleyebildiği için önbelleğe PNG yazılır)."""
    from .. import paths
    from . import icons
    path = paths.ensure_private_dir(paths.data_dir() / "ui") / f"{name}-{color.lstrip('#')}.png"
    if not path.exists():
        try:
            icons.pixmap(name, color, 24).save(str(path), "PNG")
        except Exception:
            return ""
    return path.as_posix()


def stylesheet(p: Palette) -> str:
    return f"""
* {{ outline: none; }}
QWidget {{ color: {p.text}; }}
QToolTip {{ background: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; border-radius: 6px; padding: 5px 8px; }}

/* Ana pencere */
#Shell {{ background: {p.bg}; border: 1px solid {p.border}; border-radius: 16px; }}
#Sidebar {{ background: {p.sidebar}; border-top-left-radius: 16px; border-bottom-left-radius: 16px;
            border-right: 1px solid {p.border}; }}
#Brand {{ font-size: 15px; font-weight: 700; letter-spacing: 0.2px; }}
#BrandSub {{ color: {p.faint}; font-size: 11px; }}
#NavButton {{ text-align: left; padding: 9px 12px; border: none; border-radius: 9px; color: {p.muted};
              font-weight: 500; background: transparent; }}
#NavButton:hover {{ background: {p.hover}; color: {p.text}; }}
#NavButton:checked {{ background: {p.surface}; color: {p.text}; font-weight: 600; border: 1px solid {p.border}; }}
#StatusChip {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 9px; padding: 8px 10px;
               color: {p.muted}; font-size: 11px; }}

#PageTitle {{ font-size: 19px; font-weight: 700; }}
#PageHint {{ color: {p.muted}; font-size: 12px; }}
#SectionTitle {{ font-size: 13px; font-weight: 700; color: {p.text}; }}
#Muted {{ color: {p.muted}; }}
#Faint {{ color: {p.faint}; font-size: 11px; }}

/* Arama */
#Search {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 11px; padding: 9px 12px 9px 36px;
           font-size: 14px; selection-background-color: {p.accent}; }}
#Search:focus {{ border: 1px solid {p.accent}; }}

/* Kartlar */
#Card {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}
#CardFlat {{ background: {p.surface2}; border: none; border-radius: 12px; }}
#Badge {{ background: {p.accent_soft}; color: {p.accent_text}; border-radius: 8px; padding: 2px 8px;
          font-weight: 700; font-size: 12px; }}
#Chip {{ background: {p.surface2}; color: {p.muted}; border: 1px solid {p.border}; border-radius: 7px;
         padding: 2px 7px; font-size: 11px; }}
#KeyCap {{ background: {p.surface2}; color: {p.muted}; border: 1px solid {p.border}; border-bottom-width: 2px;
           border-radius: 6px; padding: 1px 6px; font-size: 11px; font-weight: 600; }}

/* Düğmeler */
QPushButton {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 9px; padding: 7px 13px;
               font-weight: 500; }}
QPushButton:hover {{ background: {p.hover}; }}
QPushButton:pressed {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.faint}; background: {p.surface2}; }}
QPushButton#Primary {{ background: {p.accent}; color: white; border: 1px solid {p.accent}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {p.accent_hover}; border-color: {p.accent_hover}; }}
QPushButton#Danger {{ color: {p.danger}; }}
QPushButton#Danger:hover {{ background: {p.danger}; color: white; border-color: {p.danger}; }}
QPushButton#Ghost {{ background: transparent; border: none; padding: 6px; border-radius: 8px; }}
QPushButton#Ghost:hover {{ background: {p.hover}; }}
QPushButton#Tool {{ text-align: left; padding: 9px 12px; }}
QPushButton#Filter {{ background: transparent; border: 1px solid {p.border}; border-radius: 13px; padding: 4px 12px;
                      color: {p.muted}; font-size: 12px; }}
QPushButton#Filter:hover {{ background: {p.hover}; color: {p.text}; }}
QPushButton#Filter:checked {{ background: {p.accent_soft}; color: {p.accent_text}; border-color: {p.accent}; font-weight: 600; }}
QToolButton {{ background: transparent; border: none; border-radius: 8px; padding: 5px; }}
QToolButton:hover {{ background: {p.hover}; }}

/* Girdi alanları */
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser, QSpinBox, QComboBox, QDateTimeEdit, QKeySequenceEdit QLineEdit {{
    background: {p.surface}; border: 1px solid {p.border}; border-radius: 9px; padding: 6px 9px;
    selection-background-color: {p.accent}; selection-color: white; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus, QDateTimeEdit:focus {{
    border: 1px solid {p.accent}; }}
QComboBox::drop-down, QDateTimeEdit::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow, QDateTimeEdit::down-arrow {{ image: url("{_chevron(p.muted)}"); width: 12px; height: 12px; }}
QComboBox {{ padding-right: 26px; }}
QListView::indicator, QTreeView::indicator {{ width: 16px; height: 16px; border: 1px solid {p.border};
    border-radius: 4px; background: {p.surface}; }}
QListView::indicator:checked, QTreeView::indicator:checked {{ background: {p.accent}; border-color: {p.accent};
    image: url("{_chevron('#FFFFFF', 'check')}"); }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 8px;
    selection-background-color: {p.accent_soft}; selection-color: {p.text}; padding: 4px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}

/* Listeler */
QListView, QListWidget {{ background: transparent; border: none; }}
QListWidget::item {{ border-radius: 9px; padding: 8px 10px; margin: 1px 0; }}
QListWidget::item:hover {{ background: {p.hover}; }}
QListWidget::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}

/* Kaydırma çubukları */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.faint}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QScrollBar:horizontal {{ height: 0; }}

/* Menüler */
QMenu {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QMenu::item:disabled {{ color: {p.faint}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 8px; }}

QCheckBox {{ spacing: 8px; }}
QSplitter::handle {{ background: transparent; width: 6px; }}
QDialog {{ background: {p.bg}; }}
QMessageBox {{ background: {p.bg}; }}
"""
