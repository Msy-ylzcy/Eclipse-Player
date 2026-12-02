from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.mpv_backend import MpvBackend
from app.video_surface import VideoSurface


class DropFiles(ctypes.Structure):
    _fields_ = [
        ("files_offset", ctypes.c_uint32),
        ("x", ctypes.c_int32),
        ("y", ctypes.c_int32),
        ("non_client", ctypes.c_int32),
        ("wide", ctypes.c_int32),
    ]


def main() -> int:
    if os.name != "nt":
        raise SystemExit("This smoke test requires Windows.")

    app = QApplication([])
    window = QWidget()
    layout = QVBoxLayout(window)
    surface = VideoSurface()
    layout.addWidget(surface)
    window.resize(800, 500)
    window.show()

    backend: MpvBackend | None = None
    failure: list[Exception] = []
    try:
        library = Path(__file__).resolve().parents[1] / "vendor" / "mpv" / "libmpv-2.dll"
        backend = MpvBackend(library, int(surface.winId()))
        surface.install_input_bridge()
        bridge = surface._input_bridge
        if bridge is None:
            raise RuntimeError("Win32 input bridge was not created.")

        events: list[tuple[str, object]] = []
        clicks = {
            "single": 0,
            "double": 0,
            "wheel": [],
            "keys": [],
            "keyups": [],
            "drop": [],
        }
        backend.signals.event.connect(lambda name, value: events.append((name, value)))
        bridge.clicked.connect(lambda: clicks.__setitem__("single", clicks["single"] + 1))
        bridge.doubleClicked.connect(
            lambda: clicks.__setitem__("double", clicks["double"] + 1)
        )
        bridge.wheelDelta.connect(clicks["wheel"].append)
        bridge.keyPressed.connect(
            lambda key, auto_repeat: clicks["keys"].append((key, auto_repeat))
        )
        bridge.keyReleased.connect(clicks["keyups"].append)
        bridge.filesDropped.connect(clicks["drop"].extend)
        backend.command(
            "loadfile",
            "av://lavfi:testsrc=duration=0.7:size=640x360:rate=30",
            "replace",
        )

        user32 = ctypes.WinDLL("user32")
        kernel32 = ctypes.WinDLL("kernel32")
        user32.SendMessageW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
        ]
        user32.SendMessageW.restype = ctypes.c_ssize_t
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_int

        def finish() -> None:
            try:
                handles = list(bridge._old_procs)
                if not handles:
                    raise RuntimeError("No libmpv child HWND was found.")
                hwnd = ctypes.c_void_p(handles[0])
                user32.SendMessageW(hwnd, 0x0202, 0, 0)
                user32.SendMessageW(hwnd, 0x020A, 120 << 16, 0)
                user32.SendMessageW(hwnd, 0x0203, 0, 0)
                user32.SendMessageW(hwnd, 0x0202, 0, 0)
                user32.SendMessageW(hwnd, 0x0100, 0x20, 0)
                user32.SendMessageW(hwnd, 0x0100, 0x25, 1 << 30)
                user32.SendMessageW(hwnd, 0x0101, 0x20, 0)
                _send_drop(kernel32, user32, hwnd, r"C:\media\smoke.mkv")

                def verify() -> None:
                    loaded = any(name == "file-loaded" for name, _ in events)
                    if not loaded:
                        failure.append(RuntimeError("libmpv did not report file-loaded."))
                    positions = [
                        value
                        for name, value in events
                        if name == "time-pos" and isinstance(value, (int, float))
                    ]
                    if len(positions) < 2 or positions[-1] <= positions[0]:
                        failure.append(
                            RuntimeError(f"Video time did not advance: {positions}")
                        )
                    durations = [
                        value
                        for name, value in events
                        if name == "duration" and isinstance(value, (int, float))
                    ]
                    pauses = [value for name, value in events if name == "pause"]
                    if not durations or not positions or positions[-1] < durations[-1] - 0.05:
                        failure.append(
                            RuntimeError(
                                f"Finite video did not reach its final frame: "
                                f"position={positions[-1:]}, duration={durations[-1:]}"
                            )
                        )
                    if not pauses or pauses[-1] is not True:
                        failure.append(
                            RuntimeError(
                                f"Playback did not pause at EOF with keep-open: {pauses}"
                            )
                        )
                    if clicks["single"] != 1 or clicks["double"] != 1:
                        failure.append(RuntimeError(f"Unexpected click events: {clicks}"))
                    if clicks["wheel"] != [120]:
                        failure.append(RuntimeError(f"Unexpected wheel events: {clicks}"))
                    if clicks["keys"] != [(0x20, False), (0x25, True)]:
                        failure.append(RuntimeError(f"Unexpected key events: {clicks}"))
                    if clicks["keyups"] != [0x20]:
                        failure.append(RuntimeError(f"Unexpected key-up events: {clicks}"))
                    if clicks["drop"] != [r"C:\media\smoke.mkv"]:
                        failure.append(RuntimeError(f"Unexpected drop events: {clicks}"))
                    if failure:
                        print("MVP smoke test: FAIL")
                    else:
                        print("MVP smoke test: PASS")
                        print("libmpv decoded video, advanced time-pos, and held at EOF.")
                        print("Native click, double-click, wheel, keyboard, and file drop relayed to Qt.")
                    _close()

                QTimer.singleShot(250, verify)
            except Exception as exc:
                failure.append(exc)
                _close()

        def _close() -> None:
            surface.remove_input_bridge()
            if backend:
                backend.close()
            window.close()
            app.quit()

        QTimer.singleShot(1000, finish)
        app.exec()
    finally:
        surface.remove_input_bridge()
        if backend:
            backend.close()
        window.close()

    if failure:
        raise failure[0]
    return 0


def _send_drop(
    kernel32: ctypes.WinDLL,
    user32: ctypes.WinDLL,
    hwnd: ctypes.c_void_p,
    path: str,
) -> None:
    header = DropFiles(ctypes.sizeof(DropFiles), 0, 0, 0, 1)
    wide_path = ctypes.create_unicode_buffer(path + "\0")
    total_size = ctypes.sizeof(header) + ctypes.sizeof(wide_path)
    memory = kernel32.GlobalAlloc(0x0042, total_size)
    if not memory:
        raise OSError("GlobalAlloc failed for synthetic WM_DROPFILES test.")
    address = kernel32.GlobalLock(memory)
    if not address:
        raise OSError("GlobalLock failed for synthetic WM_DROPFILES test.")
    ctypes.memmove(address, ctypes.byref(header), ctypes.sizeof(header))
    ctypes.memmove(
        address + ctypes.sizeof(header), wide_path, ctypes.sizeof(wide_path)
    )
    kernel32.GlobalUnlock(memory)
    user32.SendMessageW(
        hwnd,
        0x0233,
        ctypes.cast(memory, ctypes.c_void_p).value,
        0,
    )


if __name__ == "__main__":
    raise SystemExit(main())
