"""过渡动画基础设施：时长 / 曲线常量 + 可复用的淡入、位移、截图交叉淡化。

设计约束（参数以 `docs/motion-spec.md` 为准；只在本文件维护毫秒与位移常量）：

* 页面切换不做「给整个页面装 QGraphicsOpacityEffect」这种实时透明度动画——
  重页面每帧都要重新排版绘制，必然掉帧。这里改成 **截图交叉淡化**：
  切换前抓一张旧页截图做浮层，切换后让浮层淡出并上移 8px，新页保持静止。
  每帧只合成一张位图，开销固定且很小。深浅主题切换同理，用整窗截图 240ms
  交叉淡化，不逐帧重建 QSS。
* 侧栏选中指示器用几何动画滑动，只重绘一块圆角矩形。
* 系统在 Windows「辅助功能 → 视觉效果 → 动画效果」里关掉动画时（或设置环境
  变量 ``GRADELAB_REDUCE_MOTION=1``），所有过渡立即到位，不注册定时器。

业务代码只需要调用 :func:`switch_page`、:func:`crossfade`、:func:`slide_geometry`、
:func:`fade_in`；浮层需要提前收尾时调用 :func:`dismiss_crossfade`。
"""
from __future__ import annotations

import os
import sys
import time

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QElapsedTimer,
    QObject,
    QParallelAnimationGroup,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
)
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGraphicsEffect,
    QGraphicsOpacityEffect,
    QVBoxLayout,
    QWidget,
)

# ---------------------------------------------------------------------------
# 时长 / 曲线常量（单位 ms / px）
# ---------------------------------------------------------------------------

#: 页面切换：淡入 + 上移的总时长
PAGE_DURATION = 200
#: 页面切换的上移距离
PAGE_OFFSET = 8
#: 侧栏选中指示器滑动时长
INDICATOR_DURATION = 240
#: 弹窗进场（0.96 → 1）时长，供后续弹窗使用
DIALOG_DURATION = 180
#: 弹窗窗口透明度进场时长
DIALOG_WINDOW_DURATION = 160
#: 弹窗退场时长
DIALOG_OUT_DURATION = 120
#: 小弹窗 body 进 / 退场缩放
DIALOG_SCALE_IN = 0.96
DIALOG_SCALE_OUT = 0.98
#: 深浅主题整窗截图交叉淡化
THEME_DURATION = 240
#: 工程 / 教学背景换色（位图混合）
MODE_DURATION = 320
#: 列表 / 卡片错峰进场
STAGGER_STEP = 32
STAGGER_ITEM = 160
STAGGER_MAX = 192
STAGGER_OFFSET = 6
#: Toast / 关闭反馈
TOAST_IN = 160
TOAST_OUT = 140
TOAST_OFFSET = 8
TOAST_OFFSET_OUT = 4
TOAST_HOLD = 2000
TOAST_REPLACE = 100
TOAST_MAX_WIDTH = 420
TOAST_HEIGHT = 44
TOAST_MARGIN = 24
CLOSE_DURATION = 120
HOVER_DURATION = 160
#: 小控件淡入默认时长
FADE_DURATION = 180

#: 调试开关：设置 GRADELAB_MOTION_DEBUG=1 时向 stderr 打印耗时
MOTION_DEBUG = str(os.environ.get("GRADELAB_MOTION_DEBUG", "") or "").strip() in {
    "1",
    "true",
    "yes",
    "on",
}

# Windows：SPI_GETCLIENTAREAANIMATION，对应「显示动画」开关
_SPI_GETCLIENTAREAANIMATION = 0x1042

_motion_enabled: bool | None = None


def ease_out() -> QEasingCurve:
    """统一的进场缓动：先快后慢。"""
    return QEasingCurve(QEasingCurve.Type.OutCubic)


def ease_in() -> QEasingCurve:
    """统一的退场缓动（弹窗退场、Toast 退场等）。"""
    return QEasingCurve(QEasingCurve.Type.InCubic)


# ---------------------------------------------------------------------------
# 「减少动画」偏好
# ---------------------------------------------------------------------------


