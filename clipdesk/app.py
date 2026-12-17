"""Uygulama denetleyicisi: pano, kısayollar, paneller, notlar ve tepsi simgesi."""
from __future__ import annotations

import getpass
import hashlib
import logging
import os
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QMimeData, QObject, QPoint, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
import shiboken6
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import APP_NAME, __version__, actions, paths, translate, turkish
from .security import app_matches, has_concealed_marker, normalize_apps, sensitive_reason
from .clipboard import ClipboardWatcher, clone_mime, read_mime, to_mime
from .live_engine import DELIMITERS, LiveEngine, build_snippet_index
from .models import KIND_FILES, KIND_IMAGE, KIND_TEXT, ClipContent, Note
from .platform import get_platform, hotkey_label, parse_hotkey
from .settings import Settings
from .storage import Storage
from .ui import icons, theme
from .ui.overlays import ResultDialog, SnipSession, WelcomeDialog
from .ui.widgets import Toast

log = logging.getLogger(__name__)


class Signals(QObject):
    slots_changed = Signal()
    snippets_changed = Signal()
    notes_changed = Signal()
    settings_changed = Signal()


class _TaskSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = _TaskSignals()

    def run(self):
        try:
            result = self.fn()
        except Exception as exc:
            log.info("Arka plan işi başarısız: %s", exc.__class__.__name__)
            self._emit(self.signals.failed, str(exc) or "Beklenmeyen hata")
        else:
            self._emit(self.signals.done, result)

    @staticmethod
    def _emit(signal, value):
        try:
            signal.emit(value)
        except RuntimeError:
            pass   # uygulama kapanırken iş bitti; sonucu alacak kimse yok


SUGGEST_HOTKEY_ID = 900        # öneri kartı açıkken geçici Ctrl+Space


def instance_key() -> str:
    user = getpass.getuser() or "user"
    return "ClipDesk-" + hashlib.sha256(user.encode()).hexdigest()[:16]


