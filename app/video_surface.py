from __future__ import annotations

import ctypes
import os
import time

from PySide6.QtCore import QObject, QMimeData, QTimer, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider, QWidget


class VideoSurface(QWidget):
    filesDropped = Signal(list)
    clicked = Signal()
    doubleClicked = Signal()
    wheelDelta = Signal(int)
    keyPressed = Signal(int, bool)
    keyReleased = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("videoSurface")
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors, True)
        self.setAcceptDrops(True)
        self.setMinimumSize(480, 270)
        self._input_bridge: Win32InputBridge | None = None

    def install_input_bridge(self) -> None:
        if os.name == "nt" and self._input_bridge is None:
            self._input_bridge = Win32InputBridge(int(self.winId()), self)
            self._input_bridge.filesDropped.connect(self.filesDropped)
            self._input_bridge.clicked.connect(self.clicked)
            self._input_bridge.doubleClicked.connect(self.doubleClicked)
            self._input_bridge.wheelDelta.connect(self.wheelDelta)
            self._input_bridge.keyPressed.connect(self.keyPressed)
            self._input_bridge.keyReleased.connect(self.keyReleased)

    def remove_input_bridge(self) -> None:
        if self._input_bridge:
            self._input_bridge.close()
            self._input_bridge = None

    def dragEnterEvent(self, event) -> None:
        if self._has_local_files(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        urls = event.mimeData().urls()
        paths = [url.toLocalFile() for url in urls if url.isLocalFile()]
        if paths:
            self.filesDropped.emit(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    @staticmethod
    def _has_local_files(mime: QMimeData) -> bool:
        return any(url.isLocalFile() for url in mime.urls())


class SeekSlider(QSlider):
    """Seek on a click anywhere on the rail while preserving handle dragging."""

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self._tracking_rail = False

    def _value_at(self, x: float) -> int:
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        groove = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderGroove,
            self,
        )
        span = max(1, groove.width() - 1)
        offset = max(0, min(span, round(x - groove.left())))
        return QStyle.sliderValueFromPosition(
            self.minimum(),
            self.maximum(),
            offset,
            span,
            option.upsideDown,
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderHandle,
            self,
        )
        if handle.contains(event.position().toPoint()):
            super().mousePressEvent(event)
            return

        self._tracking_rail = True
        self.setSliderDown(True)
        self.setSliderPosition(self._value_at(event.position().x()))
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._tracking_rail:
            self.setSliderPosition(self._value_at(event.position().x()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._tracking_rail and event.button() == Qt.MouseButton.LeftButton:
            self._tracking_rail = False
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class Win32InputBridge(QObject):
    """Forward input addressed to mpv's native child HWNDs back to Qt."""

    filesDropped = Signal(list)
    clicked = Signal()
    doubleClicked = Signal()
    wheelDelta = Signal(int)
    keyPressed = Signal(int, bool)
    keyReleased = Signal(int)

    WM_LBUTTONUP = 0x0202
    WM_LBUTTONDBLCLK = 0x0203
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    WM_MOUSEWHEEL = 0x020A
    WM_SYSKEYDOWN = 0x0104
    WM_SYSKEYUP = 0x0105
    WM_DROPFILES = 0x0233
    GWLP_WNDPROC = -4
    KEYBOARD_KEYS = {0x20, 0x25, 0x26, 0x27, 0x28}

    def __init__(self, host_hwnd: int, parent: QWidget) -> None:
        super().__init__(parent)
        self._host_hwnd = ctypes.c_void_p(host_hwnd)
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self._old_procs: dict[int, int] = {}
        self._callbacks: dict[int, object] = {}
        self._suppress_up: set[int] = set()
        self._last_click: tuple[int, float, int, int] | None = None
        self._declare_api()

        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(125)
        self._scan_timer.timeout.connect(self._install_children)
        self._scan_timer.start()
        self._install_children()

    def _declare_api(self) -> None:
        hwnd = ctypes.c_void_p
        lresult = ctypes.c_ssize_t
        self._user32.EnumChildWindows.argtypes = [
            hwnd,
            ctypes.WINFUNCTYPE(ctypes.c_int, hwnd, ctypes.c_ssize_t),
            ctypes.c_ssize_t,
        ]
        self._user32.EnumChildWindows.restype = ctypes.c_int
        self._user32.SetWindowLongPtrW.argtypes = [hwnd, ctypes.c_int, hwnd]
        self._user32.SetWindowLongPtrW.restype = hwnd
        self._user32.CallWindowProcW.argtypes = [
            hwnd, hwnd, ctypes.c_uint, ctypes.c_size_t, lresult
        ]
        self._user32.CallWindowProcW.restype = lresult
        self._user32.IsWindow.argtypes = [hwnd]
        self._user32.IsWindow.restype = ctypes.c_int
        self._shell32.DragAcceptFiles.argtypes = [hwnd, ctypes.c_int]
        self._shell32.DragAcceptFiles.restype = None
        self._shell32.DragQueryFileW.argtypes = [
            hwnd, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_uint
        ]
        self._shell32.DragQueryFileW.restype = ctypes.c_uint
        self._shell32.DragFinish.argtypes = [hwnd]
        self._shell32.DragFinish.restype = None
        self._user32.GetDoubleClickTime.argtypes = []
        self._user32.GetDoubleClickTime.restype = ctypes.c_uint
        self._user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        self._user32.GetSystemMetrics.restype = ctypes.c_int

    def _install_children(self) -> None:
        window_proc_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
        )

        def collect(hwnd, _lparam):
            numeric = int(hwnd or 0)
            if numeric:
                self._subclass(numeric, window_proc_type)
            return True

        enum_callback = ctypes.WINFUNCTYPE(
            ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t
        )(collect)
        self._user32.EnumChildWindows(self._host_hwnd, enum_callback, 0)

    def _subclass(self, hwnd_value: int, callback_type) -> None:
        if hwnd_value in self._old_procs:
            return
        hwnd = ctypes.c_void_p(hwnd_value)

        @callback_type
        def window_proc(target, message, wparam, lparam):
            if message == self.WM_MOUSEWHEEL:
                delta = ctypes.c_short((wparam >> 16) & 0xFFFF).value
                self.wheelDelta.emit(delta)
                return 0
            if (
                message in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN)
                and wparam in self.KEYBOARD_KEYS
            ):
                self.keyPressed.emit(int(wparam), bool((lparam >> 30) & 1))
                return 0
            if (
                message in (self.WM_KEYUP, self.WM_SYSKEYUP)
                and wparam in self.KEYBOARD_KEYS
            ):
                self.keyReleased.emit(int(wparam))
                return 0
            if message == self.WM_LBUTTONDBLCLK:
                self._last_click = None
                self._suppress_up.add(hwnd_value)
                self.doubleClicked.emit()
            elif message == self.WM_LBUTTONUP:
                if hwnd_value in self._suppress_up:
                    self._suppress_up.discard(hwnd_value)
                else:
                    x = ctypes.c_short(lparam & 0xFFFF).value
                    y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                    now = time.monotonic()
                    previous = self._last_click
                    max_x = max(1, self._user32.GetSystemMetrics(36))
                    max_y = max(1, self._user32.GetSystemMetrics(37))
                    interval = self._user32.GetDoubleClickTime() / 1000
                    if (
                        previous
                        and previous[0] == hwnd_value
                        and now - previous[1] <= interval
                        and abs(x - previous[2]) <= max_x
                        and abs(y - previous[3]) <= max_y
                    ):
                        self._last_click = None
                        self.doubleClicked.emit()
                    else:
                        self._last_click = (hwnd_value, now, x, y)
                        self.clicked.emit()
            elif message == self.WM_DROPFILES:
                self._emit_drop_files(ctypes.c_void_p(wparam))
                return 0

            old_proc = self._old_procs.get(hwnd_value)
            if not old_proc:
                return 0
            return self._user32.CallWindowProcW(
                ctypes.c_void_p(old_proc),
                target,
                message,
                wparam,
                lparam,
            )

        callback_ptr = ctypes.cast(window_proc, ctypes.c_void_p)
        ctypes.set_last_error(0)
        previous = self._user32.SetWindowLongPtrW(
            hwnd, self.GWLP_WNDPROC, callback_ptr
        )
        error = ctypes.get_last_error()
        if not previous and error:
            return
        self._old_procs[hwnd_value] = int(previous or 0)
        self._callbacks[hwnd_value] = window_proc
        self._shell32.DragAcceptFiles(hwnd, True)

    def _emit_drop_files(self, drop_handle: ctypes.c_void_p) -> None:
        paths: list[str] = []
        try:
            count = self._shell32.DragQueryFileW(drop_handle, 0xFFFFFFFF, None, 0)
            for index in range(count):
                buffer = ctypes.create_unicode_buffer(32768)
                length = self._shell32.DragQueryFileW(
                    drop_handle,
                    index,
                    ctypes.cast(buffer, ctypes.c_wchar_p),
                    len(buffer),
                )
                if length:
                    paths.append(buffer.value)
        finally:
            self._shell32.DragFinish(drop_handle)
        if paths:
            self.filesDropped.emit(paths)

    def close(self) -> None:
        self._scan_timer.stop()
        for hwnd_value, old_proc in tuple(self._old_procs.items()):
            hwnd = ctypes.c_void_p(hwnd_value)
            if self._user32.IsWindow(hwnd) and old_proc:
                self._user32.SetWindowLongPtrW(
                    hwnd, self.GWLP_WNDPROC, ctypes.c_void_p(old_proc)
                )
        self._old_procs.clear()
        self._callbacks.clear()
        self._suppress_up.clear()
        self._last_click = None
