"""主窗口：左侧导航 + 页面容器"""
from __future__ import annotations

from PySide6.QtCore import Qt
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

from . import theme
from .config import APP_NAME, APP_VERSION, Config
from .lan_server import lan_server
from .pages.history_page import HistoryPage
from .pages.home_page import HomePage
from .pages.settings_page import SettingsPage
from .pages.template_page import TemplatePage
from .store import ProjectStore
from .widgets import GlassBackdrop, NewTaskButton, fade_in

NAV_ITEMS = ["工作台", "报告单模板", "历史项目", "设置"]


class MainWindow(QMainWindow):
    def __init__(self, config: Config, store: ProjectStore) -> None:
        super().__init__()
        self.config = config
        self.store = store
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
        for index, text in enumerate(NAV_ITEMS):
            button = QPushButton(text)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, i=index: self.navigate(i))
            self.nav_group.addButton(button, index)
            lay.addWidget(button)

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
        if self.stack.currentIndex() != index:
            fade_in(self.stack.widget(index), 160)
        self.stack.setCurrentIndex(index)
        button = self.nav_group.button(index)
        if button is not None:
            button.setChecked(True)
        if index == 2:
            self.history.refresh()
        if index == 0:
            self.home.refresh_chips()
        if index == 3:
            self.settings.refresh_lan_state()
        self.refresh_api_status()

    def _open_project(self, workspace: str) -> None:
        if workspace:
            self.home.set_workspace(workspace)
        self.navigate(0)

    def _apply_theme(self) -> None:
        app = QApplication.instance()
        if app is not None:
            theme.apply(app, self.config)
        mode = theme.resolve_mode(str(self.config.get("theme.mode", "system")))
        self.root.set_mode(mode)
        self.root.set_background_image(
            str(self.config.get("theme.background_image", "") or "")
        )
        self.home.set_glass_mode(mode)
        self.btn_new_task.set_theme(mode)

    def closeEvent(self, event) -> None:
        self.home.shutdown()
        lan_server.stop()
        super().closeEvent(event)
