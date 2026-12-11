"""Pano okuma/yazma ve değişiklik izleme (Qt)."""
from __future__ import annotations

import base64
import logging
import re
import time
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMimeData, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QClipboard, QGuiApplication, QImage

from . import security
from .models import KIND_FILES, KIND_HTML, KIND_IMAGE, KIND_TEXT, ClipContent
from .storage import Storage, content_hash

log = logging.getLogger(__name__)

MAX_TEXT_CHARS = 1_000_000
MAX_HTML_CHARS = 2_000_000
MAX_FORMAT_BYTES = 16 * 1024 * 1024        # tek bir ham biçim
MAX_FORMATS_TOTAL = 24 * 1024 * 1024       # bir kopyadaki tüm ham biçimler
MAX_EMBED_IMAGE = 8 * 1024 * 1024          # HTML'e gömülecek tek yerel görsel

# Kendimiz ayrıca sakladığımız ya da Qt'nin kendisinin ürettiği biçimler
_STANDARD = {"text/plain", "text/html", "text/uri-list", "application/x-qt-image", "application/x-color"}
# Kaynak uygulamaya bağlı (OLE) ya da tutamaç tabanlı biçimler: başka zamanda geri basılınca bozuk ya da
# canlı bağlantı oluşturur. Pano gizlilik işaretleri de saklanmaz.
_BLOCKED = ("link source", "object descriptor", "ole private data", "embed source", "dataobject", "native",
            "ownerlink", "objectlink", "metafile", "bitmap", "dib", "shell idlist", "filename", "filecontents",
            "filegroupdescriptor", "preferred dropeffect", "excludeclipboardcontent", "canincludeinclipboardhistory",
            "canuploadtocloudclipboard", "clipboard viewer ignore", "concealed", "transient", "x-kde-passwordmanager",
            "chromium internal source", "chromium web custom", "image/", "tiff", "png", "jfif", "gif")


def _format_allowed(name: str) -> bool:
    if name in _STANDARD:
        return False
    low = name.lower()
    return not any(b in low for b in _BLOCKED)


def capture_formats(mime: QMimeData) -> Dict[str, bytes]:
    """Uygulamaya özgü ham biçimleri (RTF, Excel Biff12 / XML Spreadsheet, CSV…) bayt bayt kopyalar."""
    out: Dict[str, bytes] = {}
    total = 0
    for f in mime.formats():
        if not _format_allowed(f):
            continue
        data = bytes(mime.data(f))
        if not data or len(data) > MAX_FORMAT_BYTES:
            continue
        total += len(data)
        if total > MAX_FORMATS_TOTAL:
            break
        out[f] = data
    return out


_IMG_SRC = re.compile(r"""(<img\b[^>]*?\bsrc\s*=\s*)(["'])(file:[^"']+)\2""", re.IGNORECASE)
_MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"),
          (b"BM", "image/bmp"), (b"RIFF", "image/webp"))


def _sniff_image(data: bytes) -> str:
    for magic, mt in _MAGIC:
        if data.startswith(magic):
            if mt == "image/webp" and data[8:12] != b"WEBP":
                continue
            return mt
    return ""


def embed_local_images(html: str) -> str:
    """Mail/Word'den kopyalanan HTML'deki yerel görselleri (file:///…) Base64 data URI olarak gömer.

    Yalnızca gerçekten görsel olan (dosya imzası denetlenen) ve boyut sınırını aşmayan dosyalar okunur;
    diğer bağlantılara dokunulmaz.
    """
    if "file:" not in html:
        return html

    def repl(m):
        local = QUrl(m.group(3)).toLocalFile()
        try:
            p = Path(local)
            if not local or not p.is_file() or p.stat().st_size > MAX_EMBED_IMAGE:
                return m.group(0)
            data = p.read_bytes()
        except OSError:
            return m.group(0)
        mt = _sniff_image(data)
        if not mt:
            return m.group(0)
        q = m.group(2)
        return f"{m.group(1)}{q}data:{mt};base64,{base64.b64encode(data).decode('ascii')}{q}"

    return _IMG_SRC.sub(repl, html)


def image_to_png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def read_mime(mime: QMimeData, max_image_bytes: int) -> Tuple[Optional[ClipContent], bytes]:
    """QMimeData -> (ClipContent, png_bytes). Desteklenmeyen/çok büyük içerikte (None, b'')."""
    if mime is None:
        return None, b""
    if mime.hasUrls():
        files = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
        if files:
            return ClipContent(kind=KIND_FILES, files=files[:500], text="\n".join(files[:500])), b""
    if mime.hasImage() and not mime.hasText():
        img = mime.imageData()
        if isinstance(img, QImage) and not img.isNull():
            if img.width() * img.height() * 4 > max_image_bytes * 4:
                return None, b""
            png = image_to_png(img)
            if len(png) > max_image_bytes:
                return None, b""
            return ClipContent(kind=KIND_IMAGE, text=f"Görsel {img.width()}×{img.height()}"), png
    if mime.hasText():
        text = mime.text()
        if not text.strip() or len(text) > MAX_TEXT_CHARS:
            return None, b""
        formats = capture_formats(mime)
        if mime.hasHtml():
            html = mime.html()
            if html and len(html) <= MAX_HTML_CHARS:
                html = embed_local_images(html)
                if len(html) <= MAX_HTML_CHARS * 4:
                    return ClipContent(kind=KIND_HTML, text=text, html=html, formats=formats), b""
        return ClipContent(kind=KIND_TEXT, text=text, formats=formats), b""
    return None, b""


