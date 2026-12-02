from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QSlider,
    QStyle,
    QStyleOptionComboBox,
    QWidget,
)

from .icons import render_eclipse_badge_pixmap


class EclipseBrandBadge(QWidget):
    """Crisp high-DPI Eclipse emblem in the quiet top header."""

    def __init__(self, size: int = 20, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        pixmap = render_eclipse_badge_pixmap(self._size, scale=2)
        painter.drawPixmap(0, 0, self._size, self._size, pixmap)


class WarmCheckBox(QCheckBox):
    """QCheckBox with an anti-aliased terracotta fill and crisp vector checkmark."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(max(hint.width() + 4, 24), max(hint.height(), 24))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        box_size = 15.0
        box_y = (self.height() - box_size) / 2.0
        box_rect = QRectF(1.0, box_y, box_size, box_size)
        checked = self.isChecked()
        hovered = self.underMouse() and self.isEnabled()
        focused = self.hasFocus()

        if focused:
            focus_rect = box_rect.adjusted(-2.0, -2.0, 2.0, 2.0)
            painter.setPen(QPen(QColor("#5b9cf5"), 1.3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(focus_rect, 5.0, 5.0)

        if checked:
            fill = QColor("#e38869" if hovered else "#d97757")
            if not self.isEnabled():
                fill = QColor("#5c443b")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(box_rect, 4.0, 4.0)

            check_pen = QPen(QColor("#141413"), 1.85)
            check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(check_pen)
            path = QPainterPath()
            path.moveTo(box_rect.left() + 3.4, box_rect.top() + 7.7)
            path.lineTo(box_rect.left() + 6.4, box_rect.top() + 10.6)
            path.lineTo(box_rect.left() + 11.7, box_rect.top() + 4.7)
            painter.drawPath(path)
        else:
            bg = QColor("#2a2926" if hovered else "#1e1d1b")
            border = QColor("#68645d" if hovered else "#46443f")
            painter.setPen(QPen(border, 1.2))
            painter.setBrush(QBrush(bg))
            painter.drawRoundedRect(box_rect, 4.0, 4.0)

        text_color = QColor("#d9d5cd" if self.isEnabled() else "#6d6962")
        painter.setPen(text_color)
        painter.setFont(self.font())
        text_rect = QRectF(
            box_rect.right() + 7.0,
            0.0,
            max(0.0, self.width() - box_rect.right() - 7.0),
            float(self.height()),
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.text(),
        )


class WarmComboBox(QComboBox):
    """QComboBox with a clean painted chevron instead of chunky Fusion arrows."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        arrow_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            option,
            QStyle.SubControl.SC_ComboBoxArrow,
            self,
        )
        if not arrow_rect.isValid():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = arrow_rect.center().x()
        cy = arrow_rect.center().y() + 0.5
        color = "#d6d2c9" if (self.underMouse() and self.isEnabled()) else "#8f8a82"
        pen = QPen(QColor(color), 1.45)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        path = QPainterPath()
        path.moveTo(cx - 3.6, cy - 1.6)
        path.lineTo(cx, cy + 2.0)
        path.lineTo(cx + 3.6, cy - 1.6)
        painter.drawPath(path)


class WarmDoubleSpinBox(QDoubleSpinBox):
    """Clean borderless-stepper QDoubleSpinBox using dedicated +/- neighbors."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)


class VolumeSlider(QSlider):
    """Refined warm horizontal slider with click-anywhere positioning and boost tint."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(22)
        self.setMouseTracking(True)
        self._hovered = False
        self._dragging = False

    def _rail_bounds(self) -> tuple[float, float]:
        margin = 7.0
        return margin, max(margin + 1.0, float(self.width()) - margin)

    def _value_at(self, x: float) -> int:
        left, right = self._rail_bounds()
        ratio = max(0.0, min(1.0, (x - left) / (right - left)))
        return round(self.minimum() + ratio * (self.maximum() - self.minimum()))

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.setSliderDown(True)
            self.setValue(self._value_at(event.position().x()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self.setValue(self._value_at(event.position().x()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        left, right = self._rail_bounds()
        cy = self.height() / 2.0
        track_h = 4.4 if (self._hovered or self._dragging) else 3.6
        span = max(1, self.maximum() - self.minimum())
        ratio = max(0.0, min(1.0, (self.value() - self.minimum()) / span))
        knob_x = left + ratio * (right - left)

        # Background rail
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#2f2d2a")))
        painter.drawRoundedRect(
            QRectF(left, cy - track_h / 2.0, right - left, track_h),
            track_h / 2.0,
            track_h / 2.0,
        )

        # Active fill (warm ivory up to 100%, transitions gently to clay when boosted > 100%)
        fill_color = QColor("#d97757" if self.value() > 100 else "#cfc9be")
        if self._hovered or self._dragging:
            fill_color = QColor("#e38869" if self.value() > 100 else "#ece8e0")
        if knob_x > left:
            painter.setBrush(QBrush(fill_color))
            painter.drawRoundedRect(
                QRectF(left, cy - track_h / 2.0, knob_x - left, track_h),
                track_h / 2.0,
                track_h / 2.0,
            )

        # Subtle 100% unity tick mark when range > 100
        if self.maximum() > 100:
            unity_x = left + ((100 - self.minimum()) / span) * (right - left)
            painter.setPen(QPen(QColor("#4a4741"), 1.0))
            painter.drawLine(QPointF(unity_x, cy - 5.0), QPointF(unity_x, cy - 2.8))

        # Thumb
        r = 5.4 if (self._hovered or self._dragging) else 4.4
        if self.hasFocus():
            painter.setPen(QPen(QColor("#5b9cf5"), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(knob_x, cy), r + 2.4, r + 2.4)

        painter.setPen(QPen(QColor("#1a1a19"), 1.5))
        painter.setBrush(QBrush(QColor("#f3f1ec")))
        painter.drawEllipse(QPointF(knob_x, cy), r, r)
