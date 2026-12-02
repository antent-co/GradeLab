"""主窗口：左侧导航 + 页面容器（自绘无边框窗口）"""
from __future__ import annotations

import sys

try:
    import ctypes
    from ctypes import wintypes
except Exception:  # pragma: no cover - 仅 Windows 桌面环境会用到
    ctypes = None  # type: ignore[assignment]
    wintypes = None  # type: ignore[assignment]

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSlider,
    QApplication,
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollBar,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from . import theme, transitions
from .config import APP_NAME, APP_VERSION, Config
from .lan_server import lan_server
from .pages.history_page import HistoryPage
from .pages.home_page import HomePage
from .pages.settings_page import SettingsPage
from .pages.template_page import TemplatePage
from .store import ProjectStore
from .widgets import (
    GlassBackdrop,
    NewTaskButton,
    SlidingIndicator,
    WindowControlButton,
)

NAV_ITEMS = ["工作台", "报告单模板", "历史项目", "设置"]

# ---------------------------------------------------------------- 无边框窗口
TITLE_BAR_HEIGHT = 30
RESIZE_BORDER = 6

IS_WINDOWS = bool(sys.platform.startswith("win") and ctypes is not None and wintypes is not None)

WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
WM_NCLBUTTONDBLCLK = 0x00A3
WM_GETMINMAXINFO = 0x0024

HTCAPTION = 2
HTCLIENT = 1
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_THICKFRAME = 0x00040000
WS_MAXIMIZEBOX = 0x00010000
WS_MINIMIZEBOX = 0x00020000
WS_SYSMENU = 0x00080000
WS_EX_APPWINDOW = 0x00040000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020

DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2
MONITOR_DEFAULTTONEAREST = 2

if IS_WINDOWS:

    class _MINMAXINFO(ctypes.Structure):
        _fields_ = [
            ("ptReserved", wintypes.POINT),
            ("ptMaxSize", wintypes.POINT),
            ("ptMaxPosition", wintypes.POINT),
            ("ptMinTrackSize", wintypes.POINT),
            ("ptMaxTrackSize", wintypes.POINT),
        ]

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

else:  # pragma: no cover
    _MINMAXINFO = None  # type: ignore[assignment]
    _MONITORINFO = None  # type: ignore[assignment]



