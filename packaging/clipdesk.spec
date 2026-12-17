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

version_info = None
if IS_WIN:
    # Sürüm bilgisi (Özellikler > Ayrıntılar): imzasız paketlerde antivirüs yanlış alarmını azaltır.
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    import re as _re
    _ver = _re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "clipdesk" / "__init__.py").read_text()).group(1)
    _nums = tuple(int(n) for n in _ver.split(".")[:3]) + (0,)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=_nums, prodvers=_nums),
        kids=[
            StringFileInfo([StringTable("041F04B0", [
                StringStruct("CompanyName", "ClipDesk (açık kaynak)"),
                StringStruct("FileDescription", "ClipDesk"),
                StringStruct("FileVersion", _ver),
                StringStruct("InternalName", "ClipDesk"),
                StringStruct("LegalCopyright", "MIT Lisansı"),
                StringStruct("OriginalFilename", "ClipDesk.exe"),
                StringStruct("ProductName", "ClipDesk"),
                StringStruct("ProductVersion", _ver),
                StringStruct("Comments", "https://github.com/sertacsipka/clipdesk"),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x041F, 1200])]),
        ],
    )

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="ClipDesk",
    console=False,
    icon=str(ROOT / "assets" / ("icon.icns" if IS_MAC else "icon.ico")),
    codesign_identity=None,        # imzalama ayrı adımda: packaging/README.md
    entitlements_file=None,
    version=version_info,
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
            "CFBundleShortVersionString": "2.6.3",
            "CFBundleVersion": "2.6.3",
            "LSUIElement": True,                     # Dock simgesi yok, menü çubuğunda yaşar
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "ClipDesk",
            "NSAppleEventsUsageDescription": "ClipDesk yalnızca seçili metni kopyalamak ve yapıştırmak için tuş gönderir.",
        },
    )
