"""液态玻璃风格的基础控件与动效

Qt 无法像浏览器那样对背景做实时折射，这里用「环境色光斑 + 半透明玻璃层 +
边缘高光 + 缓动动画」来近似 Liquid Glass 的观感。
"""
from __future__ import annotations

import math

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QMovie,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

GLASS_LIGHT = {
    "track_off": "#d7dbe4",
    "knob": "#ffffff",
    "label": "#0f1115",
    "label_off": "#61666b",
}

GLASS_DARK = {
    "track_off": "#3a3a3d",
    "knob": "#f4f5f7",
    "label": "#f9fafb",
    "label_off": "#a1a1a6",
}

# 背景光斑：工程批改为蓝紫冷色，教学批改为琥珀暖色
BACKDROPS = {
    "light": {
        "engineering": {
            "base_top": "#f7f9fd",
            "base_bottom": "#eef2fa",
            "blobs": [
                (0.10, 0.04, 0.55, "#dbe4ff", 72),
                (0.93, 0.10, 0.48, "#ffe2ea", 52),
                (0.80, 0.96, 0.55, "#d7f5e9", 52),
                (0.16, 0.92, 0.45, "#e6e0ff", 48),
            ],
        },
        "teaching": {
            "base_top": "#fdf9f4",
            "base_bottom": "#f1f5f3",
            "blobs": [
                (0.12, 0.06, 0.55, "#ffe6c7", 68),
                (0.92, 0.12, 0.50, "#ffd9e4", 54),
                (0.80, 0.94, 0.55, "#cfeee5", 52),
                (0.18, 0.90, 0.46, "#e8e1ff", 44),
            ],
        },
    },
    "dark": {
        "engineering": {
            "base_top": "#111319",
            "base_bottom": "#0b0d11",
            "blobs": [
                (0.14, 0.08, 0.62, "#2b3a67", 62),
                (0.90, 0.16, 0.52, "#4a2340", 48),
                (0.76, 0.90, 0.60, "#123c34", 48),
                (0.20, 0.86, 0.50, "#2a2550", 44),
            ],
        },
        "teaching": {
            "base_top": "#141210",
            "base_bottom": "#0c1112",
            "blobs": [
                (0.12, 0.08, 0.60, "#5c3f1f", 58),
                (0.90, 0.14, 0.52, "#552636", 48),
                (0.78, 0.92, 0.56, "#0f3d36", 46),
                (0.20, 0.86, 0.50, "#2b2550", 42),
            ],
        },
    },
}


def _cover_size(source_w: int, source_h: int, target_w: int, target_h: int) -> QSize:
    """按「填满窗口」计算缩放尺寸（保持比例）。"""
    if source_w <= 0 or source_h <= 0:
        return QSize(target_w, target_h)
    scale = max(target_w / source_w, target_h / source_h)
    return QSize(
        max(1, round(source_w * scale)), max(1, round(source_h * scale))
    )


