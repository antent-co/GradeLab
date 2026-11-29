"""主窗口：左侧导航 + 页面容器"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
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
from .widgets import GlassBackdrop, NewTaskButton, SlidingIndicator

NAV_ITEMS = ["工作台", "报告单模板", "历史项目", "设置"]


class MainWindow(QMainWindow):
    def __init__(self, config: Config, store: ProjectStore) -> None:
        super().__init__()
        self.config = config
        self.store = store
        self._nav_ready = False
        transitions.refresh_motion_preference(config)
        self.setWindowTitle("")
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
        self.history = HistoryPage(self.store)
        self.settings = SettingsPage(self.config)
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.template)
        self.stack.addWidget(self.history)
        self.stack.addWidget(self.settings)
        layout.addWidget(self.stack, 1)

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
        self.btn_new_task.set_theme(mode)
        self.root.set_mode_theme(str(self.config.get("app.mode", "engineering")))
        self.root.set_background_image(
            str(self.config.get("theme.background_image", "") or "")
        )
        self._apply_nav_indicator_theme()
        self._theme_mode = mode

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

        brand = QHBoxLayout()
        brand.setSpacing(6)
        logo = QLabel(APP_NAME)
        logo.setObjectName("Logo")
        brand.addWidget(logo)
        brand.addStretch(1)
        version = QLabel(f"V{APP_VERSION}")
        version.setObjectName("VersionChip")
        brand.addWidget(version)
        lay.addLayout(brand)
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
        self.btn_new_task.set_theme(mode)
        self._apply_nav_indicator_theme()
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
