"""动效回归探针：页面切换截图浮层必须在最上层、结束回落到新页、减少动画时退化。

用法（源码版，任意工作目录）：

    python tests/motion_probe.py

脚本使用 Qt 离屏平台，不会弹出窗口；全部断言通过时退出码为 0。
断言口径见 ``docs/motion-spec.md`` §4.6 / §12.3。
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

# 必须在导入 Qt 之前设置离屏平台
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import transitions
from app.widgets import HoverLift, Toast, show_toast

# 旧页 / 新页用高对比纯色，方便读中心像素
OLD_COLOR = "#dde6ff"
NEW_COLOR = "#ffdde6"


class _SmallProbeDialog(transitions.AnimatedDialog):
    def __init__(self) -> None:
        super().__init__()
        self.resize(320, 220)
        QVBoxLayout(self._body).addWidget(QLabel("motion probe"))


class _BigProbeDialog(transitions.AnimatedDialog):
    def __init__(self) -> None:
        super().__init__()
        self.resize(1100, 800)
        QVBoxLayout(self._body).addWidget(QLabel("motion probe"))


def _pump(app: QApplication, ms: int) -> None:
    """跑一段时间的事件循环，让动画推进。"""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    app.processEvents()


def _wait_until(app: QApplication, predicate, timeout_ms: int = 1500) -> bool:
    """跑事件循环直到条件成立或超时（慢机上不靠固定 sleep 断言）。"""
    if predicate():
        return True
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(10)
    deadline = time.monotonic() + timeout_ms / 1000.0

    def tick() -> None:
        if predicate() or time.monotonic() >= deadline:
            timer.stop()
            loop.quit()

    timer.timeout.connect(tick)
    timer.start()
    loop.exec()
    app.processEvents()
    return bool(predicate())


def _center_color(stack: QStackedWidget) -> str:
    image = stack.grab().toImage()
    return image.pixelColor(stack.width() // 2, stack.height() // 2).name()


def _dialog_checks(app: QApplication, check) -> None:
    """弹窗：小弹窗 body 缩放淡入、大弹窗只淡入、退场与减少动画。"""
    transitions.set_motion_enabled(True)

    small = _SmallProbeDialog()
    small.show()
    app.processEvents()
    _pump(app, 60)
    check(
        "小弹窗进场：body 有缩放淡入",
        isinstance(small._body.graphicsEffect(), transitions.ScaleFadeEffect),
        True,
    )
    _pump(app, 220)
    check("小弹窗进场：结束摘掉 effect", small._body.graphicsEffect(), None)
    check("小弹窗进场：窗口不透明度回到 1", round(small.windowOpacity(), 3), 1.0)

    small.done(7)
    check("小弹窗退场：期间仍可见", small.isVisible(), True)
    _pump(app, transitions.DIALOG_OUT_DURATION + 80)
    check("小弹窗退场：结束隐藏", small.isVisible(), False)
    check("小弹窗退场：返回码保留", small.result(), 7)
    small.deleteLater()

    big = _BigProbeDialog()
    big.show()
    app.processEvents()
    _pump(app, 60)
    check("大弹窗进场：不装 body 缩放", big._body.graphicsEffect(), None)
    _pump(app, 220)
    check("大弹窗进场：窗口不透明度回到 1", round(big.windowOpacity(), 3), 1.0)
    big.done(3)
    _pump(app, transitions.DIALOG_OUT_DURATION + 80)
    check("大弹窗退场：结束隐藏", big.isVisible(), False)
    check("大弹窗退场：返回码保留", big.result(), 3)
    big.deleteLater()

    transitions.set_motion_enabled(False)
    reduced = _SmallProbeDialog()
    reduced.show()
    app.processEvents()
    check("减少动画：弹窗直接不透明", reduced.windowOpacity(), 1.0)
    check("减少动画：弹窗无 body effect", reduced._body.graphicsEffect(), None)
    reduced.done(5)
    app.processEvents()
    check("减少动画：弹窗立即关闭", reduced.isVisible(), False)
    check("减少动画：弹窗返回码保留", reduced.result(), 5)
    reduced.deleteLater()


def _toast_checks(app: QApplication, check) -> None:
    """Toast：进场落点、连发只留一条、到时清理、减少动画退化。"""
    transitions.set_motion_enabled(True)

    host = QWidget()
    host.resize(800, 600)
    host.show()
    app.processEvents()

    first = show_toast(host, "第一条", duration=200)
    check("Toast：已创建", first is not None, True)
    _pump(app, transitions.TOAST_IN + 40)
    check("Toast：进场结束可见", first.isVisible() if first else None, True)
    if first is not None:
        expected = QPoint(
            (host.width() - first.width()) // 2,
            host.height() - first.height() - transitions.TOAST_MARGIN,
        )
        check("Toast：底部居中落点", first.pos(), expected)

    show_toast(host, "第二条", duration=200)
    check("Toast：连发时旧条开始退场", first._closing if first else None, True)
    _pump(app, transitions.TOAST_REPLACE + transitions.TOAST_IN + 80)
    current = getattr(host, "_toast", None)
    check("Toast：连发后只剩一条", current is not None and current.text() == "第二条", True)
    visible = [item for item in host.findChildren(Toast) if item.isVisible()]
    check("Toast：连发无残影", len(visible), 1)

    _pump(app, 200 + transitions.TOAST_OUT + 120)
    check("Toast：到时清理", getattr(host, "_toast", None), None)

    # 关闭类反馈：先淡出，再从布局移除
    card = QWidget(host)
    card.resize(120, 60)
    card.show()
    app.processEvents()
    finished: list[bool] = []
    transitions.dismiss_widget(card, on_finished=lambda: finished.append(True))
    check("关闭反馈：开始淡出", card.graphicsEffect() is not None, True)
    _pump(app, transitions.CLOSE_DURATION + 100)
    check("关闭反馈：结束回调一次", len(finished), 1)
    check("关闭反馈：结束摘掉 effect", card.graphicsEffect(), None)
    card.deleteLater()

    transitions.set_motion_enabled(False)
    instant = show_toast(host, "瞬时", duration=80)
    app.processEvents()
    check("减少动画：Toast 直接可见", instant is not None and instant.isVisible(), True)
    check(
        "减少动画：Toast 无透明度 effect",
        instant.graphicsEffect() if instant else None,
        None,
    )
    _pump(app, 160)
    check("减少动画：Toast 到点清理", getattr(host, "_toast", None), None)

    host.close()
    host.deleteLater()


def _stagger_checks(app: QApplication, check) -> None:
    """错峰：前 6 项才有 effect、首项先出、封顶、减少动画一次到位。"""
    transitions.set_motion_enabled(True)
    host = QWidget()
    host.resize(600, 480)
    host.show()
    layout = QVBoxLayout(host)
    cards: list[QWidget] = []
    for _ in range(8):
        card = QWidget(host)
        card.setFixedSize(220, 28)
        card.show()
        layout.addWidget(card)
        cards.append(card)
    app.processEvents()

    runner = transitions.StaggerRunner(host)
    started = runner.start(cards)
    check("错峰：启动", started, True)
    effect_count = sum(
        1
        for card in cards
        if isinstance(card.graphicsEffect(), transitions.SlideFadeEffect)
    )
    check("错峰：只给前 6 项加 effect", effect_count, 6)
    first_effect = cards[0].graphicsEffect()
    check(
        "错峰：首项起点透明",
        round(first_effect.progress, 3) if first_effect is not None else None,
        0.0,
    )

    _pump(app, 80)
    p_first = (
        cards[0].graphicsEffect().progress
        if isinstance(cards[0].graphicsEffect(), transitions.SlideFadeEffect)
        else 1.0
    )
    p_last = (
        cards[5].graphicsEffect().progress
        if isinstance(cards[5].graphicsEffect(), transitions.SlideFadeEffect)
        else 1.0
    )
    check("错峰：首项先于末项（按步进）", p_first > p_last, True)

    done = _wait_until(
        app,
        lambda: all(
            not isinstance(card.graphicsEffect(), transitions.SlideFadeEffect)
            for card in cards[:6]
        ),
    )
    check("错峰：结束后摘掉 effect", done, True)
    check(
        "错峰：第 7/8 项始终无 effect",
        sum(
            1
            for card in cards[6:]
            if isinstance(card.graphicsEffect(), transitions.SlideFadeEffect)
        ),
        0,
    )

    transitions.set_motion_enabled(False)
    reduced = runner.start(cards)
    check("错峰：减少动画不播放", reduced, False)
    check(
        "错峰：减少动画无 effect",
        sum(
            1
            for card in cards
            if isinstance(card.graphicsEffect(), transitions.SlideFadeEffect)
        ),
        0,
    )

    runner.cancel()
    host.close()
    host.deleteLater()


def _hover_checks(app: QApplication, check) -> None:
    """hover：只动阴影、不动几何；离开后摘除 effect；减少动画直接跳过。"""
    transitions.set_motion_enabled(True)
    host = QWidget()
    host.resize(600, 400)
    host.show()
    card = QWidget(host)
    card.setFixedSize(240, 120)
    card.show()
    app.processEvents()
    lift = HoverLift(card)
    before = card.geometry()

    QApplication.sendEvent(card, QEvent(QEvent.Type.Enter))
    check(
        "hover：进入后装上阴影",
        isinstance(card.graphicsEffect(), QGraphicsDropShadowEffect),
        True,
    )
    check("hover：几何不变（进场）", card.geometry(), before)
    _pump(app, transitions.HOVER_DURATION + 80)

    effect = card.graphicsEffect()
    check(
        "hover：阴影抬升（blur 22 / offset 6）",
        (
            round(effect.blurRadius(), 1),
            effect.offset(),
        )
        if isinstance(effect, QGraphicsDropShadowEffect)
        else None,
        (22.0, QPointF(0.0, 6.0)),
    )
    check("hover：几何不变（hover 中）", card.geometry(), before)

    QApplication.sendEvent(card, QEvent(QEvent.Type.Leave))
    _pump(app, transitions.HOVER_DURATION + 320)
    check("hover：离开后摘掉阴影", card.graphicsEffect(), None)
    check("hover：几何最终不变", card.geometry(), before)

    transitions.set_motion_enabled(False)
    card2 = QWidget(host)
    card2.setFixedSize(240, 120)
    card2.show()
    app.processEvents()
    HoverLift(card2)
    QApplication.sendEvent(card2, QEvent(QEvent.Type.Enter))
    check("hover：减少动画不装 effect", card2.graphicsEffect(), None)
    QApplication.sendEvent(card2, QEvent(QEvent.Type.Leave))

    host.close()
    host.deleteLater()


def main() -> int:
    app = QApplication.instance() or QApplication([])

    stack = QStackedWidget()
    stack.resize(300, 200)
    old_page = QLabel()
    old_page.setStyleSheet(f"background: {OLD_COLOR};")
    new_page = QLabel()
    new_page.setStyleSheet(f"background: {NEW_COLOR};")
    stack.addWidget(old_page)
    stack.addWidget(new_page)
    stack.setCurrentIndex(0)
    stack.show()
    app.processEvents()

    failures: list[str] = []

    def check(name: str, actual, expected) -> None:
        ok = actual == expected
        print(
            f"[{'PASS' if ok else 'FAIL'}] {name}: got={actual!r} want={expected!r}"
        )
        if not ok:
            failures.append(name)

    # 1) 正常动画：浮层必须在最上层，起点看到旧页色
    transitions.set_motion_enabled(True)
    finished_once: list[bool] = []
    animated = transitions.switch_page(
        stack, 1, on_finished=lambda: finished_once.append(True)
    )
    check("过渡已启动（浮层创建）", animated, True)
    check("起点：顶层可见旧页色（浮层未被新页盖住）", _center_color(stack), OLD_COLOR)

    # 2) 等浮层真正收尾（最多 1500ms，避免慢机假失败），再断新页
    cleared = _wait_until(app, lambda: getattr(stack, "_motion_ghost", None) is None)
    check("结束：浮层在 1500ms 内清空", cleared, True)
    check("结束：on_finished 回调一次", len(finished_once), 1)
    check("结束：显示新页", _center_color(stack), NEW_COLOR)

    # 3) 减少动画：不建浮层、直接到终态，回调立即触发
    transitions.set_motion_enabled(False)
    reduced_once: list[bool] = []
    started = transitions.switch_page(
        stack, 0, on_finished=lambda: reduced_once.append(True)
    )
    check("减少动画：不播放过渡", started, False)
    check("减少动画：on_finished 立即回调", len(reduced_once), 1)
    check("减少动画：无浮层", getattr(stack, "_motion_ghost", None), None)
    check("减少动画：直接到目标页", _center_color(stack), OLD_COLOR)

    _dialog_checks(app, check)
    _toast_checks(app, check)
    _stagger_checks(app, check)
    _hover_checks(app, check)

    transitions.set_motion_enabled(None)
    stack.close()
    app.processEvents()

    if failures:
        print(f"\nRESULT: FAIL ({len(failures)} 项)")
        return 1
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
