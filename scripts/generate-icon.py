from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.icons import render_eclipse_badge_pixmap


def main() -> int:
    app = QGuiApplication(sys.argv[:1])
    _ = app
    out_dir = ROOT / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    ico_path = out_dir / "eclipse.ico"
    png_path = out_dir / "eclipse-256.png"

    sizes = [16, 24, 32, 48, 64, 128, 256]
    images: list[Image.Image] = []
    for sz in sizes:
        pixmap = render_eclipse_badge_pixmap(sz, scale=1)
        qbuf = QBuffer()
        qbuf.open(QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(qbuf, "PNG")
        img = Image.open(io.BytesIO(bytes(qbuf.data()))).convert("RGBA")
        images.append(img)

    images[-1].save(png_path, format="PNG")
    images[-1].save(
        ico_path,
        format="ICO",
        sizes=[(sz, sz) for sz in sizes],
        append_images=images[:-1],
    )
    print(f"Generated {ico_path} ({ico_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
