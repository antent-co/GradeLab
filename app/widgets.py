"""液态玻璃风格的基础控件与动效

Qt 无法像浏览器那样对背景做实时折射，这里用「环境色光斑 + 半透明玻璃层 +
边缘高光 + 缓动动画」来近似 Liquid Glass 的观感。
"""
from __future__ import annotations

import math

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QObject,
    QParallelAnimationGroup,
    QPoint,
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
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from . import transitions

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


class ToggleSwitch(QCheckBox):
    """自绘滑动开关：QCheckBox 的选中语义 + 玻璃轨道/滑块动画。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setText("")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(40, 22)
        self._mode = "light"
        self._progress = 1.0 if self.isChecked() else 0.0
        self._anim = QPropertyAnimation(self, b"progress", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate_toggle)

    def set_mode(self, mode: str) -> None:
        self._mode = "dark" if mode == "dark" else "light"
        self.update()

    def setChecked(self, checked: bool) -> None:
        checked = bool(checked)
        if checked == self.isChecked():
            return
        if self.signalsBlocked():
            super().setChecked(checked)
            self._progress = 1.0 if checked else 0.0
            self.update()
            return
        super().setChecked(checked)

    def _animate_toggle(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._progress)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def _get_progress(self) -> float:
        return self._progress

    def _set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    progress = Property(float, _get_progress, _set_progress)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def sizeHint(self):
        return QSize(40, 22)

    def paintEvent(self, event) -> None:
        palette = GLASS_DARK if self._mode == "dark" else GLASS_LIGHT
        accent = QColor("#7aaaff" if self._mode == "dark" else "#4176e6")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self.isEnabled():
            painter.setOpacity(0.42)

        track = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        off = QColor(palette["track_off"])
        blend = QColor(
            round(off.red() + (accent.red() - off.red()) * self._progress),
            round(off.green() + (accent.green() - off.green()) * self._progress),
            round(off.blue() + (accent.blue() - off.blue()) * self._progress),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blend)
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)

        rim = QLinearGradient(track.topLeft(), track.bottomLeft())
        rim.setColorAt(0.0, QColor(255, 255, 255, 90))
        rim.setColorAt(0.5, QColor(255, 255, 255, 0))
        painter.setBrush(rim)
        painter.drawRoundedRect(
            track.adjusted(0.5, 0.5, -0.5, -0.5),
            track.height() / 2,
            track.height() / 2,
        )

        knob_d = track.height() - 4.0
        left = track.left() + 2.0 + self._progress * (track.width() - knob_d - 4.0)
        knob = QRectF(left, track.top() + 2.0, knob_d, knob_d)
        painter.setBrush(QColor(0, 0, 0, 25))
        painter.drawEllipse(knob.adjusted(-0.5, 0.8, 0.5, 1.2))
        painter.setBrush(QColor(palette["knob"]))
        painter.drawEllipse(knob)

        if self.hasFocus() and self.isEnabled():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 255, 225), 1.8))
            focus_rect = track.adjusted(0.9, 0.9, -0.9, -0.9)
            painter.drawRoundedRect(
                focus_rect,
                focus_rect.height() / 2,
                focus_rect.height() / 2,
            )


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


class SlidingIndicator(QWidget):
    """侧栏导航选中底：一块圆角玻璃。

    自身不处理交互，几何由 ``transitions.slide_geometry()`` 驱动；放在导航
    按钮下层，按钮背景透明，因此滑动时不会盖住文字。
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._fill = QColor("#ebeeF2")
        self._border = QColor(0, 0, 0, 0)
        self._radius = 12.0

    def set_palette(self, fill: str, border: str = "", radius: float = 12.0) -> None:
        self._fill = QColor(fill)
        self._border = QColor(border) if border else QColor(0, 0, 0, 0)
        self._radius = max(0.0, float(radius))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._border.alpha() > 0:
            painter.setPen(QPen(self._border, 1))
        else:
            painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._fill)
        painter.drawRoundedRect(rect, self._radius, self._radius)


