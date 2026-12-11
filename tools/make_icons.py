"""assets/ altında uygulama simgelerini üretir: icon.png, icon.ico ve (macOS'ta) icon.icns."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from clipdesk.ui.icons import APP_ICON_SVG

app = QGuiApplication([])
out = Path(__file__).resolve().parent.parent / "assets"
out.mkdir(exist_ok=True)
(out / "icon.svg").write_text(APP_ICON_SVG, encoding="utf-8")
renderer = QSvgRenderer(QByteArray(APP_ICON_SVG.encode()))


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    renderer.render(p, QRectF(0, 0, size, size))
    p.end()
    return img


render(1024).save(str(out / "icon.png"))
render(256).save(str(out / "icon.ico"), "ICO")
if sys.platform == "darwin":
    iconset = out / "icon.iconset"
    iconset.mkdir(exist_ok=True)
    for s in (16, 32, 128, 256, 512):
        render(s).save(str(iconset / f"icon_{s}x{s}.png"))
        render(s * 2).save(str(iconset / f"icon_{s}x{s}@2x.png"))
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out / "icon.icns")], check=True)
    shutil.rmtree(iconset)
print("Icons:", ", ".join(sorted(p.name for p in out.iterdir())))
