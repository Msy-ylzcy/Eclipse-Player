from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)


def _render_pixmap(size: int, draw_fn, scale: int = 2) -> QPixmap:
    pixel_size = size * scale
    pixmap = QPixmap(pixel_size, pixel_size)
    pixmap.fill(Qt.GlobalColor.transparent)
    pixmap.setDevicePixelRatio(scale)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    draw_fn(painter, float(size))
    painter.end()
    return pixmap


def _stroke_pen(color: str, width: float = 1.6) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def make_icon(
    draw_fn,
    *,
    size: int = 18,
    color: str = "#e8e5de",
    disabled_color: str = "#5b5852",
) -> QIcon:
    icon = QIcon()
    icon.addPixmap(
        _render_pixmap(size, lambda p, s: draw_fn(p, s, color)),
        QIcon.Mode.Normal,
        QIcon.State.Off,
    )
    icon.addPixmap(
        _render_pixmap(size, lambda p, s: draw_fn(p, s, disabled_color)),
        QIcon.Mode.Disabled,
        QIcon.State.Off,
    )
    return icon


def render_eclipse_badge_pixmap(size: int, scale: int = 2) -> QPixmap:
    """Warm obsidian app emblem: luminous terracotta corona + eclipsed ivory crescent."""

    def draw(p: QPainter, s: float) -> None:
        pad = s * 0.055
        box = QRectF(pad, pad, s - pad * 2, s - pad * 2)
        radius = s * 0.24

        # Warm obsidian rounded tile with subtle warm rim
        p.setPen(QPen(QColor("#322f2b"), max(1.0, s * 0.025)))
        p.setBrush(QBrush(QColor("#171615")))
        p.drawRoundedRect(box, radius, radius)

        cx, cy = s * 0.50, s * 0.50
        r = s * 0.295

        # Subtle warm terracotta eclipsed corona disc shifted slightly upper-right
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#d97757")))
        p.drawEllipse(QPointF(cx + r * 0.16, cy - r * 0.08), r * 0.98, r * 0.98)

        # Warm ivory main solar/lunar disc
        p.setBrush(QBrush(QColor("#f2f0ea")))
        p.drawEllipse(QPointF(cx - r * 0.08, cy + r * 0.04), r * 0.94, r * 0.94)

        # Clean obsidian eclipsing shadow disc creating a poised crescent + terracotta rim
        p.setBrush(QBrush(QColor("#171615")))
        p.drawEllipse(QPointF(cx + r * 0.25, cy - r * 0.04), r * 0.78, r * 0.78)

        # Crisp centered play micro-accent inside the dark eclipse core (subtle & iconic)
        play = QPainterPath()
        px = cx + r * 0.13
        py = cy - r * 0.04
        pr = r * 0.26
        play.moveTo(px - pr * 0.45, py - pr * 0.85)
        play.lineTo(px + pr * 0.95, py)
        play.lineTo(px - pr * 0.45, py + pr * 0.85)
        play.closeSubpath()
        p.setBrush(QBrush(QColor("#d97757")))
        p.drawPath(play)

    return _render_pixmap(size, draw, scale=scale)


def eclipse_app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_eclipse_badge_pixmap(sz, scale=1))
    return icon


def play_icon(color: str = "#141413", size: int = 16) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        path = QPainterPath()
        # Optically shifted slightly right for visual centering
        path.moveTo(s * 0.31, s * 0.20)
        path.lineTo(s * 0.79, s * 0.50)
        path.lineTo(s * 0.31, s * 0.80)
        path.closeSubpath()
        p.setPen(QPen(QColor(c), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(QBrush(QColor(c)))
        p.drawPath(path)

    return make_icon(draw, size=size, color=color)


def pause_icon(color: str = "#141413", size: int = 16) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(c)))
        bar_w = s * 0.19
        bar_h = s * 0.56
        top = s * 0.22
        r = bar_w * 0.35
        p.drawRoundedRect(QRectF(s * 0.25, top, bar_w, bar_h), r, r)
        p.drawRoundedRect(QRectF(s * 0.56, top, bar_w, bar_h), r, r)

    return make_icon(draw, size=size, color=color)


