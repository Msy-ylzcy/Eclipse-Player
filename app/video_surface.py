from __future__ import annotations

import ctypes
import os

from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QMouseEvent, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import QLabel, QSlider, QWidget


_QT_KEY_TO_VK = {
    Qt.Key.Key_Space: 0x20,
    Qt.Key.Key_Left: 0x25,
    Qt.Key.Key_Up: 0x26,
    Qt.Key.Key_Right: 0x27,
    Qt.Key.Key_Down: 0x28,
}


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
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)
        self.setMinimumSize(480, 270)
        self._input_bridge: Win32InputBridge | None = None
        self._suppress_next_release = False

    def install_input_bridge(self) -> None:
        if os.name == "nt" and self._input_bridge is None:
            self._input_bridge = Win32InputBridge(int(self.winId()), self)

    def remove_input_bridge(self) -> None:
        if self._input_bridge:
            self._input_bridge.close()
            self._input_bridge = None

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and isinstance(event, QKeyEvent)
            and event.key() in _QT_KEY_TO_VK
        ):
            event.accept()
            return True
        return super().event(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._suppress_next_release:
                self._suppress_next_release = False
            else:
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._suppress_next_release = True
            self.doubleClicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta:
            self.wheelDelta.emit(delta)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        vk = _QT_KEY_TO_VK.get(event.key())
        if vk is not None:
            self.keyPressed.emit(vk, event.isAutoRepeat())
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        vk = _QT_KEY_TO_VK.get(event.key())
        if vk is not None:
            if not event.isAutoRepeat():
                self.keyReleased.emit(vk)
            event.accept()
            return
        super().keyReleaseEvent(event)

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
    """Warm custom-painted timeline rail with click-anywhere seek and hover time preview."""

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self._tracking_rail = False
        self._hovered = False
        self._hover_x: float | None = None
        self._hover_formatter = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setFixedHeight(24)

        self._preview_pill = QLabel(self, Qt.WindowType.ToolTip)
        self._preview_pill.setObjectName("seekPreviewPill")
        self._preview_pill.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        self._preview_pill.setAttribute(
            Qt.WidgetAttribute.WA_ShowWithoutActivating, True
        )
        self._preview_pill.setStyleSheet(
            "QLabel#seekPreviewPill {"
            "  background: #22211f; color: #f2f0ea;"
            "  border: 1px solid #383530; border-radius: 6px;"
            "  padding: 3px 7px;"
            "  font-family: 'Cascadia Mono', Consolas, monospace;"
            "  font-size: 11px;"
            "}"
        )
        self._preview_pill.hide()

    def set_hover_formatter(self, formatter) -> None:
        self._hover_formatter = formatter

    def _rail_bounds(self) -> tuple[float, float]:
        margin = 8.0
        return margin, max(margin + 1.0, float(self.width()) - margin)

    def _value_at(self, x: float) -> int:
        left, right = self._rail_bounds()
        ratio = max(0.0, min(1.0, (x - left) / (right - left)))
        return round(self.minimum() + ratio * (self.maximum() - self.minimum()))

    def _update_hover_pill(self, x: float) -> None:
        if not self._hover_formatter or not self.isVisible():
            self._preview_pill.hide()
            return
        left, right = self._rail_bounds()
        clamped_x = max(left, min(right, x))
        ratio = (clamped_x - left) / (right - left)
        text = self._hover_formatter(ratio)
        if not text:
            self._preview_pill.hide()
            return
        self._preview_pill.setText(text)
        self._preview_pill.adjustSize()
        global_top = self.mapToGlobal(QPoint(round(clamped_x), 0))
        pill_x = global_top.x() - self._preview_pill.width() // 2
        pill_y = global_top.y() - self._preview_pill.height() - 6
        self._preview_pill.move(pill_x, pill_y)
        if not self._preview_pill.isVisible():
            self._preview_pill.show()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._hover_x = None
        if not self._tracking_rail:
            self._preview_pill.hide()
        self.update()
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:
        self._preview_pill.hide()
        super().hideEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._tracking_rail = True
        self._hover_x = event.position().x()
        self.setSliderDown(True)
        self.setSliderPosition(self._value_at(event.position().x()))
        self._update_hover_pill(event.position().x())
        self.update()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._hover_x = event.position().x()
        if self._tracking_rail:
            self.setSliderPosition(self._value_at(event.position().x()))
            self._update_hover_pill(event.position().x())
            self.update()
            event.accept()
            return
        self._update_hover_pill(event.position().x())
        self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._tracking_rail and event.button() == Qt.MouseButton.LeftButton:
            self._tracking_rail = False
            self.setSliderDown(False)
            if not self._hovered:
                self._preview_pill.hide()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        left, right = self._rail_bounds()
        cy = self.height() / 2.0
        active = self._hovered or self._tracking_rail
        track_h = 5.4 if active else 3.8
        span = max(1, self.maximum() - self.minimum())
        current_value = self.sliderPosition() if self.isSliderDown() else self.value()
        ratio = max(0.0, min(1.0, (current_value - self.minimum()) / span))
        knob_x = left + ratio * (right - left)

        # Base rail
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#2c2a27")))
        painter.drawRoundedRect(
            QRectF(left, cy - track_h / 2.0, right - left, track_h),
            track_h / 2.0,
            track_h / 2.0,
        )

        # Subtle hover ghost fill ahead of current progress
        if self._hovered and self._hover_x is not None and not self._tracking_rail:
            hx = max(left, min(right, self._hover_x))
            if hx > knob_x:
                painter.setBrush(QBrush(QColor(242, 240, 234, 34)))
                painter.drawRoundedRect(
                    QRectF(knob_x, cy - track_h / 2.0, hx - knob_x, track_h),
                    track_h / 2.0,
                    track_h / 2.0,
                )

        # Warm terracotta progress fill
        if knob_x > left:
            fill = QColor("#e38869" if active else "#d97757")
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(
                QRectF(left, cy - track_h / 2.0, knob_x - left, track_h),
                track_h / 2.0,
                track_h / 2.0,
            )

        # Thumb handle
        radius = 6.2 if active else 4.6
        if self.hasFocus():
            painter.setPen(QPen(QColor("#5b9cf5"), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(knob_x, cy), radius + 2.6, radius + 2.6)

        painter.setPen(QPen(QColor("#1a1a19"), 1.6))
        painter.setBrush(QBrush(QColor("#f5f3ee" if active else "#ebe8e1")))
        painter.drawEllipse(QPointF(knob_x, cy), radius, radius)


class Win32InputBridge(QObject):
    """Make libmpv's foreign-thread child HWNDs input-transparent without hooking WndProc.

    Installing a Python ctypes WndProc onto libmpv's VO-thread HWND causes a
    classic Python-GIL vs. cross-thread SendMessage deadlock whenever Qt resizes,
    opens a drawer/menu, or enters fullscreen. Setting WS_DISABLED via EnableWindow
    routes all mouse, wheel, keyboard focus, and drag-and-drop input directly to
    VideoSurface on Qt's main thread with zero foreign-thread Python callbacks.
    """

    GWL_STYLE = -16
    WS_DISABLED = 0x08000000

    def __init__(self, host_hwnd: int, parent: QWidget) -> None:
        super().__init__(parent)
        self._host_hwnd = ctypes.c_void_p(host_hwnd)
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._managed_children: set[int] = set()
        self._declare_api()

        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(125)
        self._scan_timer.timeout.connect(self._disable_children)
        self._scan_timer.start()
        self._disable_children()

    def _declare_api(self) -> None:
        hwnd = ctypes.c_void_p
        self._user32.EnumChildWindows.argtypes = [
            hwnd,
            ctypes.WINFUNCTYPE(ctypes.c_int, hwnd, ctypes.c_ssize_t),
            ctypes.c_ssize_t,
        ]
        self._user32.EnumChildWindows.restype = ctypes.c_int
        self._user32.GetWindowLongW.argtypes = [hwnd, ctypes.c_int]
        self._user32.GetWindowLongW.restype = ctypes.c_long
        self._user32.EnableWindow.argtypes = [hwnd, ctypes.c_int]
        self._user32.EnableWindow.restype = ctypes.c_int
        self._user32.IsWindow.argtypes = [hwnd]
        self._user32.IsWindow.restype = ctypes.c_int

    @property
    def managed_children(self) -> list[int]:
        return [
            hwnd_value
            for hwnd_value in self._managed_children
            if self._user32.IsWindow(ctypes.c_void_p(hwnd_value))
        ]

    def _disable_children(self) -> None:
        def collect(hwnd, _lparam):
            numeric = int(hwnd or 0)
            if numeric:
                style = self._user32.GetWindowLongW(
                    ctypes.c_void_p(numeric), self.GWL_STYLE
                )
                if not (style & self.WS_DISABLED):
                    self._user32.EnableWindow(ctypes.c_void_p(numeric), 0)
                self._managed_children.add(numeric)
            return True

        enum_callback = ctypes.WINFUNCTYPE(
            ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t
        )(collect)
        self._user32.EnumChildWindows(self._host_hwnd, enum_callback, 0)

    def close(self) -> None:
        self._scan_timer.stop()
        self._managed_children.clear()