def _env_flag(name: str) -> bool | None:
    raw = str(os.environ.get(name, "") or "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return None


def _windows_animations_allowed() -> bool | None:
    """读取 Windows「显示动画」设置；读不到时返回 None（按允许动画处理）。"""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes

        enabled = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(
            _SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0
        )
        if ok:
            return bool(enabled.value)
    except Exception:
        return None
    return None


def refresh_motion_preference(config=None) -> None:
    """重新解析动画偏好。

    ``config`` 提供 ``theme.reduce_motion``（可选，缺省跟随系统）时以其为准，
    便于以后在设置页加「减少动画」开关。
    """
    global _motion_enabled
    pref = None
    if config is not None:
        pref = config.get("theme.reduce_motion", None)
    if pref is not None:
        _motion_enabled = not bool(pref)
        return
    env = _env_flag("GRADELAB_REDUCE_MOTION")
    if env is not None:
        _motion_enabled = not env
        return
    allowed = _windows_animations_allowed()
    _motion_enabled = True if allowed is None else allowed


def set_motion_enabled(enabled: bool | None) -> None:
    """测试 / 调试用：强制开关动画，``None`` 恢复自动探测。"""
    global _motion_enabled
    _motion_enabled = enabled


def motion_enabled() -> bool:
    """当前是否允许播放动画（首次调用时探测系统设置）。"""
    if _motion_enabled is None:
        refresh_motion_preference()
    return bool(_motion_enabled)


def _log(message: str) -> None:
    if MOTION_DEBUG:
        print(f"[motion] {message}", file=sys.stderr)


# ---------------------------------------------------------------------------
# 截图交叉淡化
# ---------------------------------------------------------------------------


class _CrossfadeGhost(QWidget):
    """旧内容截图浮层：progress 0→1 时淡出并上移 offset 像素。"""

    def __init__(self, parent: QWidget, pixmap: QPixmap, offset: int) -> None:
        super().__init__(parent)
        self._pixmap = pixmap
        self._offset = max(0, int(offset))
        self._progress = 0.0
        self._frame_stamps: list[float] = []
        self._paint_stamps: list[float] = []
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def _get_progress(self) -> float:
        return self._progress

    def _set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        if MOTION_DEBUG:
            self._frame_stamps.append(time.perf_counter() * 1000.0)
        self.update()

    progress = Property(float, _get_progress, _set_progress)

    def paintEvent(self, event) -> None:
        if self._pixmap.isNull():
            return
        start = time.perf_counter() if MOTION_DEBUG else 0.0
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(max(0.0, 1.0 - self._progress))
        dy = -self._offset * self._progress
        target = QRectF(0.0, dy, float(self.width()), float(self.height()))
        painter.drawPixmap(target, self._pixmap, QRectF(self._pixmap.rect()))
        painter.end()
        if MOTION_DEBUG:
            self._paint_stamps.append((time.perf_counter() - start) * 1000.0)


def dismiss_crossfade(parent: QWidget) -> None:
    """立即收尾并删除 ``parent`` 上的截图浮层（页面 / 整窗共用）。"""
    ghost = getattr(parent, "_motion_ghost", None)
    if ghost is None:
        return
    try:
        anim = getattr(ghost, "_motion_anim", None)
        if anim is not None:
            anim.stop()
        ghost.hide()
        ghost.deleteLater()
    except RuntimeError:
        pass
    parent._motion_ghost = None


def crossfade(
    parent: QWidget,
    pixmap: QPixmap,
    rect: QRect,
    duration: int = PAGE_DURATION,
    offset: int = PAGE_OFFSET,
    on_finished=None,
) -> _CrossfadeGhost | None:
    """在 ``parent`` 上盖一张截图并淡出（可带上移），结束后自动删除。

    调用方负责在截图之后切换真实内容；浮层只做位图合成，不触发下层重绘。
    浮层引用挂在 ``parent._motion_ghost``，便于 :func:`dismiss_crossfade` 收尾。
    """
    if pixmap.isNull() or duration <= 0:
        return None
    if not motion_enabled():
        return None

    dismiss_crossfade(parent)
    ghost = _CrossfadeGhost(parent, pixmap, offset)
    ghost.setGeometry(rect)
    ghost.show()
    ghost.raise_()
    parent._motion_ghost = ghost

    anim = QPropertyAnimation(ghost, b"progress", ghost)
    anim.setDuration(int(duration))
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(ease_out())

    def _done() -> None:
        if MOTION_DEBUG:
            stamps = ghost._frame_stamps
            if len(stamps) >= 2:
                gaps = [b - a for a, b in zip(stamps, stamps[1:])]
                _log(
                    f"ghost frames={len(stamps)} "
                    f"max_gap={max(gaps):.1f}ms avg_gap={sum(gaps) / len(gaps):.1f}ms "
                    f"paint_max={max(ghost._paint_stamps or [0.0]):.2f}ms"
                )
        if on_finished is not None:
            try:
                on_finished()
            except Exception:
                pass
        if getattr(parent, "_motion_ghost", None) is ghost:
            parent._motion_ghost = None
        ghost.hide()
        ghost.deleteLater()

    anim.finished.connect(_done)
    anim.start()
    ghost._motion_anim = anim  # 持有引用，避免动画对象被回收
    return ghost


def switch_page(
    stack: QWidget,
    index: int,
    duration: int = PAGE_DURATION,
    offset: int = PAGE_OFFSET,
    on_finished=None,
) -> bool:
    """页面切换：截图交叉淡化 + 上移，返回是否播放了动画。

    ``stack`` 为 ``QStackedWidget``。不接管业务逻辑，只改当前页与视觉过渡。
    ``on_finished`` 在浮层收尾（或直接切页）后调用，供后续错峰进场使用。
    """
    if stack.currentIndex() == index:
        return False

    if not motion_enabled() or duration <= 0 or not stack.isVisible():
        dismiss_crossfade(stack)
        stack.setCurrentIndex(index)
        if on_finished is not None:
            on_finished()
        return False

    old_page = stack.currentWidget()
    pixmap = old_page.grab() if old_page is not None else QPixmap()
    if pixmap.isNull():
        dismiss_crossfade(stack)
        stack.setCurrentIndex(index)
        if on_finished is not None:
            on_finished()
        return False

    clock = QElapsedTimer()
    clock.start()
    ghost = crossfade(
        stack,
        pixmap,
        old_page.geometry(),
        duration=duration,
        offset=offset,
        on_finished=on_finished,
    )
    stack.setCurrentIndex(index)
    if ghost is not None:
        # P0：setCurrentIndex() 会把新页抬到浮层之上，必须再抬一次浮层。
        ghost.raise_()
    elif on_finished is not None:
        on_finished()
    _log(
        f"switch_page {index}: grab+setup {clock.elapsed()}ms, "
        f"duration {duration}ms, offset {offset}px"
    )
    return ghost is not None


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def slide_geometry(
    widget: QWidget,
    target: QRect,
    duration: int = INDICATOR_DURATION,
    on_finished=None,
) -> QPropertyAnimation | None:
    """把控件几何滑到 ``target``（侧栏指示器这类轻量控件专用）。

    动画期间再次调用会从当前几何继续，不会跳变。
    """
    if widget.geometry() == target:
        return None

    old = getattr(widget, "_slide_anim", None)
    if old is not None:
        old.stop()
        widget._slide_anim = None

    if not motion_enabled() or duration <= 0:
        widget.setGeometry(target)
        if on_finished is not None:
            on_finished()
        return None

    anim = QPropertyAnimation(widget, b"geometry", widget)
    anim.setDuration(int(duration))
    anim.setStartValue(widget.geometry())
    anim.setEndValue(target)
    anim.setEasingCurve(ease_out())

    def _done() -> None:
        if getattr(widget, "_slide_anim", None) is anim:
            widget._slide_anim = None
        if on_finished is not None:
            on_finished()

    anim.finished.connect(_done)
    anim.start()
    widget._slide_anim = anim
    return anim


def fade_in(widget: QWidget, duration: int = FADE_DURATION) -> None:
    """小控件淡入（气泡、卡片等）；大块页面请用 :func:`switch_page`。

    结束或关闭动画偏好时都会摘掉 effect，避免残留叠层。
    """
    old = getattr(widget, "_fade_anim", None)
    if old is not None:
        old.stop()
        widget._fade_anim = None

    if not motion_enabled() or duration <= 0:
        widget.setGraphicsEffect(None)
        widget.update()
        return

    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(int(duration))
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(ease_out())

    def _done() -> None:
        # 动画被新动画顶掉时不要误摘 effect
        if getattr(widget, "_fade_anim", None) is anim:
            widget.setGraphicsEffect(None)
            widget._fade_anim = None

    anim.finished.connect(_done)
    anim.start()
    widget._fade_anim = anim


def stagger_delay(
    index: int, step: int = STAGGER_STEP, maximum: int = STAGGER_MAX
) -> int:
    """列表错峰进场的延迟毫秒数（封顶，避免长列表尾部等待过久）。"""
    return max(0, min(int(maximum), int(index) * int(step)))


class ScaleFadeEffect(QGraphicsEffect):
    """绘制期缩放 + 透明度，不改变控件几何（不触发布局重排）。

    用于小弹窗 body 的 0.96→1 进场，以及关闭反馈的 1→0.98 退场；
    ``drawSource`` 由 Qt 负责取源图，这里只调整画笔。
    """

    def __init__(
        self,
        parent=None,
        *,
        scale: float = 1.0,
        opacity: float = 1.0,
        anchor_x: float = 0.5,
        anchor_y: float = 0.45,
    ) -> None:
        super().__init__(parent)
        self._scale = float(scale)
        self._opacity = float(opacity)
        self._anchor_x = float(anchor_x)
        self._anchor_y = float(anchor_y)

    def _get_scale(self) -> float:
        return self._scale

    def _set_scale(self, value: float) -> None:
        self._scale = float(value)
        self.update()

    scale = Property(float, _get_scale, _set_scale)

    def _get_opacity(self) -> float:
        return self._opacity

    def _set_opacity(self, value: float) -> None:
        self._opacity = max(0.0, min(1.0, float(value)))
        self.update()

    opacity = Property(float, _get_opacity, _set_opacity)

    def draw(self, painter: QPainter) -> None:
        rect = self.sourceBoundingRect()
        if rect.isEmpty():
            return
        anchor = QPointF(
            rect.left() + rect.width() * self._anchor_x,
            rect.top() + rect.height() * self._anchor_y,
        )
        painter.save()
        painter.setOpacity(self._opacity)
        if abs(self._scale - 1.0) > 1e-4:
            painter.translate(anchor)
            painter.scale(self._scale, self._scale)
            painter.translate(-anchor)
        self.drawSource(painter)
        painter.restore()


class AnimatedDialog(QDialog):
    """带进 / 退场动效的弹窗基类。

    * 小弹窗（最长边 ≤ 1000px）：窗口透明度 160ms + body 0.96→1 缩放淡入 180ms；
    * 大弹窗：只做窗口透明度，不缩放、不碰内部 WebEngine；
    * 退场统一 120ms，body 反向到 0.98 并淡出，动画结束才真正 ``done()``；
    * 减少动画：不设透明度、不装 effect，``done()`` 立即生效。

    子类把原来的 ``root = QVBoxLayout(self)`` 改成 ``QVBoxLayout(self._body)`` 即可，
    静态外观不变。
    """

    max_small_side = 1000

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._body = QWidget(self)
        self._body.setObjectName("DialogBody")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._body)

        self._motion_shown = False
        self._closing = False
        self._finished = False
        self._enter_group: QParallelAnimationGroup | None = None
        self._exit_group: QParallelAnimationGroup | None = None
        self._body_effect: ScaleFadeEffect | None = None
        self._window_in: QPropertyAnimation | None = None
        self._window_out: QPropertyAnimation | None = None

        self.setWindowOpacity(0.0 if motion_enabled() else 1.0)

    # -------------------------------------------------------------- 进场
    def _is_small(self) -> bool:
        return max(self.width(), self.height()) <= self.max_small_side

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._motion_shown:
            return
        self._motion_shown = True
        if not motion_enabled():
            self.setWindowOpacity(1.0)
            return
        self.setWindowOpacity(0.0)
        QTimer.singleShot(0, self._play_enter)

    def _stop_enter(self) -> None:
        group = self._enter_group
        self._enter_group = None
        if group is not None:
            group.stop()
            group.deleteLater()

    def _play_enter(self) -> None:
        if self._closing or not self.isVisible():
            return
        self._stop_enter()
        group = QParallelAnimationGroup(self)

        window = QPropertyAnimation(self, b"windowOpacity", group)
        window.setDuration(DIALOG_WINDOW_DURATION)
        window.setStartValue(0.0)
        window.setEndValue(1.0)
        window.setEasingCurve(ease_out())
        group.addAnimation(window)
        self._window_in = window

        if self._is_small():
            effect = ScaleFadeEffect(
                self._body, scale=DIALOG_SCALE_IN, opacity=0.0
            )
            self._body.setGraphicsEffect(effect)
            self._body_effect = effect
            for prop, start, end, duration in (
                (b"scale", DIALOG_SCALE_IN, 1.0, DIALOG_DURATION),
                (b"opacity", 0.0, 1.0, DIALOG_DURATION),
            ):
                anim = QPropertyAnimation(effect, prop, group)
                anim.setDuration(duration)
                anim.setStartValue(start)
                anim.setEndValue(end)
                anim.setEasingCurve(ease_out())
                group.addAnimation(anim)

        group.finished.connect(self._enter_done)
        self._enter_group = group
        group.start()

    def _enter_done(self) -> None:
        self._enter_group = None
        self._window_in = None
        self.setWindowOpacity(1.0)
        if self._body_effect is not None:
            self._body.setGraphicsEffect(None)
            self._body_effect = None

    # -------------------------------------------------------------- 退场
    def done(self, result: int) -> None:
        if self._closing or self._finished:
            return
        if (
            not motion_enabled()
            or not self.isVisible()
            or QApplication.closingDown()
        ):
            self._finish(result)
            return

        self._closing = True
        self._stop_enter()
        group = QParallelAnimationGroup(self)

        window = QPropertyAnimation(self, b"windowOpacity", group)
        window.setDuration(DIALOG_OUT_DURATION)
        window.setStartValue(self.windowOpacity())
        window.setEndValue(0.0)
        window.setEasingCurve(ease_in())
        group.addAnimation(window)
        self._window_out = window

        if self._is_small():
            effect = self._body_effect
            if effect is None:
                effect = ScaleFadeEffect(self._body, scale=1.0, opacity=1.0)
                self._body.setGraphicsEffect(effect)
                self._body_effect = effect
            for prop, end in ((b"scale", DIALOG_SCALE_OUT), (b"opacity", 0.0)):
                anim = QPropertyAnimation(effect, prop, group)
                anim.setDuration(DIALOG_OUT_DURATION)
                anim.setStartValue(getattr(effect, prop.decode()))
                anim.setEndValue(end)
                anim.setEasingCurve(ease_in())
                group.addAnimation(anim)

        group.finished.connect(lambda: self._finish(result))
        self._exit_group = group
        group.start()

    def _finish(self, result: int) -> None:
        if self._finished:
            return
        self._finished = True
        self._closing = True
        # 不要在这里 deleteLater() 动画组：在 finished 回调里销毁动画组，
        # 随后再销毁对话框会触发 Qt/PySide 的访问冲突（实测 0xC0000409）。
        # 动画组是对话框的子对象，随对话框一起回收即可。
        self._exit_group = None
        self._window_out = None
        if self._body_effect is not None:
            self._body.setGraphicsEffect(None)
            self._body_effect = None
        super().done(result)

    def closeEvent(self, event) -> None:
        # QDialog 默认 closeEvent 会直接 reject/hide；这里改为走统一退场，
        # 动画结束前忽略 close 事件，避免窗口被立刻隐藏。
        if self._finished:
            super().closeEvent(event)
            return
        self.reject()
        event.ignore()


