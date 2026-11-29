"""模板页：创建入口、快速创建向导、高级表格、预览与保存

流程：
- 开始创建 → 选择「快速创建（AI 提问）」或「高级创建（填表格）」
- 快速创建问完后进入确认页：问答清单 + 高级设置（API 预填表格）+ 生成模板
- 表格提交后由 API 生成模板 JSON，本地渲染预览 PNG，确认后保存到「管理模板」
"""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..llm_client import LLMError, resolve_api_config
from ..template_ai import MAX_STEPS, TYPE_QUESTION
from ..template_fields import FIELDS, empty_fields, mode_label
from ..template_manager import TemplateManagerDialog
from ..template_preview import render_html_preview, render_template_preview
from ..template_sections import (
    COMMENT_STEP,
    PART_FIELDS,
    STEPS,
    build_sections,
    empty_values,
    section_text,
)
from ..template_store import TemplateStore
from ..transitions import StaggerRunner
from ..widgets import HoverLift, drop_hover_effects, show_toast
from ..workers import TemplateBuildWorker, TemplateQuestionWorker

LANDING = 0
MODE = 1
WIZARD = 2
REVIEW = 3
FORM = 4
PREVIEW = 5
STEP = 6

SUBJECT_OPTIONS = {
    "教学批改": ["语文", "数学", "英语"],
    "工程批改": ["计算机与软件", "电子电气", "机械与制造"],
}


class OptionRow(QFrame):
    """整行可点的选项卡：刷新按钮放在框内右侧，避免各选项长短不一。"""

    activated = Signal()
    refresh_requested = Signal()

    def __init__(self, text: str, selected: bool, show_refresh: bool, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("OptionRow")
        self.setProperty("selected", "true" if selected else "false")
        self.setMinimumHeight(48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 10 if show_refresh else 16, 8)
        lay.setSpacing(6)

        self.label = QLabel(("● " if selected else "○ ") + text)
        self.label.setWordWrap(True)
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.label, 1)

        self.btn_refresh: QPushButton | None = None
        if show_refresh:
            self.btn_refresh = QPushButton("↻")
            self.btn_refresh.setObjectName("InlineRefresh")
            self.btn_refresh.setToolTip("换掉这个选项")
            self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_refresh.setFixedSize(30, 30)
            self.btn_refresh.clicked.connect(self.refresh_requested.emit)
            lay.addWidget(self.btn_refresh, 0)
        HoverLift(self)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit()
        super().mouseReleaseEvent(event)