class Controller(QObject):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.quitting = False
        self.signals = Signals()
        self.settings = Settings.load()
        self.settings.save()          # sürüm geçişi yapıldıysa dosyaya yaz
        self.vault = self._open_vault()
        self.storage = Storage(vault=self.vault)
        if self.storage.key_mismatch:
            QTimer.singleShot(500, self._key_mismatch_dialog)
        self.platform = get_platform()
        self.platform.prepare_app()
        app.focusWindowChanged.connect(self._on_focus_window)
        self.palette = theme.apply(app, self.settings.theme)
        self.toaster = Toast()
        self.panel = None
        self.note_windows: Dict[int, object] = {}
        self._tasks = set()
        self._dialogs = set()
        self._snip = None
        self._self_activating = False

        # Pano yalnız kullanıcı bir işlem yaptığında okunur/yazılır; kopyalananlar izlenmez ve kaydedilmez.
        self.watcher = ClipboardWatcher(self.platform, self)

        # canlı yazım
        self.live_hook = None
        self.live_active = False
        self.engine = LiveEngine(snippet_lookup=self._snippet_lookup)
        self._snippet_index = {}
        self._snippet_by_abbr = {}
        self.alarm_cards: Dict[int, object] = {}
        self.main_bubble = None
        self._update_info = None
        self.calendar_window = None
        self.suggestion_card = None
        self._suggest_hotkey_on = False
        self.selection_bubble = None
        self.mouse_watcher = None
        self.notes_bubble = None
        self.notes_tray = None
        self._topmost_timer = None
        self._topmost_suspended = False
        self._last_expansion = None
        self._live_app = None
        self._live_excluded = False
        self._last_key = 0.0
        self.signals.snippets_changed.connect(self._rebuild_snippet_index)
        self._rebuild_snippet_index()

        self._build_tray()
        failed = self.reload_hotkeys()
        if failed:
            QTimer.singleShot(1500, lambda: self.toast("Kullanılamayan kısayollar: " + ", ".join(failed), "warn", 5000))

        # bakım ve hatırlatıcılar
        self.storage.cleanup_orphan_images()
        self._maint = QTimer(self, interval=3600_000, timeout=self._maintenance)
        self._maint.start()
        self._reminders = QTimer(self, interval=15_000, timeout=self._check_reminders)
        self._reminders.start()
        QTimer.singleShot(3000, self._check_reminders)
        QTimer.singleShot(20_000, self.check_for_updates)
        QTimer.singleShot(45_000, self._update_hint)
        self._update_timer = QTimer(self, interval=6 * 3600_000, timeout=self.check_for_updates)
        self._update_timer.start()

        self.storage.purge_empty_notes()          # boş not kutucukları açılışta ekrana gelmesin
        for n in self.storage.open_notes():
            self.open_note(n.id)
        if self.settings.start_at_login:
            # Uygulama taşındıysa açılış kaydını yeni konuma göre yenile.
            try:
                self.platform.set_start_at_login(True)
            except Exception:
                log.exception("Açılış kaydı yenilenemedi")
        if self.settings.live_typing_enabled:
            QTimer.singleShot(500, self.refresh_live_typing)
        QTimer.singleShot(700, self.refresh_mouse_watcher)
        try:
            QGuiApplication.styleHints().colorSchemeChanged.connect(self._system_theme_changed)
        except AttributeError:
            pass
        if self.platform.name == "macos":
            app.applicationStateChanged.connect(self._app_state_changed)
        if self.settings.show_welcome:
            QTimer.singleShot(400, self._welcome)

    def _on_focus_window(self, _window=None):
        """Modal bir kutu odak alınca 'her zaman üstte' panelin önüne çıkar; yoksa arkada kalıp
        görünmüyor ama tıklamaları engelliyordu."""
        if self.quitting:
            return
        dlg = QApplication.activeModalWidget()
        if dlg is not None and dlg.isWindow():
            QTimer.singleShot(0, lambda d=dlg: self._lift_modal(d))

    def _lift_modal(self, dlg):
        try:
            if shiboken6.isValid(dlg) and dlg.isVisible():
                self.platform.lift_window(dlg)
        except Exception:
            log.debug("İletişim kutusu öne alınamadı", exc_info=True)

    @contextmanager
    def file_dialog(self):
        """Yerel dosya penceresi 'her zaman üstte' panelin arkasında kalmasın."""
        p = self.panel
        paused = bool(p is not None and p.isVisible() and self.settings.panel_on_top)
        if paused:
            self.platform.pause_topmost(p, True)
        try:
            yield
        finally:
            if paused and shiboken6.isValid(p):
                self.platform.pause_topmost(p, False)

    @staticmethod
    def _open_vault():
        """Anahtarı açar. İşletim sistemi anahtarı vermezse yeni anahtar üretmek yerine tekrar sorar;
        yeni anahtar eski verileri kalıcı olarak açılamaz hale getirirdi."""
        from . import vault
        while True:
            try:
                return vault.open_vault()
            except vault.KeyAccessError:
                mac = sys.platform == "darwin"
                box = QMessageBox(
                    QMessageBox.Warning, "ClipDesk anahtarına erişilemedi",
                    ("Verilerini açan anahtar Anahtar Zinciri'nde duruyor, ama macOS ClipDesk'e vermedi. "
                     "Uygulama güncellenince macOS bir kez izin sorar.\n\n"
                     "“Tekrar dene”ye bas; macOS sorduğunda Mac'inin giriş parolasını yaz ve "
                     "“Her zaman izin ver”i seç." if mac else
                     "Verilerini açan anahtar bu Windows hesabında duruyor, ama şu an açılamadı.\n\n"
                     "Başka bir Windows hesabıyla mı açtın? Kendi hesabınla dene ya da “Tekrar dene”ye bas.")
                    + "\n\nVerilerin silinmedi ve yeni anahtar üretilmedi.")
                retry = box.addButton("Tekrar dene", QMessageBox.AcceptRole)
                box.addButton("ClipDesk'i kapat", QMessageBox.RejectRole)
                box.setDefaultButton(retry)
                box.exec()
                if box.clickedButton() is not retry:
                    sys.exit(0)

    def _key_mismatch_dialog(self):
        box = QMessageBox(QMessageBox.Warning, "Şifreleme anahtarı bulunamadı",
                          "ClipDesk verilerin bu cihazın anahtar deposundaki anahtarla şifrelenmişti, ama anahtar "
                          "bulunamadı ya da değişti. Eski kayıtlar açılamıyor (🔒 olarak görünür).\n\n"
                          "Şifreli bir yedeğin varsa Ayarlar > Yedekleme > Yedekten geri yükle ile kurtarabilirsin. "
                          "Ya da eski verileri bir kenara alıp temiz başlayabilirsin.",
                          QMessageBox.NoButton)
        restore = box.addButton("Yedekten geri yükle…", QMessageBox.AcceptRole)
        fresh = box.addButton("Temiz başla", QMessageBox.DestructiveRole)
        box.addButton("Şimdilik böyle kalsın", QMessageBox.RejectRole)
        self._activate_self()
        box.exec()
        if box.clickedButton() is restore:
            self.restore_backup()
        elif box.clickedButton() is fresh:
            sure = QMessageBox(QMessageBox.Warning, "Temiz başla",
                               "Açılamayan eski kayıtlar silinmez, veri klasöründe “acilamayan-…” adlı bir klasöre "
                               "taşınır. Anahtarı bulunmadıkça ClipDesk onları açamaz.\n\nTemiz başlansın mı?",
                               QMessageBox.Yes | QMessageBox.No)
            sure.button(QMessageBox.Yes).setText("Temiz başla")
            sure.button(QMessageBox.No).setText("Vazgeç")
            sure.setDefaultButton(QMessageBox.No)
            if sure.exec() == QMessageBox.Yes:
                self.start_fresh()

    def start_fresh(self):
        """Açılamayan eski veritabanını silmeden yana alır ve temiz başlar."""
        self.shutdown()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        old = paths.data_dir() / f"acilamayan-{stamp}"
        old.mkdir(parents=True, exist_ok=True)
        for name in ("clipdesk.db", "clipdesk.db-wal", "clipdesk.db-shm"):
            p = paths.data_dir() / name
            if p.exists():
                p.rename(old / name)
        if paths.images_dir().exists():
            paths.images_dir().rename(old / "images")
        self.restart()

    # ================================================================ genel
    def toast(self, msg: str, kind: str = "info", msec: int = 2600):
        self.toaster.show_message(msg, kind, msec)

    def save_settings(self):
        self.settings.validate()
        self.settings.save()
        if self.panel:
            self.panel.update_status()

    def apply_theme(self):
        self.palette = theme.apply(self.app, self.settings.theme)
        was_visible = bool(self.panel and self.panel.isVisible())
        page = self.panel.current_key() if self.panel else "settings"
        if self.panel:
            self.panel.hide()
            self.panel.deleteLater()
            self.panel = None
        if was_visible:
            self.show_panel(page)
        for w in list(self.note_windows.values()):
            w.apply_color()

    def _system_theme_changed(self, *_):
        if self.settings.theme == "system":
            self.apply_theme()

    def run_async(self, fn: Callable, on_done: Callable, on_fail: Callable):
        task = _Task(fn)
        sig = task.signals
        self._tasks.add(sig)

        def finish(handler, value):
            self._tasks.discard(sig)
            handler(value)

        sig.done.connect(lambda v: finish(on_done, v))
        sig.failed.connect(lambda m: finish(on_fail, m))
        QThreadPool.globalInstance().start(task)

    def _keep(self, dialog):
        self._dialogs.add(dialog)
        dialog.finished.connect(lambda *_: self._dialogs.discard(dialog))
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _welcome(self):
        self._activate_self()
        dlg = WelcomeDialog(self)
        dlg.exec()
        self.settings.show_welcome = False
        self.save_settings()
        self.show_panel()   # ilk açılışta uygulamanın nerede olduğunu göster

    def _activate_self(self):
        """Kendi penceremizi öne getirirken, bunu kullanıcının simgeye tıklaması sanmamak için işaret koy."""
        self._self_activating = True
        QTimer.singleShot(800, lambda: setattr(self, "_self_activating", False))
        self.platform.activate_self()

    def _app_state_changed(self, state):
        # macOS: uygulama zaten açıkken Finder/Launchpad'den yeniden açılınca hiçbir pencere görünmüyordu.
        if state != Qt.ApplicationActive or self._self_activating or self.quitting:
            return
        visible = [w for w in QApplication.topLevelWidgets()
                   if w.isVisible() and w.windowType() in (Qt.Window, Qt.Dialog, Qt.Tool)]
        if not visible:
            self.show_panel()

    def clipboard_text(self) -> str:
        t = QGuiApplication.clipboard().text()
        return t[:200_000] if t else ""

    # ---- kaydetmeden önce güvenlik denetimi (kopyalananlar kendiliğinden hiç kaydedilmez)
    def _clipboard_is_concealed(self) -> bool:
        """Sistem panosundaki içerik bir parola yöneticisinin 'gizli' işaretini taşıyor mu?"""
        mime = QGuiApplication.clipboard().mimeData()
        if mime is None:
            return False
        return has_concealed_marker(list(mime.formats()) + self.platform.clipboard_extra_types())

    def confirm_sensitive_save(self, content: Optional[ClipContent], parent=None) -> bool:
        """Kart numarası, gizli anahtar gibi içerik bilinçli kaydedilsin mi? (Diğerleri için sormaz.)"""
        if content is None or content.kind not in (KIND_TEXT, "html"):
            return True
        reason = sensitive_reason(content.text)
        if not reason:
            return True
        self._activate_self()
        box = QMessageBox(QMessageBox.Warning, "Hassas içerik",
                          f"Kaydetmek istediğin içerik {reason} içeriyor gibi görünüyor.\n\n"
                          "Panolar şifreli saklanır, ama parola ve kart bilgisi gibi içerikleri parola yöneticisinde "
                          "tutman daha güvenli. Yine de kaydedilsin mi?", QMessageBox.Yes | QMessageBox.No, parent)
        box.button(QMessageBox.Yes).setText("Yine de kaydet")
        box.button(QMessageBox.No).setText("Vazgeç")
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def _concealed_toast(self):
        self.toast("Parola yöneticisinden kopyalanan içerik güvenlik için hiçbir panoya kaydedilmez", "warn", 4500)

    def current_clipboard_content(self) -> Optional[ClipContent]:
        if self._clipboard_is_concealed():
            self._concealed_toast()
            return None
        content, png = read_mime(QGuiApplication.clipboard().mimeData(), self.settings.max_image_mb * 1024 * 1024)
        if content is None:
            return None
        if png:
            content.image_path = self.storage.save_image(png)
        return content

    def copy_content(self, content: ClipContent, plain: bool = False):
        self.watcher.set_clipboard(to_mime(content, self.storage, plain))

    def paste_content(self, content: ClipContent, plain: bool = False, refocus: bool = True,
                      backup=None, restore: Optional[bool] = None):
        """İçeriği panoya koyup etkin uygulamaya yapıştırır; isterse önceki panoyu geri yükler."""
        restore = self.settings.restore_clipboard_after_paste if restore is None else restore
        if backup is None and restore:
            backup = clone_mime(QGuiApplication.clipboard().mimeData())
        self.copy_content(content, plain)
        if refocus:
            if self.panel and self.panel.isVisible() and not self.settings.keep_panel_open_after_paste:
                self.panel.hide()
            # Panel odak almadan tıklandıysa (Windows) yazı yazılan uygulama zaten önde: dokunma.
            if self.platform.we_are_foreground():
                self.platform.restore_foreground()
        if not self.platform.supports_paste:
            self.toast("Kopyalandı")
            return
        delay = 140 if self.platform.name == "macos" and refocus else 60
        self._when_modifiers_released(lambda: self._do_paste(backup if restore else None), delay)

    def _when_modifiers_released(self, fn: Callable, delay: int = 60, tries: int = 60):
        if tries > 0 and self.platform.modifiers_down():
            QTimer.singleShot(25, lambda: self._when_modifiers_released(fn, delay, tries - 1))
            return
        QTimer.singleShot(delay, fn)

    def _do_paste(self, backup):
        if not self.platform.send_paste():
            key = "⌘V" if self.platform.name == "macos" else "Ctrl+V"
            self.toast(f"Kopyalandı; {key} ile yapıştır. Otomatik yapıştırma için Ayarlar > macOS izinleri."
                       if self.platform.name == "macos" else f"Kopyalandı; {key} ile yapıştır.", "warn", 4200)
            return
        if backup is not None:
            # Hedef uygulamanın panoyu okumasına zaman tanı; bu arada kullanıcı yeni bir şey
            # kopyaladıysa onun üzerine yazma.
            serial = self.watcher.serial()
            delay = 900 if self.platform.name == "macos" else 750

            def restore():
                if self.watcher.serial() == serial:
                    self.watcher.set_clipboard(backup)

            QTimer.singleShot(delay, restore)

    def copy_selection(self, callback: Callable):
        """Etkin uygulamadaki seçimi kopyalar: callback(ClipContent|None, önceki_pano, neden).

        neden: None (başarılı), "permission" (tuş gönderme izni yok), "empty" (seçim yok),
        "concealed" (parola yöneticisinin gizli işaretli içeriği: okunmaz).
        """
        backup = clone_mime(QGuiApplication.clipboard().mimeData())
        start = self.watcher.serial()
        self.watcher.suppress(2.0)

        def after_release():
            if not self.platform.send_copy():
                callback(None, backup, "permission")
                return
            self._wait_clipboard(start, 24, lambda changed: finish(changed))

        def finish(changed: bool):
            self.watcher.sync()
            if not changed:
                callback(None, backup, "empty")
                return
            if self._clipboard_is_concealed():
                callback(None, backup, "concealed")
                return
            content, png = read_mime(QGuiApplication.clipboard().mimeData(), self.settings.max_image_mb * 1024 * 1024)
            if content is not None and png:
                content.image_path = self.storage.save_image(png)
            callback(content, backup, None if content is not None else "empty")

        self._when_modifiers_released(after_release, 30)

    def _permission_toast(self):
        if self.platform.name == "macos":
            self.toast("Seçili metni almak için Erişilebilirlik izni gerekiyor: Ayarlar > macOS izinleri.", "warn", 5000)
        else:
            self.toast("Seçili metin kopyalanamadı.", "warn")

    def _wait_clipboard(self, start: int, tries: int, done: Callable[[bool], None]):
        if self.watcher.serial() != start:
            QTimer.singleShot(40, lambda: done(True))
            return
        if tries <= 0:
            done(False)
            return
        QTimer.singleShot(40, lambda: self._wait_clipboard(start, tries - 1, done))

    def _restore_clipboard(self, backup):
        if backup is not None:
            self.watcher.set_clipboard(backup)

    # ================================================================ düz metin
    def paste_plain_clipboard(self):
        text = self.clipboard_text()
        if not text.strip():
            self.toast("Sistem panosunda düz metne çevrilecek bir şey yok", "warn")
            return
        self.paste_content(ClipContent(kind=KIND_TEXT, text=text), plain=True, refocus=False)

    # ================================================================ doldurmalı alanlar
    def paste_with_fields(self, text: str, from_live: bool = False):
        from .ui.overlays import FieldsDialog
        fields = actions.find_fields(text)
        if fields:
            if from_live:
                self.platform.remember_foreground()
            self._activate_self()
            dlg = FieldsDialog(fields)
            if not dlg.exec():
                self.platform.restore_foreground()
                return
            text = actions.fill_fields(text, dlg.values())
        self.paste_content(ClipContent(kind=KIND_TEXT, text=text))

    # ================================================================ yedekleme
    def create_backup(self, parent=None):
        from PySide6.QtWidgets import QFileDialog, QInputDialog, QLineEdit
        from . import backup
        pw, ok = QInputDialog.getText(parent, "Şifreli yedek", f"Yedek parolası (en az {backup.MIN_PASSWORD} karakter):",
                                      QLineEdit.Password)
        if not ok:
            return
        if len(pw) < backup.MIN_PASSWORD:
            self.toast(f"Parola en az {backup.MIN_PASSWORD} karakter olmalı", "warn")
            return
        pw2, ok = QInputDialog.getText(parent, "Şifreli yedek", "Parolayı tekrar yaz:", QLineEdit.Password)
        if not ok or pw2 != pw:
            self.toast("Parolalar eşleşmedi", "warn")
            return
        name = time.strftime("ClipDesk-yedek-%Y%m%d-%H%M.clipdesk")
        with self.file_dialog():
            path, _ = QFileDialog.getSaveFileName(parent, "Yedeği kaydet", str(Path.home() / name),
                                                  "ClipDesk yedeği (*.clipdesk)")
        if not path:
            return
        try:
            size = backup.create_backup(self.storage, Path(path), pw)
        except Exception as exc:
            log.info("Yedek alınamadı: %s", exc.__class__.__name__)
            self.toast(f"Yedek alınamadı: {exc}", "error", 5000)
            return
        self.toast(f"Şifreli yedek kaydedildi ({size // 1024} KB). Parolayı unutma: onsuz açılamaz.", "info", 6000)

    def restore_backup(self, parent=None):
        from PySide6.QtWidgets import QFileDialog, QInputDialog, QLineEdit
        from . import backup
        with self.file_dialog():
            path, _ = QFileDialog.getOpenFileName(parent, "Yedeği aç", str(Path.home()),
                                                  "ClipDesk yedeği (*.clipdesk)")
        if not path:
            return
        pw, ok = QInputDialog.getText(parent, "Yedekten geri yükle", "Yedek parolası:", QLineEdit.Password)
        if not ok:
            return
        try:
            backup.read_backup(Path(path), pw)          # önce doğrula; mevcut veriye dokunmadan
        except Exception as exc:
            self.toast(str(exc), "error", 5000)
            return
        box = QMessageBox(QMessageBox.Warning, "Yedekten geri yükle",
                          "Şu anki panolar, hazır metinler, notlar ve ayarlar yedektekilerle DEĞİŞTİRİLECEK. "
                          "ClipDesk ardından yeniden başlayacak. Devam edilsin mi?",
                          QMessageBox.Yes | QMessageBox.No, parent)
        box.button(QMessageBox.Yes).setText("Geri yükle")
        box.button(QMessageBox.No).setText("Vazgeç")
        if box.exec() != QMessageBox.Yes:
            return
        self.shutdown()
        try:
            backup.restore_backup(Path(path), pw, paths.data_dir())
        except Exception:
            log.exception("Geri yükleme başarısız")
        self.restart()

    def restart(self):
        from PySide6.QtCore import QProcess
        if getattr(sys, "frozen", False):
            program, args = sys.executable, []
        else:
            program, args = sys.executable, ["-m", "clipdesk"]
        server = getattr(self, "server", None)
        if server is not None:
            server.close()     # yeni kopya, kapanmakta olan bu kopyaya "göster" iletip çıkmasın
        QProcess.startDetached(program, args)
        self.app.quit()

    # ================================================================ panolar
    def _slot_for_digit(self, digit: int) -> Optional[int]:
        n = self.storage.slot_for_hotkey(digit)
        if n is None:
            self.toast(f"{digit} rakamı hiçbir panoya atanmamış (Panolar sayfasında kısayol seç)", "warn", 4000)
        return n

    def paste_slot_hotkey(self, digit: int):
        n = self._slot_for_digit(digit)
        if n is not None:
            self.paste_slot(n)

    def save_slot_hotkey(self, digit: int):
        n = self._slot_for_digit(digit)
        if n is not None:
            self.save_slot(n)

    def paste_slot(self, n: int):
        slot = self.storage.get_slot(n)
        if slot.content.is_empty():
            self.toast(f"Pano {n} boş", "warn")
            return
        self.paste_content(slot.content, refocus=False)

    def save_slot(self, n: int):
        if self.storage.get_slot(n).pinned:
            self.toast(f"Pano {n} sabitlenmiş; önce ★ işaretini kaldır", "warn")
            return

        def got(content, backup, reason=None):
            if reason == "permission":
                self._permission_toast()
                return
            if reason == "concealed":
                self._restore_clipboard(backup)
                self._concealed_toast()
                return
            if content is None or content.is_empty():
                content = None
                current = self.current_clipboard_content() if backup is not None else None
                if current is not None and self.confirm_sensitive_save(current):
                    self.storage.set_slot(n, current)
                    self.signals.slots_changed.emit()
                    self.toast(f"Seçim bulunamadı; sistem panosundaki içerik {turkish.pano_dat(n)} kaydedildi")
                else:
                    self.toast("Önce kaydetmek istediğin metni seç", "warn")
                return
            if not self.confirm_sensitive_save(content):
                self._restore_clipboard(backup)
                return
            self.storage.set_slot(n, content)
            self.signals.slots_changed.emit()
            self._restore_clipboard(backup)
            self.toast(f"{turkish.pano_dat(n)} kaydedildi: {content.preview(40)}")

        self.copy_selection(got)

    # ================================================================ hazır metinler / canlı yazım
    def _rebuild_snippet_index(self):
        snippets = self.storage.list_snippets()
        self._snippet_index = build_snippet_index(snippets)
        self._snippet_by_abbr = {s.abbreviation: s for s in snippets if s.abbreviation}

    def _snippet_lookup(self, word: str) -> Optional[str]:
        text = self._snippet_index.get(word)
        if text is None:
            return None
        self._last_expansion = word
        return actions.expand_placeholders(text, self.clipboard_text())

    def snippet_content(self, snip, values: Optional[dict] = None) -> ClipContent:
        """Hazır metni yapıştırılacak içeriğe çevirir: yer tutucular doldurulur, biçim korunur."""
        import html as _html
        clip = self.clipboard_text()
        text = actions.expand_placeholders(snip.text, clip)
        source = snip.html
        if not source:
            from .richtext import tsv_to_html
            source = tsv_to_html(snip.text)            # biçimsiz Excel tablosu: tablo olarak yapıştır
        html = actions.expand_placeholders(source, _html.escape(clip)) if source else ""
        if values:
            text = actions.fill_fields(text, values)
            if html:
                html = actions.fill_fields(html, {k: _html.escape(v) for k, v in values.items()})
        # Ham biçimler (RTF, Excel…) yer tutucu içeremez; metin değiştiyse onları kullanma
        formats = dict(snip.formats) if text == snip.text else {}
        return ClipContent(kind="html" if html else KIND_TEXT, text=text, html=html, formats=formats)

    def paste_snippet(self, snip, from_live: bool = False):
        from .ui.overlays import FieldsDialog
        fields = actions.find_fields(snip.text)
        values = None
        if fields:
            if from_live:
                self.platform.remember_foreground()
            self._activate_self()
            dlg = FieldsDialog(fields)
            if not dlg.exec():
                self.platform.restore_foreground()
                return
            values = dlg.values()
            refocus = True
        else:
            refocus = not from_live
        self.paste_content(self.snippet_content(snip, values), refocus=refocus)

    def set_live_typing(self, on: bool) -> bool:
        if on and not self.live_active:
            box = QMessageBox(QMessageBox.Question, "Canlı yazımı aç",
                              "Canlı yazım açıkken ClipDesk klavyeden yazdığın son kelimeyi bellekte tutar ve "
                              "boşluğa bastığında düzeltme ya da kısaltma açılımı yapar.\n\n"
                              "• Tuşlar diske, günlüğe ya da internete yazılmaz.\n"
                              "• Parola yöneticileri ve listedeki uygulamalar atlanır.\n"
                              "• İstediğin an buradan ya da tepsi menüsünden kapatabilirsin.\n\nAçılsın mı?")
            box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            box.button(QMessageBox.Yes).setText("Aç")
            box.button(QMessageBox.No).setText("Vazgeç")
            if box.exec() != QMessageBox.Yes:
                return False
        self.settings.live_typing_enabled = on
        self.save_settings()
        self.refresh_live_typing()
        self.signals.settings_changed.emit()
        return self.live_active == on

    def refresh_live_typing(self):
        s = self.settings
        self.engine.autocorrect = s.autocorrect_enabled
        self.engine.expand = s.snippet_expansion_enabled
        self._excluded = normalize_apps(s.excluded_apps)
        from .settings import BROWSERS
        self._browsers = normalize_apps(BROWSERS)
        want = s.live_typing_enabled and (s.autocorrect_enabled or s.snippet_expansion_enabled)
        self.engine.checker = self._live_checker if s.live_suggestions_enabled else None
        want = s.live_typing_enabled and (s.autocorrect_enabled or s.snippet_expansion_enabled
                                          or s.live_suggestions_enabled)
        if want and not self.live_active:
            hook = self.platform.create_live_hook(self._live_char, self._live_reset, self._live_backspace)
            if hook is None or not hook.start():
                self.settings.live_typing_enabled = False
                self.settings.save()
                msg = ("Canlı yazım için Sistem Ayarları > Gizlilik ve Güvenlik > Girdi İzleme'de ClipDesk'e izin ver, "
                       "sonra uygulamayı yeniden başlat." if self.platform.name == "macos"
                       else "Klavye dinleyicisi başlatılamadı.")
                self.toast(msg, "warn", 6000)
                if self.platform.name == "macos":
                    self.platform.open_privacy_settings("input")
            else:
                self.live_hook = hook
                self.live_active = True
        elif not want and self.live_active:
            self.live_hook.stop()
            self.live_hook = None
            self.live_active = False
            self.engine.reset()
        if not self.live_active:
            self._hide_suggestion()
        self.act_live.blockSignals(True)
        self.act_live.setChecked(self.live_active)
        self.act_live.blockSignals(False)
        if self.panel:
            self.panel.update_status()
        self.refresh_mouse_watcher()

    # ---- canlı öneri kartı
    def _live_checker(self, line: str):
        from . import turkish
        return turkish.check_text(line, use_system=True)

    def _live_reset(self):
        self.engine.reset()
        self._hide_suggestion()

    def _live_backspace(self):
        self.engine.backspace()
        self._update_suggestion()

    def _suggest_hotkey_text(self) -> str:
        return "Meta+Space" if self.platform.name == "macos" else "Ctrl+Space"

    def _update_suggestion(self):
        issues = self.engine.issues if self.live_active else []
        if not issues:
            self._hide_suggestion()
            return
        from .ui.spell_ui import SuggestionCard
        if self.suggestion_card is None:
            self.suggestion_card = SuggestionCard(hotkey_label(self._suggest_hotkey_text()))
            self.suggestion_card.fix_requested.connect(self._apply_suggestion)
            self.suggestion_card.ignore_requested.connect(self._ignore_suggestion)
            self.suggestion_card.dismissed.connect(self._suggestion_hidden)
        rect = self.platform.caret_rect()
        anchor = rect.bottomLeft() if rect is not None else QCursor.pos() + QPoint(0, 18)
        self.suggestion_card.show_for(issues, self.engine.line, anchor)
        if not self._suggest_hotkey_on:
            hk = parse_hotkey(self._suggest_hotkey_text())
            self._suggest_hotkey_on = bool(hk and self.platform.register_hotkey(
                SUGGEST_HOTKEY_ID, hk, lambda: self._apply_suggestion(None, None)))

    def _hide_suggestion(self):
        if self.suggestion_card is not None and self.suggestion_card.isVisible():
            self.suggestion_card.hide()
        else:
            self._suggestion_hidden()

    def _suggestion_hidden(self):
        if self._suggest_hotkey_on:
            self.platform.unregister_hotkey(SUGGEST_HOTKEY_ID)
            self._suggest_hotkey_on = False

    def _apply_suggestion(self, issues, suggestion):
        """Kelimeyi yerinde düzeltir (geri silip yeniden yazar; pano kullanılmaz)."""
        if not self.live_hook or not self.engine.issues:
            self._hide_suggestion()
            return
        rep = self.engine.fix(issues, suggestion)
        if rep is None:
            return

        def type_it():
            self.live_hook.type_replacement(rep.backspaces, rep.text)
            self._update_suggestion()

        self._when_modifiers_released(type_it, 30)

    def _ignore_suggestion(self, issue):
        self.engine.ignore(issue)
        self._update_suggestion()

    def _live_char(self, ch: str):
        now = time.monotonic()
        if now - self._last_key > 60:
            self.engine.reset()
            self._hide_suggestion()
        self._last_key = now
        app_name = self.platform.frontmost_app_name()
        if app_name != self._live_app:
            self._live_app = app_name
            self.engine.reset()
            self._live_excluded = app_matches(app_name, self._excluded) or app_name == APP_NAME
        if self._live_excluded or QApplication.activeWindow() is not None:
            self.engine.reset()
            return
        # Parola alanında ya da (isteğe bağlı) tarayıcıda hiçbir şey yapma
        if self.platform.focused_is_password() or (
                self.settings.live_skip_browsers and app_matches(app_name, self._browsers)):
            self.engine.reset()
            return
        self._last_expansion = None
        rep = self.engine.feed(ch)
        if rep and self.live_hook:
            snip = self._snippet_by_abbr.get(self._last_expansion) if self._last_expansion else None
            if snip is not None and (snip.html or snip.formats or len(rep.text) > 200 or "\n" in rep.text
                                     or actions.find_fields(snip.text)):
                # Biçimli, uzun ya da doldurmalı hazır metin: tuş tuş yazmak yerine kısaltmayı silip yapıştır
                self.live_hook.type_replacement(rep.backspaces, "")
                QTimer.singleShot(80, lambda: self.paste_snippet(snip, from_live=True))
            elif actions.find_fields(rep.text):
                # Doldurmalı alanı olan hazır metin: kısaltmayı sil, alanları sor, sonra yapıştır.
                self.live_hook.type_replacement(rep.backspaces, "")
                text = rep.text
                QTimer.singleShot(80, lambda: self.paste_with_fields(text, from_live=True))
            else:
                self.live_hook.type_replacement(rep.backspaces, rep.text)
        if ch in DELIMITERS or ch == "\n":
            self._update_suggestion()

    # ================================================================ seçim balonu ve yazım denetimi
    def refresh_mouse_watcher(self):
        """Seçim balonu (ve 5. aşamadaki teker menüsü) için fare izleyicisini açar/kapatır."""
        want = self.settings.selection_bubble_enabled or self.settings.middle_click_menu_enabled
        if want and self.mouse_watcher is None:
            w = self.platform.create_mouse_watcher(self._on_selection_gesture, self._on_middle_double)
            if w is not None and w.start():
                self.mouse_watcher = w
        elif not want and self.mouse_watcher is not None:
            self.mouse_watcher.stop()
            self.mouse_watcher = None

    def _on_selection_gesture(self, pos):
        if not self.settings.selection_bubble_enabled or QApplication.activeWindow() is not None:
            return
        app_name = self.platform.frontmost_app_name()
        if app_matches(app_name, normalize_apps(self.settings.excluded_apps)) or self.platform.focused_is_password():
            return
        from .ui.spell_ui import SelectionBubble
        if self.selection_bubble is None:
            self.selection_bubble = SelectionBubble()
            self.selection_bubble.clicked.connect(self.check_selection)
        self.selection_bubble.popup(pos)

    def check_selection(self):
        """Seçili metni kopyalayıp (pano sonra geri yüklenir) üç renkli denetim penceresinde açar."""
        self.platform.remember_foreground()

        def got(content, backup, reason=None):
            if reason == "permission":
                self._permission_toast()
                return
            if reason == "concealed":
                self._restore_clipboard(backup)
                self.toast("Parola yöneticisinden gelen içerik işlenmez", "warn")
                return
            if content is None or content.kind in (KIND_IMAGE, KIND_FILES) or not content.text.strip():
                self._restore_clipboard(backup)
                self.toast("Önce bir metin seç", "warn")
                return
            self._restore_clipboard(backup)
            self.open_spell_check(content.text, backup)

        self.copy_selection(got)

    def open_spell_check(self, text: str, backup=None):
        from . import turkish
        from .ui.spell_ui import SpellCheckDialog
        issues = turkish.check_text(text, use_system=True)
        self._activate_self()
        dlg = SpellCheckDialog(text, issues)
        dlg.setWindowIcon(icons.app_icon())
        dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.platform.activate_window(dlg)
        if not dlg.exec():
            self.platform.restore_foreground()
            return
        fixed = dlg.fixed_text()
        if dlg.copy_only:
            self.copy_content(ClipContent(kind=KIND_TEXT, text=fixed))
            self.platform.restore_foreground()
            self.toast("Düzeltilmiş metin kopyalandı")
            return
        # Seçim hâlâ duruyor: düzeltilmiş metni üstüne yapıştır, sonra önceki panoyu geri yükle
        self.paste_content(ClipContent(kind=KIND_TEXT, text=fixed), refocus=True, backup=backup, restore=True)

    def _on_middle_double(self, pos):
        """Fare tekerine çift tık: ekran görüntüsü ve OCR hızlı menüsü (imlecin olduğu yerde)."""
        if not self.settings.middle_click_menu_enabled:
            return
        self.capture_menu(pos)

    # ================================================================ ekran görüntüsü
    def capture_menu(self, pos=None):
        p = theme.current()
        m = QMenu()
        m.addAction(icons.icon("scan", p.accent), "Ekran görüntüsü al…  (kırp, sonra hedef seç)",
                    lambda: self.start_capture(None))
        m.addSeparator()
        m.addAction(icons.icon("copy", p.text), "Kırp → kopyala", lambda: self.start_capture("copy"))
        m.addAction(icons.icon("slots", p.text), "Kırp → ilk boş panoya", lambda: self.start_capture("slot"))
        m.addAction(icons.icon("folder", p.text), "Kırp → masaüstüne PNG", lambda: self.start_capture("desktop"))
        m.addAction(icons.icon("text", p.text), "Kırp → metni oku (OCR)", lambda: self.start_capture("ocr"))
        images = [sl for sl in self.storage.list_slots() if sl.content.kind == KIND_IMAGE]
        if images and self.platform.supports_ocr:
            sub = m.addMenu(icons.icon("slots", p.text), "Panodaki görselin metnini oku")
            for sl in images:
                sub.addAction(f"Pano {sl.number}" + (f" · {sl.label}" if sl.label else ""),
                              lambda path=sl.content.image_path: self.ocr_stored_image(path))
        self._capture_menu_ref = m
        m.exec(pos if pos is not None else QCursor.pos())

    def start_capture(self, target: Optional[str] = None):
        """Bütün ekranlarda kırpma katmanı açar. target: copy | slot | desktop | ocr | None (sonra sor)."""
        if not self.platform.screen_capture_granted(prompt=True):
            self.toast("Ekran görüntüsü için Sistem Ayarları > Gizlilik ve Güvenlik > Ekran Kaydı'nda ClipDesk'e "
                       "izin ver.", "warn", 6000)
            self.platform.open_privacy_settings("screen")
            return
        if target == "ocr" and not self.platform.supports_ocr:
            self.toast("Bu sistemde ekrandan metin okuma desteklenmiyor", "warn")
            return

        def got(img):
            self._snip = None
            if target:
                self.capture_to(img, target)
            else:
                self._ask_capture_target(img)

        def open_snip():
            self._activate_self()
            self._snip = SnipSession(got)

        if self.panel and self.panel.isVisible():
            self.panel.hide()
            QTimer.singleShot(250, open_snip)
        else:
            open_snip()

    def _ask_capture_target(self, img):
        from .ui.capture_ui import CaptureActions
        bar = CaptureActions()
        bar.chosen.connect(lambda key: self.capture_to(img, key))
        bar.cancelled.connect(lambda: self.platform.restore_foreground())
        self._capture_bar = bar
        bar.popup(QCursor.pos())

    def capture_to(self, img, target: str):
        from .clipboard import image_to_png
        if img is None or img.isNull():
            return
        if target == "ocr":
            self._ocr_image(img)
            return
        png = image_to_png(img)        # kayıpsız, tam çözünürlük
        label = f"Görsel {img.width()}×{img.height()}"
        if target == "copy":
            mime = QMimeData()
            mime.setImageData(img)
            self.watcher.set_clipboard(mime)
            self.toast("Ekran görüntüsü kopyalandı")
        elif target == "slot":
            free = next((sl.number for sl in self.storage.list_slots() if sl.content.is_empty() and not sl.pinned), None)
            if free is None:
                self.toast("Boş pano yok; Panolar sayfasında yeni pano aç ya da başka bir hedef seç", "warn", 4000)
                return
            name = self.storage.save_image(png)
            self.storage.set_slot(free, ClipContent(kind=KIND_IMAGE, text=label, image_path=name))
            self.signals.slots_changed.emit()
            self.toast(f"Ekran görüntüsü {turkish.pano_dat(free)} kaydedildi")
        elif target == "desktop":
            path = self.save_png_to_desktop(png)
            if path:
                self.toast(f"Masaüstüne kaydedildi: {path.name}")
        self.platform.restore_foreground()

    @staticmethod
    def save_png_to_desktop(png: bytes) -> Optional[Path]:
        from PySide6.QtCore import QStandardPaths
        desk = Path(QStandardPaths.writableLocation(QStandardPaths.DesktopLocation) or Path.home() / "Desktop")
        desk.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H.%M.%S")
        path = desk / f"ClipDesk {stamp}.png"
        n = 2
        while path.exists():
            path = desk / f"ClipDesk {stamp} ({n}).png"
            n += 1
        with open(path, "xb") as fh:          # var olan bir dosyanın üzerine asla yazma
            fh.write(png)
        return path

    # ================================================================ seçili metin işlemleri
    def selection_actions(self):
        self.platform.remember_foreground()

        def got(content, backup, reason=None):
            if reason == "permission":
                self._permission_toast()
                return
            if reason == "concealed":
                self._restore_clipboard(backup)
                self.toast("Parola yöneticisinden gelen içerik işlenmez", "warn")
                return
            if content is None or content.kind in (KIND_IMAGE, KIND_FILES) or not content.text.strip():
                self._restore_clipboard(backup)
                self.toast("Önce bir metin seç", "warn")
                return
            self._selection_menu(content.text, backup)

        self.copy_selection(got)

    def _selection_menu(self, text: str, backup):
        p = theme.current()
        menu = QMenu()
        head = menu.addAction(icons.icon("text", p.faint), (text[:48] + "…") if len(text) > 48 else text)
        head.setEnabled(False)
        menu.addSeparator()
        chosen = {"done": False}

        def replace_with(func):
            def run():
                chosen["done"] = True
                self.paste_content(ClipContent(kind=KIND_TEXT, text=func(text)), backup=backup)
            return run

        def spell_check():
            chosen["done"] = True
            self._restore_clipboard(backup)
            QTimer.singleShot(0, lambda: self.open_spell_check(text, backup))

        menu.addAction(icons.icon("wand", p.accent), "Yazım denetle… (yazım · TDK · noktalama)").triggered.connect(
            spell_check)
        for aid, ic in (("fix", "check"), ("upper", None), ("lower", None), ("title", None), ("sentence", None),
                        ("trim", None), ("ascii", None)):
            a = actions.ACTIONS_BY_ID[aid]
            act = menu.addAction(icons.icon(ic or "text", p.text), a.title)
            act.triggered.connect(replace_with(a.func))

        def do_translate():
            chosen["done"] = True
            self._restore_clipboard(backup)
            if not self.can_translate() and not self.ask_translate_consent():
                self.platform.restore_foreground()
                return
            sub = ("Bu Mac'te, internete gönderilmeden çevrildi" if self.translation_mode() == "local"
                   else "Google Çeviri ile çevrildi")
            self.translate_text(text, self.settings.translate_target,
                                lambda r: self._keep(ResultDialog(self, "Çeviri", r, sub)),
                                lambda m: self.toast(m, "error", 5000))

        menu.addAction(icons.icon("translate", p.text), "Çevir…", do_translate)
        menu.addSeparator()
        slot_menu = menu.addMenu(icons.icon("slots", p.text), "Panoya kaydet")
        for sl in self.storage.list_slots():
            def save(_=False, n=sl.number):
                chosen["done"] = True
                if self.storage.get_slot(n).pinned:
                    self.toast(f"Pano {n} sabitlenmiş", "warn")
                    return
                if not self.confirm_sensitive_save(ClipContent(kind=KIND_TEXT, text=text)):
                    self._restore_clipboard(backup)
                    return
                self.storage.set_slot(n, ClipContent(kind=KIND_TEXT, text=text))
                self.signals.slots_changed.emit()
                self._restore_clipboard(backup)
                self.platform.restore_foreground()
                self.toast(f"{turkish.pano_dat(n)} kaydedildi")
            name = f"Pano {sl.number}" + (f" · {sl.label}" if sl.label else "") + (" ★" if sl.pinned else "") + \
                ("" if sl.content.is_empty() else f" — {sl.content.preview(24)}")
            slot_menu.addAction(name, save)

        def other(fn):
            def run():
                chosen["done"] = True
                self._restore_clipboard(backup)
                fn()
            return run

        menu.addAction(icons.icon("snippets", p.text), "Hazır metin olarak kaydet", other(lambda: self.save_as_snippet(text)))
        menu.addAction(icons.icon("notes", p.text), "Not olarak kaydet", other(lambda: self.new_note(body=text)))
        menu.addAction(icons.icon("tools", p.text), "Yazım Aracında aç", other(lambda: self.open_in_tools(text)))
        menu.addAction(icons.icon("search", p.text), "Web'de ara", other(
            lambda: QDesktopServices.openUrl(QUrl("https://www.google.com/search?q=" +
                                                  QUrl.toPercentEncoding(text[:300]).data().decode()))))
        self._activate_self()
        menu.exec(QCursor.pos())
        if not chosen["done"]:
            self._restore_clipboard(backup)
            self.platform.restore_foreground()

    # ================================================================ güncelleme denetimi
    REPO = "sertacsipka/clipdesk"

    def ask_update_consent(self) -> bool:
        box = QMessageBox(QMessageBox.Question, "Yeni sürümleri denetle",
                          "Açarsan ClipDesk günde bir kez GitHub'a bağlanıp son sürüm numarasını okur. Hiçbir kişisel "
                          "veri ya da pano içeriği gönderilmez; yeni sürüm kendiliğinden indirilmez, yalnızca haber verilir."
                          "\n\nAçılsın mı?")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.button(QMessageBox.Yes).setText("Aç")
        box.button(QMessageBox.No).setText("Vazgeç")
        self._activate_self()
        return box.exec() == QMessageBox.Yes

    def check_for_updates(self, manual: bool = False, force: bool = False):
        if not manual:
            if not self.settings.update_check_enabled:
                return
            if not force and time.time() - self.settings.last_update_check < 86400:
                return
        from . import updates

        def done(info):
            self.settings.last_update_check = int(time.time())
            self.save_settings()
            latest = info["version"]
            if latest and updates.is_newer(latest, __version__):
                self._update_info = info
                self._update_tray_update_item()
                msg = (f"ClipDesk {latest} yayımlandı (sende {__version__}). Yüklemek için tepsi menüsünden "
                       f"“ClipDesk {latest} sürümünü yükle”ye tıkla.")
                self.toast(msg, "spark", 7000)
                if QSystemTrayIcon.supportsMessages() and not manual:
                    self.tray.showMessage("Yeni ClipDesk sürümü", msg, icons.app_icon(), 8000)
                if manual:
                    self.install_update()
            elif manual:
                self._update_info = None
                self._update_tray_update_item()
                self.toast(f"En son sürümü kullanıyorsun ({__version__})")

        def fail(msg):
            if manual:
                self.toast(f"Sürüm denetlenemedi: {msg}", "error", 4000)

        self.run_async(lambda: updates.release_info(self.REPO), done, fail)

    def _update_hint(self):
        """Denetim kapalıysa bir kez, odak çalmadan hatırlat (kutu açmaz)."""
        if self.quitting or self.settings.update_check_enabled or self.settings.update_hint_shown:
            return
        self.settings.update_hint_shown = True
        self.save_settings()
        msg = ("Yeni ClipDesk sürümlerinden haberin olsun ister misin? Ayarlar > “Yeni sürümleri denetle”yi "
               "açarsan günde bir kez denetlenir; tepsi menüsündeki “Güncellemeleri denetle” ile elle de bakabilirsin.")
        self.toast(msg, "spark", 9000)

    def update_action(self):
        """Tepsideki güncelleme seçeneği: yeni sürüm biliniyorsa yükle, değilse denetle."""
        if self._update_info:
            self.install_update()
        else:
            self.toast("Güncellemeler denetleniyor…", "info", 1500)
            self.check_for_updates(manual=True)

    def install_update(self):
        """Onaydan sonra yeni sürümü indirir, SHA256 ile doğrular ve kurulumu açar."""
        from . import updates
        info = self._update_info
        if not info:
            return
        name = updates.installer_name(info["assets"])
        if not name:
            QDesktopServices.openUrl(QUrl(info["url"]))
            return
        self._activate_self()
        how = ("Kurulum sihirbazı açılacak ve ClipDesk kapanacak; verilerin ve ayarların korunur."
               if self.platform.name == "windows" else
               "İndirilen disk görüntüsü açılacak ve ClipDesk kapanacak. ClipDesk'i Uygulamalar klasörüne sürükleyip "
               "eskisinin yerine koy; verilerin ve ayarların korunur.")
        box = QMessageBox(QMessageBox.Question, "ClipDesk'i güncelle",
                          f"ClipDesk {info['version']} indirilsin mi? (sende {__version__})\n\n"
                          f"Dosya ({name}) yalnızca ClipDesk'in GitHub sürüm sayfasından indirilir ve yayımlanan "
                          f"SHA256 özetiyle doğrulanır; tutmazsa açılmaz.\n\n{how}",
                          QMessageBox.Yes | QMessageBox.No)
        box.button(QMessageBox.Yes).setText("İndir ve kur")
        box.button(QMessageBox.No).setText("Sonra")
        if box.exec() != QMessageBox.Yes:
            return
        self.toast(f"ClipDesk {info['version']} indiriliyor…", "info", 4000)
        if hasattr(self, "act_update"):
            self.act_update.setEnabled(False)

        def done(path):
            if hasattr(self, "act_update"):
                self.act_update.setEnabled(True)
            self.toast("İndirildi ve doğrulandı; kurulum açılıyor", "info", 3000)
            if self.platform.name == "windows":
                os.startfile(str(path))            # noqa: S606 — doğrulanmış kendi kurulum dosyamız
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            QTimer.singleShot(1500, self.quit)

        def fail(msg):
            if hasattr(self, "act_update"):
                self.act_update.setEnabled(True)
            self.toast(f"Güncelleme indirilemedi: {msg}", "error", 6000)

        self.run_async(lambda: updates.download_installer(info, paths.temp_dir() / "update"), done, fail)

    def _update_tray_update_item(self):
        if not hasattr(self, "act_update"):
            return
        info = self._update_info
        if info:
            self.act_update.setText(f"⬆  ClipDesk {info['version']} sürümünü yükle")
            self.act_update.setToolTip("Tıkla: indir, doğrula ve kur")
            if getattr(self, "tray", None) is not None:
                self.tray.setToolTip(f"ClipDesk {__version__} · yeni sürüm hazır: {info['version']}")
        else:
            self.act_update.setText(f"Güncellemeleri denetle  (sürüm {__version__})")

    # ================================================================ çeviri
    def ask_translate_consent(self) -> bool:
        box = QMessageBox(QMessageBox.Question, "Çeviriyi aç",
                          "Çeviri için seçtiğin metin HTTPS ile Google Çeviri'ye gönderilir. ClipDesk metni saklamaz; "
                          "ancak Google'ın kendi gizlilik koşulları geçerlidir.\n\n"
                          "Kişisel veri, parola ya da gizli belge içeren metinleri çevirme.\n\nÇeviri açılsın mı?")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.button(QMessageBox.Yes).setText("Aç")
        box.button(QMessageBox.No).setText("Vazgeç")
        self._activate_self()
        if box.exec() != QMessageBox.Yes:
            return False
        self.settings.translate_enabled = True
        self.save_settings()
        self.signals.settings_changed.emit()
        return True

    def translation_mode(self) -> str:
        """local: macOS cihaz içi çeviri (ağ yok) · google: Google Çeviri (rıza gerekir)."""
        if self.settings.translate_engine == "local" and translate.local_available():
            return "local"
        return "google"

    def can_translate(self) -> bool:
        return self.translation_mode() == "local" or self.settings.translate_enabled

    def translate_text(self, text: str, target: str, on_done: Callable, on_fail: Callable):
        if self.translation_mode() == "local":
            self.run_async(lambda: translate.translate_local(text, target)[0], on_done, on_fail)
            return
        if not self.settings.translate_enabled:
            on_fail("Çeviri kapalı")
            return
        self.run_async(lambda: translate.translate(text, target)[0], on_done, on_fail)

    # ================================================================ OCR
    def start_ocr(self):
        if not self.platform.supports_ocr:
            self.toast("Bu sistemde ekrandan metin okuma desteklenmiyor", "warn")
            return
        if not self.platform.screen_capture_granted(prompt=True):
            self.toast("Ekrandan okumak için Sistem Ayarları > Gizlilik ve Güvenlik > Ekran Kaydı'nda ClipDesk'e izin ver.",
                       "warn", 6000)
            self.platform.open_privacy_settings("screen")
            return
        if self.panel and self.panel.isVisible():
            self.panel.hide()
            QTimer.singleShot(250, self._open_snip)
        else:
            self._open_snip()

    def _open_snip(self):
        self._activate_self()
        self._snip = SnipSession(self._ocr_image)

    def _ocr_image(self, img):
        self._snip = None
        path = paths.temp_dir() / f"{uuid.uuid4().hex}.png"
        img.save(str(path), "PNG")
        paths.restrict_file(path)
        self._run_ocr(path, delete_after=True)

    def ocr_stored_image(self, image_name: str):
        """Panodaki bir görselin içindeki metni okur."""
        if not self.platform.supports_ocr:
            self.toast("Bu sistemde metin okuma desteklenmiyor", "warn")
            return
        path = self.storage.image_temp_copy(image_name)   # şifresiz geçici kopya; okununca silinir
        if path is None:
            self.toast("Görsel bulunamadı", "error")
            return
        self._run_ocr(path, delete_after=True)

    def _run_ocr(self, path, delete_after: bool):
        self.toast("Metin okunuyor…", "spark", 1500)

        def cleanup():
            if not delete_after:
                return
            try:
                path.unlink()
            except OSError:
                pass

        def done(text):
            cleanup()
            text = (text or "").strip()
            if not text:
                self.toast("Seçilen alanda yazı bulunamadı", "warn")
                return
            content = ClipContent(kind=KIND_TEXT, text=text)
            self.copy_content(content)
            self.toast(f"Okunan metin kopyalandı ({len(text)} karakter)")

        def fail(msg):
            cleanup()
            self.toast(msg, "error", 4500)

        self.run_async(lambda: self.platform.ocr_image(str(path)), done, fail)

    # ================================================================ notlar
    def open_note(self, note_id: int):
        from .ui.note_window import NoteWindow
        win = self.note_windows.get(note_id)
        if win is not None:
            win.show()
            win.raise_()
            win.activateWindow()
            return
        note = self.storage.get_note(note_id)
        if note is None:
            return
        if note.archived:
            note.archived = False
        note.is_open = True
        self.storage.save_note(note)
        win = NoteWindow(self, note)
        win.closed.connect(lambda nid: self.note_windows.pop(nid, None))
        self.note_windows[note_id] = win
        self._keep_clear_of_panel(win)
        win.show()
        self.platform.activate_window(win)
        self.signals.notes_changed.emit()

    def _keep_clear_of_panel(self, win):
        """Panel her zaman üstte durduğu için, altında kalacak not penceresini panelin yanına taşı.

        (Windows'ta yeni not panelin tam altında, ekranın ortasında açılıyor ve görünmüyordu.)
        """
        if not (self.panel and self.panel.isVisible()):
            return
        pg = self.panel.frameGeometry()
        if not pg.intersects(win.frameGeometry()):
            return
        screen = QGuiApplication.screenAt(pg.center()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        w, h = win.width(), win.height()
        y = max(geo.top() + 10, min(pg.top() + 40, geo.bottom() - h - 10))
        if pg.right() + w + 12 <= geo.right():
            win.move(pg.right() + 12, y)
        elif pg.left() - w - 12 >= geo.left():
            win.move(pg.left() - w - 12, y)
        else:
            self.panel.hide()            # yan tarafta yer yok: notun önünü aç

    def new_note(self, body: str = ""):
        n = Note(id=None, body=body, title=body.strip().split("\n", 1)[0][:40] if body else "")
        self.storage.save_note(n)
        self._activate_self()
        self.open_note(n.id)
        win = self.note_windows.get(n.id)
        if win:
            (win.body if body else win.title).setFocus()

    def _check_reminders(self):
        for n in self.storage.due_reminders():
            if n.repeat:
                nxt = actions.next_occurrence(n.remind_at, n.repeat, time.time())
                self.storage.update_note(n.id, remind_at=nxt, reminded=False)
            else:
                self.storage.update_note(n.id, reminded=True)
            self.fire_alarm(n.id)
        self.signals.notes_changed.emit()

    def fire_alarm(self, note_id: int):
        """Sesli uyarı + sistem bildirimi + öne çıkan uyarı kartı (erteleme, aç, tamamlandı)."""
        from .ui.alarm_card import AlarmCard
        n = self.storage.get_note(note_id)
        if n is None:
            return
        title = n.title or n.body.strip().split("\n", 1)[0][:60] or "Hatırlatma"
        body = n.body.strip()[:140] or "Notun için hatırlatma zamanı geldi"
        try:
            self.platform.play_alert()
        except Exception:
            log.debug("Uyarı sesi çalınamadı", exc_info=True)
        if hasattr(self, "tray") and QSystemTrayIcon.supportsMessages():
            self.tray.showMessage(f"⏰ {title}", body, icons.app_icon(), 8000)
        old = self.alarm_cards.pop(note_id, None)
        if old is not None:
            old.close()
        card = AlarmCard(self, n)
        card.closed.connect(lambda nid=note_id: self.alarm_cards.pop(nid, None))
        self.alarm_cards[note_id] = card
        self._stack_alarm_cards()
        card.show()

    def _stack_alarm_cards(self):
        screen = QGuiApplication.primaryScreen().availableGeometry()
        y = screen.bottom() - 12
        for card in list(self.alarm_cards.values()):
            card.adjustSize()
            y -= card.height()
            card.move(screen.right() - card.width() - 12, max(screen.top(), y))
            y -= 8

    def snooze_note(self, note_id: int, seconds: int):
        n = self.storage.get_note(note_id)
        if n is None:
            return
        if n.repeat:
            # Tekrarlayan alarmın takvimi kaymasın: erteleme yalnız bu oturumda tutulur
            QTimer.singleShot(seconds * 1000, lambda: self.fire_alarm(note_id))
        else:
            self.storage.update_note(note_id, remind_at=time.time() + seconds, reminded=False)
            self.signals.notes_changed.emit()
        mins = seconds // 60
        self.toast(f"⏰ {mins // 60} saat sonra yeniden hatırlatılacak" if mins >= 60 and mins % 60 == 0
                   else f"⏰ {mins} dk sonra yeniden hatırlatılacak")

    def complete_note(self, note_id: int):
        n = self.storage.get_note(note_id)
        if n is None:
            return
        done = self.storage.done_column()
        if done is not None:
            self.storage.move_note(note_id, done.id, 0)
        if not n.repeat:
            self.storage.update_note(note_id, remind_at=0, reminded=False)
        card = self.alarm_cards.pop(note_id, None)
        if card is not None:
            card.close()
        self.signals.notes_changed.emit()
        self.toast("✓ Tamamlandı")

    def update_note(self, note_id: int, **fields):
        self.storage.update_note(note_id, **fields)
        self.signals.notes_changed.emit()

    def move_note(self, note_id: int, column_id: int, index: int = -1):
        self.storage.move_note(note_id, column_id, index)
        self.signals.notes_changed.emit()

    def edit_note(self, note_id: Optional[int], column_id: int = 0, parent=None):
        """Kart düzenleme penceresi; note_id None ise yeni not (verilen sütuna)."""
        from .ui.note_dialogs import NoteEditDialog
        note = self.storage.get_note(note_id) if note_id else Note(id=None, column_id=column_id)
        if note is None:
            return
        cats = {n.category for n in self.storage.list_notes() if n.category}
        dlg = NoteEditDialog(note, cats, parent, new=note_id is None)
        if not dlg.exec():
            return
        n = dlg.apply()
        if not (n.title.strip() or n.body.strip()) and note_id is None:
            self.toast("Boş not eklenmedi", "warn")
            return
        if note_id is None:
            self.storage.save_note(n)
        else:
            self.storage.update_note(n.id, title=n.title, body=n.body, color=n.color, priority=n.priority,
                                     category=n.category, tags=n.tags, remind_at=n.remind_at, repeat=n.repeat,
                                     reminded=n.reminded)
        self.signals.notes_changed.emit()
        if dlg.popout:
            self.open_note(n.id)

    def set_note_alarm(self, note_id: int, parent=None):
        from .ui.note_dialogs import ReminderPicker
        n = self.storage.get_note(note_id)
        if n is None:
            return
        d = ReminderPicker(n.remind_at, parent, n.repeat)
        if d.exec():
            self.storage.update_note(note_id, remind_at=d.value(),
                                     repeat="" if d.remove else d.repeat.currentData(), reminded=False)
            self.signals.notes_changed.emit()
            if not d.remove:
                self.toast("Alarm kuruldu")

    # ---- takvim
    def open_note_in_panel(self, note_id: int):
        """Notu Notlar ekranındaki düzenleme alanında açar."""
        self.show_panel("notes")
        self.panel.pages["notes"].edit_in_app(note_id)

    def show_calendar(self):
        from .ui.calendar_window import CalendarWindow
        if self.calendar_window is None:
            self.calendar_window = CalendarWindow(self)
            self.calendar_window.setWindowIcon(icons.app_icon())
            geo = QGuiApplication.primaryScreen().availableGeometry()
            w = self.calendar_window
            w.move(geo.right() - w.width() - 24, geo.top() + 40)
        self.calendar_window.show()
        self.platform.activate_window(self.calendar_window)

    def calendar_menu(self, note_id: int, pos, parent=None):
        p = theme.current()
        m = QMenu(parent)
        m.addAction(icons.icon("calendar", p.text), "Outlook / Apple Takvim'e ekle (.ics)",
                    lambda: self.add_note_to_calendar(note_id, "ics"))
        m.addAction(icons.icon("external", p.text), "Google Takvim'e ekle (tarayıcıda açılır)",
                    lambda: self.add_note_to_calendar(note_id, "google"))
        self._calendar_menu_ref = m
        m.exec(pos)

    def add_note_to_calendar(self, note_id: int, target: str):
        """Tek notu takvim uygulamasına ekler. .ics varsayılan takvim uygulamasında (Outlook, Apple Takvim)
        açılır; Google için doldurulmuş etkinlik sayfası tarayıcıda açılır (kaydetmek kullanıcıya kalır)."""
        from . import calendar_export as cal
        n = self.storage.get_note(note_id)
        if n is None:
            return
        if not cal.has_date(n):
            self.toast("Önce nota bir tarih ya da hatırlatıcı ver", "warn")
            return
        if target == "google":
            QDesktopServices.openUrl(QUrl(cal.google_url(n)))
            self.toast("Google Takvim açıldı; etkinliği orada kaydet")
            return
        path = paths.temp_dir() / f"ClipDesk-not-{n.id}.ics"
        path.write_text(cal.to_ics([n]), encoding="utf-8")
        paths.restrict_file(path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        self.toast("Takvim uygulamasında açıldı; eklemek için onayla")

    def export_calendar_ics(self, parent=None):
        from PySide6.QtWidgets import QFileDialog
        from . import calendar_export as cal
        notes = [n for n in self.storage.list_notes() if cal.has_date(n)]
        if not notes:
            self.toast("Tarihli ya da hatırlatıcılı not yok", "warn")
            return
        with self.file_dialog():
            path, _ = QFileDialog.getSaveFileName(parent, "Notları takvime aktar",
                                                  str(Path.home() / "ClipDesk-notlar.ics"), "Takvim (*.ics)")
        if not path:
            return
        Path(path).write_text(cal.to_ics(notes), encoding="utf-8")
        paths.restrict_file(Path(path))
        self.toast(f"{len(notes)} not takvim dosyasına aktarıldı. Outlook / Apple Takvim'de aç ya da "
                   "Google Takvim > Ayarlar > İçe aktar ile ekle.", "info", 6000)

    # ---- masaüstü notlarını düzenleme
    def _open_note_windows(self):
        return [w for w in self.note_windows.values() if w.isVisible()]

    def cascade_notes(self):
        wins = self._open_note_windows()
        if not wins:
            self.toast("Masaüstünde açık not yok")
            return
        geo = QGuiApplication.primaryScreen().availableGeometry()
        x, y = geo.left() + 40, geo.top() + 40
        for w in wins:
            w.set_shaded(False)
            if y + w.height() > geo.bottom():
                x, y = x + 60, geo.top() + 40
            w.move(x, y)
            w.raise_()
            w.save()
            x, y = x + 32, y + 32

    def tile_notes_right(self):
        wins = self._open_note_windows()
        if not wins:
            self.toast("Masaüstünde açık not yok")
            return
        geo = QGuiApplication.primaryScreen().availableGeometry()
        total = sum(w.height() for w in wins) + 8 * len(wins)
        shade = total > geo.height()                  # sığmıyorsa tek satıra katla
        y = geo.top() + 8
        for w in wins:
            w.set_shaded(shade)
            w.move(geo.right() - w.width() - 8, y)
            w.raise_()
            w.save()
            y += w.height() + 4

    def collect_notes(self):
        wins = self._open_note_windows()
        for w in wins:
            w.close()
        self.signals.notes_changed.emit()
        if wins:
            self.toast(f"{len(wins)} masaüstü notu tahtaya toplandı")

    # ================================================================ panel
    def show_panel(self, page: Optional[str] = None):
        from .ui.panel import Panel
        if self.panel is None:
            self.panel = Panel(self)
            self.panel.setWindowIcon(icons.app_icon())
        if not self.panel.isVisible():
            self.platform.remember_foreground()
        if self.main_bubble is not None:
            self.main_bubble.hide()
        if page == "notes" and self.notes_bubble is not None:
            self.notes_bubble.hide()
        self._activate_self()
        self.panel.open_centered(page)
        self._guard_topmost()

    def toggle_panel(self):
        """Kısayol: panel açıksa küçült (baloncuk/tepsi), değilse geri aç."""
        p = self.panel
        if p and p.isVisible() and (p.isActiveWindow() or self.settings.panel_on_top):
            self.minimize_panel()
        else:
            self.show_panel()

    # ================================================================ küçültme: baloncuklar ve tepsi
    def minimize_panel(self):
        if self.panel and self.panel.isVisible():
            self.panel.hide_panel()
        if self.settings.bubble_enabled:
            self._main_bubble().show()
        else:
            self.toast(f"{APP_NAME} sistem tepsisinde · {hotkey_label(self.settings.hotkeys.get('panel', ''))} ile aç")

    def _main_bubble(self):
        from .ui.bubble import Bubble
        if self.main_bubble is None:
            b = Bubble(icons.app_icon(), theme.current().accent, f"{APP_NAME} · tıkla: aç · ✕: tepsiye indir",
                       f"{APP_NAME} baloncuğu")
            b.activated.connect(lambda: self.show_panel())
            b.dismissed.connect(self._main_bubble_dismissed)
            b.moved.connect(lambda x, y: self._save_bubble_pos("bubble", x, y))
            b.menu_requested.connect(lambda pos: self._bubble_menu(pos, notes=False))
            b.place(self.settings.bubble_x, self.settings.bubble_y)
            self.main_bubble = b
        return self.main_bubble

    def _main_bubble_dismissed(self):
        self.main_bubble.hide()
        self.toast(f"{APP_NAME} sistem tepsisine (gizli simgeler) indi")

    def minimize_notes(self):
        """Notlar modülünü ayrı baloncuğa (alarm/not sayaçlı) küçültür."""
        if self.panel and self.panel.isVisible():
            self.panel.hide_panel()
        if self.notes_tray is not None:
            self.notes_tray.hide()
        b = self._notes_bubble()
        self._update_notes_badge()
        b.show()

    def _notes_bubble(self):
        from .ui.bubble import Bubble
        if self.notes_bubble is None:
            b = Bubble(icons.icon("notes", "#FFFFFF", 28), "#2F9E44", "Notlar · tıkla: aç · ✕: tepsiye indir",
                       "Notlar baloncuğu")
            b.activated.connect(lambda: self.show_panel("notes"))
            b.dismissed.connect(self._notes_to_tray)
            b.moved.connect(lambda x, y: self._save_bubble_pos("notes_bubble", x, y))
            b.menu_requested.connect(lambda pos: self._bubble_menu(pos, notes=True))
            b.place(self.settings.notes_bubble_x, self.settings.notes_bubble_y, default_corner="below")
            self.notes_bubble = b
            self.signals.notes_changed.connect(self._update_notes_badge)
        return self.notes_bubble

    def _notes_to_tray(self):
        """Notlar baloncuğunu gizleyip tepside ayrı, yeşil 'Notlar' simgesi gösterir."""
        if self.notes_bubble is not None:
            self.notes_bubble.hide()
        if self.notes_tray is None:
            p = theme.current()
            t = QSystemTrayIcon(icons.notes_tray_icon(), self)
            m = QMenu()
            m.addAction(icons.icon("notes", p.text), "Notları aç", lambda: self.show_panel("notes"))
            m.addAction(icons.icon("plus", p.text), "Yeni not", lambda: self.new_note())
            m.addAction("Baloncuk olarak göster", self.minimize_notes)
            m.addSeparator()
            m.addAction("Notlar simgesini gizle", lambda: self.notes_tray.hide())
            t.setContextMenu(m)
            self._notes_tray_menu = m
            t.activated.connect(lambda r: self.show_panel("notes")
                                if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
            self.notes_tray = t
            self.signals.notes_changed.connect(self._update_notes_badge)
        self._update_notes_badge()
        self.notes_tray.show()

    def _update_notes_badge(self):
        notes = self.storage.list_notes()
        done = self.storage.done_column()
        alarms = sum(1 for n in notes if n.remind_at and not n.reminded)
        active = sum(1 for n in notes if not done or n.column_id != done.id)
        badge = f"⏰{alarms}" if alarms else (str(active) if active else "")
        if self.notes_bubble is not None:
            self.notes_bubble.set_badge(badge)
            self.notes_bubble.setToolTip(f"Notlar · {active} etkin not, {alarms} alarm · tıkla: aç · ✕: tepsiye indir")
        if self.notes_tray is not None:
            self.notes_tray.setToolTip(f"ClipDesk Notlar · {active} etkin not, {alarms} alarm")

    def _bubble_menu(self, pos, notes: bool):
        p = theme.current()
        m = QMenu()
        if notes:
            m.addAction(icons.icon("notes", p.text), "Notları aç", lambda: self.show_panel("notes"))
            m.addAction(icons.icon("plus", p.text), "Yeni not", lambda: self.new_note())
            m.addAction("Tepsiye indir", self._notes_to_tray)
        else:
            m.addAction(icons.icon("slots", p.text), "Paneli aç", lambda: self.show_panel())
            m.addAction(icons.icon("notes", p.text), "Notlar baloncuğu", self.minimize_notes)
            m.addAction("Tepsiye indir", self._main_bubble_dismissed)
        self._bubble_menu_ref = m
        m.exec(pos)

    def _save_bubble_pos(self, key: str, x: int, y: int):
        setattr(self.settings, f"{key}_x", x)
        setattr(self.settings, f"{key}_y", y)
        self.save_settings()

    # ================================================================ her zaman üstte
    def set_panel_on_top(self, on: bool):
        self.settings.panel_on_top = on
        self.save_settings()
        if self.panel is not None:
            self._topmost_suspended = False
            self.platform.set_topmost(self.panel, on)
            self.panel.update_pin()
            t = getattr(self.panel.pages.get("settings"), "t_on_top", None)
            if t is not None and t.isChecked() != on:
                t.blockSignals(True)
                t.setChecked(on)
                t.blockSignals(False)
        self._guard_topmost()

    def _guard_topmost(self):
        """Windows: panel üstteyken bir sistem/izin penceresi (Ayarlar, kimlik bilgisi, dosya iletişim kutusu…)
        öne gelince 'her zaman üstte'yi geçici bırak; pencere gidince geri al."""
        if self.platform.name != "windows":
            return
        if self._topmost_timer is None:
            self._topmost_timer = QTimer(self, interval=500, timeout=self._topmost_tick)
        if self.settings.panel_on_top and self.panel is not None and self.panel.isVisible():
            self._topmost_timer.start()
        else:
            self._topmost_timer.stop()
            self._topmost_suspended = False

    def _topmost_tick(self):
        if not (self.panel and self.panel.isVisible() and self.settings.panel_on_top):
            self._topmost_timer.stop()
            self._topmost_suspended = False
            return
        prompt = self.platform.foreground_is_system_prompt()
        if prompt and not self._topmost_suspended:
            self._topmost_suspended = True
            self.platform.set_topmost(self.panel, False)
            for w in self.note_windows.values():
                if w.isVisible() and w.note.on_top:
                    self.platform.set_topmost(w, False)
        elif not prompt and self._topmost_suspended:
            self._topmost_suspended = False
            self.platform.set_topmost(self.panel, True)
            for w in self.note_windows.values():
                if w.isVisible() and w.note.on_top:
                    self.platform.set_topmost(w, True)

    def save_as_snippet(self, content):
        """content: düz metin ya da (biçimi korunacak) ClipContent."""
        self.show_panel("snippets")
        self.panel.pages["snippets"].prefill(content)

    def open_in_tools(self, text: str):
        self.show_panel("tools")
        self.panel.pages["tools"].set_text(text)

    def open_data_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.data_dir())))

    def request_permission(self, kind: str):
        pf = self.platform
        if kind == "accessibility":
            pf.accessibility_granted(prompt=True)
        elif kind == "input":
            pf.input_monitoring_granted(prompt=True)
        elif kind == "screen":
            pf.screen_capture_granted(prompt=True)
        pf.open_privacy_settings(kind)

    # ================================================================ kısayollar
    def reload_hotkeys(self) -> List[str]:
        self.platform.unregister_all()
        self._suggest_hotkey_on = False
        if not self.platform.supports_hotkeys:
            return []
        handlers = {"panel": self.toggle_panel, "selection_actions": self.selection_actions,
                    "ocr": self.start_ocr, "screenshot": lambda: self.start_capture(None), "new_note": self.new_note,
                    "paste_plain": self.paste_plain_clipboard}
        for i in range(1, 10):
            handlers[f"slot_paste_{i}"] = (lambda d=i: self.paste_slot_hotkey(d))
            handlers[f"slot_save_{i}"] = (lambda d=i: self.save_slot_hotkey(d))
        failed = []
        for hid, (name, cb) in enumerate(handlers.items(), start=1):
            text = self.settings.hotkeys.get(name, "")
            if not text:
                continue
            hk = parse_hotkey(text)
            if hk is None or not self.platform.register_hotkey(hid, hk, cb):
                failed.append(hotkey_label(text))
        if hasattr(self, "tray"):
            self._update_tray_labels()
        return failed

    # ================================================================ tepsi
    def _build_tray(self):
        p = theme.current()
        is_mac = self.platform.name == "macos"
        self.tray = QSystemTrayIcon(icons.tray_icon(mac_template=is_mac, dark_menu_bar=p.dark), self)
        self.tray.setToolTip(f"{APP_NAME} {__version__}")
        m = QMenu()
        self.act_panel = m.addAction(icons.icon("slots", p.text), "Paneli aç", self.show_panel)
        self.act_note = m.addAction(icons.icon("notes", p.text), "Yeni not", lambda: self.new_note())
        m.addAction(icons.icon("calendar", p.text), "Not takvimi", self.show_calendar)
        self.act_ocr = m.addAction(icons.icon("scan", p.text), "Ekrandan metin oku", self.start_ocr)
        self.act_shot = m.addAction(icons.icon("copy", p.text), "Ekran görüntüsü al…", lambda: self.start_capture(None))
        m.addSeparator()
        self.act_live = m.addAction(icons.icon("wand", p.text), "Canlı yazım")
        self.act_live.setCheckable(True)
        self.act_live.setEnabled(self.platform.supports_live_typing)
        self.act_live.toggled.connect(self._tray_live_toggled)
        m.addSeparator()
        m.addAction(icons.icon("settings", p.text), "Ayarlar", lambda: self.show_panel("settings"))
        self.act_update = m.addAction(icons.icon("spark", p.text), "", self.update_action)
        self._update_tray_update_item()
        m.addAction(icons.icon("power", p.text), f"{APP_NAME}'ten çık", self.quit)
        self.tray_menu = m
        self.tray.setContextMenu(m)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _update_tray_labels(self):
        hk = self.settings.hotkeys
        self.act_panel.setText(f"Paneli aç\t{hotkey_label(hk.get('panel', ''))}")
        self.act_note.setText(f"Yeni not\t{hotkey_label(hk.get('new_note', ''))}")
        self.act_ocr.setText(f"Ekrandan metin oku\t{hotkey_label(hk.get('ocr', ''))}")
        self.act_shot.setText(f"Ekran görüntüsü al…\t{hotkey_label(hk.get('screenshot', ''))}")

    def _tray_live_toggled(self, on: bool):
        if not self.set_live_typing(on):
            self.act_live.blockSignals(True)
            self.act_live.setChecked(self.live_active)
            self.act_live.blockSignals(False)

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) and self.platform.name != "macos":
            self.toggle_panel()

    # ================================================================ bakım ve çıkış
    def _maintenance(self):
        self.storage.cleanup_orphan_images()
        for f in list(paths.temp_dir().glob("*.png")) + list(paths.temp_dir().glob("*.ics")):
            try:
                if time.time() - f.stat().st_mtime > 600:
                    f.unlink()
            except OSError:
                pass

    def quit(self):
        self.shutdown()
        self.app.quit()

    def shutdown(self):
        """Çıkış temizliği. Menüden çıkışta, ⌘Q'da, oturum kapanırken ve bilgisayar kapanırken çalışır."""
        if getattr(self, "_shut_down", False):
            return
        self._shut_down = True
        self.quitting = True
        try:
            self.app.focusWindowChanged.disconnect(self._on_focus_window)
        except (RuntimeError, TypeError):
            pass
        try:
            for w in list(self.note_windows.values()):
                w.close()
            if self.live_hook:
                self.live_hook.stop()
            if self.mouse_watcher is not None:
                self.mouse_watcher.stop()
            self.platform.unregister_all()
        except Exception:
            log.exception("Çıkış temizliği tamamlanamadı")
        finally:
            self.storage.close()
            self.tray.hide()

    # ================================================================ not silme
    def delete_note(self, note_id: int, parent=None) -> bool:
        box = QMessageBox(QMessageBox.Warning, "Notu sil", "Bu not kalıcı olarak silinsin mi? Geri alınamaz.",
                          QMessageBox.Yes | QMessageBox.No, parent)
        box.button(QMessageBox.Yes).setText("Sil")
        box.button(QMessageBox.No).setText("Vazgeç")
        if box.exec() != QMessageBox.Yes:
            return False
        win = self.note_windows.pop(note_id, None)
        if win is not None:
            win.deleted = True
            win.close()
        card = self.alarm_cards.pop(note_id, None)
        if card is not None:
            card.close()
        self.storage.delete_note(note_id)
        self.signals.notes_changed.emit()
        self.toast("Not silindi")
        return True

    def set_note_archived(self, note_id: int, archived: bool):
        note = self.storage.get_note(note_id)
        if note is None:
            return
        win = self.note_windows.get(note_id)
        if archived and win is not None:
            win.archive()
            return
        self.storage.update_note(note_id, archived=archived, is_open=False if archived else note.is_open)
        self.signals.notes_changed.emit()
        self.toast("Not arşivlendi" if archived else "Not arşivden çıkarıldı")


