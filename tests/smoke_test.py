from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDropEvent, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.mpv_backend import MpvBackend
from app.paths import resolve_libmpv_path
from app.video_surface import VideoSurface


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
        library = resolve_libmpv_path()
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
        backend.signals.event.connect(
            lambda name, value: events.append((name, value))
        )
        surface.clicked.connect(
            lambda: clicks.__setitem__("single", clicks["single"] + 1)
        )
        surface.doubleClicked.connect(
            lambda: clicks.__setitem__("double", clicks["double"] + 1)
        )
        surface.wheelDelta.connect(clicks["wheel"].append)
        surface.keyPressed.connect(
            lambda key, auto_repeat: clicks["keys"].append((key, auto_repeat))
        )
        surface.keyReleased.connect(clicks["keyups"].append)
        surface.filesDropped.connect(clicks["drop"].extend)
        backend.command(
            "loadfile",
            "av://lavfi:testsrc=duration=0.7:size=640x360:rate=30",
            "replace",
        )

        user32 = ctypes.WinDLL("user32")
        user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long

        def finish() -> None:
            try:
                handles = bridge.managed_children
                if not handles:
                    raise RuntimeError("No libmpv child HWND was found.")
                for handle in handles:
                    style = user32.GetWindowLongW(ctypes.c_void_p(handle), -16)
                    if not (style & 0x08000000):
                        raise RuntimeError(
                            f"libmpv child HWND {handle} was not disabled (WS_DISABLED missing)."
                        )

                # Verify zero deadlock during fullscreen + resize transitions while mpv renders
                window.showFullScreen()
                app.processEvents()
                window.showNormal()
                app.processEvents()
                window.resize(920, 560)
                app.processEvents()

                # Dispatch Qt-native events that Windows forwards to VideoSurface once child HWND is disabled
                center = QPointF(surface.width() / 2.0, surface.height() / 2.0)
                global_center = QPointF(surface.mapToGlobal(center.toPoint()))
                QApplication.sendEvent(
                    surface,
                    QMouseEvent(
                        QMouseEvent.Type.MouseButtonRelease,
                        center,
                        global_center,
                        Qt.MouseButton.LeftButton,
                        Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
                QApplication.sendEvent(
                    surface,
                    QWheelEvent(
                        center,
                        global_center,
                        QPoint(0, 0),
                        QPoint(0, 120),
                        Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase,
                        False,
                    ),
                )
                QApplication.sendEvent(
                    surface,
                    QMouseEvent(
                        QMouseEvent.Type.MouseButtonDblClick,
                        center,
                        global_center,
                        Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
                QApplication.sendEvent(
                    surface,
                    QMouseEvent(
                        QMouseEvent.Type.MouseButtonRelease,
                        center,
                        global_center,
                        Qt.MouseButton.LeftButton,
                        Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
                QApplication.sendEvent(
                    surface,
                    QKeyEvent(
                        QKeyEvent.Type.KeyPress,
                        Qt.Key.Key_Space,
                        Qt.KeyboardModifier.NoModifier,
                        "",
                        False,
                    ),
                )
                QApplication.sendEvent(
                    surface,
                    QKeyEvent(
                        QKeyEvent.Type.KeyPress,
                        Qt.Key.Key_Left,
                        Qt.KeyboardModifier.NoModifier,
                        "",
                        True,
                    ),
                )
                QApplication.sendEvent(
                    surface,
                    QKeyEvent(
                        QKeyEvent.Type.KeyRelease,
                        Qt.Key.Key_Space,
                        Qt.KeyboardModifier.NoModifier,
                        "",
                        False,
                    ),
                )
                mime = QMimeData()
                mime.setUrls([QUrl.fromLocalFile(r"C:\media\smoke.mkv")])
                drag_enter = QDropEvent(
                    center,
                    Qt.DropAction.CopyAction,
                    mime,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                    QEvent.Type.DragEnter,
                )
                surface.dragEnterEvent(drag_enter)
                if not drag_enter.isAccepted():
                    raise RuntimeError("VideoSurface rejected local file drag-enter.")
                drop = QDropEvent(
                    center,
                    Qt.DropAction.CopyAction,
                    mime,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                surface.dropEvent(drop)

                def verify() -> None:
                    loaded = any(name == "file-loaded" for name, _ in events)
                    if not loaded:
                        failure.append(
                            RuntimeError("libmpv did not report file-loaded.")
                        )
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
                    if (
                        not durations
                        or not positions
                        or positions[-1] < durations[-1] - 0.05
                    ):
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
                        failure.append(
                            RuntimeError(f"Unexpected click events: {clicks}")
                        )
                    if clicks["wheel"] != [120]:
                        failure.append(
                            RuntimeError(f"Unexpected wheel events: {clicks}")
                        )
                    if clicks["keys"] != [(0x20, False), (0x25, True)]:
                        failure.append(
                            RuntimeError(f"Unexpected key events: {clicks}")
                        )
                    if clicks["keyups"] != [0x20]:
                        failure.append(
                            RuntimeError(f"Unexpected key-up events: {clicks}")
                        )
                    if [
                        os.path.normcase(os.path.normpath(p)) for p in clicks["drop"]
                    ] != [os.path.normcase(r"C:\media\smoke.mkv")]:
                        failure.append(
                            RuntimeError(f"Unexpected drop events: {clicks}")
                        )
                    if failure:
                        print("MVP smoke test: FAIL")
                    else:
                        print("MVP smoke test: PASS")
                        print(
                            "libmpv decoded video, advanced time-pos, held at EOF, "
                            "and survived fullscreen/resize with zero GIL deadlock."
                        )
                        print(
                            "WS_DISABLED passthrough + Qt click, double-click, wheel, "
                            "keyboard, and file drop verified."
                        )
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


if __name__ == "__main__":
    raise SystemExit(main())
