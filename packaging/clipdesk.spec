# PyInstaller tanımı — macOS'ta .app, Windows'ta tek klasörlü .exe üretir.
#   pyinstaller --noconfirm packaging/clipdesk.spec
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

hidden = ["cryptography.hazmat.primitives.ciphers.aead", "cryptography.hazmat.primitives.kdf.scrypt"]
binaries = []
if IS_MAC:
    hidden += ["AppKit", "Foundation", "Quartz", "Vision", "Security", "objc"]
    helper = ROOT / "clipdesk" / "bin" / "clipdesk-translate"   # tools/build_mac_helper.sh üretir
    if helper.is_file():
        binaries.append((str(helper), "clipdesk/bin"))

# Kullanılmayan büyük Qt modüllerini paketten çıkar (boyut ve saldırı yüzeyi küçülür)
excludes = ["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick",
            "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtCharts", "PySide6.QtDataVisualization",
            "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql", "PySide6.QtTest"]

a = Analysis(
    [str(ROOT / "packaging" / "run_clipdesk.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "assets" / "icon.png"), "assets")],
    binaries=binaries,
    hiddenimports=hidden,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="ClipDesk",
    console=False,
    icon=str(ROOT / "assets" / ("icon.icns" if IS_MAC else "icon.ico")),
    codesign_identity=None,        # imzalama ayrı adımda: packaging/README.md
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ClipDesk")

if IS_MAC:
    app = BUNDLE(
        coll,
        name="ClipDesk.app",
        icon=str(ROOT / "assets" / "icon.icns"),
        bundle_identifier="org.clipdesk.app",
        info_plist={
            "CFBundleName": "ClipDesk",
            "CFBundleDisplayName": "ClipDesk",
            "CFBundleShortVersionString": "2.1.0",
            "CFBundleVersion": "2.1.0",
            "LSUIElement": True,                     # Dock simgesi yok, menü çubuğunda yaşar
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "ClipDesk",
            "NSAppleEventsUsageDescription": "ClipDesk yalnızca seçili metni kopyalamak ve yapıştırmak için tuş gönderir.",
        },
    )
