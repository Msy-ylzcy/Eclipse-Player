from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from .icons import eclipse_app_icon
from .main_window import MainWindow
from .win32_window import set_process_app_user_model_id


def _normalize_media_arg(raw: str) -> str | None:
    text = raw.strip().strip('"')
    if not text:
        return None
    if text.lower().startswith("file://"):
        parsed = urlparse(text)
        decoded = unquote(parsed.path)
        if len(decoded) >= 3 and decoded[0] == "/" and decoded[2] == ":":
            decoded = decoded[1:]
        text = decoded
    path = Path(text).expanduser()
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    return str(resolved)


def _extract_media_args(argv: list[str]) -> list[str]:
    """Accept arbitrary paths from Windows 'Open with', including hyphen-prefixed names."""
    files: list[str] = []
    literal_only = False
    for raw in argv:
        if not literal_only and raw == "--":
            literal_only = True
            continue
        if not literal_only and raw in ("-h", "--help"):
            print("Usage: EclipsePlayer.exe [MEDIA_FILES ...]")
            raise SystemExit(0)
        if not literal_only and raw.startswith("-") and not Path(raw).exists():
            continue
        normalized = _normalize_media_arg(raw)
        if normalized:
            files.append(normalized)
    return files


def _build_warm_dark_palette() -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#141413"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#f2f0ea"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#1e1d1b"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#1a1a19"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#22211f"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#f2f0ea"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#f2f0ea"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#22211f"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#f2f0ea"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#2a78d6"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.Link, QColor("#d97757"))
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#6e6a63")
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.ButtonText,
        QColor("#6e6a63"),
    )
    return palette


def main() -> int:
    media_files = _extract_media_args(sys.argv[1:])

    set_process_app_user_model_id("Eclipse.Player.Desktop")
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Eclipse Player")
    app.setApplicationDisplayName("Eclipse Player")
    app.setStyle("Fusion")
    app.setPalette(_build_warm_dark_palette())
    app.setWindowIcon(eclipse_app_icon())

    window = MainWindow(media_files)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
