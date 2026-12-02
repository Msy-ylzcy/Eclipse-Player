from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from .main_window import MainWindow


def main() -> int:
    parser = argparse.ArgumentParser(description="Eclipse local media player")
    parser.add_argument("files", nargs="*", help="Media files to open")
    args = parser.parse_args()

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Eclipse Player")
    app.setStyle("Fusion")
    window = MainWindow([str(Path(item).resolve()) for item in args.files])
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
