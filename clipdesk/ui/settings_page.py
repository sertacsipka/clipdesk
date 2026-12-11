"""Ayarlar sayfası."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QComboBox, QKeySequenceEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSpinBox, QWidget)

from .. import __version__
from ..platform import hotkey_label, parse_hotkey
from ..settings import IS_MAC, LANGUAGES
from . import icons, theme
from .widgets import Card, IconLabel, Toggle, hbox, label, vbox

MAIN_HOTKEYS = [
    ("panel", "Paneli aç", "Geçmiş, yuvalar ve notların olduğu bu pencere"),
    ("selection_actions", "Seçili metin işlemleri", "Seçili metni düzelt, çevir, dönüştür ya da yuvaya kaydet"),
    ("ocr", "Ekrandan metin oku", "Ekranın bir bölümünü seç; içindeki yazı panoya gelir"),
    ("screenshot", "Ekran görüntüsü al", "Kırp; panoya, ilk boş yuvaya, masaüstüne PNG ya da metin olarak al"),
    ("new_note", "Yeni not", "Masaüstünde yeni bir yapışkan not açar"),
    ("paste_plain", "Düz metin olarak yapıştır", "Panodakini biçimsiz, yalnızca metin olarak yapıştırır"),
    ("paste_next", "Sıradakini yapıştır", "Geçmişte seçip “Sırayla yapıştır” dediğin öğeleri tek tek yapıştırır"),
]
SLOT_MODIFIERS_MAC = ["Meta+Alt", "Meta+Shift", "Ctrl+Meta", "Ctrl+Alt"]
SLOT_MODIFIERS_WIN = ["Alt", "Alt+Shift", "Ctrl+Shift", "Ctrl+Alt+Shift"]


def _mods_of(hk: str) -> str:
    return hk.rsplit("+", 1)[0] if "+" in hk else ""


class SettingsPage(QWidget):
    title = "Ayarlar"
    hint = "Gizlilik, kısayollar ve görünüm"

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        s = ctl.settings
        p = theme.current()
        body = QWidget()
        lay = vbox(spacing=14, margins=(0, 0, 8, 12))
        body.setLayout(lay)

        # ---------------------------------------------------------- görünüm
        self.theme = QComboBox()
        for key, name in (("system", "Sistemle aynı"), ("light", "Açık"), ("dark", "Koyu")):
            self.theme.addItem(name, key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(s.theme)))
        self.theme.currentIndexChanged.connect(self._theme_changed)
        lay.addWidget(self._section("palette", "Görünüm", [
            self._row("Tema", "Açık, koyu ya da sistem ayarına göre", self.theme)]))

        # ---------------------------------------------------------- geçmiş
        self.t_history = Toggle(s.history_enabled)
        self.t_history.toggled.connect(lambda v: self._set("history_enabled", v))
        self.sp_max = self._spin(50, 5000, s.history_max_items, 50, "history_max_items", " kayıt")
        self.sp_days = self._spin(0, 3650, s.history_retention_days, 1, "history_retention_days", " gün")
        self.sp_days.setSpecialValueText("Süresiz")
        self.t_sensitive = Toggle(s.skip_sensitive)
        self.t_sensitive.toggled.connect(lambda v: self._set("skip_sensitive", v))
        self.t_clear_exit = Toggle(s.clear_history_on_exit)
        self.t_clear_exit.toggled.connect(lambda v: self._set("clear_history_on_exit", v))
        self.t_restore = Toggle(s.restore_clipboard_after_paste)
        self.t_restore.toggled.connect(lambda v: self._set("restore_clipboard_after_paste", v))
        self.sp_img = self._spin(1, 50, s.max_image_mb, 1, "max_image_mb", " MB")
        self.t_clean = Toggle(s.clean_tracking_urls)
        self.t_clean.toggled.connect(lambda v: self._set("clean_tracking_urls", v))
        self.sp_clear = self._spin(0, 600, s.clear_sensitive_seconds, 15, "clear_sensitive_seconds", " sn")
        self.sp_clear.setSpecialValueText("Kapalı")
        self.t_ocr_index = Toggle(s.ocr_index_images)
        self.t_ocr_index.setEnabled(ctl.platform.supports_ocr)
        self.t_ocr_index.toggled.connect(lambda v: self._set("ocr_index_images", v))
        btn_clear = QPushButton(icons.icon("trash", p.danger), "  Geçmişi temizle")
        btn_clear.setObjectName("Danger")
        btn_clear.clicked.connect(self._clear_history)
        self.hist_excluded = QPlainTextEdit("\n".join(s.history_excluded_apps))
        self.hist_excluded.setFixedHeight(90)
        btn_hist_ex = QPushButton("Listeyi kaydet")
        btn_hist_ex.clicked.connect(self._save_hist_excluded)
        lay.addWidget(self._section("history", "Pano geçmişi", [
            self._row("Geçmişi kaydet", "Kapalıyken kopyaladıkların hiç kaydedilmez", self.t_history),
            self._row("En fazla", "Sabitlenenler bu sayıya dahil değildir", self.sp_max),
            self._row("Saklama süresi", "Bu süreden eski kayıtlar kendiliğinden silinir", self.sp_days),
            self._row("Hassas içeriği kaydetme",
                      "Parola yöneticilerinden kopyalananlar her zaman atlanır. Bu ayar ayrıca kart numarası, IBAN, "
                      "T.C. kimlik no ve erişim anahtarı içerenleri de atlar.", self.t_sensitive),
            self._row("Çıkışta geçmişi temizle", "Sabitlenenler ve yuvalar korunur", self.t_clear_exit),
            self._row("Yapıştırdıktan sonra panoyu geri yükle", "Yuva ya da geçmişten yapıştırınca önceki pano içeriği geri gelir",
                      self.t_restore),
            self._row("En büyük görsel", "Bundan büyük görseller geçmişe alınmaz", self.sp_img),
            self._row("Bağlantılardan izleme parametrelerini temizle",
                      "Kopyaladığın bağlantıdaki utm_*, fbclid, gclid gibi takip ekleri çıkarılır; bağlantı aynı yere gider.",
                      self.t_clean),
            self._row("Hassas içeriği panodan sil",
                      "Parola yöneticisinden ya da kart/IBAN gibi hassas bir içerik kopyalanınca, bu süre sonunda pano "
                      "boşaltılır (bu arada başka bir şey kopyalarsan dokunulmaz).", self.sp_clear),
            self._row("Görsellerdeki yazıyı aramaya kat",
                      "Geçmişteki görsellerin yazısı arka planda, cihaz üzerinde okunur ve aranabilir olur.",
                      self.t_ocr_index),
            label("Bu uygulamalardan kopyalananlar geçmişe hiç yazılmaz (her satıra bir ad; adın içinde geçmesi yeter):",
                  "Muted", wrap=True),
            self.hist_excluded, hbox(btn_hist_ex, None, btn_clear, spacing=8)]))

        # ---------------------------------------------------------- kısayollar
        self.hk_edits = {}
        rows = []
        for key, title, sub in MAIN_HOTKEYS:
            ed = QKeySequenceEdit(QKeySequence.fromString(s.hotkeys.get(key, ""), QKeySequence.PortableText))
            ed.setMaximumSequenceLength(1)
            ed.setClearButtonEnabled(True)
            ed.setFixedWidth(190)
            self.hk_edits[key] = ed
            rows.append(self._row(title, sub, ed))
        mods = SLOT_MODIFIERS_MAC if IS_MAC else SLOT_MODIFIERS_WIN
        self.slot_paste_mod = self._mod_combo(mods, _mods_of(s.hotkeys.get("slot_paste_1", "")))
        self.slot_save_mod = self._mod_combo(mods, _mods_of(s.hotkeys.get("slot_save_1", "")))
        rows.append(self._row("Yuvadan yapıştır", "Seçilen tuşlar + 1…9", self.slot_paste_mod))
        rows.append(self._row("Seçili metni yuvaya kaydet", "Seçilen tuşlar + 1…9", self.slot_save_mod))
        btn_apply = QPushButton(icons.icon("check", "#FFFFFF"), "  Kısayolları uygula")
        btn_apply.setObjectName("Primary")
        btn_apply.clicked.connect(self._apply_hotkeys)
        btn_reset = QPushButton("Varsayılana dön")
        btn_reset.clicked.connect(self._reset_hotkeys)
        self.hk_status = label("", "Faint", wrap=True)
        rows.append(hbox(self.hk_status, None, btn_reset, btn_apply, spacing=8))
        lay.addWidget(self._section("keyboard", "Kısayollar", rows))

        # ---------------------------------------------------------- canlı yazım
        self.t_live = Toggle(s.live_typing_enabled)
        self.t_live.setEnabled(ctl.platform.supports_live_typing)
        self.t_live.toggled.connect(self._live_toggled)
        self.t_auto = Toggle(s.autocorrect_enabled)
        self.t_auto.toggled.connect(lambda v: self._set("autocorrect_enabled", v, live=True))
        self.t_expand = Toggle(s.snippet_expansion_enabled)
        self.t_expand.toggled.connect(lambda v: self._set("snippet_expansion_enabled", v, live=True))
        self.t_browsers = Toggle(s.live_skip_browsers)
        self.t_browsers.toggled.connect(lambda v: self._set("live_skip_browsers", v, live=True))
        self.t_suggest = Toggle(s.live_suggestions_enabled)
        self.t_suggest.toggled.connect(lambda v: self._set("live_suggestions_enabled", v, live=True))
        self.t_selbubble = Toggle(s.selection_bubble_enabled)
        self.t_selbubble.toggled.connect(self._selbubble_toggled)
        self.excluded = QPlainTextEdit("\n".join(s.excluded_apps))
        self.excluded.setFixedHeight(96)
        btn_ex = QPushButton("Listeyi kaydet")
        btn_ex.clicked.connect(self._save_excluded)
        lay.addWidget(self._section("wand", "Canlı yazım (isteğe bağlı)", [
            label("Açıkken ClipDesk yazdığın son kelimeyi bellekte tutar; boşluğa basınca sık yapılan yazım yanlışlarını "
                  "düzeltir ve hazır metin kısaltmalarını açar. Tuşlar hiçbir yere kaydedilmez, gönderilmez. "
                  + ("macOS parola alanlarında tuşları zaten iletmez; ayrıca “Girdi İzleme” izni ister."
                     if IS_MAC else "Parola alanlarını ve aşağıdaki uygulamaları atlar."),
                  "Muted", wrap=True),
            self._row("Canlı yazımı aç", "Klavye izleme izni gerektirir", self.t_live),
            self._row("Yazım yanlışlarını düzelt", "örn. herkez → herkes, şuan → şu an", self.t_auto),
            self._row("Kısaltmaları aç", "örn. /imza yazıp boşluk → e-posta imzan", self.t_expand),
            self._row("Öneri kartı", "Yazım (kırmızı), TDK kuralı (turuncu) ya da noktalama (mavi) hatası olunca imlecin "
                      "yanında odak çalmayan bir kart açılır; " + ("⌃Space" if IS_MAC else "Ctrl+Space") +
                      " ya da tıklama ile kelime yerinde düzelir. Satırdaki önceki hatalar da kartta kalır.",
                      self.t_suggest),
            self._row("Seçim balonu", "Bir uygulamada metni seçince imlecin altında küçük bir düğme belirir; "
                      "tıklayınca seçili metin denetlenir ve tek tıkla düzeltilip geri yapıştırılır. Yalnız fare "
                      "tıklamaları izlenir; metin, düğmeye basana kadar okunmaz.", self.t_selbubble),
            self._row("Tarayıcılarda çalışmasın",
                      "Windows, web sayfalarındaki parola alanlarını uygulamalara bildirmez; açık kalması önerilir. "
                      "Klasik Windows parola kutuları her zaman atlanır.", self.t_browsers),
            label("Canlı yazımın hiç çalışmayacağı uygulamalar (her satıra bir ad):", "Muted"),
            self.excluded, hbox(None, btn_ex)]))

        # ---------------------------------------------------------- çeviri
        from .. import translate as tr_mod
        self.t_translate = Toggle(s.translate_enabled)
        self.t_translate.toggled.connect(self._translate_toggled)
        self.lang = QComboBox()
        for code, name in LANGUAGES.items():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(s.translate_target)))
        self.lang.currentIndexChanged.connect(lambda _: self._set("translate_target", self.lang.currentData()))
        rows = []
        if tr_mod.local_available():
            self.engine = QComboBox()
            self.engine.addItem("Bu Mac'te (internetsiz)", "local")
            self.engine.addItem("Google Çeviri", "google")
            self.engine.setCurrentIndex(max(0, self.engine.findData(s.translate_engine)))
            self.engine.setFixedWidth(190)
            self.engine.currentIndexChanged.connect(self._engine_changed)
            rows.append(self._row("Çeviri yöntemi", "Bu Mac'te çeviri Apple'ın cihaz içi dil paketlerini kullanır; "
                                  "eksik dil paketi Sistem Ayarları > Genel > Dil ve Bölge > Çeviri Dilleri'nden indirilir.",
                                  self.engine))
        rows.append(self._row("Google Çeviri'yi kullanmaya izin ver",
                              "Açıksa çevirdiğin metin HTTPS ile Google'a gönderilir. ClipDesk'in internete çıktığı tek yer.",
                              self.t_translate))
        rows.append(self._row("Varsayılan hedef dil", "", self.lang))
        lay.addWidget(self._section("translate", "Çeviri", rows))

        # ---------------------------------------------------------- izinler (macOS)
        if IS_MAC:
            self.perm_rows = {}
            rows = []
            for key, title, sub in (("accessibility", "Erişilebilirlik", "Otomatik yapıştırma ve seçili metni kopyalama için"),
                                    ("input", "Girdi İzleme", "Yalnızca canlı yazım için"),
                                    ("screen", "Ekran Kaydı", "Yalnızca ekrandan metin okuma için")):
                chip = label("", "Chip")
                btn = QPushButton("Ayarları aç")
                btn.clicked.connect(lambda _=False, k=key: self.ctl.request_permission(k))
                self.perm_rows[key] = chip
                rows.append(self._row(title, sub, hbox(chip, btn, spacing=8)))
            btn_refresh = QPushButton("Durumu yenile")
            btn_refresh.clicked.connect(self.refresh_permissions)
            rows.append(hbox(label("İzin verdikten sonra ClipDesk'i yeniden başlatman gerekebilir.", "Faint"), None,
                             btn_refresh))
            lay.addWidget(self._section("lock", "macOS izinleri", rows))
            self.refresh_permissions()

        # ---------------------------------------------------------- sistem
        frozen = getattr(sys, "frozen", False)
        self.t_login = Toggle(s.start_at_login)
        self.t_login.setEnabled(frozen)
        self.t_login.toggled.connect(self._login_toggled)
        self.t_updates = Toggle(s.update_check_enabled)
        self.t_updates.toggled.connect(self._updates_toggled)
        btn_check_now = QPushButton("Şimdi denetle")
        btn_check_now.clicked.connect(lambda: self.ctl.check_for_updates(manual=True))
        self.t_bubble = Toggle(s.bubble_enabled)
        self.t_bubble.toggled.connect(lambda v: self._set("bubble_enabled", v))
        self.t_on_top = Toggle(s.panel_on_top)
        self.t_on_top.toggled.connect(lambda v: self.ctl.set_panel_on_top(v))
        self.t_keep_open = Toggle(s.keep_panel_open_after_paste)
        self.t_keep_open.toggled.connect(lambda v: self._set("keep_panel_open_after_paste", v))
        self.t_midclick = Toggle(s.middle_click_menu_enabled)
        self.t_midclick.toggled.connect(self._midclick_toggled)
        self.t_single = Toggle(s.snippet_single_click_paste)
        self.t_single.toggled.connect(lambda v: self._set("snippet_single_click_paste", v))
        lay.addWidget(self._section("tools", "Pencere ve yapıştırma", [
            self._row("Her zaman üstte", "Panel diğer pencerelerin üstünde durur (başlıktaki 📌 ile de değişir). "
                      "Windows'ta bir sistem ya da izin penceresi açılınca geçici olarak geri çekilir.", self.t_on_top),
            self._row("Küçültünce baloncuk", "Küçült düğmesi ve panel kısayolu paneli masaüstünde yüzen bir baloncuğa "
                      "çevirir; kapalıyken yalnız sistem tepsisinde kalır.", self.t_bubble),
            self._row("Yapıştırınca panel açık kalsın", "Hazır metin, yuva ya da geçmişten tek tıkla yapıştırınca panel "
                      "kapanmaz; Windows'ta panele tıklamak yazdığın uygulamanın odağını çalmaz.", self.t_keep_open),
            self._row("Hazır metinde tek tık yapıştırır", "Kapalıyken tıklamak metni düzenlemek için açar.",
                      self.t_single),
            self._row("Tekere çift tık: ekran görüntüsü menüsü", "Fare tekerine (orta tuş) hızlıca iki kez basınca "
                      "imlecin yanında ekran görüntüsü ve metin okuma menüsü açılır. Yalnız fare tıklamaları izlenir.",
                      self.t_midclick)]))

        btn_data = QPushButton(icons.icon("folder", p.text), "  Veri klasörünü aç")
        btn_data.clicked.connect(self.ctl.open_data_folder)
        lay.addWidget(self._section("power", "Sistem", [
            self._row("Bilgisayar açılınca başlat", "" if frozen else "Yalnızca kurulu uygulamada kullanılabilir",
                      self.t_login),
            self._row("Yeni sürümleri denetle",
                      "Günde bir kez GitHub'daki son sürüm numarasına bakar; yeni sürüm varsa haber verir, kendiliğinden "
                      "indirmez. İsteğe bağlı; açıkken GitHub'a bağlanılır.", hbox(btn_check_now, self.t_updates, spacing=8)),
            hbox(None, btn_data)]))

        # ---------------------------------------------------------- yedekleme
        btn_backup = QPushButton(icons.icon("lock", p.text), "  Şifreli yedek al…")
        btn_backup.clicked.connect(lambda: self.ctl.create_backup(self))
        btn_restore = QPushButton(icons.icon("archive", p.text), "  Yedekten geri yükle…")
        btn_restore.clicked.connect(lambda: self.ctl.restore_backup(self))
        lay.addWidget(self._section("shield", "Yedekleme", [
            label("Geçmiş, yuvalar, hazır metinler, notlar ve ayarlar tek bir dosyaya, senin belirlediğin parolayla "
                  "AES-256 şifrelenerek kaydedilir. Parola saklanmaz; unutulursa yedek açılamaz.", "Muted", wrap=True),
            hbox(btn_backup, btn_restore, None, spacing=8)]))

        # ---------------------------------------------------------- gizlilik
        if self.ctl.storage.encrypted:
            enc_line = ("• Veriler diskte AES-256 ile şifreli; anahtar "
                        + ("Anahtar Zinciri'nde" if IS_MAC else "Windows'un kullanıcı anahtar deposunda (DPAPI)")
                        + " duruyor.\n")
        else:
            enc_line = "• Bu sistemde anahtar deposu kullanılamadığı için veriler diskte şifresiz.\n"
        lay.addWidget(self._section("shield", "Gizlilik ve güvenlik", [label(
            enc_line +
            "• Tüm veriler bu bilgisayarda, yalnızca senin kullanıcı hesabının okuyabildiği klasörde tutulur.\n"
            "• İnternete çıkan tek özellik isteğe bağlı Google Çeviri'dir; Mac'te çeviri cihaz içinde de yapılabilir. "
            "Reklam, takip ya da otomatik güncelleme yoktur.\n"
            "• Silinen kayıtlar veritabanında üzerine yazılarak silinir.\n"
            "• Ekrandan metin okuma tamamen cihaz üzerinde çalışır (macOS Vision / Windows OCR).\n"
            "• Kısayollar klavye izlemeden çalışır; klavye yalnızca canlı yazımı açarsan dinlenir.\n"
            "• Günlük dosyalarına pano içeriği yazılmaz.", "Muted", wrap=True)]))
        lay.addWidget(label(f"ClipDesk {__version__}", "Faint"))
        lay.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        self.setLayout(vbox(scroll))

    # ------------------------------------------------------------------ yardımcılar
    def set_query(self, q: str):
        pass

    def _section(self, icon_name, title, rows) -> Card:
        card = Card()
        lay = vbox(hbox(IconLabel(icon_name, theme.current().accent, 18), label(title, "SectionTitle"), None, spacing=8),
                   spacing=12, margins=(16, 14, 16, 16))
        for r in rows:
            if isinstance(r, QWidget):
                lay.addWidget(r)
            else:
                lay.addLayout(r)
        card.setLayout(lay)
        return card

    def _row(self, title, subtitle, widget):
        texts = vbox(label(title), spacing=2)
        if subtitle:
            texts.addWidget(label(subtitle, "Faint", wrap=True))
        lay = hbox(texts, 12, spacing=12)
        lay.setStretch(0, 1)
        if isinstance(widget, QWidget):
            lay.addWidget(widget, 0, Qt.AlignRight | Qt.AlignVCenter)
        else:
            lay.addLayout(widget)
        return lay

    def _spin(self, lo, hi, value, step, key, suffix):
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        sp.setValue(value)
        sp.setSuffix(suffix)
        sp.setFixedWidth(120)
        sp.valueChanged.connect(lambda v: self._set(key, v))
        return sp

    def _mod_combo(self, mods, current):
        cb = QComboBox()
        for m in mods:
            cb.addItem(hotkey_label(m + "+1").replace("1", "") + " 1…9", m)
        idx = cb.findData(current)
        if idx < 0 and current:
            cb.addItem(hotkey_label(current + "+1").replace("1", "") + " 1…9", current)
            idx = cb.count() - 1
        cb.setCurrentIndex(max(0, idx))
        cb.setFixedWidth(190)
        return cb

    def _midclick_toggled(self, v: bool):
        self._set("middle_click_menu_enabled", v)
        self.ctl.refresh_mouse_watcher()

    def _selbubble_toggled(self, v: bool):
        self._set("selection_bubble_enabled", v)
        self.ctl.refresh_mouse_watcher()

    def _set(self, key, value, live=False):
        setattr(self.ctl.settings, key, value)
        self.ctl.save_settings()
        if live:
            self.ctl.refresh_live_typing()

    # ------------------------------------------------------------------ olaylar
    def _theme_changed(self):
        self._set("theme", self.theme.currentData())
        self.ctl.apply_theme()

    def _clear_history(self):
        if QMessageBox.question(self, "Geçmişi temizle",
                                "Sabitlenmemiş tüm pano geçmişi kalıcı olarak silinsin mi?") == QMessageBox.Yes:
            self.ctl.clear_history()

    def _apply_hotkeys(self):
        hk = dict(self.ctl.settings.hotkeys)
        for key, ed in self.hk_edits.items():
            text = ed.keySequence().toString(QKeySequence.PortableText)
            if text and not parse_hotkey(text):
                self.hk_status.setText(f"“{text}” kullanılamaz: Ctrl, Alt ya da {'⌘/⌃' if IS_MAC else 'Win'} tuşlarından biri gerekir.")
                return
            hk[key] = text
        for i in range(1, 10):
            hk[f"slot_paste_{i}"] = f"{self.slot_paste_mod.currentData()}+{i}"
            hk[f"slot_save_{i}"] = f"{self.slot_save_mod.currentData()}+{i}"
        if self.slot_paste_mod.currentData() == self.slot_save_mod.currentData():
            self.hk_status.setText("Yapıştırma ve kaydetme için farklı tuşlar seç.")
            return
        values = [v for v in hk.values() if v]
        if len(values) != len(set(values)):
            self.hk_status.setText("Aynı kısayol birden fazla işe atanmış.")
            return
        self.ctl.settings.hotkeys = hk
        self.ctl.save_settings()
        failed = self.ctl.reload_hotkeys()
        self.hk_status.setText("Kısayollar uygulandı." if not failed else
                               "Başka bir uygulama kullandığı için kaydedilemeyenler: " + ", ".join(failed))
        self.ctl.signals.settings_changed.emit()

    def _reset_hotkeys(self):
        from ..settings import default_hotkeys
        d = default_hotkeys()
        for key, ed in self.hk_edits.items():
            ed.setKeySequence(QKeySequence.fromString(d[key], QKeySequence.PortableText))
        for cb, k in ((self.slot_paste_mod, "slot_paste_1"), (self.slot_save_mod, "slot_save_1")):
            cb.setCurrentIndex(max(0, cb.findData(_mods_of(d[k]))))
        self._apply_hotkeys()

    def _live_toggled(self, on: bool):
        ok = self.ctl.set_live_typing(on)
        if on and not ok:
            self.t_live.blockSignals(True)
            self.t_live.setChecked(False)
            self.t_live.blockSignals(False)

    def _translate_toggled(self, on: bool):
        if on and not self.ctl.ask_translate_consent():
            self.t_translate.blockSignals(True)
            self.t_translate.setChecked(False)
            self.t_translate.blockSignals(False)
            return
        if not on:
            self._set("translate_enabled", False)
        self.ctl.signals.settings_changed.emit()

    def _save_hist_excluded(self):
        names = [ln.strip() for ln in self.hist_excluded.toPlainText().splitlines() if ln.strip()]
        self._set("history_excluded_apps", names[:200])
        self.ctl.toast("Liste kaydedildi")

    def _updates_toggled(self, on: bool):
        if on and not self.ctl.ask_update_consent():
            self.t_updates.blockSignals(True)
            self.t_updates.setChecked(False)
            self.t_updates.blockSignals(False)
            return
        self._set("update_check_enabled", on)

    def _engine_changed(self):
        self._set("translate_engine", self.engine.currentData())
        self.ctl.signals.settings_changed.emit()

    def _save_excluded(self):
        names = [ln.strip() for ln in self.excluded.toPlainText().splitlines() if ln.strip()]
        self._set("excluded_apps", names[:200], live=True)
        self.ctl.toast("Liste kaydedildi")

    def _login_toggled(self, on: bool):
        if self.ctl.platform.set_start_at_login(on):
            self._set("start_at_login", on)
        else:
            self.ctl.toast("Açılışta başlatma ayarlanamadı", "error")

    def refresh_permissions(self):
        if not IS_MAC:
            return
        pf = self.ctl.platform
        states = {"accessibility": pf.accessibility_granted(), "input": pf.input_monitoring_granted(),
                  "screen": pf.screen_capture_granted()}
        p = theme.current()
        for key, ok in states.items():
            chip = self.perm_rows[key]
            chip.setText("İzin verildi" if ok else "İzin yok")
            chip.setStyleSheet(f"color: {p.success if ok else p.warning};")

    def sync_from_settings(self):
        s = self.ctl.settings
        for t, v in ((self.t_live, s.live_typing_enabled), (self.t_translate, s.translate_enabled)):
            t.blockSignals(True)
            t.setChecked(v)
            t.set_knob(1.0 if v else 0.0)
            t.blockSignals(False)
        self.refresh_permissions()
