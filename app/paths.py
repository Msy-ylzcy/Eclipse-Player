from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def bundle_root() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if is_frozen() and meipass:
        return Path(meipass).resolve()
    return app_root()


def resolve_libmpv_path() -> Path:
    override = os.environ.get("ECLIPSE_LIBMPV_PATH")
    if override:
        return Path(override).expanduser().resolve()

    candidates: list[Path] = []
    root = app_root()
    candidates.append(root / "vendor" / "mpv" / "libmpv-2.dll")
    if is_frozen():
        bundled = bundle_root()
        candidates.append(bundled / "vendor" / "mpv" / "libmpv-2.dll")
        candidates.append(root / "libmpv-2.dll")
        candidates.append(bundled / "libmpv-2.dll")

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def resolve_asset_path(*parts: str) -> Path:
    for base in (app_root(), bundle_root()):
        candidate = base.joinpath("assets", *parts)
        if candidate.exists():
            return candidate
    return app_root().joinpath("assets", *parts)


def default_state_path() -> Path:
    override = os.environ.get("ECLIPSE_PLAYER_STATE_PATH")
    if override:
        return Path(override)
    app_data = Path(
        os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    )
    return app_data / "EclipsePlayer" / "playback.json"