def dismiss_widget(
    widget: QWidget,
    duration: int = CLOSE_DURATION,
    on_finished=None,
) -> QParallelAnimationGroup | None:
    """关闭 / 删除类反馈：1→0.98 缩放 + 淡出，结束后再交给调用方移出布局。"""
    if not motion_enabled() or duration <= 0 or not widget.isVisible():
        if on_finished is not None:
            on_finished()
        return None

    effect = ScaleFadeEffect(widget, scale=1.0, opacity=1.0)
    widget.setGraphicsEffect(effect)

    group = QParallelAnimationGroup(widget)
    for prop, end in ((b"scale", 0.98), (b"opacity", 0.0)):
        anim = QPropertyAnimation(effect, prop, group)
        anim.setDuration(int(duration))
        anim.setStartValue(getattr(effect, prop.decode()))
        anim.setEndValue(end)
        anim.setEasingCurve(ease_in())
        group.addAnimation(anim)

    def _done() -> None:
        # 不在 finished 内做摘 effect / 触发列表重建；延后一轮，避开
        # "动画组 finished 内销毁对象" 的 0xC0000409 时序。
        QTimer.singleShot(0, _after)

    def _after() -> None:
        try:
            if widget.graphicsEffect() is effect:
                widget.setGraphicsEffect(None)
        except RuntimeError:
            pass
        if on_finished is not None:
            on_finished()

    group.finished.connect(_done)
    group.start()
    widget._dismiss_group = group
    return group


