"""设置页：API 设置、主题设置、进阶主题设置"""
from __future__ import annotations

from pathlib import Path
import socket
import time

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    APP_VERSION,
    DEFAULT_DEEPSEEK_BASE,
    DEFAULT_DEEPSEEK_MODEL,
    Config,
)
from ..contract import GRADING_JSON_SCHEMA, TABLE_PARSE_SYSTEM
from ..lan_server import lan_server
from ..llm_client import LLMError, request_candidates, resolve_api_config
from ..submit_server import submit_server
from .. import theme as theme_module
from ..transitions import AnimatedDialog
from ..update_check import GITHUB_REPO_URL, GITHUB_RELEASES_URL, is_newer
from ..widgets import ToggleSwitch, show_toast
from ..workers import ApiTestWorker, UpdateCheckWorker


def validate_submit_port(
    value, batch_port, occupied: bool = False
) -> tuple[bool, str]:
    """提交页端口校验（纯函数，供设置页与代码层断言共用）。"""
    try:
        port = int(value)
    except (TypeError, ValueError):
        return False, "端口必须是 1024–65535 的整数。"
    if port < 1024 or port > 65535:
        return False, "端口必须是 1024–65535 的整数。"
    try:
        batch = int(batch_port)
    except (TypeError, ValueError):
        batch = 8765
    if port == batch:
        return False, "与局域网批改端口冲突，请换一个端口。"
    if occupied:
        return False, f"端口 {port} 正被其他程序占用，请换一个端口。"
    return True, ""