SMOKE_FLAG = "--smoke-test"


def _smoke_write(text: str) -> None:
    out = os.environ.get("CLIPDESK_SMOKE_OUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def run(argv) -> int:
    smoke = SMOKE_FLAG in argv
    if smoke:
        # Paket duman testi (CI): uygulama gerçekten açılıyor, panel sayfaları kuruluyor mu?
        # Çıktı CLIPDESK_SMOKE_OUT dosyasına yazılır (Windows paketinde konsol yok).
        try:
            return _run(argv, smoke=True)
        except BaseException as exc:   # noqa: BLE001 — hata iletisi pencere açmasın, dosyaya yazılsın
            import traceback
            _smoke_write("SMOKE FAIL\n" + "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
            return 1
    return _run(argv)


def _run(argv, smoke: bool = False) -> int:
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icons.app_icon())
    app.setFont(theme.base_font())

    # tek kopya: ikinci açılış ilk kopyanın panelini açar
    key = instance_key() + ("-smoke" if smoke else "")
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return 0
    QLocalServer.removeServer(key)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(key)

    if smoke:
        st = Settings.load()
        st.show_welcome = False
        st.save()
    ctl = Controller(app)
    ctl.server = server
    if smoke:
        errors = []
        prev_hook = sys.excepthook

        def hook(exc_type, exc, tb):
            import traceback
            errors.append("".join(traceback.format_exception(exc_type, exc, tb)))
            prev_hook(exc_type, exc, tb)

        sys.excepthook = hook
        from .ui.panel import PAGES
        steps = [(lambda k=k: ctl.show_panel(k)) for k, _t, _c in PAGES]

        def finish():
            if errors:
                _smoke_write("SMOKE FAIL\n" + "\n".join(errors))
                app.exit(2)
            else:
                _smoke_write(f"SMOKE OK {__version__} {ctl.platform.name}")
                ctl.quit()

        for i, step in enumerate(steps):
            QTimer.singleShot(1500 + i * 400, step)
        QTimer.singleShot(1500 + len(steps) * 400 + 1500, finish)
    elif not ctl.settings.show_welcome and "--background" not in argv:
        # Elle açıldıysa paneli göster; açılışta otomatik başlatmada (--background) sessiz kal.
        QTimer.singleShot(300, ctl.show_panel)

    def on_conn():
        conn = server.nextPendingConnection()
        if conn is None:
            return
        conn.waitForReadyRead(300)
        if bytes(conn.read(16)) == b"show":
            ctl.show_panel()
        conn.disconnectFromServer()

    server.newConnection.connect(on_conn)
    app.aboutToQuit.connect(lambda: server.close())
    app.aboutToQuit.connect(ctl.shutdown)                      # ⌘Q, oturum kapanışı
    return app.exec()