def to_mime(c: ClipContent, storage: Optional[Storage] = None, plain: bool = False) -> QMimeData:
    mime = QMimeData()
    if c.kind == KIND_FILES and c.files and not plain:
        mime.setUrls([QUrl.fromLocalFile(f) for f in c.files])
        mime.setText("\n".join(c.files))
    elif c.kind == KIND_IMAGE and storage is not None:
        img = QImage.fromData(storage.image_bytes(c.image_path))
        if not img.isNull():
            mime.setImageData(img)
    else:
        mime.setText(c.text)
        if c.kind == KIND_HTML and c.html and not plain:
            mime.setHtml(c.html)
        if not plain:
            for name, data in c.formats.items():
                if _format_allowed(name):          # eski kayıtlarda engellenen biçim varsa bile geri basılmaz
                    mime.setData(name, QByteArray(data))
    return mime


class ClipboardWatcher(QObject):
    """Pano değişikliklerini izler.

    Windows'ta Qt'nin dataChanged sinyali sistem bildirimine bağlıdır. macOS'ta
    arka plandaki bir uygulamaya bildirim gelmediği için NSPasteboard.changeCount
    yarım saniyede bir okunur (içerik değil, yalnızca sayaç).
    """

    captured = Signal(object, bytes, str)       # ClipContent, png, source_app
    skipped = Signal(str)                        # neden
    sensitive_seen = Signal()                    # panoda hassas içerik var (temizleme zamanlayıcısı için)

    def __init__(self, platform, settings_getter: Callable, parent=None):
        super().__init__(parent)
        self.platform = platform
        self.settings = settings_getter
        self.paused = False
        self._suppress_until = 0.0
        self._serial = 0
        self._last_count = platform.clipboard_change_count()
        self.cb: QClipboard = QGuiApplication.clipboard()
        if self._last_count is None:
            self.cb.dataChanged.connect(self._on_signal)
        else:
            self._timer = QTimer(self)
            self._timer.setInterval(500)
            self._timer.timeout.connect(self._poll)
            self._timer.start()

    # --- kendi değişikliklerimizi geçmişe yazmamak için
    def suppress(self, seconds: float = 1.0) -> None:
        self._suppress_until = max(self._suppress_until, time.monotonic() + seconds)

    def sync(self) -> None:
        """Pano sayacını şimdiki değere eşitler (macOS); bekleyen değişiklik yok sayılır."""
        count = self.platform.clipboard_change_count()
        if count is not None:
            self._last_count = count

    def serial(self) -> int:
        """Pano her değiştiğinde artan sayı (macOS'ta anlık sorgulanır)."""
        count = self.platform.clipboard_change_count()
        return count if count is not None else self._serial

    def set_clipboard(self, mime: QMimeData) -> None:
        self.suppress(1.0)
        self.cb.setMimeData(mime)
        self.sync()

    def _on_signal(self) -> None:
        self._serial += 1
        self._on_changed()

    def _poll(self) -> None:
        count = self.platform.clipboard_change_count()
        if count is not None and count != self._last_count:
            self._last_count = count
            self._on_changed()

    def _on_changed(self) -> None:
        if time.monotonic() < self._suppress_until:
            return
        s = self.settings()
        if self.paused or not s.history_enabled:
            return
        try:
            mime = self.cb.mimeData()
            if mime is None:
                return
            source = self.platform.frontmost_app_name()
            if security.app_matches(source, security.normalize_apps(s.history_excluded_apps)):
                return     # kayıt dışı bırakılan uygulama: sessizce atla
            formats = list(mime.formats()) + self.platform.clipboard_extra_types()
            if security.has_concealed_marker(formats):
                self.skipped.emit("Parola yöneticisinden kopyalanan içerik kaydedilmedi")
                self.sensitive_seen.emit()
                return
            content, png = read_mime(mime, s.max_image_mb * 1024 * 1024)
            if content is None or (content.is_empty() and not png):
                return
            if s.skip_sensitive and content.kind in (KIND_TEXT, KIND_HTML):
                reason = security.sensitive_reason(content.text)
                if reason:
                    self.skipped.emit(f"Hassas içerik ({reason}) geçmişe kaydedilmedi")
                    self.sensitive_seen.emit()
                    return
            self.captured.emit(content, png, source)
        except Exception:
            log.exception("Pano okunamadı")


def clone_mime(src: QMimeData, limit: int = 64 * 1024 * 1024) -> Optional[QMimeData]:
    """Panonun kopyasını bellekte tutar (yapıştırma sonrası geri yüklemek için)."""
    if src is None:
        return None
    dst = QMimeData()
    total = 0
    for f in src.formats():
        data = src.data(f)
        total += data.size()
        if total > limit:
            return None
        dst.setData(f, data)
    return dst


def store_capture(storage: Storage, content: ClipContent, png: bytes, source: str) -> int:
    digest = content_hash(content, png, storage.v)
    if png:
        content.image_path = storage.save_image(png)
    return storage.add_clip(content, source_app=source[:80], digest=digest)