def stop_icon(color: str = "#a6a198", size: int = 15) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(c)))
        margin = s * 0.26
        side = s - margin * 2
        p.drawRoundedRect(QRectF(margin, margin, side, side), s * 0.12, s * 0.12)

    return make_icon(draw, size=size, color=color)


def skip_back_icon(color: str = "#e8e5de", size: int = 18) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        pen = _stroke_pen(c, 1.55)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        # Clean open counter-clockwise arc
        rect = QRectF(s * 0.18, s * 0.20, s * 0.64, s * 0.64)
        p.drawArc(rect, 115 * 16, -295 * 16)
        # Small arrowhead pointing left-down at top-left of arc
        p.drawLine(QPointF(s * 0.35, s * 0.23), QPointF(s * 0.22, s * 0.22))
        p.drawLine(QPointF(s * 0.35, s * 0.23), QPointF(s * 0.31, s * 0.35))
        # Subtle crisp "5" in the center
        font = p.font()
        font.setFamily("Segoe UI")
        font.setPixelSize(max(7, round(s * 0.36)))
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(0, s * 0.06, s, s), Qt.AlignmentFlag.AlignCenter, "5")

    return make_icon(draw, size=size, color=color)


def skip_forward_icon(color: str = "#e8e5de", size: int = 18) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        pen = _stroke_pen(c, 1.55)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        rect = QRectF(s * 0.18, s * 0.20, s * 0.64, s * 0.64)
        p.drawArc(rect, 65 * 16, 295 * 16)
        p.drawLine(QPointF(s * 0.65, s * 0.23), QPointF(s * 0.78, s * 0.22))
        p.drawLine(QPointF(s * 0.65, s * 0.23), QPointF(s * 0.69, s * 0.35))
        font = p.font()
        font.setFamily("Segoe UI")
        font.setPixelSize(max(7, round(s * 0.36)))
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(0, s * 0.06, s, s), Qt.AlignmentFlag.AlignCenter, "5")

    return make_icon(draw, size=size, color=color)


def volume_icon(level: str = "high", color: str = "#d8d4cc", size: int = 17) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        pen = _stroke_pen(c, 1.5)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # Speaker body
        body = QPainterPath()
        body.moveTo(s * 0.16, s * 0.40)
        body.lineTo(s * 0.31, s * 0.40)
        body.lineTo(s * 0.50, s * 0.24)
        body.lineTo(s * 0.50, s * 0.76)
        body.lineTo(s * 0.31, s * 0.60)
        body.lineTo(s * 0.16, s * 0.60)
        body.closeSubpath()
        p.drawPath(body)

        if level == "mute":
            p.setPen(_stroke_pen("#d97757", 1.6))
            p.drawLine(QPointF(s * 0.65, s * 0.38), QPointF(s * 0.86, s * 0.62))
            p.drawLine(QPointF(s * 0.86, s * 0.38), QPointF(s * 0.65, s * 0.62))
        else:
            p.drawArc(QRectF(s * 0.51, s * 0.35, s * 0.20, s * 0.30), -50 * 16, 100 * 16)
            if level == "high":
                p.drawArc(QRectF(s * 0.53, s * 0.24, s * 0.32, s * 0.52), -50 * 16, 100 * 16)

    return make_icon(draw, size=size, color=color)


def audio_track_icon(color: str = "#c5c0b7", size: int = 15) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(_stroke_pen(c, 1.55))
        bars = ((0.20, 0.38, 0.62), (0.40, 0.22, 0.78), (0.60, 0.32, 0.68), (0.80, 0.42, 0.58))
        for x, y1, y2 in bars:
            p.drawLine(QPointF(s * x, s * y1), QPointF(s * x, s * y2))

    return make_icon(draw, size=size, color=color)


