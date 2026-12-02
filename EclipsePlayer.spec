# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT = Path(SPECPATH).resolve()
VENDOR_MPV = ROOT / "vendor" / "mpv"

mpv_binaries = [
    (str(dll), "vendor/mpv")
    for dll in sorted(VENDOR_MPV.glob("*.dll"))
]
if not mpv_binaries:
    raise FileNotFoundError(
        f"No libmpv DLLs found in {VENDOR_MPV}. Run scripts/get-libmpv.ps1 first."
    )

mpv_datas = []
build_info = VENDOR_MPV / "build-info.txt"
if build_info.is_file():
    mpv_datas.append((str(build_info), "vendor/mpv"))

EXCLUDES = [
    "torch",
    "torchvision",
    "torchaudio",
    "transformers",
    "cv2",
    "numpy",
    "scipy",
    "pandas",
    "polars",
    "matplotlib",
    "PIL",
    "playwright",
    "onnx",
    "onnxruntime",
    "ultralytics",
    "librosa",
    "soundfile",
    "sklearn",
    "sympy",
    "ctranslate2",
    "faster_whisper",
    "fastapi",
    "uvicorn",
    "starlette",
    "openai",
    "litellm",
    "pygame",
    "customtkinter",
    "tkinter",
    "unittest",
    "pytest",
    "pydoc",
    "xmlrpc",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtSql",
    "PySide6.QtNetwork",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtDesigner",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtTest",
    "PySide6.QtXml",
    "PySide6.QtWebSockets",
    "PySide6.QtWebChannel",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech",
    "PySide6.QtVirtualKeyboard",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtHttpServer",
    "PySide6.QtPrintSupport",
    "PySide6.QtDBus",
    "PySide6.QtHelp",
    "PySide6.QtUiTools",
    "PySide6.QtSpatialAudio",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=mpv_binaries,
    datas=mpv_datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=1,
)

# Trim unneeded Qt plugins & bloated translations/QML artifacts if pulled transitively
DROP_BINARY_PREFIXES = (
    "qt6webengine",
    "qt6qml",
    "qt6quick",
    "qt6multimedia",
    "qt63d",
    "qt6pdf",
    "qt6charts",
    "qt6sql",
    "qt6network",
    "qt6opengl",
    "qt6svg",
    "qt6designer",
    "qt6printsupport",
    "qt6dbus",
    "qt6virtualkeyboard",
    "qt6bluetooth",
    "qt6sensors",
    "qt6positioning",
    "qt6serialport",
    "qt6websockets",
    "qt6webchannel",
    "opengl32sw",
    "d3dcompiler_47",
)

def _keep_binary(entry):
    dest = entry[0].replace("\\", "/").lower()
    name = Path(dest).name
    if any(name.startswith(prefix) for prefix in DROP_BINARY_PREFIXES):
        return False
    if "pyside6/plugins/imageformats/" in dest:
        return name in ("qico.dll", "qpng.dll")
    if "pyside6/plugins/platforms/" in dest:
        return name == "qwindows.dll"
    if "pyside6/plugins/styles/" in dest:
        return True
    if "pyside6/plugins/" in dest:
        return False
    return True

a.binaries = [b for b in a.binaries if _keep_binary(b)]
a.datas = [
    d for d in a.datas
    if "pyside6/translations/" not in d[0].replace("\\", "/").lower()
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EclipsePlayer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "eclipse.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="EclipsePlayer",
)
