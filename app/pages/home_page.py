"""主页：选择工作区 -> 输入批改要求 -> 批量批改"""
from __future__ import annotations

import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..excel_service import ExcelError, find_student_roster, read_student_list
from ..grading_service import SUPPORTED_EXT, collect_submissions
from ..lan_server import lan_ip, lan_server
from ..lan_submit_dialog import LanSubmitDialog
from ..llm_client import LLMError, resolve_api_config
from ..models import Student
from ..preview_dialog import SubmissionPreviewDialog
from ..result_dialog import GradingResultDialog
from ..risk_service import aggregate
from ..store import ProjectStore
from ..submit_server import submit_server
from ..template_picker import TemplatePickerPopup
from ..template_preview import render_imported_html
from ..template_store import TemplateStore
from ..widgets import ModePill, ShimmerBar, ToggleSwitch, fade_in
from ..workers import AiImportWorker, GradingWorker


def _fmt_number(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return str(int(number)) if abs(number - int(number)) < 1e-6 else f"{number:.1f}"


class ChatInput(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class HomePage(QWidget):
    project_saved = Signal()
    mode_changed = Signal(str)

    def __init__(self, config: Config, store: ProjectStore, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.store = store
        self.template_store = TemplateStore()
        self.template_popup: TemplatePickerPopup | None = None
        self.students: list[Student] = []
        self.worker: GradingWorker | None = None
        self.import_worker: AiImportWorker | None = None
        self._last_summary_path = ""
        self._started_at = 0.0
        self._phase = "正在请求 API…"
        self._chat_mode = False
        self._pending_context: dict = {}
        self._last_result: dict | None = None
        self._last_context: dict = {}
        self._last_record: dict | None = None
        self._paused_seconds = 0.0
        self._pause_started: float | None = None
        self._progress_done = 0
        self._progress_total = 0
        mode = str(self.config.get("app.mode", "engineering") or "engineering")
        self._mode = mode if mode in ("engineering", "teaching") else "engineering"
        self._bubbles: list[QWidget] = []

        self._elapsed = QTimer(self)
        self._elapsed.setInterval(1000)
        self._elapsed.timeout.connect(self._tick_elapsed)

        self.workspace: Path | None = None
        self._lan_dialog: LanSubmitDialog | None = None
        self._lan_switch_sync = False
        saved = str(self.config.get("app.last_workspace", "") or "")
        if saved and Path(saved).is_dir():
            self.workspace = Path(saved)

        self._build_ui()
        self._restore_state()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 18, 28, 18)
        root.setSpacing(10)

        header_widget = QWidget()
        header = QHBoxLayout(header_widget)
        header.setContentsMargins(2, 4, 2, 2)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.title_label = QLabel("工程批改")
        self.title_label.setObjectName("PageTitle")
        titles.addWidget(self.title_label)
        header.addLayout(titles)
        header.addStretch(1)

        self.btn_open_dir = QPushButton("打开工作区")
        self.btn_open_dir.setObjectName("Ghost")
        self.btn_open_dir.clicked.connect(self._open_workspace_folder)
        header.addWidget(self.btn_open_dir)
        root.addWidget(header_widget)
        self.header_widget = header_widget

        root.addWidget(self._build_chat_card(), 1)
        root.addWidget(self._build_stats_bar())
        root.addWidget(self._build_options_bar())
        root.addWidget(self._build_composer())

    def _build_options_bar(self) -> QWidget:
        holder = QWidget()
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.setSpacing(0)

        self.options_panel = QWidget()
        panel = QHBoxLayout(self.options_panel)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.setSpacing(8)

        self.btn_grade_template = QPushButton("报告单模板：系统默认")
        self.btn_grade_template.setObjectName("Chip")
        self.btn_grade_template.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_grade_template.setToolTip(
            "选择报告单（PNG）模板：只影响报告单版式与评语写法，不改变成绩单 Excel 与评分标准"
        )
        self.btn_grade_template.clicked.connect(self._choose_grade_template)
        panel.addWidget(self.btn_grade_template)

        self.btn_exam = QPushButton("考卷：未选")
        self.btn_exam.setObjectName("Chip")
        self.btn_exam.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exam.clicked.connect(self._choose_exam)
        panel.addWidget(self.btn_exam)

        self.btn_answer = QPushButton("参考答案：未选")
        self.btn_answer.setObjectName("Chip")
        self.btn_answer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_answer.clicked.connect(self._choose_answer)
        panel.addWidget(self.btn_answer)

        self.btn_template = QPushButton("成绩单模板：默认")
        self.btn_template.setObjectName("Chip")
        self.btn_template.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_template.setToolTip("选择 Excel 成绩单模板（只影响成绩单，不影响报告单）")
        self.btn_template.clicked.connect(self._choose_template)
        panel.addWidget(self.btn_template)

        self.btn_rubric = QPushButton("规则：未选")
        self.btn_rubric.setObjectName("Chip")
        self.btn_rubric.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rubric.clicked.connect(self._choose_rubric)
        panel.addWidget(self.btn_rubric)

        panel.addStretch(1)
        lay.addWidget(self.options_panel)
        return holder

    def _build_composer(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Composer")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 10)
        lay.setSpacing(8)

        self.input = ChatInput()
        self.input.setObjectName("ComposerInput")
        self.input.setPlaceholderText(
            "描述批改要求，例如：按功能完整性 40 分、实用性 40 分、UI 设计 20 分评分，"
            "重点关注异常处理与代码规范"
        )
        self.input.setFixedHeight(64)
        self.input.submitted.connect(self._send)
        lay.addWidget(self.input)

        content_row = QHBoxLayout()
        content_row.setSpacing(8)
        self.btn_ws = QPushButton("工作区：未选择")
        self.btn_ws.setObjectName("Chip")
        self.btn_ws.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ws.clicked.connect(self._choose_workspace)
        content_row.addWidget(self.btn_ws)

        self.btn_students = QPushButton("名单：未导入")
        self.btn_students.setObjectName("Chip")
        self.btn_students.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_students.clicked.connect(self._import_students)
        content_row.addWidget(self.btn_students)

        content_row.addStretch(1)

        self.lbl_status = QLabel("准备就绪")
        self.lbl_status.setObjectName("Muted")
        content_row.addWidget(self.lbl_status)
        lay.addLayout(content_row)

        divider = QFrame()
        divider.setObjectName("Divider")
        lay.addWidget(divider)

        bar = QHBoxLayout()
        bar.setSpacing(8)

        lan_box = QWidget()
        lan_lay = QHBoxLayout(lan_box)
        lan_lay.setContentsMargins(0, 0, 0, 0)
        lan_lay.setSpacing(6)
        self.lbl_lan_switch = QLabel("局域网工作区")
        self.lbl_lan_switch.setObjectName("Muted")
        lan_lay.addWidget(self.lbl_lan_switch)
        self.sw_lan = ToggleSwitch()
        self.sw_lan.setAccessibleName("局域网工作区")
        self.sw_lan.setToolTip("开启后以当前工作区启动学生提交服务")
        self.sw_lan.toggled.connect(self._on_lan_switch_toggled)
        lan_lay.addWidget(self.sw_lan)
        bar.addWidget(lan_box)

        self.btn_submit_admin = QPushButton("管理 / 查看局域网文件")
        self.btn_submit_admin.setObjectName("Ghost")
        self.btn_submit_admin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_submit_admin.setFixedHeight(36)
        self.btn_submit_admin.clicked.connect(self._open_submit_admin)
        self.btn_submit_admin.setEnabled(False)
        self.btn_submit_admin.setToolTip("先开启局域网工作区")
        bar.addWidget(self.btn_submit_admin)

        self.btn_submit_open = QPushButton("打开提交目录")
        self.btn_submit_open.setObjectName("Ghost")
        self.btn_submit_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_submit_open.setFixedHeight(36)
        self.btn_submit_open.clicked.connect(self._open_submit_dir)
        self.btn_submit_open.hide()
        bar.addWidget(self.btn_submit_open)

        bar.addStretch(1)

        self.btn_preview = QPushButton("预览")
        self.btn_preview.setObjectName("Ghost")
        self.btn_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_preview.setFixedHeight(36)
        self.btn_preview.setToolTip("预览学生作业类型、文件清单与内容（本地，不调用 API）")
        self.btn_preview.clicked.connect(self._preview_submissions)
        bar.addWidget(self.btn_preview)

        self.btn_stop = QPushButton("停止")
        self.btn_stop.setObjectName("Ghost")
        self.btn_stop.setFixedHeight(36)
        self.btn_stop.hide()
        self.btn_stop.clicked.connect(self._stop)
        bar.addWidget(self.btn_stop)

        self.btn_send = QPushButton("开始批改")
        self.btn_send.setObjectName("Primary")
        self.btn_send.setStyleSheet("padding-left: 14px; padding-right: 14px;")
        self.btn_send.setFixedHeight(36)
        self.btn_send.setToolTip("开始批改（Ctrl + Enter）")
        self.btn_send.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send.clicked.connect(self._send)
        bar.addWidget(self.btn_send)
        lay.addLayout(bar)

        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(15, 17, 21, 26))
        card.setGraphicsEffect(shadow)
        self.composer_shadow = shadow
        self.composer = card
        self.input.installEventFilter(self)

        return card

    def eventFilter(self, obj, event):
        if obj is self.input:
            if event.type() == QEvent.Type.FocusIn:
                self._animate_composer(True)
            elif event.type() == QEvent.Type.FocusOut:
                self._animate_composer(False)
        return super().eventFilter(obj, event)

    def _animate_composer(self, focused: bool) -> None:
        if not hasattr(self, "composer_shadow"):
            return
        anim = QPropertyAnimation(self.composer_shadow, b"blurRadius", self)
        anim.setDuration(180)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(self.composer_shadow.blurRadius())
        anim.setEndValue(40 if focused else 26)
        anim.start()
        self._focus_anim = anim
        self.composer_shadow.setColor(QColor(15, 17, 21, 44 if focused else 26))

    def set_glass_mode(self, mode: str) -> None:
        self.progress.set_mode(mode)
        self.mode_pill.set_theme(mode)
        self.sw_lan.set_mode(mode)
        if hasattr(self, "composer_shadow"):
            self.composer_shadow.setColor(
                QColor(0, 0, 0, 130) if mode == "dark" else QColor(15, 17, 21, 26)
            )

    def _build_stats_bar(self) -> QWidget:
        self.stats_bar = QWidget()
        row = QHBoxLayout(self.stats_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        self.stat_values: dict[str, QLabel] = {}
        for key, caption in (
            ("total", "参评项目"),
            ("avg", "平均分"),
            ("max", "最高分"),
            ("pass", "及格率"),
        ):
            card = QFrame()
            card.setObjectName("StatCard")
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 9, 16, 9)
            box.setSpacing(1)
            value = QLabel("—")
            value.setObjectName("StatValue")
            cap = QLabel(caption)
            cap.setObjectName("StatCaption")
            box.addWidget(value)
            box.addWidget(cap)
            row.addWidget(card, 1)
            self.stat_values[key] = value

        self.btn_stats_summary = QPushButton("查看总成绩单")
        self.btn_stats_summary.setObjectName("Ghost")
        self.btn_stats_summary.setEnabled(False)
        self.btn_stats_summary.clicked.connect(self._open_last_summary)
        row.addWidget(self.btn_stats_summary)

        self.stats_bar.hide()
        return self.stats_bar

    def _build_chat_card(self) -> QWidget:
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setObjectName("ChatScroll")
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.chat_body = QWidget()
        self.chat_layout = QVBoxLayout(self.chat_body)
        self.chat_layout.setContentsMargins(2, 8, 8, 8)
        self.chat_layout.setSpacing(14)
        self.hero = self._build_hero()
        self.chat_layout.addWidget(self.hero, 1)
        self.chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_body)

        self.progress = ShimmerBar()
        self.progress_card = self._build_progress_card()

        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self.chat_scroll, 1)
        lay.addWidget(self.progress_card)
        lay.addWidget(self.progress)
        return container

    def _build_progress_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("ProgressCard")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 10, 14, 10)
        box.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(10)
        title = QLabel("批改进度")
        title.setObjectName("ItemTitle")
        row.addWidget(title)
        row.addStretch(1)
        self.btn_progress_pause = QPushButton("暂停")
        self.btn_progress_pause.setObjectName("Ghost")
        self.btn_progress_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_progress_pause.setToolTip("暂停后，当前这份批改完成即停止请求，可随时继续")
        self.btn_progress_pause.clicked.connect(self._toggle_pause)
        row.addWidget(self.btn_progress_pause)
        box.addLayout(row)

        self.lbl_progress_phase = QLabel("准备中…")
        self.lbl_progress_phase.setObjectName("Muted")
        self.lbl_progress_phase.setWordWrap(True)
        box.addWidget(self.lbl_progress_phase)

        self.grade_progress = QProgressBar()
        self.grade_progress.setObjectName("GradeProgress")
        self.grade_progress.setRange(0, 1)
        self.grade_progress.setValue(0)
        self.grade_progress.setFormat("%v / %m")
        self.grade_progress.setTextVisible(True)
        self.grade_progress.setFixedHeight(18)
        box.addWidget(self.grade_progress)

        self.lbl_progress_meta = QLabel("")
        self.lbl_progress_meta.setObjectName("Caption")
        box.addWidget(self.lbl_progress_meta)

        card.hide()
        return card

    def _build_hero(self) -> QWidget:
        hero = QWidget()
        hero.setObjectName("Hero")
        outer = QVBoxLayout(hero)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)

        center = QHBoxLayout()
        center.addStretch(1)
        col = QVBoxLayout()
        col.setSpacing(10)

        self.mode_pill = ModePill(self._mode)
        self.mode_pill.changed.connect(self._on_mode_changed)
        col.addWidget(self.mode_pill, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(4)

        self.hero_title = QLabel("开始一次工程批改")
        self.hero_title.setObjectName("HeroTitle")
        self.hero_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(self.hero_title)

        self.hero_sub = QLabel("")
        self.hero_sub.setObjectName("HeroSub")
        self.hero_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(self.hero_sub)

        self.preset_holder = QWidget()
        self.preset_row = QHBoxLayout(self.preset_holder)
        self.preset_row.setContentsMargins(0, 0, 0, 0)
        self.preset_row.setSpacing(8)
        col.addWidget(self.preset_holder, 0, Qt.AlignmentFlag.AlignHCenter)

        center.addLayout(col)
        center.addStretch(1)
        outer.addLayout(center)
        outer.addStretch(1)
        return hero

    PRESETS = {
        "engineering": [
            ("按 40 / 40 / 20 标准评分", "按功能完整性 40 分、实用性 40 分、UI 设计 20 分评分，满分 100。"),
            ("重点检查异常处理", "按功能 40、实用性 40、UI 20 评分，重点检查异常处理与边界情况。"),
            ("对比功能与 UI 完成度", "按功能 40、实用性 40、UI 20 评分，重点对比功能实现与界面完成度。"),
        ],
        "teaching": [
            ("按题号逐项评分", "请按题号逐项评分，每题给出得分与失分原因，最后给出总分与等级。"),
            ("严格依据参考答案", "严格依据参考答案评分，要点缺失或错误需在明细中说明扣分原因。"),
            ("按步骤给分", "按解题步骤给分，思路正确但结果错误可给部分分，并说明得分点。"),
        ],
    }

    def _rebuild_presets(self) -> None:
        while self.preset_row.count():
            item = self.preset_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for label, prompt in self.PRESETS[self._mode]:
            chip = QPushButton(label)
            chip.setObjectName("Chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, p=prompt: self._use_preset(p))
            self.preset_row.addWidget(chip)

    def _on_mode_changed(self, mode: str) -> None:
        self._mode = mode
        self.config.set("app.mode", mode)
        self.config.save()
        self._refresh_mode_texts()
        self.mode_changed.emit(mode)

    def _refresh_mode_texts(self) -> None:
        teaching = self._mode == "teaching"
        self.title_label.setText("教学批改" if teaching else "工程批改")
        self.hero_title.setText("开始一次教学批改" if teaching else "开始一次工程批改")
        self.hero_sub.setText(
            "上传学生作答（文档 / 表格 / 图片文字）→ 可选考卷与参考答案 → 逐项评分"
            if teaching
            else "选择工作区 → 描述评分要求 → 生成单人报告与全班总成绩"
        )
        self.input.setPlaceholderText(
            "描述批改要求，例如：按题号逐项评分，严格参照参考答案，主观题按要点给分"
            if teaching
            else "描述批改要求，例如：按功能完整性 40 分、实用性 40 分、UI 设计 20 分评分，"
            "重点关注异常处理与代码规范"
        )
        self.btn_exam.setVisible(teaching)
        self.btn_answer.setVisible(teaching)
        self.btn_preview.setVisible(not teaching)
        self._rebuild_presets()
        self._refresh_chips()

    def _enter_chat_mode(self) -> None:
        """首次发送后切换为纯聊天视图，隐藏标题区与技术提示。"""
        if self._chat_mode:
            return
        self._chat_mode = True
        self.header_widget.hide()
        self.hero.hide()
        self.mode_pill.hide()

    def _use_preset(self, text: str) -> None:
        self.input.setPlainText(text)
        self.input.setFocus()

    def _refresh_chips(self) -> None:
        prefix = "作答目录" if self._mode == "teaching" else "工作区"
        lan_active = bool(
            submit_server.running
            and submit_server.workspace
            and self.workspace
            and submit_server.workspace.resolve() == self.workspace.resolve()
        )
        if lan_active and self.workspace is not None:
            port = submit_server.port
            self.btn_ws.setText(
                f"局域网工作区：{self.workspace.name} · 提交端 {port}"
            )
            self.btn_ws.setToolTip(
                f"学生提交端：\n{submit_server.submit_url()}\n\n"
                f"教师批改端（另一个服务）：\n{self._batch_url()}"
            )
        elif self.workspace:
            self.btn_ws.setText(f"{prefix}：{self.workspace.name or self.workspace}")
            self.btn_ws.setToolTip(str(self.workspace))
        else:
            self.btn_ws.setText(f"{prefix}：未选择")
            self.btn_ws.setToolTip("")
        self.btn_submit_open.setVisible(lan_active)

        running = bool(submit_server.running)
        self.btn_submit_admin.setEnabled(running)
        if running:
            self.btn_submit_admin.setToolTip(
                f"打开本机提交管理后台（127.0.0.1:{submit_server.port}/admin，仅本机可访问）"
            )
        else:
            self.btn_submit_admin.setToolTip("先开启局域网工作区")
        self._set_lan_switch(running)

        self.btn_students.setText(
            f"名单：{len(self.students)} 人" if self.students else "名单：未导入"
        )

        grade_template = self.template_store.load(
            str(self.config.get("app.grade_template_id", "") or "")
        )
        if grade_template:
            self.btn_grade_template.setText(
                f"报告单模板：{grade_template.get('name') or '已选模板'}"
            )
            self.btn_grade_template.setToolTip(str(grade_template.get("summary") or ""))
        else:
            self.btn_grade_template.setText("报告单模板：系统默认")
            self.btn_grade_template.setToolTip(
                "当前使用内置报告单版式与通用评语；模板只影响 PNG 报告单，不改变成绩单 Excel 与评分标准"
            )

        template = str(self.config.get("app.template_path", "") or "")
        if template and Path(template).is_file():
            self.btn_template.setText(f"成绩单模板：{Path(template).stem}")
            self.btn_template.setToolTip(template)
        else:
            self.btn_template.setText("成绩单模板：默认")
            self.btn_template.setToolTip("未选择 Excel 模板时自动生成标准成绩单")

        rubric = str(self.config.get("app.rubric_path", "") or "")
        if rubric and Path(rubric).is_file():
            self.btn_rubric.setText(f"规则：{Path(rubric).stem}")
            self.btn_rubric.setToolTip(rubric)
        else:
            self.btn_rubric.setText("规则：未选")
            self.btn_rubric.setToolTip("可选：上传评分规则文件（txt/md/docx/pdf/xlsx）")

        exam = str(self.config.get("app.exam_path", "") or "")
        if exam and Path(exam).is_file():
            self.btn_exam.setText(f"考卷：{Path(exam).stem}")
            self.btn_exam.setToolTip(exam)
        else:
            self.btn_exam.setText("考卷：未选")
            self.btn_exam.setToolTip("可选：上传考卷（txt/md/docx/pdf/xlsx/csv）")

        answer = str(self.config.get("app.answer_path", "") or "")
        if answer and Path(answer).is_file():
            self.btn_answer.setText(f"参考答案：{Path(answer).stem}")
            self.btn_answer.setToolTip(answer)
        else:
            self.btn_answer.setText("参考答案：未选")
            self.btn_answer.setToolTip("可选：上传参考答案（txt/md/docx/pdf/xlsx/csv）")

        self.btn_preview.setEnabled(
            bool(self.workspace)
            and self._mode == "engineering"
            and (self.worker is None or not self.worker.isRunning())
        )

    def refresh_chips(self) -> None:
        """外部（管理模板里切换当前模板后）刷新选项栏。"""
        self._refresh_chips()

    def _choose_exam(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择考卷",
            "",
            "文档文件 (*.txt *.md *.docx *.pdf *.xlsx *.xlsm *.csv)",
        )
        if not path:
            return
        self.config.set("app.exam_path", path)
        self.config.save()
        self._refresh_chips()
        self._append(f"已设置考卷：{path}", "ai")

    def _choose_answer(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择参考答案",
            "",
            "文档文件 (*.txt *.md *.docx *.pdf *.xlsx *.xlsm *.csv)",
        )
        if not path:
            return
        self.config.set("app.answer_path", path)
        self.config.save()
        self._refresh_chips()
        self._append(f"已设置参考答案：{path}", "ai")

    def _choose_rubric(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择评分规则文件",
            "",
            "规则文件 (*.txt *.md *.docx *.pdf *.xlsx *.xlsm *.csv)",
        )
        if not path:
            return
        self.config.set("app.rubric_path", path)
        self.config.save()
        self._refresh_chips()
        self._append(f"已设置评分规则：{path}", "ai")

    def _choose_grade_template(self) -> None:
        popup = TemplatePickerPopup(
            self.template_store,
            self,
            current_id=str(self.config.get("app.grade_template_id", "") or ""),
        )
        popup.selected.connect(self._apply_grade_template)
        popup.import_requested.connect(self._import_grade_template)
        self.template_popup = popup

        popup.adjustSize()
        anchor = self.btn_grade_template.rect()
        pos = self.btn_grade_template.mapToGlobal(anchor.bottomLeft())
        screen = self.screen().availableGeometry() if self.screen() is not None else None
        if screen is not None and pos.y() + popup.height() > screen.bottom():
            top = self.btn_grade_template.mapToGlobal(anchor.topLeft())
            pos.setY(top.y() - popup.height())
        popup.popup_at(pos)

    def _apply_grade_template(self, template: dict) -> None:
        template_id = str(template.get("id") or "")
        self.config.set("app.grade_template_id", template_id)
        self.config.save()
        self._refresh_chips()
        if template_id:
            self._append(f"已选择报告单模板：{template.get('name')}", "ai")
        else:
            self._append("已切回系统默认报告单模板", "ai")

    def _unique_template_name(self, base: str) -> str:
        names = {str(item.get("name") or "") for item in self.template_store.list()}
        base = (base or "").strip() or "未命名"
        if base not in names:
            return base
        index = 1
        while f"{base}{index}" in names:
            index += 1
        return f"{base}{index}"

    def _import_grade_template(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入报告模板",
            "",
            "模板文件 (*.json *.html *.htm)",
        )
        if not path:
            return
        if Path(path).suffix.lower() in (".html", ".htm"):
            self._import_html_template(path)
            return
        try:
            template = self.template_store.import_file(path)
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", f"无法导入这个模板：{exc}")
            return
        self._apply_grade_template(template)

    def _import_html_template(self, path: str) -> None:
        try:
            html_text = Path(path).read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", f"无法读取这个文件：{exc}")
            return
        if not html_text.strip():
            QMessageBox.warning(self, "导入失败", "这个 HTML 文件是空的。")
            return

        default_name = self._unique_template_name("未命名")
        name, ok = QInputDialog.getText(
            self,
            "命名模板",
            "给这个 HTML 模板起个名字（留空就用默认名）：",
            text=default_name,
        )
        if not ok:
            return
        final_name = self._unique_template_name(str(name or ""))
        template = {
            "name": final_name,
            "mode": "engineering",
            "kind": "html",
            "html": html_text,
            "summary": f"导入的 HTML 模板 · {Path(path).name}",
            "prompt": "",
            "fields": {"mode": "工程批改"},
        }
        pixmap = render_imported_html(html_text, template["mode"])
        saved = self.template_store.save(template, pixmap)
        self._apply_grade_template(saved)

    def _materialize_template_html(self, template: dict) -> str:
        """把模板里的 HTML 写成临时文件，供报告渲染链路使用。"""
        html_text = str(template.get("html") or "")
        if not html_text.strip():
            return ""
        target = Path(tempfile.gettempdir()) / f"gradelab_tpl_{template.get('id', 'html')}.html"
        try:
            target.write_text(html_text, encoding="utf-8")
            return str(target)
        except Exception:
            return ""

    def _restore_state(self) -> None:
        self._refresh_mode_texts()

    # ------------------------------------------------------------- actions
    def set_workspace(self, path: str) -> None:
        p = Path(path)
        if not p.is_dir():
            return
        if submit_server.running:
            active = submit_server.workspace
            if active is None or active.resolve() != p.resolve():
                # 只做安全停机；局域网起停由开关和「局域网工作区…」菜单负责。
                self._stop_lan_submit(quiet=True)
        self.workspace = p
        self.config.set("app.last_workspace", str(p))
        self.config.save()
        if not self.students:
            found = find_student_roster(p)
            if found:
                roster_path, roster = found
                self.students = list(roster)
                self._append(
                    f"已自动识别名单：{roster_path.name}（{len(roster)} 人）", "ai"
                )
        self._refresh_chips()

    def _set_lan_switch(self, checked: bool) -> None:
        """只同步开关显示，不再反向触发启动/停止。"""
        self._lan_switch_sync = True
        previous = self.sw_lan.blockSignals(True)
        try:
            self.sw_lan.setChecked(bool(checked))
        finally:
            self.sw_lan.blockSignals(previous)
            self._lan_switch_sync = False

    def _on_lan_switch_toggled(self, checked: bool) -> None:
        if self._lan_switch_sync:
            return
        if not checked:
            self._stop_lan_submit()
            return
        if self.workspace is None or not self.workspace.is_dir():
            self._set_lan_switch(False)
            QMessageBox.information(
                self,
                "先选择工作区",
                "开启局域网工作区前，请先选择学生项目所在目录。",
            )
            self._choose_lan_workspace()
            return
        self._start_lan_submit(self.workspace)

    def _start_lan_submit(self, workspace: Path | None = None) -> bool:
        target = Path(workspace) if workspace is not None else self.workspace
        if target is None or not target.is_dir():
            self._set_lan_switch(False)
            self._refresh_chips()
            return False
        if submit_server.running:
            active = submit_server.workspace
            if active is not None and active.resolve() == target.resolve():
                self._refresh_chips()
                return True
            submit_server.stop()
        try:
            info = submit_server.start(self.config, target)
        except (OSError, ValueError) as exc:
            submit_server.stop()
            self._refresh_chips()
            self.lbl_status.setText("局域网工作区开启失败")
            QMessageBox.warning(
                self,
                "无法开启局域网工作区",
                f"提交服务启动失败：{exc}\n\n开关已回到关闭状态。",
            )
            return False
        self._refresh_chips()
        self.lbl_status.setText(
            f"局域网工作区已开启（提交端 {info.get('port')}）"
        )
        return True

    def _choose_workspace(self) -> None:
        menu = QMenu(self)
        act_local = menu.addAction("本地工作区…")
        act_lan = menu.addAction("局域网工作区…")
        chosen = menu.exec(self.btn_ws.mapToGlobal(self.btn_ws.rect().bottomLeft()))
        if chosen is act_local:
            self._choose_local_workspace()
        elif chosen is act_lan:
            self._choose_lan_workspace()

    def _pick_workspace_path(self) -> str:
        """选目录（含“外层壳下钻”询问），本地与局域网分支共用。"""
        start = str(self.workspace) if self.workspace else ""
        path = QFileDialog.getExistingDirectory(self, "选择工作区（学生项目所在目录）", start)
        if not path:
            return ""
        suggestion = self._find_nested_workspace(Path(path))
        if suggestion is not None:
            child, count = suggestion
            answer = QMessageBox.question(
                self,
                "检测到学生目录",
                f"「{Path(path).name}」下的「{child.name}」包含 {count} 个学生子目录。\n\n"
                f"是否直接以「{child.name}」作为工作区？（不切换也能正常批改，"
                "切换只是便于下次打开）",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                path = str(child)
        return path

    def _choose_local_workspace(self) -> None:
        # 选「本地工作区」即关闭局域网提交：先停服回关，再选目录。
        self._stop_lan_submit(quiet=True)
        path = self._pick_workspace_path()
        if not path:
            self._refresh_chips()
            return
        self.set_workspace(path)
        self._append(f"已选择工作区：{path}", "ai")

    def _batch_url(self) -> str:
        batch_port = int(self.config.get("lan.port", 8765) or 8765)
        address = lan_server.address()
        return address or f"http://{lan_ip()}:{batch_port}/"

    def _lan_submit_info(self, info: dict) -> dict:
        data = dict(info or {})
        data["batch_port"] = int(self.config.get("lan.port", 8765) or 8765)
        data["batch_url"] = self._batch_url()
        return data

    def _choose_lan_workspace(self) -> None:
        path = self._pick_workspace_path()
        if not path:
            self._refresh_chips()
            return
        if submit_server.running:
            submit_server.stop()
        try:
            info = submit_server.start(self.config, path)
        except (OSError, ValueError) as exc:
            submit_server.stop()
            self._refresh_chips()
            QMessageBox.warning(self, "无法启动提交服务", str(exc))
            return
        self.set_workspace(path)
        self._refresh_chips()
        self._lan_dialog = LanSubmitDialog(self._lan_submit_info(info), self)
        self._lan_dialog.stop_requested.connect(self._stop_lan_submit)
        self._lan_dialog.restart_requested.connect(self._restart_lan_submit)
        self._lan_dialog.exec()
        self._lan_dialog = None
        self._refresh_chips()

    def _restart_lan_submit(self) -> None:
        if self._lan_dialog is None:
            return
        workspace = submit_server.workspace
        if workspace is None:
            return
        submit_server.stop()
        try:
            info = submit_server.start(self.config, workspace)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "重启提交页失败", str(exc))
            self._lan_dialog.mark_stopped()
            self._refresh_chips()
            return
        info = self._lan_submit_info(info)
        self._lan_dialog.refresh_info(info)
        self._refresh_chips()
        QMessageBox.information(
            self,
            "提交页已重启",
            f"提交端实际使用端口：{info.get('port')}",
        )

    def _stop_lan_submit(self, quiet: bool = False) -> None:
        was_running = submit_server.running
        submit_server.stop()
        if was_running and not quiet:
            self.lbl_status.setText("局域网提交服务已停止")
        self._refresh_chips()

    def _open_submit_dir(self) -> None:
        self._open_workspace_folder()

    def _open_submit_admin(self) -> None:
        if not submit_server.running or submit_server.port <= 0:
            return
        QDesktopServices.openUrl(
            QUrl(f"http://127.0.0.1:{submit_server.port}/admin")
        )

    def _preview_submissions(self) -> None:
        if self._mode != "engineering":
            return
        if not self.workspace or not self.workspace.is_dir():
            QMessageBox.information(self, "作业预览", "请先选择工作区。")
            return
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "作业预览", "正在批改，完成后再预览。")
            return
        dialog = SubmissionPreviewDialog(
            str(self.workspace),
            [student.to_dict() for student in self.students],
            self,
        )
        dialog.exec()

    def _find_nested_workspace(self, root: Path):
        """若所选目录只是一个外壳，返回其内部真正的学生目录容器。"""
        try:
            children = [
                p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")
            ]
        except OSError:
            return None

        best = None
        for child in children:
            try:
                subs = [p for p in child.iterdir() if p.is_dir()]
            except OSError:
                continue
            count = 0
            for sub in subs:
                try:
                    if any(
                        f.is_file() and f.suffix.lower() in SUPPORTED_EXT
                        for f in sub.rglob("*")
                    ):
                        count += 1
                except OSError:
                    continue
            if count >= 3 and (best is None or count > best[1]):
                best = (child, count)
        return best

    def _open_workspace_folder(self) -> None:
        if not self.workspace:
            QMessageBox.information(self, "提示", "尚未选择工作区。")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.workspace)))

    def _import_students(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "导入学生名单", "", "表格文件 (*.xlsx *.xlsm *.csv)"
        )
        if not path:
            return
        try:
            students = read_student_list(path)
        except ExcelError as exc:
            answer = QMessageBox.question(
                self,
                "表格无法直接识别",
                f"{exc}\n\n是否调用 API 把这份表格转写成学生名单？"
                "（需要先在「设置」中配置好 API）",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._ai_import(path)
            return

        self._apply_students(students, Path(path).name)

    def _ai_import(self, path: str) -> None:
        if self.import_worker is not None:
            return
        try:
            api = resolve_api_config(self.config)
        except LLMError as exc:
            QMessageBox.warning(self, "无法调用 API", str(exc))
            return

        self.btn_students.setEnabled(False)
        self.btn_students.setText("名单：解析中…")
        self._append("正在调用 API 转写表格，请稍候…", "ai")

        self.import_worker = AiImportWorker(path, api)
        self.import_worker.succeeded.connect(self._on_ai_import_ok)
        self.import_worker.failed.connect(self._on_ai_import_failed)
        self.import_worker.finished.connect(self._on_ai_import_finished)
        self.import_worker.start()

    def _on_ai_import_ok(self, rows: list) -> None:
        students = [Student(**row) for row in rows if isinstance(row, dict)]
        if students:
            self._apply_students(students, "API 转写")
        else:
            self._append("API 没有从表格中解析出学生记录。", "ai")

    def _on_ai_import_failed(self, message: str) -> None:
        self._append(f"表格转写失败：{message}", "ai")

    def _on_ai_import_finished(self) -> None:
        worker = self.import_worker
        self.import_worker = None
        if worker is not None:
            worker.deleteLater()
        self.btn_students.setEnabled(True)
        self._refresh_chips()

    def _apply_students(self, students, source: str) -> None:
        self.students = list(students)
        self._refresh_chips()
        self.btn_students.setToolTip(str(source))
        self._append(f"已导入学生名单：共 {len(self.students)} 人。", "ai")

    def _choose_template(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 Excel 成绩单模板", "", "Excel 文件 (*.xlsx *.xlsm)"
        )
        if not path:
            return
        self.config.set("app.template_path", path)
        self.config.save()
        self._refresh_chips()
        self._append(f"已设置成绩单模板：{path}", "ai")

    def _show_stats(self, result: dict) -> None:
        scores = [
            r.get("score")
            for r in (result.get("results") or [])
            if r.get("score") is not None
        ]
        top = max(scores) if scores else 0
        pass_rate = (
            round(100 * sum(1 for s in scores if s >= 60) / len(scores), 1)
            if scores
            else 0
        )
        self.stat_values["total"].setText(str(result.get("total", 0)))
        self.stat_values["avg"].setText(_fmt_number(result.get("average")))
        self.stat_values["max"].setText(_fmt_number(top))
        self.stat_values["pass"].setText(f"{pass_rate}%")
        self.stats_bar.show()

    def _open_last_summary(self) -> None:
        if self._last_summary_path:
            self._open_path(self._last_summary_path)
        else:
            QMessageBox.information(self, "提示", "还没有生成全班总成绩单。")

    def shutdown(self) -> None:
        """退出前中止后台线程，避免线程未结束时销毁窗口导致崩溃。"""
        submit_server.stop()
        self._elapsed.stop()
        if self.worker is not None:
            self.worker.cancel()
            self.worker.wait(3000)
        if self.import_worker is not None:
            self.import_worker.wait(1500)

    # -------------------------------------------------------------- grading
    def _send(self) -> None:
        if self.worker is not None:
            self.lbl_status.setText("正在批改中，请稍候…")
            return

        instruction = self.input.toPlainText().strip()
        if not instruction:
            self.lbl_status.setText("请先输入批改要求")
            self.input.setFocus()
            return

        if not self.workspace or not self.workspace.is_dir():
            self.lbl_status.setText("请先选择工作区")
            self._append(
                "开始前需要选择工作区：把每位学生的提交放在独立子目录中，"
                "再点下方「工作区」chip 选择目录。",
                "ai",
            )
            QMessageBox.information(
                self, "需要工作区", "请先选择工作区目录，目录中放置学生项目。"
            )
            return

        try:
            api = resolve_api_config(self.config)
        except LLMError as exc:
            self.lbl_status.setText("API 未配置")
            self._append(f"无法开始批改：{exc}", "ai")
            return

        template = str(self.config.get("app.template_path", "") or "")
        exclude = {Path(template)} if template else set()
        try:
            submissions = collect_submissions(self.workspace, exclude=exclude)
        except Exception:
            submissions = []
        if not submissions:
            self.lbl_status.setText("工作区没有可批改的项目")
            self._append(
                "工作区中没有找到可批改的文件。请确认选择的是学生目录这一层，"
                "里面每个学生一个子目录（支持源码、txt/md/docx/pdf/xlsx/csv）。",
                "ai",
            )
            return

        self.input.clear()
        self._enter_chat_mode()
        self._append(instruction, "user")

        self._set_busy(True)
        self._start_progress_card(len(submissions))
        self._phase = f"已识别 {len(submissions)} 个项目，正在请求 API…"
        self.lbl_status.setText(self._phase)
        self.stats_bar.hide()
        self.progress.start()

        rubric = str(self.config.get("app.rubric_path", "") or "")
        h5 = str(self.config.get("app.report_template_h5", "") or "")
        grade_template = self.template_store.load(
            str(self.config.get("app.grade_template_id", "") or "")
        )
        if grade_template and grade_template.get("html"):
            h5 = self._materialize_template_html(grade_template) or h5
        teaching = self._mode == "teaching"
        use_h5 = not teaching and bool(h5) and Path(h5).is_file()
        self._pending_context = {
            "mode": self._mode,
            "title": instruction[:40],
            "h5_template": h5 if use_h5 else "",
            "template_path": str(self.config.get("app.template_path", "") or ""),
            "rubric_path": rubric,
            "exam_path": str(self.config.get("app.exam_path", "") or ""),
            "answer_path": str(self.config.get("app.answer_path", "") or ""),
            "report_background": str(self.config.get("app.report_background", "") or ""),
            "export_defaults": {"sheet": True, "summary": True, "report": True},
            "api": api,
            "show_completion_prompt": True,
            "current_workspace": str(self.workspace),
        }

        params = dict(
            workspace=str(self.workspace),
            instruction=instruction,
            students=[s.to_dict() for s in self.students],
            api=api,
            generate_sheet=False,
            generate_reports=False,
            generate_summary=False,
            template_path=str(self.config.get("app.template_path", "") or ""),
            template_prompt=str((grade_template or {}).get("prompt") or ""),
            rubric_path=rubric,
            mode=self._mode,
            exam_path=str(self.config.get("app.exam_path", "") or ""),
            answer_path=str(self.config.get("app.answer_path", "") or ""),
            report_background=str(self.config.get("app.report_background", "") or ""),
            risk_ai_review=bool(self.config.get("grading.risk_ai_review", True)),
            risk_ai_sample=int(self.config.get("grading.risk_ai_sample", 10) or 0),
        )

        self.worker = GradingWorker(params)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(self._on_log)
        self.worker.paused.connect(self._on_paused)
        self.worker.resumed.connect(self._on_resumed)
        self.worker.succeeded.connect(self._on_succeeded)
        self.worker.failed.connect(self._on_failed)
        self.worker.aborted.connect(self._on_aborted)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()
        self.config.save()

    def _stop(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.lbl_status.setText("正在停止…")

    def _on_progress(self, done: int, total: int, message: str) -> None:
        self._phase = f"{message}（{done}/{total}）"
        self.lbl_status.setText(self._phase)
        self._progress_done = done
        self._progress_total = total
        self.lbl_progress_phase.setText(message)
        if total > 0:
            self.grade_progress.setRange(0, total)
            self.grade_progress.setValue(min(done, total))
            self.grade_progress.setFormat("%v / %m")
        self.btn_progress_pause.setEnabled(total <= 0 or done < total)
        self._update_progress_meta()

    def _start_progress_card(self, total: int) -> None:
        self._progress_done = 0
        self._progress_total = max(0, total)
        self._paused_seconds = 0.0
        self._pause_started = None
        self.grade_progress.setRange(0, max(1, total))
        self.grade_progress.setValue(0)
        self.grade_progress.setFormat("%v / %m")
        self.lbl_progress_phase.setText(f"已识别 {total} 份提交，正在准备…")
        self.btn_progress_pause.setText("暂停")
        self.btn_progress_pause.setEnabled(True)
        self.btn_progress_pause.show()
        self.progress_card.show()
        self._update_progress_meta()

    def _update_progress_meta(self) -> None:
        total = self._progress_total
        done = self._progress_done
        remaining = max(0, total - done)
        self.lbl_progress_meta.setText(
            f"已完成 {done} / {total} · 剩余 {remaining} 份 · 已用 {self._elapsed_seconds()}s"
        )

    def _elapsed_seconds(self) -> int:
        if not self._started_at:
            return 0
        end = self._pause_started if self._pause_started is not None else time.monotonic()
        return max(0, int(end - self._started_at - self._paused_seconds))

    def _toggle_pause(self) -> None:
        worker = self.worker
        if worker is None:
            return
        if worker.is_paused():
            worker.resume()
        else:
            worker.pause()
            self.btn_progress_pause.setText("继续批改")
            self.lbl_progress_phase.setText("正在暂停：当前这份完成后暂停")
            self.lbl_status.setText("正在暂停…")

    def _on_paused(self) -> None:
        if self._pause_started is None:
            self._pause_started = time.monotonic()
        self.btn_progress_pause.setText("继续批改")
        self.btn_progress_pause.setEnabled(True)
        self.lbl_progress_phase.setText("已暂停 · 点击「继续批改」恢复")
        self.lbl_status.setText("已暂停")
        self.progress.stop()

    def _on_resumed(self) -> None:
        if self._pause_started is not None:
            self._paused_seconds += time.monotonic() - self._pause_started
            self._pause_started = None
        self.btn_progress_pause.setText("暂停")
        self.btn_progress_pause.setEnabled(True)
        self.lbl_status.setText("继续批改中…")
        self.progress.start()

    def _finish_progress_card(self, state: str) -> None:
        if self._pause_started is not None:
            self._paused_seconds += time.monotonic() - self._pause_started
            self._pause_started = None
        self.btn_progress_pause.hide()
        self.lbl_progress_phase.setText(state)
        if state == "批改完成" and self._progress_total:
            self.grade_progress.setValue(self._progress_total)
            self.grade_progress.setFormat("%v / %m · 完成")
        self._update_progress_meta()
        self.progress.stop()

    def _on_log(self, message: str) -> None:
        self._append(message, "info")

    def _tick_elapsed(self) -> None:
        if self.worker is None:
            self._elapsed.stop()
            return
        seconds = self._elapsed_seconds()
        self.lbl_status.setText(f"{self._phase} · 已用 {seconds}s")
        if self._pause_started is None:
            self._update_progress_meta()

    def _on_succeeded(self, result: dict) -> None:
        self._elapsed.stop()
        context = dict(self._pending_context or {})
        self._pending_context = {}

        record = {
            "id": uuid.uuid4().hex[:8],
            "title": result.get("title") or "未命名项目",
            "workspace": result.get("workspace", ""),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total": result.get("total", 0),
            "avg": result.get("average", 0),
            "sheet_path": "",
            "summary_path": "",
            "results_path": result.get("results_path", ""),
            "mode": context.get("mode") or self._mode,
            "template_path": context.get("template_path", ""),
            "h5_template": context.get("h5_template", ""),
            "rubric_path": context.get("rubric_path", ""),
            "exam_path": context.get("exam_path", ""),
            "answer_path": context.get("answer_path", ""),
            "report_background": context.get("report_background", ""),
            "risk": aggregate(result.get("results") or []),
            "status": "已完成",
        }
        self.store.add(record)
        self.project_saved.emit()

        lines = [
            f"批改完成：共 {result.get('total', 0)} 份，平均分 {result.get('average', 0)}"
        ]
        if result.get("failed"):
            lines.append(f"其中 {result['failed']} 份未能获取有效评分，可查看结果文件。")
        if result.get("flagged"):
            lines.append(
                f"其中 {result['flagged']} 份需人工复核（提示词注入、雷同或分数异常），"
                "原因见结果窗口与成绩单「状态」列。"
            )
        lines.append("已打开批改结果窗口，可查看每位学生详情，并按需导出成绩单、总成绩单或 PNG 报告。")

        actions = [
            ("查看批改详情", self._show_last_result),
            ("打开工作区", lambda: self._open_path(result.get("workspace", ""))),
        ]
        self._append("\n".join(lines), "ai", actions)
        self._last_result = result
        self._last_context = context
        self._last_record = record
        self._show_stats(result)
        self.lbl_status.setText("批改完成")
        self._finish_progress_card("批改完成")
        QTimer.singleShot(0, lambda: self._open_result_dialog(result, context, record))

    def _open_result_dialog(self, result: dict, context: dict, record: dict | None) -> None:
        context = dict(context or {})

        def on_updated(payload: dict, revision_path: str) -> None:
            if record is not None:
                record["results_path"] = revision_path
                record["review_session_id"] = str(payload.get("session_id") or "")
                record["revision"] = int(payload.get("revision") or 0)
                record["avg"] = payload.get("average", record.get("avg", 0))
                self.store.update(record)
                self.project_saved.emit()
            self._last_result = payload
            self._last_context = dict(context)
            self._last_result["results_path"] = revision_path
            self._show_stats(payload)

        context["on_result_updated"] = on_updated
        context["on_published"] = lambda: self.project_saved.emit()
        context["current_workspace"] = str(self.workspace)
        dialog = GradingResultDialog(result, context, self)
        dialog.exec()
        if isinstance(self._last_context, dict):
            self._last_context["show_completion_prompt"] = False
        session = getattr(dialog, "chat_session", None)
        if (
            record is not None
            and session is not None
            and session.file_path().is_file()
        ):
            record["review_session_id"] = session.session_id
            record["revision"] = int(session.revision or 0)
            record["results_path"] = str(dialog.result.get("results_path") or record.get("results_path", ""))
            self.store.update(record)
            self.project_saved.emit()
        self._apply_export_result(record, dialog.exported)

    def _show_last_result(self) -> None:
        if self._last_result is None:
            return
        self._open_result_dialog(self._last_result, self._last_context, self._last_record)

    def _apply_export_result(self, record: dict | None, exported: dict) -> None:
        if not record or not exported:
            return
        sheet = str(exported.get("sheet_path", "") or "")
        summary = str(exported.get("summary_path", "") or "")
        if sheet:
            record["sheet_path"] = sheet
        if summary:
            record["summary_path"] = summary
        if "report_count" in exported:
            record["report_count"] = exported.get("report_count", 0)
        self.store.update(record)
        self.project_saved.emit()

        self._last_summary_path = summary or self._last_summary_path
        self.btn_stats_summary.setEnabled(bool(self._last_summary_path))

        lines: list[str] = []
        actions = []
        if sheet and Path(sheet).is_file():
            lines.append(f"成绩单：{sheet}")
            actions.append(("打开成绩单", lambda p=sheet: self._open_path(p)))
        if summary and Path(summary).is_file():
            lines.append(f"全班总成绩单：{summary}")
            actions.append(("打开总成绩单", lambda p=summary: self._open_path(p)))
        count = int(exported.get("report_count", 0) or 0)
        if count:
            place = "各学生文件夹" if self._mode == "teaching" else "各学生项目文件夹"
            lines.append(f"PNG 报告单：已生成 {count} 张（已放入{place}）")
        if lines:
            self._append("\n".join(lines), "info", actions or None)

    def _on_failed(self, message: str) -> None:
        self._elapsed.stop()
        self._append(f"批改失败：{message}", "ai")
        self.lbl_status.setText("批改失败")
        self._finish_progress_card("批改失败")

    def _on_aborted(self, message: str) -> None:
        self._elapsed.stop()
        self._append(message, "ai")
        self.lbl_status.setText("已停止")
        self._finish_progress_card("已停止")

    def _on_worker_finished(self) -> None:
        worker = self.worker
        self.worker = None
        if worker is not None:
            worker.deleteLater()
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self.btn_send.setEnabled(not busy)
        self.btn_ws.setEnabled(not busy)
        self.btn_students.setEnabled(not busy)
        self.btn_grade_template.setEnabled(not busy)
        self.btn_template.setEnabled(not busy)
        self.btn_rubric.setEnabled(not busy)
        self.btn_exam.setEnabled(not busy)
        self.btn_answer.setEnabled(not busy)
        self.btn_preview.setEnabled(
            not busy and bool(self.workspace) and self._mode == "engineering"
        )
        self.mode_pill.setEnabled(not busy)
        self.input.setEnabled(not busy)
        self.btn_stop.setVisible(busy)
        self.btn_progress_pause.setVisible(busy)
        if busy:
            self._started_at = time.monotonic()
            self._paused_seconds = 0.0
            self._pause_started = None
            self._phase = "正在请求 API…"
            self._elapsed.start()
            self.lbl_status.setText(self._phase)
        else:
            self._elapsed.stop()

    # ----------------------------------------------------------------- chat
    def _append(self, text: str, role: str = "ai", actions=None) -> None:
        bubble = QFrame()
        bubble.setObjectName("UserBubble" if role == "user" else "AiBubble")
        box = QVBoxLayout(bubble)
        if role == "user":
            box.setContentsMargins(14, 10, 14, 10)
        else:
            box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)

        label = QLabel(text)
        label.setObjectName("InfoText" if role == "info" else "BubbleText")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(label)

        if actions:
            row = QHBoxLayout()
            row.setSpacing(14)
            for text_, callback in actions:
                btn = QPushButton(text_)
                btn.setObjectName("BubbleAction")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(callback)
                row.addWidget(btn)
            row.addStretch(1)
            box.addLayout(row)

        bubble.setMaximumWidth(620)
        wrapper = QWidget()
        wrap = QHBoxLayout(wrapper)
        wrap.setContentsMargins(0, 0, 0, 0)
        if role == "user":
            wrap.addStretch(1)
            wrap.addWidget(bubble)
        else:
            wrap.addWidget(bubble)
            wrap.addStretch(1)

        bubble.ensurePolished()
        metrics = bubble.fontMetrics()
        longest = max(
            (metrics.horizontalAdvance(line) for line in text.splitlines()), default=0
        )
        bubble.setFixedWidth(min(620, max(240, longest + 44)))

        self.chat_layout.insertWidget(self.chat_layout.count() - 1, wrapper)
        self._bubbles.append(wrapper)
        fade_in(wrapper, 180)
        QTimer.singleShot(0, self._scroll_to_bottom)

    def start_new_task(self) -> None:
        """回到初始状态：清空对话、恢复标题区与模式胶囊。"""
        if self.worker is not None:
            QMessageBox.information(
                self, "正在批改", "当前任务还在进行中，请先停止或等待完成后再新建任务。"
            )
            return

        for wrapper in self._bubbles:
            self.chat_layout.removeWidget(wrapper)
            wrapper.hide()
            wrapper.setParent(None)
            wrapper.deleteLater()
        self._bubbles.clear()

        self._chat_mode = False
        self.header_widget.show()
        self.hero.show()
        self.mode_pill.show()
        self.input.clear()
        self.input.setEnabled(True)
        self.stats_bar.hide()
        self.btn_stats_summary.setEnabled(False)
        self._last_summary_path = ""
        self._pending_context = {}
        self._last_result = None
        self._last_context = {}
        self._last_record = None
        self.progress.stop()
        self.progress_card.hide()
        self._progress_done = 0
        self._progress_total = 0
        self._pause_started = None
        self._paused_seconds = 0.0
        self.lbl_status.setText("准备就绪")
        self._refresh_chips()
        self.input.setFocus()
        QTimer.singleShot(0, self._scroll_to_bottom)

    def _scroll_to_bottom(self) -> None:
        bar = self.chat_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _open_path(self, path: str) -> None:
        if path and Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            QMessageBox.warning(self, "文件不存在", path or "路径为空")