class MainWindow(QMainWindow):
    def __init__(self, config: Config, store: ProjectStore) -> None:
        super().__init__()
        self.config = config
        self.store = store
        self._nav_ready = False
        self._native_frame_ready = False
        transitions.refresh_motion_preference(config)
        self.setWindowTitle(APP_NAME)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.resize(1180, 780)
        self.setMinimumSize(980, 660)
        self._build_ui()

    def _build_ui(self) -> None:
        self.root = GlassBackdrop(theme.resolve_mode(str(self.config.get("theme.mode", "system"))))
        self.root.setObjectName("Root")
        layout = QHBoxLayout(self.root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_sidebar())

        self.stack = QStackedWidget()
        self.home = HomePage(self.config, self.store)
        self.template = TemplatePage(self.config)
        self.history = HistoryPage(
            self.store,
            current_workspace=lambda: str(
                self.home.workspace
                or self.config.get("app.last_workspace", "")
                or ""
            ),
        )
        self.settings = SettingsPage(self.config)
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.template)
        self.stack.addWidget(self.history)
        self.stack.addWidget(self.settings)

        # 内容区 = 顶部 30px 拖拽带 + 页面栈；拖拽带透明，玻璃背景直接透到窗口边缘
        content = QWidget()
        content.setObjectName("ContentShell")
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._build_title_bar())
        column.addWidget(self.stack, 1)
        layout.addWidget(content, 1)

        self.setCentralWidget(self.root)

        # 局域网批改（Beta）：上次开启过就自动恢复
        if bool(self.config.get("lan.enabled", False)):
            try:
                lan_server.start(self.config)
            except Exception:
                pass

        self.home.project_saved.connect(self.history.refresh)
        self.history.open_workspace.connect(self._open_project)
        self.settings.theme_changed.connect(self._apply_theme)
        self.home.mode_changed.connect(self.root.set_mode_theme)
        mode = theme.resolve_mode(str(self.config.get("theme.mode", "system")))
        self.home.set_glass_mode(mode)
        self.settings.set_theme_mode(mode)
        self.btn_new_task.set_theme(mode)
        self.root.set_mode_theme(str(self.config.get("app.mode", "engineering")))
        self.root.set_background_image(
            str(self.config.get("theme.background_image", "") or "")
        )
        self._apply_nav_indicator_theme()
        self._sync_window_buttons(mode)
        self._theme_mode = mode

    def _build_title_bar(self) -> QWidget:
        """顶部拖拽带：整条空白区域可拖动 / 双击最大化，右侧是自绘窗口按钮。"""
        bar = QWidget()
        bar.setObjectName("TitleBar")
        bar.setFixedHeight(TITLE_BAR_HEIGHT)

        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 2, 6, 2)
        row.setSpacing(2)
        row.addStretch(1)

        self._btn_min = WindowControlButton("min")
        self._btn_max = WindowControlButton("max")
        self._btn_close = WindowControlButton("close")
        self._btn_min.clicked.connect(self.showMinimized)
        self._btn_max.clicked.connect(self._toggle_maximize)
        self._btn_close.clicked.connect(self.close)
        for button in (self._btn_min, self._btn_max, self._btn_close):
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._title_bar = bar
        return bar

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _sync_window_buttons(self, mode: str) -> None:
        """窗口按钮跟随深浅主题：默认低调，悬停才明显。"""
        if not hasattr(self, "_btn_close"):
            return
        dark = mode == "dark"
        palette = theme.PALETTES["dark" if dark else "light"]
        icon = QColor(palette["text_muted"])
        hover_icon = QColor(palette["text"])
        hover_bg = QColor(255, 255, 255, 26) if dark else QColor(15, 17, 21, 16)
        for button in (self._btn_min, self._btn_max, self._btn_close):
            button.set_colors(icon, hover_icon, hover_bg, QColor("#e81123"))
        self._btn_max.set_maximized(self.isMaximized())

    def _new_task(self) -> None:
        self.navigate(0)
        self.home.start_new_task()

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(216)

        lay = QVBoxLayout(sidebar)
        lay.setContentsMargins(14, 18, 14, 14)
        lay.setSpacing(4)

        # 品牌行单独包一层：这一条的空白处也作为窗口拖拽区
        self._brand_row = QWidget()
        brand = QHBoxLayout(self._brand_row)
        brand.setContentsMargins(0, 0, 0, 0)
        brand.setSpacing(6)
        logo = QLabel(APP_NAME)
        logo.setObjectName("Logo")
        brand.addWidget(logo)
        brand.addStretch(1)
        version = QLabel(f"V{APP_VERSION}")
        version.setObjectName("VersionChip")
        brand.addWidget(version)
        lay.addWidget(self._brand_row)
        lay.addSpacing(10)

        self.btn_new_task = NewTaskButton("新建任务")
        self.btn_new_task.setToolTip("新建任务（清空当前对话）")
        self.btn_new_task.clicked.connect(self._new_task)
        lay.addWidget(self.btn_new_task)
        lay.addSpacing(8)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self._nav_buttons: list[QPushButton] = []
        for index, text in enumerate(NAV_ITEMS):
            button = QPushButton(text)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, i=index: self.navigate(i))
            self.nav_group.addButton(button, index)
            self._nav_buttons.append(button)
            lay.addWidget(button)

        # 选中指示器：放在所有导航按钮下层，滑动时不会盖住按钮文字
        self.nav_indicator = SlidingIndicator(sidebar)
        self.nav_indicator.stackUnder(self._nav_buttons[0])

        lay.addStretch(1)

        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        status_row.setContentsMargins(12, 0, 0, 2)
        self.api_dot = QLabel("●")
        self.api_dot.setStyleSheet("font-size: 9px; color: #9aa0a6;")
        self.api_text = QLabel("API 未配置")
        self.api_text.setObjectName("Caption")
        status_row.addWidget(self.api_dot)
        status_row.addWidget(self.api_text)
        status_row.addStretch(1)
        lay.addLayout(status_row)

        self.nav_group.button(0).setChecked(True)
        self.refresh_api_status()
        self._sidebar = sidebar
        sidebar.installEventFilter(self)
        return sidebar

    def refresh_api_status(self) -> None:
        provider = str(self.config.get("api.provider", "deepseek") or "deepseek")
        if provider == "custom":
            ready = bool(self.config.get("api.custom_api_key")) and bool(
                self.config.get("api.custom_model")
            )
        else:
            ready = bool(self.config.get("api.deepseek_api_key"))
        if ready:
            self.api_dot.setStyleSheet("font-size: 9px; color: #22c55e;")
            self.api_text.setText("API 已配置")
        else:
            self.api_dot.setStyleSheet("font-size: 9px; color: #9aa0a6;")
            self.api_text.setText("API 未配置")

    def navigate(self, index: int) -> None:
        changed = self.stack.currentIndex() != index
        if index == 2:
            # 历史卡片重建较重，放在过渡开始前完成，避免在浮层动画中间卡一帧
            self.history.refresh()
        transitions.switch_page(
            self.stack,
            index,
            on_finished=(lambda i=index: self._queue_page_entrance(i))
            if changed
            else None,
        )
        if changed:
            self._sync_nav_indicator(animate=True)
        button = self.nav_group.button(index)
        if button is not None:
            button.setChecked(True)
        if index == 0:
            self.home.refresh_chips()
        if index == 3:
            self.settings.refresh_lan_state()
        self.refresh_api_status()

    # ------------------------------------------------------ 侧栏 / 动效
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._nav_ready:
            self._nav_ready = True
            # 首次显示后布局才有真实几何，稍后再摆指示器
            QTimer.singleShot(0, self._sync_nav_indicator)
        if not self._native_frame_ready:
            self._native_frame_ready = True
            # 原生句柄就绪后再补样式位，避免 Qt 显示流程把它覆盖掉
            QTimer.singleShot(0, self._setup_native_window)

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "_btn_max"):
            maximized = self.isMaximized()
            self._btn_max.set_maximized(maximized)
            self._set_window_corner(not maximized)
        super().changeEvent(event)

    # ---------------------------------------------- 无边框窗口（Windows 原生）
    def _setup_native_window(self) -> None:
        """补上可缩放边框、最大化能力与任务栏身份，并设置 Win11 圆角。"""
        self._apply_native_frame()
        self._set_window_corner(not self.isMaximized())

    def _apply_native_frame(self) -> None:
        """Qt 的 FramelessWindowHint 会去掉 WS_THICKFRAME / 系统菜单位。

        这里只补回「可缩放 + 最大化/最小化 + 系统菜单」与任务栏身份；
        客户区由 WM_NCCALCSIZE 返回 0 拉满整窗，视觉上仍是干净的玻璃背景。
        """
        if not IS_WINDOWS:
            return
        try:
            hwnd = wintypes.HWND(int(self.winId()))
            user32 = ctypes.windll.user32

            get_long = user32.GetWindowLongPtrW
            get_long.restype = ctypes.c_longlong
            get_long.argtypes = [wintypes.HWND, ctypes.c_int]
            set_long = user32.SetWindowLongPtrW
            set_long.restype = ctypes.c_longlong
            set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_longlong]

            style = get_long(hwnd, GWL_STYLE)
            style |= WS_THICKFRAME | WS_MAXIMIZEBOX | WS_MINIMIZEBOX | WS_SYSMENU
            set_long(hwnd, GWL_STYLE, style)

            ex_style = get_long(hwnd, GWL_EXSTYLE) | WS_EX_APPWINDOW
            set_long(hwnd, GWL_EXSTYLE, ex_style)

            user32.SetWindowPos.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint,
            ]
            user32.SetWindowPos(
                hwnd,
                wintypes.HWND(0),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
            )
        except Exception:
            pass

    def _set_window_corner(self, rounded: bool) -> None:
        """Win11 DWM 圆角；系统不支持时静默退化为直角。"""
        if not IS_WINDOWS:
            return
        try:
            preference = ctypes.c_int(DWMWCP_ROUND if rounded else DWMWCP_DONOTROUND)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(int(self.winId())),
                ctypes.c_uint(DWMWA_WINDOW_CORNER_PREFERENCE),
                ctypes.byref(preference),
                ctypes.sizeof(preference),
            )
        except Exception:
            pass

    def _drag_zone_contains(self, pos: QPoint) -> bool:
        """pos 是否落在顶部拖拽带或侧栏品牌行空白处（窗口坐标）。"""
        if hasattr(self, "_title_bar") and self._title_bar.isVisible():
            origin = self._title_bar.mapTo(self, QPoint(0, 0))
            if QRect(origin, self._title_bar.size()).contains(pos):
                return True

        brand = getattr(self, "_brand_row", None)
        if brand is not None and brand.isVisible():
            origin = brand.mapTo(self, QPoint(0, 0))
            bottom = origin.y() + brand.height()
            # 品牌行与「新建任务」之间留 2px 安全距离，避免误拖到按钮
            new_task_top = self.btn_new_task.mapTo(self, QPoint(0, 0)).y()
            bottom = min(bottom, new_task_top - 2)
            if pos.x() < self._sidebar.width() and 0 <= pos.y() <= bottom:
                return True
        return False

    def _point_on_control(self, pos: QPoint) -> bool:
        """拖拽带内的可交互控件（按钮/输入框/滚动条等）不参与拖动。"""
        widget = self.childAt(pos)
        while widget is not None and widget is not self:
            if widget is getattr(self, "_title_bar", None):
                return False
            if isinstance(
                widget,
                (
                    QAbstractButton,
                    QAbstractItemView,
                    QAbstractSlider,
                    QComboBox,
                    QLineEdit,
                    QPlainTextEdit,
                    QScrollBar,
                    QTabBar,
                ),
            ):
                return True
            # 自绘的可点击控件（如「新建任务」）统一设了点手光标
            if widget.cursor().shape() != Qt.CursorShape.ArrowCursor:
                return True
            widget = widget.parentWidget()
        return False

    def _hit_test(self) -> int:
        return self._hit_test_at(self.mapFromGlobal(QCursor.pos()))

    def _hit_test_at(self, pos: QPoint) -> int:
        """按窗口内坐标返回 WM_NCHITTEST 结果（单独拆出便于自检）。"""
        if not self.rect().contains(pos):
            return HTCLIENT

        width, height = self.width(), self.height()
        border = RESIZE_BORDER
        maximized = self.isMaximized()

        if not maximized:
            left = pos.x() < border
            right = pos.x() >= width - border
            top = pos.y() < border
            bottom = pos.y() >= height - border
            if top and left:
                return HTTOPLEFT
            if top and right:
                return HTTOPRIGHT
            if bottom and left:
                return HTBOTTOMLEFT
            if bottom and right:
                return HTBOTTOMRIGHT
            if left:
                return HTLEFT
            if right:
                return HTRIGHT
            if top:
                return HTTOP
            if bottom:
                return HTBOTTOM

        if self._drag_zone_contains(pos) and not self._point_on_control(pos):
            return HTCAPTION
        return HTCLIENT

    def _apply_maximized_metrics(self, msg) -> None:
        """最大化时贴齐工作区（不盖任务栏），并保留最小尺寸约束。"""
        try:
            info = ctypes.cast(msg.lParam, ctypes.POINTER(_MINMAXINFO)).contents
            hwnd = wintypes.HWND(int(self.winId()))
            user32 = ctypes.windll.user32
            monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
            monitor_info = _MONITORINFO()
            monitor_info.cbSize = ctypes.sizeof(_MONITORINFO)
            if not user32.GetMonitorInfoW(monitor, ctypes.byref(monitor_info)):
                return

            work = monitor_info.rcWork
            screen = monitor_info.rcMonitor
            info.ptMaxPosition.x = work.left - screen.left
            info.ptMaxPosition.y = work.top - screen.top
            info.ptMaxSize.x = work.right - work.left
            info.ptMaxSize.y = work.bottom - work.top

            dpr = self.devicePixelRatioF()
            minimum = self.minimumSize()
            info.ptMinTrackSize.x = max(1, int(round(minimum.width() * dpr)))
            info.ptMinTrackSize.y = max(1, int(round(minimum.height() * dpr)))
        except Exception:
            pass

    def nativeEvent(self, eventType, message):
        if not IS_WINDOWS:
            return super().nativeEvent(eventType, message)
        try:
            if bytes(eventType) != b"windows_generic_MSG":
                return super().nativeEvent(eventType, message)
        except Exception:
            return super().nativeEvent(eventType, message)

        try:
            msg = wintypes.MSG.from_address(int(message))
        except Exception:
            return super().nativeEvent(eventType, message)

        if msg.message == WM_NCCALCSIZE:
            # 客户区 = 整窗，去掉系统边框留白，背景才能铺到窗口边缘
            if msg.wParam:
                return True, 0
            return super().nativeEvent(eventType, message)

        if msg.message == WM_NCHITTEST:
            return True, self._hit_test()

        if msg.message == WM_GETMINMAXINFO:
            self._apply_maximized_metrics(msg)
            return True, 0

        if msg.message == WM_NCLBUTTONDBLCLK and msg.wParam == HTCAPTION:
            self._toggle_maximize()
            return True, 0

        return super().nativeEvent(eventType, message)

    def eventFilter(self, obj, event) -> bool:
        if obj is getattr(self, "_sidebar", None) and event.type() == QEvent.Type.Resize:
            self._sync_nav_indicator()
        return super().eventFilter(obj, event)

    def _nav_target_rect(self, index: int):
        button = self.nav_group.button(index)
        if button is None or button.width() <= 0 or not button.isVisible():
            return None
        return button.geometry()

    def _sync_nav_indicator(self, animate: bool = False) -> None:
        rect = self._nav_target_rect(self.stack.currentIndex())
        if rect is None:
            self.nav_indicator.hide()
            return
        self.nav_indicator.show()
        if animate and self._nav_ready:
            transitions.slide_geometry(self.nav_indicator, rect)
        else:
            self.nav_indicator.setGeometry(rect)

    def _apply_nav_indicator_theme(self) -> None:
        mode = theme.resolve_mode(str(self.config.get("theme.mode", "system")))
        palette = theme.PALETTES[mode]
        scale = max(0.7, int(self.config.get("theme.ui_scale", 100) or 100) / 100.0)
        self.nav_indicator.set_palette(
            palette["primary_soft"], palette["border"], 12.0 * scale
        )

    def _open_project(self, workspace: str) -> None:
        if workspace:
            self.home.set_workspace(workspace)
        self.navigate(0)

    def _queue_page_entrance(self, index: int) -> None:
        """页面切换浮层结束后再触发错峰；reduced-motion 下也等本次 navigate 完成。"""
        QTimer.singleShot(0, lambda: self._on_page_shown(index))

    def _on_page_shown(self, index: int) -> None:
        if not self.isVisible() or self.stack.currentIndex() != index:
            return
        hook = getattr(self.stack.widget(index), "on_page_entered", None)
        if callable(hook):
            hook()

    def _apply_theme(self) -> None:
        transitions.refresh_motion_preference(self.config)
        app = QApplication.instance()
        mode = theme.resolve_mode(str(self.config.get("theme.mode", "system")))
        previous = getattr(self, "_theme_mode", None)

        # 只有解析后的深浅模式真的变化，才做整窗截图交叉淡化；
        # 字号 / 显示大小 / 字体色 / 背景图等改动直接应用，避免拖滑块时闪。
        before = None
        if (
            previous is not None
            and previous != mode
            and self.isVisible()
            and not self.isMinimized()
            and transitions.motion_enabled()
        ):
            transitions.dismiss_crossfade(self.root)
            before = self.root.grab()

        if app is not None:
            theme.apply(app, self.config)
        self.root.set_mode(mode)
        self.root.set_background_image(
            str(self.config.get("theme.background_image", "") or "")
        )
        self.home.set_glass_mode(mode)
        self.settings.set_theme_mode(mode)
        self.btn_new_task.set_theme(mode)
        self._apply_nav_indicator_theme()
        self._sync_window_buttons(mode)
        self._theme_mode = mode

        if before is not None and not before.isNull():
            transitions.crossfade(
                self.root,
                before,
                self.root.rect(),
                duration=transitions.THEME_DURATION,
                offset=0,
            )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # 浮层与实时界面尺寸不一致时直接收尾，避免整窗/整页截图被拉伸
        if hasattr(self, "root"):
            transitions.dismiss_crossfade(self.root)
        if hasattr(self, "stack"):
            transitions.dismiss_crossfade(self.stack)

    def closeEvent(self, event) -> None:
        for page in (self.history, self.template):
            cancel = getattr(page, "cancel_motion", None)
            if callable(cancel):
                cancel()
        self.home.shutdown()
        lan_server.stop()
        super().closeEvent(event)