class WindowControlButton(QAbstractButton):
    """无边框窗口的自绘按钮：最小化 / 最大化-还原 / 关闭。

    默认低调：没有底色，图标用次要文字色；悬停才出现浅色圆角底与主文字色。
    关闭按钮悬停时整块变红、图标变白。图标全部用线条绘制，不依赖字体字形。
    """

    TOOLTIPS = {
        "min": "最小化",
        "max": "最大化",
        "close": "关闭",
    }

    def __init__(self, kind: str, parent=None) -> None:
        super().__init__(parent)
        self._kind = kind if kind in self.TOOLTIPS else "min"
        self._maximized = False
        self._hover = False
        self._icon = QColor("#61666b")
        self._hover_icon = QColor("#0f1115")
        self._hover_bg = QColor(15, 17, 21, 16)
        self._close_bg = QColor("#e81123")
        self._close_icon = QColor("#ffffff")

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(36, 26)
        self.setToolTip(self.TOOLTIPS[self._kind])
        self.setAccessibleName(self.TOOLTIPS[self._kind])

    # ------------------------------------------------------------ settings
    def kind(self) -> str:
        return self._kind

    def set_maximized(self, maximized: bool) -> None:
        maximized = bool(maximized)
        if maximized == self._maximized:
            return
        self._maximized = maximized
        if self._kind == "max":
            text = "还原" if maximized else "最大化"
            self.setToolTip(text)
            self.setAccessibleName(text)
        self.update()

    def set_colors(
        self,
        icon: QColor,
        hover_icon: QColor,
        hover_bg: QColor,
        close_bg: QColor | None = None,
    ) -> None:
        self._icon = QColor(icon)
        self._hover_icon = QColor(hover_icon)
        self._hover_bg = QColor(hover_bg)
        if close_bg is not None:
            self._close_bg = QColor(close_bg)
        self.update()

    # ------------------------------------------------------------- events
    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._hover:
            if self._kind == "close":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._close_bg)
                painter.drawRoundedRect(rect, 7, 7)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._hover_bg)
                painter.drawRoundedRect(rect, 7, 7)

        if self._kind == "close" and self._hover:
            color = self._close_icon
        elif self._hover:
            color = self._hover_icon
        else:
            color = self._icon

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        half = 4.5

        if self._kind == "min":
            painter.drawLine(QPointF(cx - half, cy), QPointF(cx + half, cy))
        elif self._kind == "max" and not self._maximized:
            side = 9.0
            painter.drawRect(QRectF(cx - side / 2, cy - side / 2, side, side))
        elif self._kind == "max":
            # 还原：后窗只画上半边与右边，前窗画完整小方框，避免线条交叉
            side = 7.6
            back = QRectF(cx - side / 2 + 2.0, cy - side / 2 - 2.0, side, side)
            front = QRectF(cx - side / 2 - 2.0, cy - side / 2 + 2.0, side, side)
            painter.drawLine(back.topLeft(), back.topRight())
            painter.drawLine(back.topRight(), back.bottomRight())
            painter.drawRect(front)
        else:
            painter.drawLine(QPointF(cx - half, cy - half), QPointF(cx + half, cy + half))
            painter.drawLine(QPointF(cx + half, cy - half), QPointF(cx - half, cy + half))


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