class GlassBackdrop(QWidget):
    """页面底层：柔和渐变 + 缓慢流动的环境光斑 + 可选背景图片。"""

    def __init__(self, mode: str = "light", parent=None) -> None:
        super().__init__(parent)
        self._theme = "dark" if mode == "dark" else "light"
        self._mode_theme = "engineering"
        self._phase = 0.0
        self._static: QPixmap | None = None
        self._blobs: QPixmap | None = None
        self._pad = 0
        self._image_path = ""
        self._image: QImage | None = None
        self._image_scaled: QPixmap | None = None
        self._image_key: tuple | None = None
        self._movie: QMovie | None = None
        self._movie_size = QSize()
        self._movie_target = QSize()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------ settings
    def set_mode(self, mode: str) -> None:
        """亮色 / 暗色主题。"""
        theme = "dark" if mode == "dark" else "light"
        if theme == self._theme:
            return
        self._theme = theme
        self._invalidate()
        self.update()

    def set_mode_theme(self, mode: str) -> None:
        """工程批改 / 教学批改，切换背景色调。"""
        mode = mode if mode in ("engineering", "teaching") else "engineering"
        if mode == self._mode_theme:
            return
        self._mode_theme = mode
        self._invalidate()
        self.update()

    def set_background_image(self, path: str) -> None:
        path = str(path or "")
        if path == self._image_path:
            return
        self._image_path = path
        self._image_key = None
        self._image_scaled = None
        self._image = None
        if self._movie is not None:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None

        if path:
            suffix = path.rsplit(".", 1)[-1].lower() if "." in path else ""
            if suffix == "gif":
                movie = QMovie(path, parent=self)
                probe = QImage(path)
                if not probe.isNull():
                    self._movie_size = probe.size()
                movie.frameChanged.connect(self.update)
                self._movie = movie
                self._apply_movie_scale()
                movie.start()
            else:
                image = QImage(path)
                if not image.isNull():
                    self._image = image
        self.update()

    # -------------------------------------------------------------- drawing
    def _palette(self) -> dict:
        return BACKDROPS[self._theme][self._mode_theme]

    def _invalidate(self) -> None:
        self._static = None
        self._blobs = None
        self._image_key = None

    def _tick(self) -> None:
        self._phase += 0.012
        if self._phase > 6.28318:
            self._phase -= 6.28318
        self.update()

    def showEvent(self, event) -> None:
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:
        self._invalidate()
        self._apply_movie_scale()
        super().resizeEvent(event)

    def _apply_movie_scale(self) -> None:
        if self._movie is None or not self._movie_size.isValid():
            return
        target = _cover_size(
            self._movie_size.width(),
            self._movie_size.height(),
            max(1, self.width()),
            max(1, self.height()),
        )
        if target != self._movie_target:
            self._movie_target = target
            self._movie.setScaledSize(target)

    def _ensure_static(self) -> None:
        w, h = max(1, self.width()), max(1, self.height())
        if self._static is not None and self._static.size() == QSize(w, h):
            return
        palette = self._palette()
        pixmap = QPixmap(w, h)
        painter = QPainter(pixmap)
        base = QLinearGradient(0, 0, 0, h)
        base.setColorAt(0.0, QColor(palette["base_top"]))
        base.setColorAt(1.0, QColor(palette["base_bottom"]))
        painter.fillRect(QRectF(0, 0, w, h), base)
        painter.end()
        self._static = pixmap

    def _ensure_blobs(self) -> None:
        w, h = max(1, self.width()), max(1, self.height())
        pad = int(max(w, h) * 0.06)
        if self._blobs is not None and self._pad == pad and self._blobs.size() == QSize(
            w + pad * 2, h + pad * 2
        ):
            return

        pixmap = QPixmap(w + pad * 2, h + pad * 2)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        for cx, cy, radius, color, alpha in self._palette()["blobs"]:
            center = QPointF(pad + w * cx, pad + h * cy)
            r = max(w, h) * radius * 0.48
            grad = QRadialGradient(center, r)
            inner = QColor(color)
            inner.setAlpha(alpha)
            outer = QColor(color)
            outer.setAlpha(0)
            grad.setColorAt(0.0, inner)
            grad.setColorAt(0.65, QColor(color).darker(100))
            grad.setColorAt(1.0, outer)
            painter.setBrush(grad)
            painter.drawEllipse(center, r, r)
        painter.end()
        self._blobs = pixmap
        self._pad = pad

    def _scaled_image(self) -> QPixmap | None:
        if self._image is None:
            return None
        w, h = max(1, self.width()), max(1, self.height())
        key = (self._image.cacheKey(), w, h)
        if self._image_key != key or self._image_scaled is None:
            size = _cover_size(self._image.width(), self._image.height(), w, h)
            self._image_scaled = QPixmap.fromImage(
                self._image.scaled(
                    size,
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            self._image_key = key
        return self._image_scaled

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = max(1, self.width()), max(1, self.height())

        self._ensure_static()
        painter.drawPixmap(0, 0, self._static)

        has_image = False
        if self._movie is not None:
            frame = self._movie.currentPixmap()
            if not frame.isNull():
                has_image = True
                painter.drawPixmap(
                    (w - frame.width()) // 2, (h - frame.height()) // 2, frame
                )
        elif self._image is not None:
            image = self._scaled_image()
            if image is not None:
                has_image = True
                painter.drawPixmap(
                    (w - image.width()) // 2, (h - image.height()) // 2, image
                )

        if has_image:
            # 压一层薄雾，保证前景文字与卡片对比度
            overlay = (
                QColor(255, 255, 255, 46)
                if self._theme == "light"
                else QColor(8, 10, 14, 96)
            )
            painter.fillRect(self.rect(), overlay)

        self._ensure_blobs()
        dx = math.sin(self._phase) * w * 0.018
        dy = math.cos(self._phase * 0.77 + 1.1) * h * 0.016
        opacity = 0.92 + 0.08 * math.sin(self._phase * 0.6)
        if has_image:
            opacity *= 0.55
        painter.setOpacity(max(0.0, min(1.0, opacity)))
        painter.drawPixmap(
            int(-self._pad + dx), int(-self._pad + dy), self._blobs
        )


class GlassSwitch(QWidget):
    """带滑块的玻璃开关：轨道与滑块都有缓动动画。"""

    toggled = Signal(bool)

    def __init__(self, text: str, checked: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._text = text
        self._checked = bool(checked)
        self._progress = 1.0 if checked else 0.0
        self._hover = False
        self._mode = "light"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(28)
        self._anim = QPropertyAnimation(self, b"progress", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self.update()

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, animate: bool = False) -> None:
        checked = bool(checked)
        if checked == self._checked:
            return
        self._checked = checked
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._progress)
            self._anim.setEndValue(1.0 if checked else 0.0)
            self._anim.start()
        else:
            self._progress = 1.0 if checked else 0.0
            self.update()
        self.toggled.emit(checked)

    def _get_progress(self) -> float:
        return self._progress

    def _set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    progress = Property(float, _get_progress, _set_progress)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked, animate=True)
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def sizeHint(self):
        from PySide6.QtCore import QSize

        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(12)
        width = self.fontMetrics().horizontalAdvance(self._text) + 56
        return QSize(width, 28)

    def paintEvent(self, event) -> None:
        palette = GLASS_DARK if self._mode == "dark" else GLASS_LIGHT
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(palette["label"] if self._checked else palette["label_off"]))
        height = self.height()
        painter.drawText(
            QRectF(0, 0, self.width() - 48, height),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self._text,
        )

        track_w, track_h = 38.0, 22.0
        track = QRectF(self.width() - track_w, (height - track_h) / 2, track_w, track_h)

        off = QColor(palette["track_off"])
        on = QColor("#4176e6") if self._mode != "dark" else QColor("#7aaaff")
        blend = QColor(
            round(off.red() + (on.red() - off.red()) * self._progress),
            round(off.green() + (on.green() - off.green()) * self._progress),
            round(off.blue() + (on.blue() - off.blue()) * self._progress),
        )
        if self._hover:
            blend = blend.lighter(106)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blend)
        painter.drawRoundedRect(track, track_h / 2, track_h / 2)

        # 边缘高光：玻璃质感的关键
        rim = QLinearGradient(track.topLeft(), track.bottomLeft())
        rim.setColorAt(0.0, QColor(255, 255, 255, 120))
        rim.setColorAt(0.5, QColor(255, 255, 255, 0))
        painter.setBrush(rim)
        painter.drawRoundedRect(track.adjusted(0.5, 0.5, -0.5, -0.5), track_h / 2, track_h / 2)

        knob_d = 18.0
        left = track.left() + 2 + self._progress * (track_w - knob_d - 4)
        knob = QRectF(left, track.top() + 2, knob_d, knob_d)
        painter.setBrush(QColor(0, 0, 0, 28))
        painter.drawEllipse(knob.adjusted(-0.5, 1.0, 0.5, 1.5))
        knob_grad = QLinearGradient(knob.topLeft(), knob.bottomRight())
        knob_grad.setColorAt(0.0, QColor(palette["knob"]))
        knob_grad.setColorAt(1.0, QColor(palette["knob"]).darker(108))
        painter.setBrush(knob_grad)
        painter.drawEllipse(knob)