class SlideFadeEffect(QGraphicsEffect):
    """错峰进场：绘制期下移 6px → 0 + 透明度 0 → 1，不改变控件几何。"""

    def __init__(self, parent=None, *, offset: int = STAGGER_OFFSET) -> None:
        super().__init__(parent)
        self._offset = max(0, int(offset))
        self._progress = 0.0
        self._paint_stamps: list[float] = []

    def _get_progress(self) -> float:
        return self._progress

    def _set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    progress = Property(float, _get_progress, _set_progress)

    def boundingRectFor(self, rect: QRectF) -> QRectF:
        # 起点内容下移 offset，向下扩一点避免底部被裁掉
        return rect.adjusted(0.0, 0.0, 0.0, float(self._offset))

    def draw(self, painter: QPainter) -> None:
        rect = self.sourceBoundingRect()
        if rect.isEmpty():
            return
        start = time.perf_counter() if MOTION_DEBUG else 0.0
        painter.save()
        painter.setOpacity(self._progress)
        painter.translate(0.0, (1.0 - self._progress) * self._offset)
        self.drawSource(painter)
        painter.restore()
        if MOTION_DEBUG:
            self._paint_stamps.append((time.perf_counter() - start) * 1000.0)


class StaggerRunner(QObject):
    """单页的错峰进场控制器：只对传入的前 ``limit`` 个可见控件播放。

    页面在 rebuild / hide 时调用 :meth:`cancel`，避免旧列表的卡片在隐藏后还闪。
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._timers: list[QTimer] = []
        self._anims: list[QPropertyAnimation] = []
        self._retired: list[QPropertyAnimation] = []
        self._effects: list[tuple[QWidget, SlideFadeEffect]] = []

    def cancel(self) -> None:
        for timer in self._timers:
            timer.stop()
            timer.deleteLater()
        self._timers.clear()
        for anim in self._anims:
            anim.stop()
            anim.deleteLater()
        self._anims.clear()
        for anim in self._retired:
            anim.deleteLater()
        self._retired.clear()
        for widget, effect in self._effects:
            try:
                if widget.graphicsEffect() is effect:
                    widget.setGraphicsEffect(None)
            except RuntimeError:
                pass
        self._effects.clear()

    def start(
        self,
        widgets,
        *,
        step: int = STAGGER_STEP,
        item: int = STAGGER_ITEM,
        offset: int = STAGGER_OFFSET,
        limit: int = 6,
    ) -> bool:
        self.cancel()
        for anim in self._retired:
            anim.deleteLater()
        self._retired.clear()
        if not motion_enabled():
            return False

        started = False
        for index, widget in enumerate(list(widgets)[: max(0, int(limit))]):
            try:
                if widget is None or not widget.isVisible():
                    continue
            except RuntimeError:
                continue
            effect = SlideFadeEffect(widget, offset=offset)
            widget.setGraphicsEffect(effect)
            self._effects.append((widget, effect))
            delay = stagger_delay(index, step=step)
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(
                lambda w=widget, e=effect: self._animate(w, e, item)
            )
            timer.start(delay)
            self._timers.append(timer)
            started = True
        return started

    def _animate(self, widget: QWidget, effect: SlideFadeEffect, item: int) -> None:
        try:
            if widget.graphicsEffect() is not effect:
                return
        except RuntimeError:
            return
        anim = QPropertyAnimation(effect, b"progress", self)
        anim.setDuration(max(1, int(item)))
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(ease_out())
        anim.finished.connect(lambda: self._animation_done(widget, effect, anim))
        anim.start()
        self._anims.append(anim)

    def _animation_done(
        self,
        widget: QWidget,
        effect: SlideFadeEffect,
        anim: QPropertyAnimation,
    ) -> None:
        if anim in self._anims:
            self._anims.remove(anim)
        self._retired.append(anim)
        # 不在 finished 里 deleteLater 动画对象：真实平台会与父对象销毁叠加成
        # 0xC0000409（同 AnimatedDialog 的坑），下一次 start/cancel 再回收。
        # 不在 finished 里同步删 effect，留到下一次事件循环（真实平台更稳）
        QTimer.singleShot(0, lambda: self._drop_effect(widget, effect))

    def _drop_effect(self, widget: QWidget, effect: SlideFadeEffect) -> None:
        if MOTION_DEBUG and effect._paint_stamps:
            _log(f"stagger paint_max={max(effect._paint_stamps):.2f}ms")
        try:
            if widget.graphicsEffect() is effect:
                widget.setGraphicsEffect(None)
        except RuntimeError:
            pass
        self._effects = [pair for pair in self._effects if pair[1] is not effect]