class Toast(QFrame):
    """底部居中的轻反馈：进场淡入 + 上移，到时/被顶掉时淡出后退场。

    同时只保留一条；新 Toast 到来时旧的在 100ms 内快速退场，再进新的。
    复用 ``QFrame#Card`` 玻璃底，不新增配色；不抢焦点、不挡鼠标。
    视觉位置以内容区（``host.stack``）为锚点，父级仍是 ``root``。
    """

    closed = Signal(object)

    def __init__(
        self,
        parent: QWidget,
        text: str,
        duration: int = 0,
        anchor: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._duration = int(duration or transitions.TOAST_HOLD)
        self._anchor = anchor
        self._closing = False
        self._finished = False
        self._replacement: tuple[str, int] | None = None
        self._target = QPoint(0, 0)
        self._effect: QGraphicsOpacityEffect | None = None
        self._group: QParallelAnimationGroup | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 0, 18, 0)
        lay.setSpacing(0)

        self.label = QLabel(self)
        self.label.setObjectName("BubbleText")
        metrics = self.label.fontMetrics()
        shown = metrics.elidedText(
            str(text), Qt.TextElideMode.ElideRight, transitions.TOAST_MAX_WIDTH - 64
        )
        self.label.setText(shown)
        lay.addWidget(self.label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.setFixedHeight(transitions.TOAST_HEIGHT)
        width = min(
            transitions.TOAST_MAX_WIDTH,
            max(160, metrics.horizontalAdvance(shown) + 48),
        )
        self.setFixedWidth(width)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)

        parent.installEventFilter(self)

    # -------------------------------------------------------------- 位置
    def text(self) -> str:
        return self.label.text()

    def _place(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        left, top, width, height = 0, 0, parent.width(), parent.height()
        anchor = self._anchor
        if anchor is not None:
            try:
                origin = anchor.mapTo(parent, QPoint(0, 0))
                left, top = origin.x(), origin.y()
                width, height = anchor.width(), anchor.height()
            except RuntimeError:
                anchor = None
        x = left + max(0, (width - self.width()) // 2)
        y = top + height - self.height() - transitions.TOAST_MARGIN
        x = min(max(0, x), max(0, parent.width() - self.width()))
        y = min(max(0, y), max(0, parent.height() - self.height()))
        self._target = QPoint(x, y)
        self.move(x, y)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            if not self._closing and self._group is None:
                self._place()
        return super().eventFilter(obj, event)

    # -------------------------------------------------------------- 进出场
    def enter(self) -> None:
        self._place()
        self.show()
        self.raise_()

        if not transitions.motion_enabled():
            self.setGraphicsEffect(None)
            self._timer.start(self._duration)
            return

        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(0.0)
        self.setGraphicsEffect(effect)
        self._effect = effect
        self.move(self._target.x(), self._target.y() + transitions.TOAST_OFFSET)

        group = QParallelAnimationGroup(self)
        fade = QPropertyAnimation(effect, b"opacity", group)
        fade.setDuration(transitions.TOAST_IN)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(transitions.ease_out())
        group.addAnimation(fade)

        slide = QPropertyAnimation(self, b"pos", group)
        slide.setDuration(transitions.TOAST_IN)
        slide.setStartValue(
            QPoint(self._target.x(), self._target.y() + transitions.TOAST_OFFSET)
        )
        slide.setEndValue(self._target)
        slide.setEasingCurve(transitions.ease_out())
        group.addAnimation(slide)

        group.finished.connect(self._entered)
        self._group = group
        group.start()

    def _entered(self) -> None:
        self._group = None
        if self._effect is not None:
            self._effect.setOpacity(1.0)
        self._timer.start(self._duration)

    def request_replacement(self, text: str, duration: int) -> None:
        """被新 Toast 顶掉：记录替换内容，快速退场后由 ``_finish`` 进场。"""
        self._replacement = (str(text), int(duration))
        if not self._closing:
            self.dismiss(quick=True)

    def dismiss(self, quick: bool = False) -> None:
        self._timer.stop()
        if self._closing:
            return
        self._closing = True
        if self._group is not None:
            self._group.stop()
            self._group.deleteLater()
            self._group = None

        if not transitions.motion_enabled():
            self._finish()
            return

        out_duration = transitions.TOAST_REPLACE if quick else transitions.TOAST_OUT
        effect = self._effect
        if effect is None:
            effect = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(effect)
            self._effect = effect
        self._effect = effect

        group = QParallelAnimationGroup(self)
        fade = QPropertyAnimation(effect, b"opacity", group)
        fade.setDuration(out_duration)
        fade.setStartValue(effect.opacity())
        fade.setEndValue(0.0)
        fade.setEasingCurve(transitions.ease_in())
        group.addAnimation(fade)

        slide = QPropertyAnimation(self, b"pos", group)
        slide.setDuration(out_duration)
        slide.setStartValue(self.pos())
        slide.setEndValue(
            QPoint(self._target.x(), self._target.y() + transitions.TOAST_OFFSET_OUT)
        )
        slide.setEasingCurve(transitions.ease_in())
        group.addAnimation(slide)

        group.finished.connect(lambda: QTimer.singleShot(0, self._finish))
        self._group = group
        group.start()

    def _finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        parent = self.parentWidget()
        replacement = self._replacement
        self._replacement = None
        self._group = None
        self.hide()
        self.closed.emit(self)
        if parent is not None and getattr(parent, "_toast", None) is self:
            parent._toast = None
        # 不在动画组 finished 里同步销毁；延后到下一次事件循环，
        # 与 AnimatedDialog / dismiss_widget 的时序规则一致。
        QTimer.singleShot(0, self.deleteLater)
        if replacement is not None and parent is not None:
            _spawn_toast(parent, replacement[0], replacement[1], self._anchor)


def _spawn_toast(
    parent: QWidget,
    text: str,
    duration: int,
    anchor: QWidget | None = None,
) -> Toast:
    toast = Toast(parent, text, duration, anchor)
    parent._toast = toast
    toast.enter()
    return toast


def show_toast(host, text: str, duration: int = 0) -> Toast | None:
    """在 ``host`` 的内容区底部弹一条 Toast；同屏只保留一条。

    父级是 ``root``，定位锚点是 ``host.stack``（内容区），避免在整窗里偏左。
    """
    parent = getattr(host, "root", host)
    if not isinstance(parent, QWidget):
        return None
    anchor = getattr(host, "stack", None)
    if not isinstance(anchor, QWidget):
        anchor = None
    text = str(text or "").strip()
    if not text:
        return None
    old = getattr(parent, "_toast", None)
    if old is not None:
        try:
            old.request_replacement(text, int(duration or transitions.TOAST_HOLD))
            return old
        except RuntimeError:
            parent._toast = None
    return _spawn_toast(parent, text, int(duration or transitions.TOAST_HOLD), anchor)


class HoverLift(QObject):
    """可点击卡片的 hover 抬升：只动阴影，不动几何。

    * 静息：offset (0,2)、blur 10、浅色 alpha 16 / 深色 30；
    * hover：offset (0,6)、blur 22、浅色 alpha 34 / 深色 60；
    * 160ms OutCubic；离开后先回静息，再延迟 200ms 摘掉 effect；
    * 同一时刻只允许一张卡带阴影 effect。
    """

    _active: "HoverLift | None" = None

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.widget = widget
        self._effect: QGraphicsDropShadowEffect | None = None
        self._group: QParallelAnimationGroup | None = None
        self._hovered = False
        self._remove = QTimer(self)
        self._remove.setSingleShot(True)
        self._remove.setInterval(200)
        self._remove.timeout.connect(self._drop)
        widget.installEventFilter(self)
        widget._hover_lift = self  # 持有 Python 引用，避免被回收

    # ------------------------------------------------------------ 主题色
    def _colors(self) -> tuple[QColor, QColor]:
        window = self.widget.window()
        mode = getattr(getattr(window, "root", None), "_theme", None)
        if mode not in ("light", "dark"):
            from . import theme

            config = getattr(window, "config", None)
            raw = str(config.get("theme.mode", "system")) if config is not None else "system"
            mode = theme.resolve_mode(raw)
        if mode == "dark":
            return QColor(0, 0, 0, 30), QColor(0, 0, 0, 60)
        return QColor(15, 17, 21, 16), QColor(15, 17, 21, 34)

    # ------------------------------------------------------------ 交互
    def eventFilter(self, obj, event) -> bool:
        if obj is self.widget:
            try:
                if event.type() == QEvent.Type.Enter:
                    self._enter()
                elif event.type() == QEvent.Type.Leave:
                    self._leave()
            except RuntimeError:
                # 控件 / effect 已被关闭反馈或刷新回收，忽略陈旧的 hover 事件
                pass
        return super().eventFilter(obj, event)

    def _enter(self) -> None:
        self._hovered = True
        self._remove.stop()
        previous = HoverLift._active
        if previous is not None and previous is not self:
            previous._force_drop()
        HoverLift._active = self

        if not transitions.motion_enabled():
            return
        if self._effect is None:
            if self.widget.graphicsEffect() is not None:
                return  # 已有常驻阴影（如输入框），不叠加
            rest, _ = self._colors()
            effect = QGraphicsDropShadowEffect(self.widget)
            effect.setBlurRadius(10.0)
            effect.setOffset(0.0, 2.0)
            effect.setColor(rest)
            self.widget.setGraphicsEffect(effect)
            self._effect = effect
        self._animate(hover=True)

    def _leave(self) -> None:
        self._hovered = False
        if self._effect is None:
            if HoverLift._active is self:
                HoverLift._active = None
            return
        if not transitions.motion_enabled():
            self._drop()
            return
        self._animate(hover=False)

    def _force_drop(self) -> None:
        self._hovered = False
        self._remove.stop()
        if HoverLift._active is self:
            HoverLift._active = None
        if self._group is not None:
            self._group.stop()
            self._group.deleteLater()
            self._group = None
        if self._effect is not None:
            try:
                if self.widget.graphicsEffect() is self._effect:
                    self.widget.setGraphicsEffect(None)
            except RuntimeError:
                pass
            self._effect = None

    def _animate(self, hover: bool) -> None:
        effect = self._effect
        if effect is None:
            return
        if self._group is not None:
            self._group.stop()
            self._group.deleteLater()
            self._group = None

        rest, active = self._colors()
        target_color = active if hover else rest
        target_blur = 22.0 if hover else 10.0
        target_offset = QPointF(0.0, 6.0) if hover else QPointF(0.0, 2.0)

        group = QParallelAnimationGroup(self)
        for prop, end in (
            (b"blurRadius", target_blur),
            (b"offset", target_offset),
            (b"color", target_color),
        ):
            anim = QPropertyAnimation(effect, prop, group)
            anim.setDuration(transitions.HOVER_DURATION)
            anim.setStartValue(getattr(effect, prop.decode()))
            anim.setEndValue(end)
            anim.setEasingCurve(transitions.ease_out())
            group.addAnimation(anim)

        def _done() -> None:
            if self._group is not group:
                return
            # 不在 finished 里 deleteLater 动画组；留着让下一次 _animate/_drop
            # 在事件循环外统一回收（真实平台更稳）。
            if not hover and not self._hovered:
                self._remove.start(200)

        group.finished.connect(_done)
        group.start()
        self._group = group

    def _drop(self) -> None:
        if self._hovered:
            return
        if HoverLift._active is self:
            HoverLift._active = None
        if self._group is not None:
            self._group.stop()
            self._group.deleteLater()
            self._group = None
        if self._effect is not None:
            try:
                if self.widget.graphicsEffect() is self._effect:
                    self.widget.setGraphicsEffect(None)
            except RuntimeError:
                pass
            self._effect = None


def attach_hover_lift(widget: QWidget) -> HoverLift:
    """给可点击卡片挂 hover 抬升；返回控制器（引用同时挂在 widget 上）。"""
    return HoverLift(widget)


def drop_hover_effects(root: QWidget) -> None:
    """页面隐藏 / 窗口关闭时收掉所有 hover 阴影，避免 effect 与动画残留。"""
    for lift in root.findChildren(HoverLift):
        lift._force_drop()


def fade_in(widget: QWidget, duration: int = 180) -> None:
    """控件淡入：用于消息气泡等小控件（实现与「减少动画」判断见 transitions）。"""
    from .transitions import fade_in as _fade_in

    _fade_in(widget, duration)