class SettingsPage(QWidget):
    theme_changed = Signal()

    def __init__(self, config: Config, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.test_worker: ApiTestWorker | None = None
        self._update_worker: UpdateCheckWorker | None = None
        self._syncing = False
        self._switches: list[ToggleSwitch] = []

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self.config.save)

        self._gate_restart_timer = QTimer(self)
        self._gate_restart_timer.setSingleShot(True)
        self._gate_restart_timer.timeout.connect(self._restart_lan)

        self._gate_tick_timer = QTimer(self)
        self._gate_tick_timer.setInterval(1000)
        self._gate_tick_timer.timeout.connect(self._tick_gate_label)
        self._gate_tick_timer.start()

        self._build_ui()
        self._sync_from_config()
        self.set_theme_mode(
            theme_module.resolve_mode(str(self.config.get("theme.mode", "system")))
        )

    def set_theme_mode(self, mode: str) -> None:
        for switch in self._switches:
            switch.set_mode(mode)

    # ------------------------------------------------------------------ UI
    FIELD_LABEL_WIDTH = 76

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionTitle")
        return label

    def _group_title(self, text: str) -> QLabel:
        """卡片内的分组标题：比卡片标题低一级。"""
        label = QLabel(text)
        label.setObjectName("GroupTitle")
        return label

    def _field(self, text: str, width: int | None = None) -> QLabel:
        label = QLabel(text)
        label.setObjectName("FieldLabel")
        if width:
            label.setFixedWidth(width)
        return label

    def _switch_row(self, text: str, switch: ToggleSwitch) -> QWidget:
        """文字在左、滑动开关固定靠右；开关宽度不随文案变化。"""
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        label = QLabel(text)
        label.setWordWrap(True)
        switch.setAccessibleName(text)
        lay.addWidget(label, 1)
        lay.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        row.setMinimumHeight(36)
        self._switches.append(switch)
        return row

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        return card, lay

    def _card_head(
        self,
        title: str,
        hint: str | None = None,
        badge: QLabel | None = None,
        action: QWidget | None = None,
    ) -> QWidget:
        """卡片标题行：标题 + 可选徽章 + 右侧动作，下面接说明文字（4px 层级）。"""
        wrap = QWidget()
        col = QVBoxLayout(wrap)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._section(title))
        if badge is not None:
            row.addWidget(badge)
        row.addStretch(1)
        if action is not None:
            row.addWidget(action, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(row)
        if hint:
            label = QLabel(hint)
            label.setObjectName("Muted")
            label.setWordWrap(True)
            col.addWidget(label)
        return wrap

    def _page_head(self) -> QWidget:
        wrap = QWidget()
        col = QVBoxLayout(wrap)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(3)
        title = QLabel("设置")
        title.setObjectName("PageTitle")
        subtitle = QLabel("配置模型接口与界面外观")
        subtitle.setObjectName("PageSub")
        col.addWidget(title)
        col.addWidget(subtitle)
        return wrap

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 20, 28, 16)
        root.setSpacing(16)

        root.addWidget(self._page_head())

        scroll = QScrollArea()
        scroll.setObjectName("SettingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget()
        content = QVBoxLayout(body)
        content.setContentsMargins(0, 0, 6, 0)
        content.setSpacing(16)
        content.addWidget(self._build_api_card())
        content.addWidget(self._build_risk_ai_card())
        content.addWidget(self._build_lan_card())
        content.addWidget(self._build_submit_card())
        content.addWidget(self._build_theme_card())
        content.addWidget(self._build_about_card())
        content.addStretch(1)

        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        root.addWidget(self._build_footer())

    def _build_api_card(self) -> QFrame:
        card, lay = self._card()
        lay.addWidget(
            self._card_head(
                "API 设置",
                "默认使用 DeepSeek 官方接口，也可接入任意 OpenAI 兼容接口。",
            )
        )

        self.rb_deepseek = QRadioButton("使用 DeepSeek 默认 API")
        self.rb_custom = QRadioButton("使用自定义 API（OpenAI 兼容）")
        group = QButtonGroup(self)
        group.addButton(self.rb_deepseek)
        group.addButton(self.rb_custom)
        row = QHBoxLayout()
        row.setSpacing(24)
        row.addWidget(self.rb_deepseek)
        row.addWidget(self.rb_custom)
        row.addStretch(1)
        lay.addLayout(row)

        self.deepseek_box = QWidget()
        grid = QGridLayout(self.deepseek_box)
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)

        self.ed_ds_key = QLineEdit()
        self.ed_ds_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_ds_key.setPlaceholderText("sk-...")
        self.ed_ds_base = QLineEdit()
        self.ed_ds_model = QLineEdit()

        grid.addWidget(self._field("API Key", self.FIELD_LABEL_WIDTH), 0, 0)
        grid.addWidget(self.ed_ds_key, 0, 1)
        grid.addWidget(self._field("接口地址", self.FIELD_LABEL_WIDTH), 1, 0)
        grid.addWidget(self.ed_ds_base, 1, 1)
        grid.addWidget(self._field("模型名称", self.FIELD_LABEL_WIDTH), 2, 0)
        grid.addWidget(self.ed_ds_model, 2, 1)

        model_hint = QLabel("deepseek-flash（快、便宜，默认）　deepseek-v4-pro（更强，成本更高）")
        model_hint.setObjectName("Muted")
        model_hint.setWordWrap(True)
        grid.addWidget(model_hint, 3, 1)
        lay.addWidget(self.deepseek_box)

        self.custom_box = QWidget()
        grid2 = QGridLayout(self.custom_box)
        grid2.setContentsMargins(0, 2, 0, 0)
        grid2.setHorizontalSpacing(12)
        grid2.setVerticalSpacing(10)
        grid2.setColumnStretch(1, 1)

        self.ed_cu_base = QLineEdit()
        self.ed_cu_base.setPlaceholderText("https://your-host/v1")
        self.ed_cu_model = QLineEdit()
        self.ed_cu_model.setPlaceholderText("model-name")
        self.ed_cu_key = QLineEdit()
        self.ed_cu_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_cu_key.setPlaceholderText("sk-...")

        grid2.addWidget(self._field("接口地址", self.FIELD_LABEL_WIDTH), 0, 0)
        grid2.addWidget(self.ed_cu_base, 0, 1)
        grid2.addWidget(self._field("模型名称", self.FIELD_LABEL_WIDTH), 1, 0)
        grid2.addWidget(self.ed_cu_model, 1, 1)
        grid2.addWidget(self._field("API Key", self.FIELD_LABEL_WIDTH), 2, 0)
        grid2.addWidget(self.ed_cu_key, 2, 1)
        lay.addWidget(self.custom_box)

        self.lbl_endpoint = QLabel("")
        self.lbl_endpoint.setObjectName("Caption")
        self.lbl_endpoint.setWordWrap(True)
        lay.addWidget(self.lbl_endpoint)

        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self.btn_contract = QPushButton("查看 API 契约")
        self.btn_contract.setObjectName("Ghost")
        self.btn_contract.clicked.connect(self._show_contract)
        test_row.addWidget(self.btn_contract)

        self.btn_test = QPushButton("测试连接")
        self.btn_test.setObjectName("Ghost")
        self.btn_test.clicked.connect(self._test_api)
        test_row.addWidget(self.btn_test)
        self.lbl_test = QLabel("")
        self.lbl_test.setObjectName("Muted")
        self.lbl_test.setWordWrap(True)
        test_row.addWidget(self.lbl_test, 1)
        lay.addLayout(test_row)

        self.rb_deepseek.toggled.connect(self._update_provider_boxes)
        self.rb_custom.toggled.connect(self._update_provider_boxes)

        self.ed_ds_key.textChanged.connect(self._on_api_changed)
        self.ed_ds_base.textChanged.connect(self._on_api_changed)
        self.ed_ds_model.textChanged.connect(self._on_api_changed)
        self.ed_cu_base.textChanged.connect(self._on_api_changed)
        self.ed_cu_model.textChanged.connect(self._on_api_changed)
        self.ed_cu_key.textChanged.connect(self._on_api_changed)
        return card

    def _build_risk_ai_card(self) -> QFrame:
        card, lay = self._card()
        lay.addWidget(
            self._card_head(
                "AI 风险复核",
                "本地规则、完全重复和相似度先跑。开关开启后，只有疑似异常 / 作弊 / "
                "攻击 / 相似的提交，才额外调用一次模型给出结论与依据。",
            )
        )

        self.chk_risk_ai = ToggleSwitch()
        self.chk_risk_ai.toggled.connect(self._on_risk_ai_toggle)
        lay.addWidget(
            self._switch_row("仅对可疑提交调用 AI 复核（默认开启）", self.chk_risk_ai)
        )

        sample_row = QHBoxLayout()
        sample_row.setSpacing(10)
        sample_row.addWidget(self._field("正常件抽检", self.FIELD_LABEL_WIDTH))
        self.sp_risk_sample = QSpinBox()
        self.sp_risk_sample.setRange(0, 100)
        self.sp_risk_sample.setValue(10)
        self.sp_risk_sample.setSuffix("%")
        self.sp_risk_sample.setFixedWidth(110)
        self.sp_risk_sample.setKeyboardTracking(False)
        self.sp_risk_sample.valueChanged.connect(self._on_risk_ai_sample)
        sample_row.addWidget(self.sp_risk_sample)
        sample_hint = QLabel("本地判为正常的提交随机抽检比例，0 = 不抽检")
        sample_hint.setObjectName("Caption")
        sample_hint.setWordWrap(True)
        sample_row.addWidget(sample_hint, 1)
        lay.addLayout(sample_row)
        self.lbl_risk_ai_hint = QLabel("")
        self.lbl_risk_ai_hint.setObjectName("Muted")
        self.lbl_risk_ai_hint.setWordWrap(True)
        lay.addWidget(self.lbl_risk_ai_hint)
        return card

    def _refresh_risk_ai_ui(self) -> None:
        if not hasattr(self, "sp_risk_sample"):
            return
        enabled = self.chk_risk_ai.isChecked()
        self.sp_risk_sample.setEnabled(enabled)
        if enabled:
            self.lbl_risk_ai_hint.setText(
                "开关开启：可疑件逐份复核；正常件按抽检比例随机复核。复核失败只记录，不影响批改结果。"
            )
        else:
            self.lbl_risk_ai_hint.setText("开关关闭：不额外调用模型，行为与当前版本一致。")
        self.lbl_risk_ai_hint.setProperty("state", "normal")
        self._repolish(self.lbl_risk_ai_hint)

    def _on_risk_ai_toggle(self, checked: bool) -> None:
        if self._syncing:
            return
        self.config.set("grading.risk_ai_review", bool(checked))
        self._refresh_risk_ai_ui()
        self._save_timer.start(300)

    def _on_risk_ai_sample(self, value: int) -> None:
        if self._syncing:
            return
        self.config.set("grading.risk_ai_sample", max(0, min(100, int(value))))
        self._save_timer.start(300)

    def _build_lan_card(self) -> QFrame:
        card, lay = self._card()

        badge = QLabel("Beta")
        badge.setObjectName("Caption")
        badge.setStyleSheet(
            "color: #a96411; background: rgba(201, 122, 22, 0.14);"
            " border-radius: 7px; padding: 1px 7px; font-weight: 600;"
        )
        lay.addWidget(
            self._card_head(
                "局域网批改",
                "以本机为主机，把批改网页发布到局域网。可设置访问口令，"
                "访客通过口令后才能注册 / 登录；账号之间的批改数据互不相通。"
                "这是 Beta 功能，请只在可信网络内开启。",
                badge=badge,
            )
        )

        self.chk_lan = ToggleSwitch()
        self.chk_lan.toggled.connect(self._on_lan_toggle)
        lay.addWidget(self._switch_row("启用局域网批改（Beta）", self.chk_lan))

        port_row = QHBoxLayout()
        port_row.setSpacing(10)
        port_row.addWidget(self._field("端口", self.FIELD_LABEL_WIDTH))
        self.sp_lan_port = QSpinBox()
        self.sp_lan_port.setRange(1024, 65535)
        self.sp_lan_port.setValue(8765)
        self.sp_lan_port.setFixedWidth(110)
        self.sp_lan_port.valueChanged.connect(self._on_lan_port)
        port_row.addWidget(self.sp_lan_port)
        port_hint = QLabel("默认 8765，被占用时换一个")
        port_hint.setObjectName("Caption")
        port_row.addWidget(port_hint)
        port_row.addStretch(1)
        lay.addLayout(port_row)

        self.chk_lan_gate = ToggleSwitch()
        self.chk_lan_gate.toggled.connect(self._on_lan_gate)
        lay.addWidget(
            self._switch_row(
                "启用访问口令（通过后才能登录 / 注册）", self.chk_lan_gate
            )
        )

        gate_row = QHBoxLayout()
        gate_row.setSpacing(10)
        gate_row.addWidget(self._field("口令方式", self.FIELD_LABEL_WIDTH))
        self.cmb_gate_mode = QComboBox()
        self.cmb_gate_mode.addItem("动态（按间隔自动变化）", "dynamic")
        self.cmb_gate_mode.addItem("静态（自己固定设置）", "static")
        self.cmb_gate_mode.setFixedWidth(220)
        self.cmb_gate_mode.currentIndexChanged.connect(self._on_gate_mode)
        gate_row.addWidget(self.cmb_gate_mode)
        gate_row.addStretch(1)
        lay.addLayout(gate_row)

        interval_row = QHBoxLayout()
        interval_row.setSpacing(10)
        interval_row.addWidget(self._field("口令轮换", self.FIELD_LABEL_WIDTH))
        self.sp_gate_interval = QSpinBox()
        self.sp_gate_interval.setRange(10, 9999)
        self.sp_gate_interval.setValue(60)
        self.sp_gate_interval.setSuffix(" 秒")
        self.sp_gate_interval.setFixedWidth(140)
        self.sp_gate_interval.valueChanged.connect(self._on_gate_interval)
        interval_row.addWidget(self.sp_gate_interval)
        interval_hint = QLabel("动态口令每隔多少秒变化一次")
        interval_hint.setObjectName("Caption")
        interval_row.addWidget(interval_hint)
        interval_row.addStretch(1)
        lay.addLayout(interval_row)

        # 静态口令整行随开关显隐，单独包一层，保证隐藏时不留空行
        self.row_gate_code = QWidget()
        code_row = QHBoxLayout(self.row_gate_code)
        code_row.setContentsMargins(0, 0, 0, 0)
        code_row.setSpacing(10)
        code_row.addWidget(self._field("静态口令", self.FIELD_LABEL_WIDTH))
        self.ed_gate_code = QLineEdit()
        self.ed_gate_code.setMaxLength(32)
        self.ed_gate_code.setFixedWidth(220)
        self.ed_gate_code.setPlaceholderText("例如 gradelab2026")
        self.ed_gate_code.editingFinished.connect(self._on_gate_code)
        code_row.addWidget(self.ed_gate_code)
        code_row.addStretch(1)
        lay.addWidget(self.row_gate_code)

        self.lbl_gate_current = QLabel("")
        self.lbl_gate_current.setObjectName("Muted")
        self.lbl_gate_current.setWordWrap(True)
        self.lbl_gate_current.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        lay.addWidget(self.lbl_gate_current)

        self.chk_lan_share = ToggleSwitch()
        self.chk_lan_share.toggled.connect(self._on_lan_share)
        lay.addWidget(
            self._switch_row(
                "允许访客复用本机 API Key（服务端加密保存，不下发浏览器）",
                self.chk_lan_share,
            )
        )

        addr_row = QHBoxLayout()
        addr_row.setSpacing(10)
        addr_row.addWidget(self._field("访问地址", self.FIELD_LABEL_WIDTH))
        self.lbl_lan_addr = QLabel("未启用")
        self.lbl_lan_addr.setObjectName("Muted")
        self.lbl_lan_addr.setWordWrap(True)
        self.lbl_lan_addr.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        addr_row.addWidget(self.lbl_lan_addr, 1)
        self.btn_lan_copy = QPushButton("复制")
        self.btn_lan_copy.setObjectName("Ghost")
        self.btn_lan_copy.setEnabled(False)
        self.btn_lan_copy.clicked.connect(self._copy_lan_addr)
        addr_row.addWidget(self.btn_lan_copy)
        lay.addLayout(addr_row)

        self.lbl_lan_status = QLabel("")
        self.lbl_lan_status.setObjectName("Caption")
        self.lbl_lan_status.setWordWrap(True)
        lay.addWidget(self.lbl_lan_status)
        return card

    def _build_submit_card(self) -> QFrame:
        card, lay = self._card()
        lay.addWidget(
            self._card_head(
                "局域网提交",
                "独立于「局域网批改」的学生提交页：在主页工作区选择「局域网工作区」时启动。"
                "两个服务端口不能相同；地址形如 http://本机IP:端口/?t=口令。",
            )
        )

        port_row = QHBoxLayout()
        port_row.setSpacing(10)
        port_row.addWidget(self._field("提交页端口", self.FIELD_LABEL_WIDTH))
        self.sp_submit_port = QSpinBox()
        self.sp_submit_port.setRange(1024, 65535)
        self.sp_submit_port.setFixedWidth(110)
        self.sp_submit_port.setKeyboardTracking(False)
        try:
            initial_port = int(self.config.get("lan.submit_port", 8766) or 8766)
        except (TypeError, ValueError):
            initial_port = 8766
        self.sp_submit_port.setValue(initial_port)
        self.sp_submit_port.editingFinished.connect(self._save_submit_port)
        self.sp_submit_port.valueChanged.connect(lambda _v: self._refresh_submit_ui())
        port_row.addWidget(self.sp_submit_port)
        port_caption = QLabel("默认 8766，范围 1024–65535；不能与局域网批改端口相同")
        port_caption.setObjectName("Caption")
        port_caption.setWordWrap(True)
        port_row.addWidget(port_caption, 1)
        lay.addLayout(port_row)

        self.chk_submit_gate = ToggleSwitch()
        self.chk_submit_gate.toggled.connect(self._on_submit_gate)
        lay.addWidget(
            self._switch_row("提交页要求访问口令（默认开启）", self.chk_submit_gate)
        )
        self.lbl_submit_gate_hint = QLabel("")
        self.lbl_submit_gate_hint.setObjectName("Muted")
        self.lbl_submit_gate_hint.setWordWrap(True)
        lay.addWidget(self.lbl_submit_gate_hint)

        self.lbl_submit_current = QLabel("")
        self.lbl_submit_current.setObjectName("Caption")
        self.lbl_submit_current.setWordWrap(True)
        self.lbl_submit_current.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        current_row = QHBoxLayout()
        current_row.setSpacing(10)
        current_row.addWidget(self.lbl_submit_current, 1)
        self.btn_submit_restart = QPushButton("重启提交页")
        self.btn_submit_restart.setObjectName("Ghost")
        self.btn_submit_restart.clicked.connect(self._restart_submit_page)
        self.btn_submit_restart.setToolTip("使用实际端口重启提交页，使口令设置立即生效")
        current_row.addWidget(self.btn_submit_restart, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(current_row)
        return card

    def _submit_port_value(self) -> int:
        try:
            return int(self.config.get("lan.submit_port", 8766) or 8766)
        except (TypeError, ValueError):
            return 8766

    def _lan_port_value(self) -> int:
        try:
            return int(self.config.get("lan.port", 8765) or 8765)
        except (TypeError, ValueError):
            return 8765

    def _refresh_submit_ui(self) -> None:
        if not hasattr(self, "lbl_submit_current"):
            return
        configured = self._submit_port_value()
        lan_port = self._lan_port_value()
        if submit_server.running:
            actual = submit_server.port
            if actual == configured:
                suffix = "与配置一致"
            else:
                suffix = f"未一致；重启提交页后按配置 {configured} 启动"
            self.lbl_submit_current.setText(
                f"配置端口：{configured} / 提交页实际运行端口：{actual}"
                f"（{suffix}）；批改端口：{lan_port}"
            )
        else:
            self.lbl_submit_current.setText(
                f"配置端口：{configured} / 提交页实际运行端口：未运行"
                f"（批改端口 {lan_port}），下次启动生效"
            )
        if hasattr(self, "lbl_submit_gate_hint"):
            desired_gate = bool(self.config.get("lan.submit_gate", True))
            if submit_server.running:
                actual_gate = bool(submit_server.gate_enabled)
                if desired_gate != actual_gate:
                    self.lbl_submit_gate_hint.setText(
                        "口令设置已修改，重启提交页后生效；可直接点右侧「重启提交页」。"
                    )
                else:
                    self.lbl_submit_gate_hint.setText(
                        "口令开关立即生效：提交页运行中会自动重启，端口与地址不变。"
                    )
            else:
                self.lbl_submit_gate_hint.setText(
                    "口令设置已保存；提交页未运行，下次开启局域网工作区时生效。"
                )
        if hasattr(self, "btn_submit_restart"):
            self.btn_submit_restart.setEnabled(bool(submit_server.running))

    @staticmethod
    def _port_available(port: int) -> bool:
        """一次 bind 探测，探测完立即释放；用于保存前提示占用。"""
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind(("0.0.0.0", int(port)))
            return True
        except OSError:
            return False
        finally:
            probe.close()

    def _save_submit_port(self) -> bool:
        if self._syncing or not hasattr(self, "sp_submit_port"):
            return True
        value = int(self.sp_submit_port.value())
        old = self._submit_port_value()
        own_running_port = submit_server.port if submit_server.running else -1
        occupied = False
        if (
            1024 <= value <= 65535
            and value != self._lan_port_value()
            and value != own_running_port
        ):
            occupied = not self._port_available(value)
        ok, message = validate_submit_port(
            value, self._lan_port_value(), occupied=occupied
        )
        if not ok:
            QMessageBox.warning(self, "端口不可用", message)
            self._reset_submit_port(old)
            return False
        if value != old:
            self.config.set("lan.submit_port", value)
            self._save_timer.start(300)
        if submit_server.running and value != own_running_port:
            QMessageBox.information(
                self,
                "提交页正在运行",
                "提交页正在运行，重启提交页后新端口生效。",
            )
        self._refresh_submit_ui()
        return True

    def _reset_submit_port(self, value: int) -> None:
        self._syncing = True
        try:
            self.sp_submit_port.setValue(int(value))
        finally:
            self._syncing = False
        self._refresh_submit_ui()

    # ------------------------------------------------------------- 局域网
    def refresh_lan_state(self) -> None:
        self._refresh_lan_ui()
        self._refresh_submit_ui()

    def _refresh_lan_ui(self) -> None:
        gate_on = bool(self.config.get("lan.gate", True))
        gate_mode = str(self.config.get("lan.gate_mode", "dynamic") or "dynamic")
        self.cmb_gate_mode.setEnabled(gate_on)
        self.sp_gate_interval.setEnabled(gate_on and gate_mode == "dynamic")
        if hasattr(self, "row_gate_code"):
            self.row_gate_code.setVisible(gate_on and gate_mode == "static")
        if not gate_on:
            self.lbl_gate_current.setText(
                "访问口令已关闭：局域网内任何人都能直接注册 / 登录。"
            )
        elif lan_server.running and lan_server.current_gate_code():
            code = lan_server.current_gate_code()
            if gate_mode == "dynamic":
                remaining = max(
                    0,
                    lan_server.gate_interval
                    - int(time.time()) % max(1, lan_server.gate_interval),
                )
                self.lbl_gate_current.setText(
                    f"当前访问口令：{code}　{remaining} 秒后自动变化"
                )
            else:
                self.lbl_gate_current.setText(f"当前访问口令：{code}")
        elif gate_mode == "static":
            code = str(self.config.get("lan.gate_code", "") or "").strip()
            self.lbl_gate_current.setText(
                "静态口令：" + code
                if code
                else "静态口令为空，开启后会临时改用动态口令。"
            )
        else:
            self.lbl_gate_current.setText(
                "动态口令：开启局域网后按设定间隔自动变化。"
            )

        if lan_server.running:
            self.lbl_lan_addr.setText(lan_server.address())
            self.lbl_lan_status.setText("运行中 · 同一局域网内用浏览器打开上面的地址")
            self.btn_lan_copy.setEnabled(True)
        else:
            self.lbl_lan_addr.setText("未启用")
            self.lbl_lan_status.setText("开启后本机成为主机；关闭后局域网无法访问")
            self.btn_lan_copy.setEnabled(False)

    def _on_lan_toggle(self, checked: bool) -> None:
        if self._syncing:
            return
        if checked:
            try:
                lan_server.start(self.config, self.sp_lan_port.value())
            except OSError as exc:
                self._syncing = True
                self.chk_lan.setChecked(False)
                self._syncing = False
                self.config.set("lan.enabled", False)
                self._save_timer.start(300)
                self._refresh_lan_ui()
                QMessageBox.warning(
                    self, "无法启动", f"端口可能被占用，换一个端口再试：{exc}"
                )
                return
            self.config.set("lan.enabled", True)
        else:
            lan_server.stop()
            self.config.set("lan.enabled", False)
        self._save_timer.start(300)
        self._refresh_lan_ui()

    def _on_lan_port(self, value: int) -> None:
        self.config.set("lan.port", int(value))
        if self._syncing:
            return
        self._save_timer.start(300)
        if lan_server.running:
            lan_server.stop()
            try:
                lan_server.start(self.config, int(value))
            except OSError as exc:
                QMessageBox.warning(self, "端口被占用", f"换一个端口再试：{exc}")
            self._refresh_lan_ui()

    def _on_lan_share(self, checked: bool) -> None:
        self.config.set("lan.share_key", bool(checked))
        self._save_timer.start(300)

    def _on_submit_gate(self, checked: bool) -> None:
        if self._syncing:
            return
        checked = bool(checked)
        old_value = bool(self.config.get("lan.submit_gate", True))
        if checked == old_value:
            return
        self.config.set("lan.submit_gate", checked)
        self._restart_submit_for_gate(old_value)
        self._save_timer.start(300)
        self._refresh_submit_ui()

    def _restart_submit_page(self) -> None:
        if not submit_server.running:
            self._refresh_submit_ui()
            return
        workspace = submit_server.workspace
        port = submit_server.port
        if workspace is None or port <= 0:
            self._refresh_submit_ui()
            return
        try:
            submit_server.start(self.config, workspace, port=port)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                "提交页重启失败",
                f"未能在原端口 {port} 重启提交页：{exc}",
            )
        self._refresh_submit_ui()

    def _restart_submit_for_gate(self, old_value: bool) -> None:
        """提交页运行中改口令时同端口重启；失败回滚开关并尽量恢复旧服务。"""
        if not submit_server.running:
            return
        workspace = submit_server.workspace
        port = submit_server.port
        if workspace is None or port <= 0:
            self._rollback_submit_gate(old_value)
            QMessageBox.warning(
                self,
                "口令未生效",
                "提交页运行状态异常，未修改口令；请重启提交页后再试。",
            )
            return
        try:
            submit_server.start(self.config, workspace, port=port)
            return
        except (OSError, ValueError) as exc:
            error = str(exc)
        self._rollback_submit_gate(old_value)
        restored = False
        try:
            submit_server.start(self.config, workspace, port=port)
            restored = True
        except (OSError, ValueError):
            submit_server.stop()
        self._refresh_submit_ui()
        if restored:
            QMessageBox.warning(
                self,
                "口令未生效",
                f"提交页重启失败：{error}\n开关已恢复为原设置，提交页仍在运行。",
            )
        else:
            QMessageBox.warning(
                self,
                "提交页已停止",
                f"提交页重启失败：{error}\n开关已恢复，但提交页未能重新启动。",
            )

    def _rollback_submit_gate(self, old_value: bool) -> None:
        self._syncing = True
        try:
            self.chk_submit_gate.setChecked(old_value)
        finally:
            self._syncing = False
        self.config.set("lan.submit_gate", old_value)

    def _on_lan_gate(self, checked: bool) -> None:
        if self._syncing:
            return
        checked = bool(checked)
        old_value = bool(self.config.get("lan.gate", True))
        if checked == old_value:
            return
        self.config.set("lan.gate", checked)
        self._restart_batch_for_gate(old_value)
        self._save_timer.start(300)
        self._refresh_lan_ui()

    def _restart_batch_for_gate(self, old_value: bool) -> None:
        """局域网批改运行中改口令时同端口重启；失败回滚并恢复旧服务。"""
        if not lan_server.running:
            return
        port = lan_server.port
        try:
            lan_server.stop()
            lan_server.start(self.config, port)
            return
        except OSError as exc:
            error = str(exc)
        self._syncing = True
        try:
            self.chk_lan_gate.setChecked(old_value)
        finally:
            self._syncing = False
        self.config.set("lan.gate", old_value)
        restored = False
        try:
            lan_server.stop()
            lan_server.start(self.config, port)
            restored = True
        except OSError:
            lan_server.stop()
        if not restored:
            self._syncing = True
            try:
                self.chk_lan.setChecked(False)
            finally:
                self._syncing = False
            self.config.set("lan.enabled", False)
        self._refresh_lan_ui()
        if restored:
            QMessageBox.warning(
                self,
                "口令未生效",
                f"局域网批改重启失败：{error}\n开关已恢复为原设置，服务仍在运行。",
            )
        else:
            QMessageBox.warning(
                self,
                "局域网批改已停止",
                f"局域网批改重启失败：{error}\n开关已恢复，但服务未能重新启动。",
            )

    def _on_gate_mode(self) -> None:
        if self._syncing:
            return
        mode = str(self.cmb_gate_mode.currentData() or "dynamic")
        self.config.set("lan.gate_mode", mode)
        self._save_timer.start(300)
        self._restart_lan()
        self._refresh_lan_ui()

    def _on_gate_interval(self, value: int) -> None:
        if self._syncing:
            return
        self.config.set("lan.gate_interval", int(value))
        self._save_timer.start(300)
        self._gate_restart_timer.start(500)

    def _tick_gate_label(self) -> None:
        """动态口令每秒刷新一次显示。"""
        if not lan_server.running:
            return
        if not bool(self.config.get("lan.gate", True)):
            return
        if str(self.config.get("lan.gate_mode", "dynamic")) != "dynamic":
            return
        code = lan_server.current_gate_code()
        if not code:
            return
        interval = max(1, lan_server.gate_interval)
        remaining = interval - int(time.time()) % interval
        self.lbl_gate_current.setText(f"当前访问口令：{code}　{remaining} 秒后自动变化")

    def _on_gate_code(self) -> None:
        if self._syncing:
            return
        self.config.set("lan.gate_code", self.ed_gate_code.text().strip())
        self._save_timer.start(300)
        self._restart_lan()
        self._refresh_lan_ui()

    def _restart_lan(self) -> None:
        """口令设置改动后重启一次，让新口令生效（动态口令会重新生成）。"""
        if not lan_server.running:
            return
        lan_server.stop()
        try:
            lan_server.start(self.config, int(self.sp_lan_port.value()))
        except OSError as exc:
            QMessageBox.warning(self, "无法重启", f"端口可能被占用：{exc}")

    def _copy_lan_addr(self) -> None:
        address = lan_server.address()
        if address:
            QApplication.clipboard().setText(address)
            self.lbl_lan_status.setText("已复制到剪贴板：" + address)
            show_toast(self.window(), "局域网地址已复制")

    def _build_about_card(self) -> QFrame:
        card, lay = self._card()
        lay.addWidget(
            self._card_head(
                "关于",
                f"GradeLab V{APP_VERSION}　·　开源仓库与版本检查",
            )
        )

        row = QHBoxLayout()
        row.setSpacing(10)
        btn_repo = QPushButton("GitHub 仓库")
        btn_repo.setObjectName("Ghost")
        btn_repo.setFixedHeight(36)
        btn_repo.clicked.connect(lambda: self._open_url(GITHUB_REPO_URL))
        row.addWidget(btn_repo)

        btn_release = QPushButton("查看 Release")
        btn_release.setObjectName("Ghost")
        btn_release.setFixedHeight(36)
        btn_release.clicked.connect(lambda: self._open_url(GITHUB_RELEASES_URL))
        row.addWidget(btn_release)

        self.btn_update = QPushButton("检查更新")
        self.btn_update.setObjectName("Primary")
        self.btn_update.setFixedHeight(36)
        self.btn_update.clicked.connect(self._check_update)
        row.addWidget(self.btn_update)
        row.addStretch(1)
        lay.addLayout(row)

        self.lbl_update = QLabel("")
        self.lbl_update.setObjectName("Caption")
        self.lbl_update.setWordWrap(True)
        self.lbl_update.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        lay.addWidget(self.lbl_update)
        return card

    def _open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def _check_update(self) -> None:
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        self.btn_update.setEnabled(False)
        self.lbl_update.setText("正在检查 GitHub 最新 Release…")
        worker = UpdateCheckWorker(self)
        worker.succeeded.connect(self._on_update_found)
        worker.failed.connect(self._on_update_error)
        worker.finished.connect(lambda: self.btn_update.setEnabled(True))
        self._update_worker = worker
        worker.start()

    def _on_update_found(self, data: dict) -> None:
        tag = str(data.get("tag_name") or "")
        url = str(data.get("html_url") or GITHUB_RELEASES_URL)
        if is_newer(tag, APP_VERSION):
            self.lbl_update.setText(
                f"发现新版本 {tag}（当前 V{APP_VERSION}）：{url}"
            )
        else:
            self.lbl_update.setText(
                f"已是最新版本（当前 V{APP_VERSION}，最新 Release {tag or '未知'}）"
            )

    def _on_update_error(self, message: str) -> None:
        self.lbl_update.setText(f"检查更新失败：{message}")

    def _build_theme_card(self) -> QFrame:
        card, lay = self._card()

        self.btn_reset_theme = QPushButton("恢复默认主题")
        self.btn_reset_theme.setObjectName("Ghost")
        self.btn_reset_theme.clicked.connect(self._reset_theme)
        lay.addWidget(self._card_head("主题设置", action=self.btn_reset_theme))

        mode_row = QHBoxLayout()
        mode_row.setSpacing(24)
        self.rb_dark = QRadioButton("深色")
        self.rb_light = QRadioButton("浅色")
        self.rb_system = QRadioButton("跟随系统")
        group = QButtonGroup(self)
        for rb in (self.rb_dark, self.rb_light, self.rb_system):
            group.addButton(rb)
            mode_row.addWidget(rb)
            rb.toggled.connect(self._on_theme_changed)
        mode_row.addStretch(1)
        lay.addLayout(mode_row)

        divider = QFrame()
        divider.setObjectName("Divider")
        lay.addWidget(divider)

        lay.addWidget(self._group_title("进阶主题设置"))

        font_row = QHBoxLayout()
        font_row.setSpacing(12)
        font_row.addWidget(self._field("字体大小", self.FIELD_LABEL_WIDTH))
        self.sl_font = QSlider(Qt.Orientation.Horizontal)
        self.sl_font.setRange(12, 22)
        self.sl_font.setSingleStep(1)
        self.sl_font.valueChanged.connect(self._on_font_size)
        font_row.addWidget(self.sl_font, 1)
        self.lbl_font = QLabel("14 px")
        self.lbl_font.setObjectName("Muted")
        self.lbl_font.setFixedWidth(56)
        self.lbl_font.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        font_row.addWidget(self.lbl_font)
        lay.addLayout(font_row)

        scale_row = QHBoxLayout()
        scale_row.setSpacing(12)
        scale_row.addWidget(self._field("显示大小", self.FIELD_LABEL_WIDTH))
        self.sl_scale = QSlider(Qt.Orientation.Horizontal)
        self.sl_scale.setRange(80, 150)
        self.sl_scale.setSingleStep(5)
        self.sl_scale.valueChanged.connect(self._on_scale)
        scale_row.addWidget(self.sl_scale, 1)
        self.lbl_scale = QLabel("100%")
        self.lbl_scale.setObjectName("Muted")
        self.lbl_scale.setFixedWidth(56)
        self.lbl_scale.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        scale_row.addWidget(self.lbl_scale)
        lay.addLayout(scale_row)

        image_row = QHBoxLayout()
        image_row.setSpacing(10)
        image_row.addWidget(self._field("背景图片", self.FIELD_LABEL_WIDTH))
        self.btn_bg_image = QPushButton("选择图片")
        self.btn_bg_image.setObjectName("Ghost")
        self.btn_bg_image.clicked.connect(self._choose_bg_image)
        image_row.addWidget(self.btn_bg_image)
        self.lbl_bg_image = QLabel("未设置")
        self.lbl_bg_image.setObjectName("Muted")
        self.lbl_bg_image.setWordWrap(True)
        image_row.addWidget(self.lbl_bg_image, 1)
        self.btn_bg_clear = QPushButton("清除")
        self.btn_bg_clear.setObjectName("Ghost")
        self.btn_bg_clear.clicked.connect(self._clear_bg_image)
        image_row.addWidget(self.btn_bg_clear)
        lay.addLayout(image_row)

        row, self.btn_font_color, self.lbl_font_color = self._build_color_row(
            "字体颜色", "theme.font_color"
        )
        lay.addLayout(row)
        self._font_row = (self.btn_font_color, self.lbl_font_color)

        row, self.btn_bg_color, self.lbl_bg_color = self._build_color_row(
            "背景颜色", "theme.background_color"
        )
        lay.addLayout(row)
        self._bg_row = (self.btn_bg_color, self.lbl_bg_color)
        return card

    def _build_color_row(self, title: str, key: str):
        row = QHBoxLayout()
        row.setSpacing(12)
        label = self._field(title, self.FIELD_LABEL_WIDTH)
        row.addWidget(label)

        swatch = QPushButton()
        swatch.setFixedSize(48, 24)
        swatch.setCursor(Qt.CursorShape.PointingHandCursor)
        swatch.clicked.connect(lambda _=False, k=key, t=title: self._pick_color(k, t))
        row.addWidget(swatch)

        value = QLabel("默认")
        value.setObjectName("Muted")
        row.addWidget(value)
        row.addStretch(1)

        reset = QPushButton("重置")
        reset.setObjectName("Ghost")
        reset.clicked.connect(lambda _=False, k=key: self._reset_color(k))
        row.addWidget(reset)

        return row, swatch, value

    def _build_footer(self) -> QWidget:
        wrap = QWidget()
        outer = QVBoxLayout(wrap)
        # 右侧留出滚动条 + 内容右边距，让分隔线与按钮和卡片右缘对齐
        outer.setContentsMargins(0, 0, 16, 0)
        outer.setSpacing(10)

        divider = QFrame()
        divider.setObjectName("Divider")
        outer.addWidget(divider)

        bar = QHBoxLayout()
        bar.setSpacing(12)

        self.btn_reset = QPushButton("恢复全部设置")
        self.btn_reset.setObjectName("Ghost")
        self.btn_reset.setFixedHeight(36)
        self.btn_reset.clicked.connect(self._reset_all)
        bar.addWidget(self.btn_reset)

        hint = QLabel("修改即时生效并自动保存")
        hint.setObjectName("Muted")
        bar.addWidget(hint)
        bar.addStretch(1)

        self.btn_save = QPushButton("保存设置")
        self.btn_save.setObjectName("Primary")
        self.btn_save.setFixedHeight(36)
        self.btn_save.clicked.connect(self._save_now)
        bar.addWidget(self.btn_save)

        outer.addLayout(bar)
        return wrap

    # ------------------------------------------------------------- helpers
    def _sync_from_config(self) -> None:
        self._syncing = True
        try:
            provider = str(self.config.get("api.provider", "deepseek") or "deepseek")
            if provider == "custom":
                self.rb_custom.setChecked(True)
            else:
                self.rb_deepseek.setChecked(True)
            self._update_provider_boxes()

            self.ed_ds_key.setText(str(self.config.get("api.deepseek_api_key", "") or ""))
            self.ed_ds_base.setText(
                str(self.config.get("api.deepseek_base_url", "") or DEFAULT_DEEPSEEK_BASE)
            )
            self.ed_ds_model.setText(
                str(self.config.get("api.deepseek_model", "") or DEFAULT_DEEPSEEK_MODEL)
            )
            self.ed_cu_base.setText(str(self.config.get("api.custom_base_url", "") or ""))
            self.ed_cu_model.setText(str(self.config.get("api.custom_model", "") or ""))
            self.ed_cu_key.setText(str(self.config.get("api.custom_api_key", "") or ""))

            self.chk_risk_ai.setChecked(
                bool(self.config.get("grading.risk_ai_review", True))
            )
            self.sp_risk_sample.setValue(
                int(self.config.get("grading.risk_ai_sample", 10) or 0)
            )
            self._refresh_risk_ai_ui()

            mode = str(self.config.get("theme.mode", "system") or "system")
            if mode == "dark":
                self.rb_dark.setChecked(True)
            elif mode == "light":
                self.rb_light.setChecked(True)
            else:
                self.rb_system.setChecked(True)

            self.sl_font.setValue(int(self.config.get("theme.font_size", 14) or 14))
            self.lbl_font.setText(f"{self.sl_font.value()} px")
            self.sl_scale.setValue(int(self.config.get("theme.ui_scale", 100) or 100))
            self.lbl_scale.setText(f"{self.sl_scale.value()}%")

            self.sp_lan_port.setValue(int(self.config.get("lan.port", 8765) or 8765))
            self.chk_lan_share.setChecked(bool(self.config.get("lan.share_key", True)))
            self.sp_submit_port.setValue(self._submit_port_value())
            self.chk_submit_gate.setChecked(
                bool(self.config.get("lan.submit_gate", True))
            )
            self.chk_lan_gate.setChecked(bool(self.config.get("lan.gate", True)))
            gate_mode = str(self.config.get("lan.gate_mode", "dynamic") or "dynamic")
            index = self.cmb_gate_mode.findData(gate_mode)
            self.cmb_gate_mode.setCurrentIndex(index if index >= 0 else 0)
            self.ed_gate_code.setText(str(self.config.get("lan.gate_code", "") or ""))
            self.sp_gate_interval.setValue(
                int(self.config.get("lan.gate_interval", 60) or 60)
            )
            self.chk_lan.setChecked(bool(self.config.get("lan.enabled", False)))
        finally:
            self._syncing = False
        self._refresh_swatches()
        self._refresh_bg_image()
        self._update_endpoint_hint()
        self._refresh_lan_ui()
        self._refresh_submit_ui()

    def _refresh_swatches(self) -> None:
        mode = str(self.config.get("theme.mode", "system") or "system")
        palette = theme_module.PALETTES[theme_module.resolve_mode(mode)]

        for key, (swatch, value_label), fallback in (
            (
                "theme.font_color",
                self._font_row,
                palette["text"],
            ),
            (
                "theme.background_color",
                self._bg_row,
                palette["bg"],
            ),
        ):
            color = str(self.config.get(key, "") or "")
            shown = color or fallback
            swatch.setStyleSheet(
                f"QPushButton {{ background: {shown}; border: 1px solid {palette['border']};"
                f" border-radius: 6px; }}"
            )
            value_label.setText(color.upper() if color else "默认")

    def _update_provider_boxes(self, *_args) -> None:
        custom = self.rb_custom.isChecked()
        self.custom_box.setVisible(custom)
        self.deepseek_box.setVisible(not custom)
        self.config.set("api.provider", "custom" if custom else "deepseek")
        self._save_timer.start(400)
        self._update_endpoint_hint()

    def _update_endpoint_hint(self) -> None:
        if self.rb_custom.isChecked():
            base = self.ed_cu_base.text().strip()
        else:
            base = self.ed_ds_base.text().strip() or DEFAULT_DEEPSEEK_BASE
        if not base:
            self.lbl_endpoint.setText("实际请求地址：未填写接口地址")
            return
        self.lbl_endpoint.setText(f"实际请求地址：{request_candidates(base)[0]}")

    def _on_api_changed(self, *_args) -> None:
        if self._syncing:
            return
        self.config.set(
            "api.provider", "custom" if self.rb_custom.isChecked() else "deepseek"
        )
        self.config.set("api.deepseek_api_key", self.ed_ds_key.text().strip())
        self.config.set("api.deepseek_base_url", self.ed_ds_base.text().strip())
        self.config.set("api.deepseek_model", self.ed_ds_model.text().strip())
        self.config.set("api.custom_base_url", self.ed_cu_base.text().strip())
        self.config.set("api.custom_model", self.ed_cu_model.text().strip())
        self.config.set("api.custom_api_key", self.ed_cu_key.text().strip())
        self._save_timer.start(400)
        self._update_endpoint_hint()

    def _on_theme_changed(self, *_args) -> None:
        if self.rb_dark.isChecked():
            mode = "dark"
        elif self.rb_light.isChecked():
            mode = "light"
        elif self.rb_system.isChecked():
            mode = "system"
        else:
            return
        self.config.set("theme.mode", mode)
        self._refresh_swatches()
        self._save_timer.start(400)
        self.theme_changed.emit()

    def _on_font_size(self, value: int) -> None:
        self.lbl_font.setText(f"{value} px")
        self.config.set("theme.font_size", value)
        self._save_timer.start(400)
        self.theme_changed.emit()

    def _on_scale(self, value: int) -> None:
        self.lbl_scale.setText(f"{value}%")
        self.config.set("theme.ui_scale", value)
        self._save_timer.start(400)
        self.theme_changed.emit()

    def _pick_color(self, key: str, title: str) -> None:
        current = str(self.config.get(key, "") or "")
        mode = str(self.config.get("theme.mode", "system") or "system")
        palette = theme_module.PALETTES[theme_module.resolve_mode(mode)]
        initial = current or (palette["text"] if "font" in key else palette["bg"])
        color = QColorDialog.getColor(QColor(initial), self, f"选择{title}")
        if color.isValid():
            self.config.set(key, color.name())
            self._refresh_swatches()
            self._save_timer.start(400)
            self.theme_changed.emit()

    def _reset_color(self, key: str) -> None:
        self.config.set(key, "")
        self._refresh_swatches()
        self._save_timer.start(400)
        self.theme_changed.emit()

    def _choose_bg_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择背景图片",
            "",
            "图片 (*.png *.jpg *.jpeg *.webp *.bmp *.gif)",
        )
        if not path:
            return
        self.config.set("theme.background_image", path)
        self._save_timer.start(400)
        self._refresh_bg_image()
        self.theme_changed.emit()

    def _clear_bg_image(self) -> None:
        self.config.set("theme.background_image", "")
        self._save_timer.start(400)
        self._refresh_bg_image()
        self.theme_changed.emit()

    def _refresh_bg_image(self) -> None:
        path = str(self.config.get("theme.background_image", "") or "")
        if path and Path(path).is_file():
            self.lbl_bg_image.setText(Path(path).name)
            self.lbl_bg_image.setToolTip(path)
            self.btn_bg_clear.setEnabled(True)
        else:
            self.lbl_bg_image.setText("未设置")
            self.lbl_bg_image.setToolTip(
                "支持 png / jpg / webp / gif，按窗口比例自适应缩放"
            )
            self.btn_bg_clear.setEnabled(False)

    # ---------------------------------------------------------------- test
    def _show_contract(self) -> None:
        text = (
            "【批改接口：模型必须返回的 JSON 契约】\n"
            + GRADING_JSON_SCHEMA
            + "\n\n【表格转写提示词：Excel 无法识别时发给 API】\n"
            + TABLE_PARSE_SYSTEM
        )
        dialog = AnimatedDialog(self)
        dialog.setWindowTitle("API 契约与提示词")
        dialog.resize(760, 560)
        lay = QVBoxLayout(dialog._body)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        title = QLabel("可直接复制给 API 服务商 / 自定义接口使用")
        title.setObjectName("Muted")
        lay.addWidget(title)

        editor = QPlainTextEdit()
        editor.setPlainText(text)
        editor.setReadOnly(True)
        lay.addWidget(editor, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        copy_btn = QPushButton("复制全部")
        copy_btn.setObjectName("Primary")

        def _copy() -> None:
            QApplication.clipboard().setText(text)
            copy_btn.setText("已复制")

        copy_btn.clicked.connect(_copy)
        close_btn = QPushButton("关闭")
        close_btn.setObjectName("Ghost")
        close_btn.clicked.connect(dialog.accept)
        row.addWidget(copy_btn)
        row.addWidget(close_btn)
        lay.addLayout(row)

        dialog.exec()

    def _test_api(self) -> None:
        if self.test_worker is not None:
            return
        self._on_api_changed()
        try:
            api = resolve_api_config(self.config)
        except LLMError as exc:
            self.lbl_test.setText(str(exc))
            self.lbl_test.setProperty("state", "danger")
            self._repolish(self.lbl_test)
            return

        self.btn_test.setEnabled(False)
        self.lbl_test.setText("正在测试连接…")
        self.lbl_test.setProperty("state", "normal")
        self._repolish(self.lbl_test)

        self.test_worker = ApiTestWorker(api)
        self.test_worker.succeeded.connect(self._on_test_ok)
        self.test_worker.failed.connect(self._on_test_fail)
        self.test_worker.finished.connect(self._on_test_finished)
        self.test_worker.start()

    def _on_test_ok(self, reply: str) -> None:
        self.lbl_test.setText(f"连接成功，模型返回：{reply}")
        self.lbl_test.setProperty("state", "success")
        self._repolish(self.lbl_test)

    def _on_test_fail(self, message: str) -> None:
        self.lbl_test.setText(f"连接失败：{message}")
        self.lbl_test.setProperty("state", "danger")
        self._repolish(self.lbl_test)

    def _on_test_finished(self) -> None:
        worker = self.test_worker
        self.test_worker = None
        if worker is not None:
            worker.deleteLater()
        self.btn_test.setEnabled(True)

    def _repolish(self, widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    # --------------------------------------------------------------- saving
    def _save_now(self) -> None:
        # 点「保存设置」时 spinbox 不一定触发 editingFinished（焦点未转移/键盘输入未提交），
        # 这里显式走一遍端口保存；非法/冲突会提示并恢复旧值，且不再显示“已保存”。
        if not self._save_submit_port():
            self.btn_save.setText("端口未保存，请先修正")
            QTimer.singleShot(1800, lambda: self.btn_save.setText("保存设置"))
            return
        self._on_api_changed()
        # 保存按钮显式写回，避免 spinbox 光标未离开时漏掉当前值。
        self.config.set("grading.risk_ai_review", bool(self.chk_risk_ai.isChecked()))
        self.config.set(
            "grading.risk_ai_sample",
            max(0, min(100, int(self.sp_risk_sample.value()))),
        )
        self.config.save()
        self.btn_save.setText("已保存")
        QTimer.singleShot(1500, lambda: self.btn_save.setText("保存设置"))
        show_toast(self.window(), "设置已保存")

    def _reset_theme(self) -> None:
        """只重置主题相关设置，保留 API Key 等配置。"""
        defaults = {
            "mode": "system",
            "font_size": 14,
            "ui_scale": 100,
            "font_color": "",
            "background_color": "",
            "background_image": "",
        }
        for key, value in defaults.items():
            self.config.set(f"theme.{key}", value)
        self.config.save()
        self._sync_from_config()
        self.theme_changed.emit()
        self.lbl_test.setText("已恢复默认主题（API 配置保持不变）")
        self.lbl_test.setProperty("state", "normal")
        self._repolish(self.lbl_test)

    def _reset_all(self) -> None:
        answer = QMessageBox.question(
            self,
            "恢复全部设置",
            "将清除 API Key、模型地址/名称、主题、工作区等全部设置，确定继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.config.reset()
        self._sync_from_config()
        self.theme_changed.emit()
        self.lbl_test.setText("已恢复默认设置")
        self.lbl_test.setProperty("state", "normal")
        self._repolish(self.lbl_test)