def subtitle_icon(color: str = "#c5c0b7", size: int = 15) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(_stroke_pen(c, 1.45))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(s * 0.13, s * 0.22, s * 0.74, s * 0.56), s * 0.12, s * 0.12)
        p.drawLine(QPointF(s * 0.26, s * 0.56), QPointF(s * 0.54, s * 0.56))
        p.drawLine(QPointF(s * 0.64, s * 0.56), QPointF(s * 0.74, s * 0.56))
        p.drawLine(QPointF(s * 0.26, s * 0.66), QPointF(s * 0.40, s * 0.66))
        p.drawLine(QPointF(s * 0.50, s * 0.66), QPointF(s * 0.74, s * 0.66))

    return make_icon(draw, size=size, color=color)


def open_folder_icon(color: str = "#e8e5de", size: int = 15) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(_stroke_pen(c, 1.45))
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(s * 0.15, s * 0.27)
        path.lineTo(s * 0.41, s * 0.27)
        path.lineTo(s * 0.49, s * 0.36)
        path.lineTo(s * 0.85, s * 0.36)
        path.lineTo(s * 0.85, s * 0.76)
        path.lineTo(s * 0.15, s * 0.76)
        path.closeSubpath()
        p.drawPath(path)

    return make_icon(draw, size=size, color=color)


def playlist_icon(color: str = "#c5c0b7", size: int = 15) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(_stroke_pen(c, 1.5))
        for y in (0.28, 0.50, 0.72):
            p.drawLine(QPointF(s * 0.18, s * y), QPointF(s * 0.82, s * y))

    return make_icon(draw, size=size, color=color)


def sliders_icon(color: str = "#c5c0b7", size: int = 15) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(_stroke_pen(c, 1.45))
        p.setBrush(QBrush(QColor("#1a1a19")))
        rows = ((0.30, 0.36), (0.52, 0.66), (0.74, 0.44))
        for y, knob_x in rows:
            p.drawLine(QPointF(s * 0.16, s * y), QPointF(s * 0.84, s * y))
            p.drawEllipse(QPointF(s * knob_x, s * y), s * 0.095, s * 0.095)

    return make_icon(draw, size=size, color=color)


def fullscreen_icon(is_fullscreen: bool = False, color: str = "#c5c0b7", size: int = 16) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(_stroke_pen(c, 1.5))
        a, b = s * 0.20, s * 0.40
        c1, c2 = s * 0.60, s * 0.80
        if not is_fullscreen:
            # Outward corners
            p.drawLine(QPointF(a, b), QPointF(a, a))
            p.drawLine(QPointF(a, a), QPointF(b, a))
            p.drawLine(QPointF(c1, a), QPointF(c2, a))
            p.drawLine(QPointF(c2, a), QPointF(c2, b))
            p.drawLine(QPointF(a, c1), QPointF(a, c2))
            p.drawLine(QPointF(a, c2), QPointF(b, c2))
            p.drawLine(QPointF(c1, c2), QPointF(c2, c2))
            p.drawLine(QPointF(c2, c2), QPointF(c2, c1))
        else:
            # Inward corners
            p.drawLine(QPointF(a, b), QPointF(b, b))
            p.drawLine(QPointF(b, b), QPointF(b, a))
            p.drawLine(QPointF(c1, a), QPointF(c1, b))
            p.drawLine(QPointF(c1, b), QPointF(c2, b))
            p.drawLine(QPointF(a, c1), QPointF(b, c1))
            p.drawLine(QPointF(b, c1), QPointF(b, c2))
            p.drawLine(QPointF(c1, c2), QPointF(c1, c1))
            p.drawLine(QPointF(c1, c1), QPointF(c2, c1))

    return make_icon(draw, size=size, color=color)


def chevron_icon(direction: str = "down", color: str = "#9e9990", size: int = 12) -> QIcon:
    def draw(p: QPainter, s: float, c: str) -> None:
        p.setPen(_stroke_pen(c, 1.5))
        path = QPainterPath()
        if direction == "up":
            path.moveTo(s * 0.22, s * 0.64)
            path.lineTo(s * 0.50, s * 0.36)
            path.lineTo(s * 0.78, s * 0.64)
        else:
            path.moveTo(s * 0.22, s * 0.38)
            path.lineTo(s * 0.50, s * 0.66)
            path.lineTo(s * 0.78, s * 0.38)
        p.drawPath(path)

    return make_icon(draw, size=size, color=color)