class ShimmerBar(QWidget):
    """不确定进度条：一道高光在轨道上循环流动。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._offset = 0.0
        self._mode = "light"
        self.setFixedHeight(3)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self.update()

    def start(self) -> None:
        self.show()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def _tick(self) -> None:
        self._offset = (self._offset + 0.012) % 1.0
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = max(1, self.width()), max(1, self.height())
        track = QColor("#e8eaf0") if self._mode != "dark" else QColor("#2c2c2e")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)

        accent = QColor("#4176e6") if self._mode != "dark" else QColor("#7aaaff")
        band = w * 0.35
        x = self._offset * (w + band) - band
        grad = QLinearGradient(x, 0, x + band, 0)
        grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        grad.setColorAt(0.5, accent)
        grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setBrush(grad)
        painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)


class ModePill(QWidget):
    """椭圆胶囊模式切换：工程批改 / 教学批改。

    高亮块随选择在两端之间缓动滑动，配合玻璃描边形成气泡感。
    """

    changed = Signal(str)
    MODES = (("engineering", "工程批改"), ("teaching", "教学批改"))

    def __init__(self, mode: str = "engineering", parent=None) -> None:
        super().__init__(parent)
        self._mode = mode if mode in ("engineering", "teaching") else "engineering"
        self._theme = "light"
        self._offset = 0.0 if self._mode == "engineering" else 1.0
        self._hover_index = -1
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setFixedHeight(38)
        self.setMinimumWidth(236)
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def set_mode(self, mode: str, animate: bool = True) -> None:
        if mode not in ("engineering", "teaching"):
            return
        target = 0.0 if mode == "engineering" else 1.0
        if mode == self._mode:
            return
        self._mode = mode
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._offset)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._offset = target
            self.update()
        self.changed.emit(mode)

    def set_theme(self, mode: str) -> None:
        self._theme = "dark" if mode == "dark" else "light"
        self.update()

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = max(0.0, min(1.0, float(value)))
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def sizeHint(self):
        from PySide6.QtCore import QSize

        return QSize(self.minimumWidth(), 38)

    def _segment_at(self, x: float) -> int:
        return 0 if x < self.width() / 2 else 1

    def mouseMoveEvent(self, event) -> None:
        index = self._segment_at(event.position().x())
        if index != self._hover_index:
            self._hover_index = index
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_index = -1
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._segment_at(event.position().x())
            self.set_mode(self.MODES[index][0])
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = float(self.width()), float(self.height())
        dark = self._theme == "dark"
        capsule = QRectF(0.5, 0.5, w - 1, h - 1)

        bg = QColor(255, 255, 255, 150) if not dark else QColor(255, 255, 255, 18)
        border = QColor(255, 255, 255, 205) if not dark else QColor(255, 255, 255, 30)
        painter.setPen(QPen(border, 1))
        painter.setBrush(bg)
        painter.drawRoundedRect(capsule, h / 2, h / 2)

        seg_w = (w - 8) / 2
        if self._hover_index >= 0:
            hovered = int(round(self._offset))
            if self._hover_index != hovered:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(
                    QColor(255, 255, 255, 70)
                    if not dark
                    else QColor(255, 255, 255, 12)
                )
                painter.drawRoundedRect(
                    QRectF(4 + self._hover_index * seg_w, 4, seg_w, h - 8),
                    (h - 8) / 2,
                    (h - 8) / 2,
                )

        active = QRectF(4 + self._offset * seg_w, 4, seg_w, h - 8)
        accent = QColor("#4176e6") if not dark else QColor("#7aaaff")
        grad = QLinearGradient(active.topLeft(), active.bottomLeft())
        grad.setColorAt(0.0, accent.lighter(114))
        grad.setColorAt(1.0, accent)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRoundedRect(active, (h - 8) / 2, (h - 8) / 2)

        highlight = QLinearGradient(active.topLeft(), active.bottomLeft())
        highlight.setColorAt(0.0, QColor(255, 255, 255, 70))
        highlight.setColorAt(0.45, QColor(255, 255, 255, 0))
        painter.setBrush(highlight)
        painter.drawRoundedRect(active.adjusted(1, 1, -1, -1), (h - 10) / 2, (h - 10) / 2)

        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        idle_color = QColor("#61666b") if not dark else QColor("#a1a1a6")
        for index, (_key, label) in enumerate(self.MODES):
            rect = QRectF(4 + index * seg_w, 4, seg_w, h - 8)
            is_active = abs(self._offset - index) < 0.5
            if is_active:
                painter.setPen(QColor("#ffffff") if not dark else QColor("#0f1115"))
            else:
                painter.setPen(idle_color)
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), label)


class NewTaskButton(QWidget):
    """侧栏「新建任务」按钮：DSH 风格的新建会话图标（气泡 + 加号）。"""

    clicked = Signal()

    def __init__(self, text: str = "新建任务", parent=None) -> None:
        super().__init__(parent)
        from PySide6.QtWidgets import QSizePolicy

        self._text = text
        self._hover = False
        self._theme = "light"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(34)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_theme(self, mode: str) -> None:
        self._theme = "dark" if mode == "dark" else "light"
        self.update()

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = float(self.width()), float(self.height())
        dark = self._theme == "dark"

        if self._hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(
                QColor(0, 0, 0, 12) if not dark else QColor(255, 255, 255, 18)
            )
            painter.drawRoundedRect(QRectF(0, 0, w, h), 10, 10)

        color = QColor("#3f4348") if not dark else QColor("#e5e7eb")
        painter.setPen(QPen(color, 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        ic = QRectF(12, (h - 12) / 2, 14, 11)
        bubble = QPainterPath()
        bubble.addRoundedRect(ic, 3.2, 3.2)
        tail = QPainterPath()
        tail.moveTo(ic.left() + 4.0, ic.bottom() - 0.4)
        tail.lineTo(ic.left() + 4.0, ic.bottom() + 3.2)
        tail.lineTo(ic.left() + 8.2, ic.bottom() - 0.4)
        tail.closeSubpath()
        painter.drawPath(bubble.united(tail))

        cy = ic.center().y()
        painter.drawLine(QPointF(ic.center().x(), cy - 3.0), QPointF(ic.center().x(), cy + 3.0))
        painter.drawLine(QPointF(ic.center().x() - 3.0, cy), QPointF(ic.center().x() + 3.0, cy))

        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(13)
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(
            QRectF(36, 0, w - 44, h),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self._text,
        )


def fade_in(widget: QWidget, duration: int = 180) -> None:
    """控件淡入：用于消息与页面切换。"""
    old = getattr(widget, "_fade_anim", None)
    if old is not None:
        old.stop()

    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))
    anim.start()
    widget._fade_anim = anim  # 持有引用，避免被回收
