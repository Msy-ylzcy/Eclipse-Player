from __future__ import annotations

import ctypes
import os


DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1 = 19
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36


def _colorref(hex_rgb: str) -> int:
    clean = hex_rgb.lstrip("#")
    red = int(clean[0:2], 16)
    green = int(clean[2:4], 16)
    blue = int(clean[4:6], 16)
    return (blue << 16) | (green << 8) | red


def set_process_app_user_model_id(app_id: str) -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def apply_dark_titlebar(
    hwnd_value: int,
    *,
    caption_hex: str = "#141413",
    text_hex: str = "#f2f0ea",
    border_hex: str = "#262522",
) -> None:
    """Style the native Windows 10/11 title bar to match the warm obsidian canvas."""
    if os.name != "nt" or not hwnd_value:
        return
    try:
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
        dwmapi.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_uint,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        hwnd = ctypes.c_void_p(hwnd_value)

        enabled = ctypes.c_int(1)
        hr = dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(enabled),
            ctypes.sizeof(enabled),
        )
        if hr != 0:
            dwmapi.DwmSetWindowAttribute(
                hwnd,
                DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1,
                ctypes.byref(enabled),
                ctypes.sizeof(enabled),
            )

        for attr, color in (
            (DWMWA_CAPTION_COLOR, caption_hex),
            (DWMWA_TEXT_COLOR, text_hex),
            (DWMWA_BORDER_COLOR, border_hex),
        ):
            value = ctypes.c_uint(_colorref(color))
            dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:
        pass