class TemplatePage(QWidget):
    """模板入口 + 创建向导 + 高级表格 + 预览保存。"""

    def __init__(self, config, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.store = TemplateStore()
        self._worker = None
        self._api: tuple[str, str, str] | None = None

        # 快速创建状态
        self._questions: list[dict] = []
        self._index = 0
        self._pending = "next"
        self._option_buttons: list[QPushButton] = []
        self._stagger = StaggerRunner(self)
        self._staggered_sig: tuple | None = None
        self.custom_input: QLineEdit | None = None
        self.note_input: QPlainTextEdit | None = None

        # 表格 / 预览状态
        self._fields: dict[str, str] = empty_fields()
        self._form_editors: dict[str, QWidget] = {}
        self._form_back = MODE
        self._template: dict | None = None
        self._preview_pixmap: QPixmap | None = None
        self._preview_back = FORM
        self._pending_sections: list[dict] | None = None
        self._editing_id = ""

        # 高级创建（分步）
        self._stage = "theme"
        self._step_values: dict[str, str] = empty_values()
        self._mode_text = "工程批改"
        self._parts_enabled = False
        self._parts: list[dict] = [{"name": "", "score": "", "desc": ""}]
        self._part_index = 0
        self._step_editors: dict[str, QWidget] = {}

        self._build_ui()

    # ---------------------------------------------------------------- 结构
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(0)

        top = QHBoxLayout()
        self.btn_back = QPushButton("返回")
        self.btn_back.setObjectName("Ghost")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.clicked.connect(lambda: self._show_state(LANDING))
        self.btn_back.hide()
        top.addWidget(self.btn_back)
        top.addStretch(1)

        self.btn_manage = QPushButton("管理报告单模板")
        self.btn_manage.setObjectName("Ghost")
        self.btn_manage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_manage.clicked.connect(self._open_manager)
        top.addWidget(self.btn_manage)
        root.addLayout(top)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_landing())
        self.stack.addWidget(self._build_mode())
        self.stack.addWidget(self._build_wizard())
        self.stack.addWidget(self._build_review())
        self.stack.addWidget(self._build_form())
        self.stack.addWidget(self._build_preview())
        self.stack.addWidget(self._build_steps())
        root.addWidget(self.stack, 1)

    def _build_landing(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addStretch(1)

        center = QVBoxLayout()
        center.setSpacing(22)
        center.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        hero = QLabel("不满意现在的模板？从这里开始")
        hero.setObjectName("HeroBig")
        hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center.addWidget(hero, 0, Qt.AlignmentFlag.AlignHCenter)

        self.btn_create = QPushButton("开始创建模板")
        self.btn_create.setObjectName("Primary")
        self.btn_create.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_create.setFixedHeight(42)
        self.btn_create.setMinimumWidth(190)
        self.btn_create.clicked.connect(lambda: self._show_state(MODE))
        center.addWidget(self.btn_create, 0, Qt.AlignmentFlag.AlignHCenter)

        note = QLabel(
            "这里创建的是成绩报告单（PNG）模板：只改变报告单的版式与评语写法，"
            "不影响成绩单 Excel，也不会改变评分标准。不创建时使用系统默认模板。"
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        note.setMaximumWidth(520)
        center.addWidget(note, 0, Qt.AlignmentFlag.AlignHCenter)

        lay.addLayout(center)
        lay.addStretch(1)
        return page

    def _card(self, min_width: int, max_width: int) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("WizardCard")
        card.setMinimumWidth(min_width)
        card.setMaximumWidth(max_width)
        inner = QVBoxLayout(card)
        inner.setContentsMargins(30, 26, 30, 24)
        inner.setSpacing(0)
        return card, inner

    def _build_mode(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 16, 0, 16)
        lay.addStretch(1)

        card, inner = self._card(560, 720)

        chip = QLabel("创建模板")
        chip.setObjectName("StepChip")
        inner.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        inner.addSpacing(14)

        title = QLabel("选择创建方式")
        title.setObjectName("HeroTitle")
        inner.addWidget(title)

        sub = QLabel("快速创建由模型一次一问地了解你的习惯；高级创建直接填写完整的批改表格。")
        sub.setObjectName("PageSub")
        sub.setWordWrap(True)
        inner.addWidget(sub)
        inner.addSpacing(20)

        quick = QPushButton("快速创建　·　AI 提问引导")
        quick.setObjectName("OptionCard")
        quick.setCursor(Qt.CursorShape.PointingHandCursor)
        quick.clicked.connect(self._start_wizard)
        inner.addWidget(quick)
        HoverLift(quick)
        quick_hint = QLabel("3~5 个问题，边问边选，最后自动整理成表格")
        quick_hint.setObjectName("Caption")
        inner.addWidget(quick_hint)
        inner.addSpacing(14)

        advanced = QPushButton("高级创建　·　直接填写表格")
        advanced.setObjectName("OptionCard")
        advanced.setCursor(Qt.CursorShape.PointingHandCursor)
        advanced.clicked.connect(self._start_advanced)
        inner.addWidget(advanced)
        HoverLift(advanced)
        advanced_hint = QLabel("已经清楚自己的批改标准，一次填完所有字段")
        advanced_hint.setObjectName("Caption")
        inner.addWidget(advanced_hint)

        lay.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        return page

    def _build_wizard(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 16, 0, 16)
        lay.addStretch(1)

        card, inner = self._card(560, 680)

        self.lbl_step = QLabel("第 1 问")
        self.lbl_step.setObjectName("StepChip")
        inner.addWidget(self.lbl_step, 0, Qt.AlignmentFlag.AlignLeft)
        inner.addSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(12)
        self.lbl_question = QLabel("")
        self.lbl_question.setObjectName("HeroTitle")
        self.lbl_question.setWordWrap(True)
        head.addWidget(self.lbl_question, 1)

        self.btn_reroll = QPushButton("换一个")
        self.btn_reroll.setObjectName("Ghost")
        self.btn_reroll.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reroll.setToolTip("换一组新的选项")
        self.btn_reroll.clicked.connect(self._reroll)
        head.addWidget(self.btn_reroll, 0, Qt.AlignmentFlag.AlignTop)
        inner.addLayout(head)

        self.lbl_hint = QLabel("")
        self.lbl_hint.setObjectName("PageSub")
        self.lbl_hint.setWordWrap(True)
        inner.addWidget(self.lbl_hint)

        inner.addSpacing(18)
        self.options_box = QVBoxLayout()
        self.options_box.setSpacing(10)
        inner.addLayout(self.options_box)

        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("Muted")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.hide()
        inner.addSpacing(10)
        inner.addWidget(self.lbl_status)

        nav = QHBoxLayout()
        self.btn_prev = QPushButton("上一步")
        self.btn_prev.setObjectName("Ghost")
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.clicked.connect(self._prev)
        self.btn_prev.hide()
        nav.addWidget(self.btn_prev)
        nav.addStretch(1)
        self.btn_next = QPushButton("下一步")
        self.btn_next.setObjectName("Primary")
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setMinimumWidth(104)
        self.btn_next.setEnabled(False)
        self.btn_next.clicked.connect(self._next)
        nav.addWidget(self.btn_next)
        inner.addSpacing(24)
        inner.addLayout(nav)

        lay.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        return page

    def _build_review(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 16, 0, 16)
        lay.addStretch(1)

        card, inner = self._card(560, 720)

        chip = QLabel("完成")
        chip.setObjectName("StepChip")
        inner.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        inner.addSpacing(14)

        title = QLabel("确认你的选择")
        title.setObjectName("HeroTitle")
        inner.addWidget(title)

        sub = QLabel("下面是这一轮的问答清单。确认无误就可以生成模板，也可以打开高级设置逐项修改。")
        sub.setObjectName("PageSub")
        sub.setWordWrap(True)
        inner.addWidget(sub)
        inner.addSpacing(14)

        scroll = QScrollArea()
        scroll.setObjectName("HistoryScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setFixedHeight(282)
        body = QWidget()
        self.review_rows = QVBoxLayout(body)
        self.review_rows.setContentsMargins(0, 0, 6, 0)
        self.review_rows.setSpacing(10)
        self.review_rows.addStretch(1)
        scroll.setWidget(body)
        inner.addWidget(scroll)

        self.lbl_review_status = QLabel("")
        self.lbl_review_status.setObjectName("Muted")
        self.lbl_review_status.setWordWrap(True)
        self.lbl_review_status.hide()
        inner.addSpacing(10)
        inner.addWidget(self.lbl_review_status)

        nav = QHBoxLayout()
        self.btn_advanced = QPushButton("高级设置")
        self.btn_advanced.setObjectName("Ghost")
        self.btn_advanced.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_advanced.setToolTip("让 API 把问答填进完整表格，再逐项修改")
        self.btn_advanced.clicked.connect(self._open_advanced_from_review)
        nav.addWidget(self.btn_advanced)
        nav.addStretch(1)
        self.btn_generate_review = QPushButton("生成模板")
        self.btn_generate_review.setObjectName("Primary")
        self.btn_generate_review.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_generate_review.setMinimumWidth(120)
        self.btn_generate_review.clicked.connect(self._generate_from_review)
        nav.addWidget(self.btn_generate_review)
        inner.addSpacing(20)
        inner.addLayout(nav)

        lay.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        return page

    def _build_form(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 8)

        card, inner = self._card(760, 880)

        self.lbl_form_chip = QLabel("高级创建")
        self.lbl_form_chip.setObjectName("StepChip")
        inner.addWidget(self.lbl_form_chip, 0, Qt.AlignmentFlag.AlignLeft)
        inner.addSpacing(12)

        title = QLabel("成绩报告单模板")
        title.setObjectName("HeroTitle")
        inner.addWidget(title)

        sub = QLabel("模型会按这张表生成报告单模板；留空的字段会被忽略。")
        sub.setObjectName("PageSub")
        inner.addWidget(sub)
        inner.addSpacing(12)

        scroll = QScrollArea()
        scroll.setObjectName("FormScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget()
        form_layout = QVBoxLayout(body)
        form_layout.setContentsMargins(0, 0, 8, 0)
        form_layout.setSpacing(12)

        for item in FIELDS:
            block = QWidget()
            block_lay = QVBoxLayout(block)
            block_lay.setContentsMargins(0, 0, 0, 0)
            block_lay.setSpacing(3)

            label = QLabel(item["label"])
            label.setObjectName("FieldLabel")
            block_lay.addWidget(label)

            hint = QLabel(item["hint"])
            hint.setObjectName("Caption")
            hint.setWordWrap(True)
            block_lay.addWidget(hint)

            if item.get("multiline"):
                editor = QPlainTextEdit()
                editor.setFixedHeight(64)
            else:
                editor = QLineEdit()
            self._form_editors[item["key"]] = editor
            block_lay.addWidget(editor)

            form_layout.addWidget(block)

        form_layout.addStretch(1)
        scroll.setWidget(body)
        inner.addWidget(scroll, 1)

        self.lbl_form_status = QLabel("")
        self.lbl_form_status.setObjectName("Muted")
        self.lbl_form_status.setWordWrap(True)
        self.lbl_form_status.hide()
        inner.addSpacing(8)
        inner.addWidget(self.lbl_form_status)

        nav = QHBoxLayout()
        self.btn_form_prev = QPushButton("上一步")
        self.btn_form_prev.setObjectName("Ghost")
        self.btn_form_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_form_prev.clicked.connect(self._leave_form)
        nav.addWidget(self.btn_form_prev)
        nav.addStretch(1)
        self.btn_generate_form = QPushButton("生成模板")
        self.btn_generate_form.setObjectName("Primary")
        self.btn_generate_form.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_generate_form.setMinimumWidth(120)
        self.btn_generate_form.clicked.connect(self._generate_from_form)
        nav.addWidget(self.btn_generate_form)
        inner.addSpacing(16)
        inner.addLayout(nav)

        lay.addWidget(card, 1, Qt.AlignmentFlag.AlignHCenter)
        return page

    def _build_preview(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 8)

        card, inner = self._card(620, 780)

        chip = QLabel("模板预览")
        chip.setObjectName("StepChip")
        inner.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        inner.addSpacing(12)

        title = QLabel("确认后保存")
        title.setObjectName("HeroTitle")
        inner.addWidget(title)

        sub = QLabel("这张图会作为模板的预览一并保存，以后在列表里可以一眼认出。")
        sub.setObjectName("PageSub")
        sub.setWordWrap(True)
        inner.addWidget(sub)
        inner.addSpacing(12)

        scroll = QScrollArea()
        scroll.setObjectName("PreviewScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.preview_label = QLabel()
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        scroll.setWidget(self.preview_label)
        inner.addWidget(scroll, 1)

        self.lbl_preview_status = QLabel("")
        self.lbl_preview_status.setObjectName("Muted")
        self.lbl_preview_status.setWordWrap(True)
        self.lbl_preview_status.hide()
        inner.addSpacing(8)
        inner.addWidget(self.lbl_preview_status)

        nav = QHBoxLayout()
        self.btn_edit_again = QPushButton("重新编辑")
        self.btn_edit_again.setObjectName("Ghost")
        self.btn_edit_again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit_again.clicked.connect(lambda: self._show_state(self._preview_back))
        nav.addWidget(self.btn_edit_again)
        nav.addStretch(1)
        self.btn_save = QPushButton("保存模板")
        self.btn_save.setObjectName("Primary")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setMinimumWidth(120)
        self.btn_save.clicked.connect(self._save_template)
        nav.addWidget(self.btn_save)
        inner.addSpacing(16)
        inner.addLayout(nav)

        lay.addWidget(card, 1, Qt.AlignmentFlag.AlignHCenter)
        return page

    def _build_steps(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 8)

        card, inner = self._card(620, 800)

        self.lbl_step_no = QLabel("第 1 步")
        self.lbl_step_no.setObjectName("StepChip")
        inner.addWidget(self.lbl_step_no, 0, Qt.AlignmentFlag.AlignLeft)
        inner.addSpacing(12)

        self.lbl_step_title = QLabel("")
        self.lbl_step_title.setObjectName("HeroTitle")
        self.lbl_step_title.setWordWrap(True)
        inner.addWidget(self.lbl_step_title)

        self.lbl_step_hint = QLabel("")
        self.lbl_step_hint.setObjectName("PageSub")
        self.lbl_step_hint.setWordWrap(True)
        inner.addWidget(self.lbl_step_hint)
        inner.addSpacing(16)

        scroll = QScrollArea()
        scroll.setObjectName("FormScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.step_fields = QVBoxLayout(body)
        self.step_fields.setContentsMargins(0, 0, 6, 0)
        self.step_fields.setSpacing(12)
        self.step_fields.addStretch(1)
        scroll.setWidget(body)
        self.step_scroll = scroll
        inner.addWidget(scroll, 0)

        self.lbl_step_status = QLabel("")
        self.lbl_step_status.setObjectName("Muted")
        self.lbl_step_status.setWordWrap(True)
        self.lbl_step_status.hide()
        inner.addSpacing(8)
        inner.addWidget(self.lbl_step_status)

        nav = QHBoxLayout()
        self.btn_step_prev = QPushButton("上一问")
        self.btn_step_prev.setObjectName("Ghost")
        self.btn_step_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_step_prev.clicked.connect(self._step_prev)
        nav.addWidget(self.btn_step_prev)

        self.btn_step_skip = QPushButton("跳过")
        self.btn_step_skip.setObjectName("Ghost")
        self.btn_step_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_step_skip.clicked.connect(self._step_skip)
        nav.addWidget(self.btn_step_skip)

        nav.addStretch(1)
        self.btn_step_next = QPushButton("下一问")
        self.btn_step_next.setObjectName("Primary")
        self.btn_step_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_step_next.setMinimumWidth(120)
        self.btn_step_next.clicked.connect(self._step_next)
        nav.addWidget(self.btn_step_next)
        inner.addSpacing(16)
        inner.addLayout(nav)

        lay.addStretch(1)
        lay.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        return page

    # ---------------------------------------------------------------- 状态
    def _show_state(self, index: int) -> None:
        self._stagger.cancel()
        self._staggered_sig = None
        self.stack.setCurrentIndex(index)
        self.btn_back.setVisible(index != LANDING)

    def on_page_entered(self) -> None:
        """翻页回调：页面状态 / 可见入口签名变化才错峰。"""
        if not self.isVisible():
            return
        widgets = []
        for widget in self.findChildren(QWidget):
            if widget.objectName() not in ("OptionCard", "OptionRow"):
                continue
            if not widget.isVisible():
                continue
            widgets.append(widget)
            if len(widgets) >= 6:
                break
        sig = (self.stack.currentIndex(), tuple(w.objectName() for w in widgets))
        if sig == self._staggered_sig:
            return
        self._stagger.start(widgets)
        self._staggered_sig = sig

    def cancel_motion(self) -> None:
        self._stagger.cancel()
        drop_hover_effects(self)

    def hideEvent(self, event) -> None:
        self.cancel_motion()
        super().hideEvent(event)

    def _ensure_api(self) -> bool:
        if self._api is not None:
            return True
        try:
            self._api = resolve_api_config(self.config)
            return True
        except LLMError as exc:
            QMessageBox.warning(self, "需要配置 API", str(exc))
            return False

    # ---------------------------------------------------------------- 快速创建
    def _start_wizard(self) -> None:
        if not self._ensure_api():
            return
        self._questions = [
            {
                "title": TYPE_QUESTION["title"],
                "hint": TYPE_QUESTION["hint"],
                "options": list(TYPE_QUESTION["options"]),
                "locked": True,
                "choice_idx": None,
                "custom_on": False,
                "custom_text": "",
            }
        ]
        self._index = 0
        self._editing_id = ""
        self.lbl_status.hide()
        self._show_state(WIZARD)
        self._render()

    def _answers(self) -> list[dict]:
        out: list[dict] = []
        for question in self._questions:
            answer = self._answer_text(question)
            if answer:
                out.append({"question": question["title"], "answer": answer})
        return out

    def _answer_text(self, question: dict) -> str | None:
        if question.get("note"):
            return str(question.get("custom_text") or "")
        if question.get("custom_on"):
            return (question.get("custom_text") or "").strip() or None
        index = question.get("choice_idx")
        if index is not None and 0 <= index < len(question["options"]):
            return question["options"][index]
        return None

    def _render(self) -> None:
        if not self._questions:
            return
        question = self._questions[self._index]
        choice = question.get("choice_idx")

        self.lbl_step.setText(f"第 {self._index + 1} 问")
        if question.get("note"):
            self.lbl_step.setText("补充说明")
        self.lbl_question.setText(question["title"])
        hint = question.get("hint") or ""
        self.lbl_hint.setText(hint)
        self.lbl_hint.setVisible(bool(hint))
        self.btn_reroll.setVisible(not question.get("locked") and not question.get("no_reroll"))
        self.btn_reroll.setEnabled(True)
        self.btn_prev.setVisible(self._index > 0)
        self.btn_prev.setEnabled(True)
        self.btn_next.setEnabled(self._answer_text(question) is not None)
        self.lbl_status.hide()

        while self.options_box.count():
            item = self.options_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._option_buttons = []
        self.custom_input = None
        self.note_input = None

        for index, text in enumerate(question["options"]):
            row = OptionRow(text, choice == index, not question.get("locked") and not question.get("no_reroll"))
            row.activated.connect(lambda i=index: self._choose(i))
            if not question.get("locked") and not question.get("no_reroll"):
                row.refresh_requested.connect(lambda i=index: self._refresh_one(i))
            self.options_box.addWidget(row)
            self._option_buttons.append(row)

        if not question.get("locked") and not question.get("note"):
            self._add_custom_row(question)

        if question.get("note"):
            editor = QPlainTextEdit(str(question.get("custom_text") or ""))
            editor.setPlaceholderText("例如：作文占比高一些、班上学生基础一般、重点看第 3 题…")
            editor.setFixedHeight(112)
            editor.textChanged.connect(self._on_note_text)
            self.options_box.addWidget(editor)
            self.note_input = editor
            self.btn_next.setEnabled(True)

    def _on_note_text(self, text: str) -> None:
        question = self._questions[self._index]
        if not question.get("note"):
            return
        question["custom_text"] = text.strip()

    def _add_custom_row(self, question: dict) -> None:
        custom_on = bool(question.get("custom_on"))
        box = QWidget()
        box_lay = QVBoxLayout(box)
        box_lay.setContentsMargins(0, 0, 0, 0)
        box_lay.setSpacing(6)

        row = OptionRow("自定义", custom_on, False)
        row.activated.connect(self._choose_custom)
        box_lay.addWidget(row)
        self._option_buttons.append(row)

        edit = QLineEdit(str(question.get("custom_text") or ""))
        edit.setPlaceholderText("写下你自己的答案")
        edit.textChanged.connect(self._on_custom_text)
        edit.returnPressed.connect(self._next)
        edit.setVisible(custom_on)
        box_lay.addWidget(edit)
        self.custom_input = edit

        self.options_box.addWidget(box)

    def _set_wizard_busy(self, message: str) -> None:
        self.lbl_status.setText(message)
        self.lbl_status.show()
        for button in self._option_buttons:
            button.setEnabled(False)
        if self.custom_input is not None:
            self.custom_input.setEnabled(False)
        if self.note_input is not None:
            self.note_input.setEnabled(False)
        self.btn_reroll.setEnabled(False)
        self.btn_prev.setEnabled(False)
        self.btn_next.setEnabled(False)

    def _choose(self, index: int) -> None:
        question = self._questions[self._index]
        changed = question.get("choice_idx") != index
        question["choice_idx"] = index
        question["custom_on"] = False
        if changed and self._index == 0 and len(self._questions) > 1:
            self._questions = self._questions[:1]
        self._render()

    def _choose_custom(self) -> None:
        question = self._questions[self._index]
        if question.get("locked"):
            return
        question["custom_on"] = True
        question["choice_idx"] = None
        self._render()
        if self.custom_input is not None:
            self.custom_input.setFocus()

    def _on_custom_text(self, text: str) -> None:
        question = self._questions[self._index]
        if not question.get("custom_on"):
            return
        question["custom_text"] = text
        self.btn_next.setEnabled(bool(text.strip()))

    def _next(self) -> None:
        question = self._questions[self._index]
        if self._answer_text(question) is None:
            return
        if question.get("note"):
            self._show_review()
            return
        # 第 1 问选定模式后，紧接着问科目 / 专业
        if self._index == 0 and len(self._questions) == 1:
            mode_text = self._answer_text(question) or "工程批改"
            self._questions.append(self._subject_question(mode_text))
            self._index = 1
            self._render()
            return
        if self._index + 1 < len(self._questions):
            self._index += 1
            self._render()
            return
        if len(self._questions) >= MAX_STEPS:
            self._ensure_note_step()
            self._index = len(self._questions) - 1
            self._render()
            return
        self._pending = "next"
        self._set_wizard_busy("正在生成下一个问题…")
        self._start_question_worker(self._answers())

    def _subject_question(self, mode_text: str) -> dict:
        options = list(SUBJECT_OPTIONS.get(mode_text, SUBJECT_OPTIONS["工程批改"]))
        teaching = "教学" in mode_text
        return {
            "title": "这门科目是什么？" if teaching else "这个专业是什么？",
            "hint": (
                "学科不同，分项与评语会跟着调整；列表里没有就点「自定义」填写"
                if teaching
                else "专业不同，报告的分项与评语会跟着调整；列表里没有就点「自定义」填写"
            ),
            "options": options,
            "locked": False,
            "no_reroll": True,
            "choice_idx": None,
            "custom_on": False,
            "custom_text": "",
        }

    def _ensure_note_step(self) -> None:
        """最后追加一步「补充说明」，留空也能直接下一步。"""
        if any(item.get("note") for item in self._questions):
            return
        self._questions.append(
            {
                "title": "还需要补充说明吗？",
                "hint": "可以写学科重点、班级情况或特殊要求；留空直接下一步",
                "options": [],
                "locked": False,
                "no_reroll": True,
                "note": True,
                "choice_idx": None,
                "custom_on": False,
                "custom_text": "",
            }
        )

    def _prev(self) -> None:
        if self._index > 0:
            self._index -= 1
            self._render()

    def _reroll(self) -> None:
        if not self._questions:
            return
        question = self._questions[self._index]
        if question.get("locked"):
            return
        self._pending = "reroll"
        self._set_wizard_busy("正在换一组选项…")
        self._start_question_worker(self._answers(), question=question)

    def _refresh_one(self, index: int) -> None:
        question = self._questions[self._index]
        if question.get("locked"):
            return
        self._pending = f"one:{index}"
        self._set_wizard_busy("正在换这个选项…")
        self._start_question_worker(self._answers(), question=question, only_index=index)

    def _start_question_worker(
        self,
        answers: list[dict],
        question: dict | None = None,
        only_index: int | None = None,
    ) -> None:
        if self._api is None:
            self.lbl_status.setText("API 未配置，无法生成问题。")
            return
        worker = TemplateQuestionWorker(
            self._api,
            answers,
            question=question,
            only_index=only_index,
            parent=self,
        )
        worker.succeeded.connect(self._on_question_ok)
        worker.failed.connect(self._on_question_fail)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_worker_finished(self) -> None:
        self._worker = None

    def _on_question_ok(self, data: dict) -> None:
        pending = self._pending
        if pending == "next":
            if data.get("done"):
                self._ensure_note_step()
                self._index = len(self._questions) - 1
                self._render()
                return
            self._questions.append(
                {
                    "title": data.get("title", ""),
                    "hint": data.get("hint", ""),
                    "options": list(data.get("options", [])),
                    "locked": False,
                    "choice_idx": None,
                    "custom_on": False,
                    "custom_text": "",
                }
            )
            self._index = len(self._questions) - 1
            self._render()
            return

        if not self._questions:
            return
        question = self._questions[self._index]
        if pending == "reroll":
            question["options"] = list(data.get("options", []))
            question["choice_idx"] = None
            question["custom_on"] = False
            self._render()
            return

        if pending.startswith("one:"):
            index = int(pending.split(":", 1)[1])
            option = str(data.get("option") or "").strip()
            if option and 0 <= index < len(question["options"]):
                question["options"][index] = option
                if question.get("choice_idx") == index:
                    question["choice_idx"] = None
            self._render()

    def _on_question_fail(self, message: str) -> None:
        self._render()
        self.lbl_status.setText(message)
        self.lbl_status.show()

    # ---------------------------------------------------------------- 确认页
    def _show_review(self) -> None:
        while self.review_rows.count() > 1:
            item = self.review_rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        for index, answer in enumerate(self._answers()):
            block = QWidget()
            block_lay = QVBoxLayout(block)
            block_lay.setContentsMargins(0, 0, 0, 0)
            block_lay.setSpacing(2)

            key = QLabel(f"{index + 1}. {answer['question']}")
            key.setObjectName("FieldLabel")
            block_lay.addWidget(key)

            value = QLabel(answer["answer"])
            value.setWordWrap(True)
            block_lay.addWidget(value)

            self.review_rows.insertWidget(index, block)

        self.lbl_review_status.hide()
        self.btn_advanced.setEnabled(True)
        self.btn_generate_review.setEnabled(True)
        self._show_state(REVIEW)

    # ---------------------------------------------------------------- 高级表格
    def _load_form(self, fields: dict) -> None:
        self._fields = dict(fields)
        for item in FIELDS:
            editor = self._form_editors[item["key"]]
            value = str(fields.get(item["key"]) or "")
            if isinstance(editor, QPlainTextEdit):
                editor.setPlainText(value)
            else:
                editor.setText(value)

    def _collect_form(self) -> None:
        for item in FIELDS:
            editor = self._form_editors[item["key"]]
            if isinstance(editor, QPlainTextEdit):
                self._fields[item["key"]] = editor.toPlainText().strip()
            else:
                self._fields[item["key"]] = editor.text().strip()

    def _start_advanced(self) -> None:
        self._stage = "theme"
        self._step_values = empty_values()
        self._mode_text = "工程批改"
        self._parts_enabled = False
        self._parts = [{"name": "", "score": "", "desc": ""}]
        self._part_index = 0
        self._form_back = MODE
        self._pending_sections = None
        self._editing_id = ""
        self.lbl_step_status.hide()
        self._show_state(STEP)
        self._render_step()

    def _leave_form(self) -> None:
        if self._form_back == REVIEW:
            self._show_state(REVIEW)
        else:
            self._show_state(MODE)

    def _set_form_busy(self, busy: bool, message: str = "") -> None:
        self.btn_generate_form.setEnabled(not busy)
        self.btn_form_prev.setEnabled(not busy)
        for editor in self._form_editors.values():
            editor.setEnabled(not busy)
        if message:
            self.lbl_form_status.setText(message)
            self.lbl_form_status.show()

    def _open_advanced_from_review(self) -> None:
        if not self._ensure_api():
            return
        self._form_back = REVIEW
        self.lbl_form_chip.setText("高级设置")
        self.btn_advanced.setEnabled(False)
        self.btn_generate_review.setEnabled(False)
        self.lbl_review_status.setText("正在按问答填写表格…")
        self.lbl_review_status.show()
        worker = TemplateBuildWorker(self._api, self._answers(), "fields", parent=self)
        worker.succeeded.connect(self._on_fields_filled)
        worker.failed.connect(self._on_fill_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_fields_filled(self, fields: dict) -> None:
        self.btn_advanced.setEnabled(True)
        self.btn_generate_review.setEnabled(True)
        self.lbl_review_status.hide()
        self._load_form(fields)
        self.lbl_form_status.hide()
        self.btn_generate_form.setEnabled(True)
        self.btn_form_prev.setEnabled(True)
        for editor in self._form_editors.values():
            editor.setEnabled(True)
        self._show_state(FORM)

    def _on_fill_failed(self, message: str) -> None:
        self.btn_advanced.setEnabled(True)
        self.btn_generate_review.setEnabled(True)
        self.lbl_review_status.setText(f"填写表格失败：{message}")
        self.lbl_review_status.show()

    def _generate_from_review(self) -> None:
        if not self._ensure_api():
            return
        self._form_back = REVIEW
        self._collect_prefilled_from_answers()

    def _collect_prefilled_from_answers(self) -> None:
        """没有打开过高级设置时，也先让 API 把问答填成表格再生成。"""
        self.btn_advanced.setEnabled(False)
        self.btn_generate_review.setEnabled(False)
        self.lbl_review_status.setText("正在整理问答并生成模板…")
        self.lbl_review_status.show()
        worker = TemplateBuildWorker(self._api, self._answers(), "fields", parent=self)
        worker.succeeded.connect(self._on_prefill_for_generate)
        worker.failed.connect(self._on_fill_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_prefill_for_generate(self, fields: dict) -> None:
        self._fields = dict(fields)
        self._build_from_fields()

    def _generate_from_form(self) -> None:
        if not self._ensure_api():
            return
        self._collect_form()
        if not any(value.strip() for value in self._fields.values()):
            self.lbl_form_status.setText("表格还是空的，至少填写模板名称与评分维度。")
            self.lbl_form_status.show()
            return
        self._build_from_fields()

    def _build_from_fields(self) -> None:
        if self._api is None:
            return
        self._pending_sections = None
        self._preview_back = FORM
        self._set_form_busy(True, "正在生成模板…")
        self.btn_generate_review.setEnabled(False)
        self.lbl_review_status.setText("正在生成模板…")
        self.lbl_review_status.show()
        worker = TemplateBuildWorker(
            self._api,
            {"fields": dict(self._fields)},
            "template",
            parent=self,
        )
        worker.succeeded.connect(self._on_template_built)
        worker.failed.connect(self._on_build_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_build_failed(self, message: str) -> None:
        self._set_form_busy(False)
        self._set_step_busy(False)
        self.btn_generate_review.setEnabled(True)
        self.lbl_review_status.setText(f"生成失败：{message}")
        self.lbl_review_status.show()
        self.lbl_form_status.setText(f"生成失败：{message}")
        self.lbl_form_status.show()
        self.lbl_step_status.setText(f"生成失败：{message}")
        self.lbl_step_status.show()

    def _on_template_built(self, data: dict) -> None:
        self._set_form_busy(False)
        self._set_step_busy(False)
        self.btn_generate_review.setEnabled(True)
        self.lbl_review_status.hide()
        self.lbl_form_status.hide()
        self.lbl_step_status.hide()

        data = dict(data)
        data["source"] = "quick" if self._form_back == REVIEW else "advanced"
        if self._form_back == REVIEW:
            data["answers"] = self._answers()
        if self._pending_sections:
            data["sections"] = self._pending_sections
            data["step_values"] = dict(self._step_values)
            data["parts"] = [dict(part) for part in self._parts]

        if self._editing_id:
            previous = self.store.load(self._editing_id)
            data["id"] = self._editing_id
            data["updated_at"] = time.strftime("%Y-%m-%d %H:%M")
            if previous:
                data["created_at"] = previous.get("created_at") or time.strftime("%Y-%m-%d %H:%M")
                if previous.get("source"):
                    data["source"] = previous["source"]
                if previous.get("answers"):
                    data["answers"] = previous["answers"]

        self._template = data
        self._preview_pixmap = None
        self._start_preview_build()

    def _start_preview_build(self) -> None:
        """让 API 按模板写一份 H5 报告单，再渲染成预览图。"""
        self.btn_save.setEnabled(False)
        self.btn_save.setText("保存模板")
        self.preview_label.setPixmap(QPixmap())
        self.preview_label.setText("API 正在按模板写一份示例报告单…")
        self.lbl_preview_status.setText("正在生成 H5 预览…")
        self.lbl_preview_status.show()
        self._show_state(PREVIEW)

        if self._api is None or self._template is None:
            self._on_preview_failed("API 未配置")
            return
        worker = TemplateBuildWorker(self._api, dict(self._template), "preview", parent=self)
        worker.succeeded.connect(self._on_preview_html)
        worker.failed.connect(self._on_preview_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_preview_html(self, data: dict) -> None:
        html_text = str((data or {}).get("html") or "").strip()
        if not html_text:
            self._on_preview_failed("模型返回的 HTML 为空")
            return
        if self._template is not None:
            self._template["preview_html"] = html_text
        self.preview_label.setText("正在渲染预览…")
        QApplication.processEvents()
        pixmap = render_html_preview(html_text)
        if pixmap is None:
            self._on_preview_failed("H5 渲染失败")
            return
        self._apply_preview(pixmap, "")

    def _on_preview_failed(self, message: str) -> None:
        """H5 生成/渲染失败时退回本地版式，保证仍可预览与保存。"""
        pixmap = render_template_preview(self._template or {})
        self._apply_preview(pixmap, f"已用本地版式生成预览（{message}）")

    def _apply_preview(self, pixmap: QPixmap, note: str) -> None:
        self._preview_pixmap = pixmap
        self.preview_label.setText("")
        target = 700 if pixmap.width() > 700 else pixmap.width()
        self.preview_label.setPixmap(
            pixmap.scaledToWidth(target, Qt.TransformationMode.SmoothTransformation)
        )
        self.btn_save.setEnabled(True)
        if note:
            self.lbl_preview_status.setText(note)
            self.lbl_preview_status.show()
        else:
            self.lbl_preview_status.hide()

    def _save_template(self) -> None:
        if self._template is None or self._preview_pixmap is None:
            return
        updated = bool(self._editing_id)
        saved = self.store.save(self._template, self._preview_pixmap)
        self._template = saved
        self._editing_id = ""
        self.btn_save.setEnabled(False)
        self.btn_save.setText("已保存")
        prefix = "已更新" if updated else "已保存到「管理模板」"
        self.lbl_preview_status.setText(f"{prefix}：{saved.get('name')}")
        self.lbl_preview_status.show()
        show_toast(self.window(), f"{prefix}：{saved.get('name')}")

    # ---------------------------------------------------------------- 高级创建
    # ---------------------------------------------------------------- 分步创建
    def _clear_step_fields(self) -> None:
        while self.step_fields.count() > 1:
            item = self.step_fields.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._step_editors = {}

    def _add_step_field(self, item: dict, value: str) -> None:
        block = QWidget()
        block_lay = QVBoxLayout(block)
        block_lay.setContentsMargins(0, 0, 0, 0)
        block_lay.setSpacing(3)

        label = QLabel(item["label"])
        label.setObjectName("FieldLabel")
        block_lay.addWidget(label)

        hint = QLabel(item["hint"])
        hint.setObjectName("Caption")
        hint.setWordWrap(True)
        block_lay.addWidget(hint)

        if item.get("multiline"):
            editor = QPlainTextEdit()
            editor.setFixedHeight(64)
            editor.setPlainText(value)
        else:
            editor = QLineEdit()
            editor.setText(value)
        self._step_editors[item["key"]] = editor
        block_lay.addWidget(editor)

        self.step_fields.insertWidget(self.step_fields.count() - 1, block)

    def _add_mode_row(self) -> None:
        block = QWidget()
        block_lay = QVBoxLayout(block)
        block_lay.setContentsMargins(0, 0, 0, 0)
        block_lay.setSpacing(3)

        label = QLabel("模板类型")
        label.setObjectName("FieldLabel")
        block_lay.addWidget(label)

        combo = QComboBox()
        combo.addItems(["工程批改", "教学批改"])
        combo.setCurrentText(self._mode_text)
        combo.currentTextChanged.connect(self._on_mode_text_changed)
        block_lay.addWidget(combo)

        self.step_fields.insertWidget(self.step_fields.count() - 1, block)

    def _on_mode_text_changed(self, text: str) -> None:
        self._mode_text = text

    def _step_of(self, key: str) -> dict:
        for step in STEPS:
            if step["key"] == key:
                return step
        return STEPS[0]

    def _render_step(self) -> None:
        self._clear_step_fields()
        self.lbl_step_status.hide()
        stage = self._stage

        if stage in ("theme", "profile", "score"):
            step = self._step_of(stage)
            self.lbl_step_no.setText(f"第 {STEPS.index(step) + 1} 步")
            self.lbl_step_title.setText(step["title"])
            self.lbl_step_hint.setText(step["hint"])
            if stage == "theme":
                self._add_mode_row()
            for item in step["fields"]:
                self._add_step_field(item, self._step_values.get(item["key"], ""))
        elif stage == "parts_question":
            self.lbl_step_no.setText("第 4 步")
            self.lbl_step_title.setText("需要添加部分评分吗？")
            self.lbl_step_hint.setText("按「开始设置」逐个添加评分项；不需要就直接「跳过」。")
            note = QLabel("例如：功能 40 分 / 实用性 40 分 / UI 20 分，报告里会分项展示。")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            self.step_fields.insertWidget(0, note)
        elif stage == "parts":
            self.lbl_step_no.setText(f"第 5 步 · 第 {self._part_index + 1} 部分")
            self.lbl_step_title.setText(f"第 {self._part_index + 1} 部分")
            self.lbl_step_hint.setText("填评分项、分值与评分要求；「下一问」继续加下一部分。")
            part = self._parts[self._part_index]
            for item in PART_FIELDS:
                self._add_step_field(item, str(part.get(item["key"], "")))
        elif stage == "comment":
            self.lbl_step_no.setText("第 6 步")
            self.lbl_step_title.setText(COMMENT_STEP["title"])
            self.lbl_step_hint.setText(COMMENT_STEP["hint"])
            for item in COMMENT_STEP["fields"]:
                self._add_step_field(item, self._step_values.get(item["key"], ""))
        else:
            self._render_confirm()

        if stage == "parts_question":
            self.btn_step_next.setText("开始设置")
            self.btn_step_skip.setText("跳过")
            self.btn_step_skip.show()
        elif stage == "parts":
            self.btn_step_next.setText("下一问")
            self.btn_step_skip.setText("结束")
            self.btn_step_skip.show()
        elif stage == "confirm":
            self.btn_step_next.setText("开始生成")
            self.btn_step_skip.hide()
        else:
            self.btn_step_next.setText("下一问")
            self.btn_step_skip.setText("跳过")
            self.btn_step_skip.show()

        self._fit_step_scroll()

    def _fit_step_scroll(self) -> None:
        """按当前步骤内容调整滚动区高度，短步骤不留大片空白。"""
        total = 0
        for index in range(self.step_fields.count()):
            item = self.step_fields.itemAt(index)
            widget = item.widget()
            if widget is not None:
                total += widget.sizeHint().height() + self.step_fields.spacing()
        self.step_scroll.setFixedHeight(max(140, min(360, total + 10)))

    def _render_confirm(self) -> None:
        self.lbl_step_no.setText("确认")
        self.lbl_step_title.setText("确认一遍，您的选项")
        self.lbl_step_hint.setText("确认无误就生成模板；需要修改可以点「上一问」返回。")

        for section in build_sections(self._step_values, self._parts, self._mode_text):
            block = QWidget()
            block_lay = QVBoxLayout(block)
            block_lay.setContentsMargins(0, 0, 0, 0)
            block_lay.setSpacing(3)

            title = QLabel(section["title"])
            title.setObjectName("FieldLabel")
            block_lay.addWidget(title)

            for entry in section["items"]:
                line = QLabel(f"{entry['label']}：{entry['value']}")
                line.setWordWrap(True)
                block_lay.addWidget(line)

            self.step_fields.insertWidget(self.step_fields.count() - 1, block)

    def _collect_step_values(self) -> None:
        if self._stage in ("theme", "profile", "score", "comment"):
            for key, editor in self._step_editors.items():
                if isinstance(editor, QPlainTextEdit):
                    self._step_values[key] = editor.toPlainText().strip()
                elif isinstance(editor, QLineEdit):
                    self._step_values[key] = editor.text().strip()
        elif self._stage == "parts":
            part = self._parts[self._part_index]
            for key, editor in self._step_editors.items():
                if isinstance(editor, QPlainTextEdit):
                    part[key] = editor.toPlainText().strip()
                elif isinstance(editor, QLineEdit):
                    part[key] = editor.text().strip()

    def _step_advance(self) -> None:
        order = ["theme", "profile", "score", "parts_question"]
        if self._stage in order:
            index = order.index(self._stage)
            self._stage = order[index + 1] if index < len(order) - 1 else "parts_question"
        elif self._stage == "comment":
            self._stage = "confirm"

    def _step_prev(self) -> None:
        self._collect_step_values()
        stage = self._stage
        if stage == "theme":
            self._show_state(MODE)
            return
        if stage == "profile":
            self._stage = "theme"
        elif stage == "score":
            self._stage = "profile"
        elif stage == "parts_question":
            self._stage = "score"
        elif stage == "parts":
            if self._part_index > 0:
                self._part_index -= 1
            else:
                self._stage = "parts_question"
        elif stage == "comment":
            if self._parts_enabled:
                self._stage = "parts"
                self._part_index = len(self._parts) - 1
            else:
                self._stage = "score"
        elif stage == "confirm":
            self._stage = "comment"
        self._render_step()

    def _step_skip(self) -> None:
        self._collect_step_values()
        stage = self._stage
        if stage == "parts_question":
            self._parts_enabled = False
            self._stage = "comment"
        elif stage == "parts":
            kept = [
                part for part in self._parts
                if any(str(value).strip() for value in part.values())
            ]
            self._parts = kept or [{"name": "", "score": "", "desc": ""}]
            self._stage = "comment"
        else:
            self._step_advance()
        self._render_step()

    def _step_next(self) -> None:
        self._collect_step_values()
        stage = self._stage
        if stage == "parts_question":
            self._parts_enabled = True
            if not any(
                any(str(value).strip() for value in part.values())
                for part in self._parts
            ):
                self._parts = [{"name": "", "score": "", "desc": ""}]
            self._part_index = 0
            self._stage = "parts"
        elif stage == "parts":
            if self._part_index + 1 >= len(self._parts):
                self._parts.append({"name": "", "score": "", "desc": ""})
            self._part_index += 1
        elif stage == "confirm":
            self._generate_from_steps()
            return
        else:
            self._step_advance()
        self._render_step()

    def _set_step_busy(self, busy: bool, message: str = "") -> None:
        for name in ("btn_step_prev", "btn_step_skip", "btn_step_next"):
            getattr(self, name).setEnabled(not busy)
        for editor in self._step_editors.values():
            editor.setEnabled(not busy)
        if message:
            self.lbl_step_status.setText(message)
            self.lbl_step_status.show()

    def _generate_from_steps(self) -> None:
        if not self._ensure_api():
            return
        self._collect_step_values()
        has_values = any(value.strip() for value in self._step_values.values())
        has_parts = any(
            any(str(value).strip() for value in part.values()) for part in self._parts
        )
        if not has_values and not has_parts:
            self.lbl_step_status.setText("还没有填写内容，至少写一下主题或评分项。")
            self.lbl_step_status.show()
            return

        self._pending_sections = build_sections(self._step_values, self._parts, self._mode_text)
        self._preview_back = STEP
        self._set_step_busy(True, "正在生成模板…")
        payload = {
            "fields": {
                "mode": self._mode_text,
                "subject": self._step_values.get("subject", ""),
            },
            "sections_text": section_text(self._step_values, self._parts, self._mode_text),
        }
        worker = TemplateBuildWorker(self._api, payload, "template", parent=self)
        worker.succeeded.connect(self._on_template_built)
        worker.failed.connect(self._on_build_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _open_manager(self) -> None:
        dialog = TemplateManagerDialog(self.store, self.config, self)
        dialog.edit_requested.connect(self._edit_template)
        dialog.exec()

    def _edit_template(self, template: dict) -> None:
        """从管理模板点「编辑」：按模板来源回到分步流程或大表格。"""
        self._editing_id = str(template.get("id") or "")
        saved_steps = template.get("step_values")
        if isinstance(saved_steps, dict):
            self._step_values = empty_values()
            self._step_values.update(
                {key: str(value) for key, value in saved_steps.items()}
            )
            raw_parts = template.get("parts") or []
            self._parts = [
                {
                    "name": str(part.get("name") or ""),
                    "score": str(part.get("score") or ""),
                    "desc": str(part.get("desc") or ""),
                }
                for part in raw_parts
                if isinstance(part, dict)
            ] or [{"name": "", "score": "", "desc": ""}]
            self._parts_enabled = bool(raw_parts)
            self._part_index = 0
            self._mode_text = mode_label(str(template.get("mode") or ""))
            self._stage = "theme"
            self._form_back = MODE
            self._pending_sections = None
            self.lbl_step_status.hide()
            self._show_state(STEP)
            self._render_step()
            return

        self._pending_sections = None
        self._form_back = MODE
        self.lbl_form_chip.setText("编辑模板")
        self.lbl_form_status.hide()
        fields = empty_fields()
        fields.update(
            {
                key: str(value)
                for key, value in (template.get("fields") or {}).items()
                if key in fields
            }
        )
        self._load_form(fields)
        self._show_state(FORM)
