"""批改结果窗口：逐个查看学生详情，按需导出 Excel 与 PNG 报告单。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEventLoop, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import grade_publish, grading_chat, risk_service
from .excel_service import write_class_summary, write_score_sheet
from .grading_chat import GradingChatError
from .grading_chat_panel import GradingChatPanel
from .report_renderer import render_report, render_teaching_report
from .risk_badge import RiskBadge
from .risk_dialog import RiskDetailDialog
from .submit_server import submit_server
from .transitions import AnimatedDialog

REPORT_KEYS = (
    ("project_overview", "项目概述"),
    ("project_background", "背景与目标"),
    ("feature_modules", "功能模块"),
    ("tech_architecture", "技术架构"),
    ("core_implementation", "关键实现"),
    ("code_quality", "代码质量"),
    ("build_deploy", "构建与运行"),
    ("testing_quality", "测试与稳定性"),
    ("security_quality", "安全与健壮性"),
    ("innovation", "难点与创新"),
    ("utility_highlights", "实用性亮点"),
    ("utility_improvements", "实用性改进点"),
    ("ui_appearance", "外观描述"),
    ("ui_evaluation", "UI 评价"),
    ("summary_outlook", "总结与展望"),
)


class GradingResultDialog(AnimatedDialog):
    def __init__(
        self,
        result: dict,
        context: dict | None = None,
        parent=None,
        *,
        open_chat: bool = False,
    ) -> None:
        super().__init__(parent)
        self.result = dict(result or {})
        self.context = dict(context or {})
        self.records = [
            item for item in (self.result.get("results") or []) if isinstance(item, dict)
        ]
        self.targets = [
            item for item in (self.result.get("report_targets") or []) if isinstance(item, dict)
        ]
        self.exported: dict = {}
        self.chat_session = None
        self.chat_panel = None
        self.chat_error = ""
        self.current_workspace = str(
            self.context.get("current_workspace") or self.result.get("workspace") or ""
        )
        self._guard_ack: tuple | None = None
        workspace = str(self.result.get("workspace") or "")
        result_path = str(self.result.get("results_path") or "")
        if workspace:
            try:
                self.chat_session = grading_chat.create_from_result(
                    result_path=result_path,
                    workspace=workspace,
                    result=self.result,
                    mode=str(self.context.get("mode") or "engineering"),
                    materials=grading_chat.materials_from_context(self.context),
                    persist=False,
                )
                self.result.setdefault("session_id", self.chat_session.session_id)
                if self.chat_session.revision > 0:
                    latest = Path(self.chat_session.latest_result_path or "")
                    if latest.is_file():
                        try:
                            data = json.loads(latest.read_text(encoding="utf-8"))
                        except Exception:
                            data = None
                        if isinstance(data, dict) and data.get("results"):
                            old_targets = self.targets
                            self.result = data
                            self.result.setdefault("results_path", str(latest))
                            self.records = [
                                item
                                for item in (self.result.get("results") or [])
                                if isinstance(item, dict)
                            ]
                            loaded_targets = [
                                item
                                for item in (self.result.get("report_targets") or [])
                                if isinstance(item, dict)
                            ]
                            self.targets = loaded_targets or old_targets
                            by_key = {
                                str(item.get("key") or ""): item for item in self.records
                            }
                            for target in self.targets:
                                record = target.get("record")
                                if isinstance(record, dict):
                                    updated = by_key.get(str(record.get("key") or ""))
                                    if updated is not None:
                                        target["record"] = updated
                            self.result["report_targets"] = self.targets
            except GradingChatError as exc:
                self.chat_error = str(exc)
        self.setWindowTitle("批改结果")
        self.resize(1180, 800)
        self.setMinimumSize(980, 680)
        self._build_ui()
        self._fill_table()
        self._refresh_stats()
        self._update_open_buttons()
        self._refresh_publish_state()
        if self.chat_session is not None and self.chat_session.status == "completed":
            self.btn_finish.setText("已结束")
            self.btn_finish.setEnabled(False)
        if open_chat and self.chat_panel is not None:
            self.inspector_tabs.setCurrentIndex(1)
        QTimer.singleShot(0, self._check_workspace_guard)

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self._body)
        root.setContentsMargins(22, 20, 22, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("批改结果")
        title.setObjectName("PageTitle")
        titles.addWidget(title)
        sub = QLabel(str(self.result.get("workspace", "")))
        sub.setObjectName("Caption")
        sub.setWordWrap(True)
        titles.addWidget(sub)
        header.addLayout(titles, 1)
        self.btn_ai = QPushButton("AI 复核")
        self.btn_ai.setObjectName("Ghost")
        self.btn_ai.clicked.connect(lambda: self.inspector_tabs.setCurrentIndex(1))
        header.addWidget(self.btn_ai)
        self.btn_finish = QPushButton("结束批改")
        self.btn_finish.setObjectName("Ghost")
        self.btn_finish.clicked.connect(self._finish_review)
        header.addWidget(self.btn_finish)
        self.btn_publish = QPushButton("发布成绩")
        self.btn_publish.setObjectName("Primary")
        self.btn_publish.clicked.connect(self._publish_grades)
        header.addWidget(self.btn_publish)
        root.addLayout(header)

        self.prompt_bar = QFrame()
        self.prompt_bar.setObjectName("CompletionBar")
        self.prompt_bar.setFixedHeight(52)
        prompt_lay = QHBoxLayout(self.prompt_bar)
        prompt_lay.setContentsMargins(14, 0, 10, 0)
        prompt_lay.setSpacing(8)
        prompt_text = QLabel("批改已完成。需要补充说明、修改评分或提出建议吗？")
        prompt_text.setObjectName("InfoText")
        prompt_text.setWordWrap(True)
        prompt_lay.addWidget(prompt_text, 1)
        self.btn_prompt_material = QPushButton("补充材料")
        self.btn_prompt_material.setObjectName("Ghost")
        self.btn_prompt_material.clicked.connect(self._prompt_material)
        prompt_lay.addWidget(self.btn_prompt_material)
        self.btn_prompt_ai = QPushButton("让 AI 调整")
        self.btn_prompt_ai.setObjectName("Primary")
        self.btn_prompt_ai.clicked.connect(self._prompt_ai)
        prompt_lay.addWidget(self.btn_prompt_ai)
        self.btn_prompt_skip = QPushButton("先看结果")
        self.btn_prompt_skip.setObjectName("Ghost")
        self.btn_prompt_skip.clicked.connect(self._dismiss_prompt)
        prompt_lay.addWidget(self.btn_prompt_skip)
        close_prompt = QPushButton("×")
        close_prompt.setObjectName("BubbleAction")
        close_prompt.setFixedWidth(24)
        close_prompt.clicked.connect(self._dismiss_prompt)
        prompt_lay.addWidget(close_prompt)
        self.prompt_bar.setVisible(bool(self.context.get("show_completion_prompt")))
        root.addWidget(self.prompt_bar)

        self.guard_banner = QFrame()
        self.guard_banner.setObjectName("PreviewWarn")
        guard_lay = QHBoxLayout(self.guard_banner)
        guard_lay.setContentsMargins(12, 8, 10, 8)
        guard_lay.setSpacing(8)
        self.guard_label = QLabel("")
        self.guard_label.setObjectName("Muted")
        self.guard_label.setWordWrap(True)
        guard_lay.addWidget(self.guard_label, 1)
        self.btn_guard_regrade = QPushButton("按当前目录重新批改")
        self.btn_guard_regrade.setObjectName("Ghost")
        self.btn_guard_regrade.clicked.connect(self._guard_regrade)
        guard_lay.addWidget(self.btn_guard_regrade)
        self.btn_guard_continue = QPushButton("继续用原快照")
        self.btn_guard_continue.setObjectName("Primary")
        self.btn_guard_continue.clicked.connect(self._guard_continue)
        guard_lay.addWidget(self.btn_guard_continue)
        self.guard_banner.hide()
        root.addWidget(self.guard_banner)

        stats = QHBoxLayout()
        stats.setSpacing(10)
        scores = [r.get("score") for r in self.records if r.get("score") is not None]
        average = self.result.get("average")
        if average is None and scores:
            average = round(sum(float(s) for s in scores) / len(scores), 1)
        passed = sum(1 for s in scores if float(s) >= 60)
        flagged = sum(
            1
            for r in self.records
            if risk_service.level_for_record(r) != "normal"
        )
        cards = (
            ("份数", str(len(self.records))),
            ("平均分", _fmt(average)),
            ("最高分", _fmt(max(scores)) if scores else "—"),
            ("及格率", f"{round(passed / len(scores) * 100)}%" if scores else "—"),
            ("需关注", str(flagged)),
        )
        self.stat_values: dict[str, QLabel] = {}
        for label, value in cards:
            card, value_label = self._stat_card(label, value)
            self.stat_values[label] = value_label
            stats.addWidget(card, 1)
        root.addLayout(stats)

        risk_row = QHBoxLayout()
        risk_row.setSpacing(6)
        risk_title = QLabel("风险状态")
        risk_title.setObjectName("Muted")
        risk_row.addWidget(risk_title)
        self.risk_chip_box = QWidget()
        self.risk_chip_layout = QHBoxLayout(self.risk_chip_box)
        self.risk_chip_layout.setContentsMargins(0, 0, 0, 0)
        self.risk_chip_layout.setSpacing(6)
        risk_row.addWidget(self.risk_chip_box)
        risk_row.addStretch(1)
        root.addLayout(risk_row)
        self.lbl_ai_review = QLabel("")
        self.lbl_ai_review.setObjectName("Caption")
        self.lbl_ai_review.setWordWrap(True)
        root.addWidget(self.lbl_ai_review)

        dist_row = QHBoxLayout()
        dist_row.setSpacing(8)
        dist_title = QLabel("分数分布")
        dist_title.setObjectName("Muted")
        dist_row.addWidget(dist_title)
        self.dist_bars: dict[str, tuple[QProgressBar, QLabel]] = {}
        for label in ("0–59", "60–69", "70–79", "80–89", "90–100"):
            column = QVBoxLayout()
            column.setSpacing(1)
            bar = QProgressBar()
            bar.setObjectName("ScoreDistBar")
            bar.setFixedHeight(6)
            bar.setTextVisible(False)
            bar.setRange(0, 1)
            count = QLabel("0")
            count.setObjectName("Caption")
            count.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tier = QLabel(label)
            tier.setObjectName("Caption")
            tier.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tier.setToolTip(f"{label} 分")
            column.addWidget(bar)
            column.addWidget(count)
            column.addWidget(tier)
            self.dist_bars[label] = (bar, count)
            container = QWidget()
            container.setLayout(column)
            dist_row.addWidget(container, 1)
        root.addLayout(dist_row)

        body = QHBoxLayout()
        body.setSpacing(14)

        table_card = QFrame()
        table_card.setObjectName("Card")
        table_lay = QVBoxLayout(table_card)
        table_lay.setContentsMargins(12, 12, 12, 12)
        table_lay.setSpacing(6)
        table_title = QLabel("学生明细")
        table_title.setObjectName("ItemTitle")
        table_lay.addWidget(table_title)
        self.table = QTableWidget(0, 6)
        self.table.setObjectName("ResultTable")
        self.table.setHorizontalHeaderLabels(["姓名", "学号", "班级", "分数", "等级", "状态"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3, 4, 5):
            self.table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self.table.itemSelectionChanged.connect(self._show_detail)
        table_lay.addWidget(self.table, 1)
        body.addWidget(table_card, 3)

        detail_card = QFrame()
        detail_card.setObjectName("Card")
        detail_lay = QVBoxLayout(detail_card)
        detail_lay.setContentsMargins(16, 14, 16, 14)
        detail_lay.setSpacing(6)
        self.lbl_name = QLabel("选择一名学生")
        self.lbl_name.setObjectName("ItemTitle")
        detail_lay.addWidget(self.lbl_name)
        self.lbl_meta = QLabel("")
        self.lbl_meta.setObjectName("Caption")
        self.lbl_meta.setWordWrap(True)
        detail_lay.addWidget(self.lbl_meta)
        self.lbl_score = QLabel("")
        self.lbl_score.setObjectName("SectionTitle")
        detail_lay.addWidget(self.lbl_score)
        self.btn_risk = QPushButton("查看风险依据")
        self.btn_risk.setObjectName("Ghost")
        self.btn_risk.setVisible(False)
        self.btn_risk.clicked.connect(self._open_selected_risk)
        detail_lay.addWidget(self.btn_risk)
        self.detail = QPlainTextEdit()
        self.detail.setObjectName("PreviewAnalysis")
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("这里显示该学生的评语、分项得分与报告要点")
        detail_lay.addWidget(self.detail, 1)

        self.inspector_tabs = QTabWidget()
        self.inspector_tabs.setObjectName("InspectorTabs")
        self.inspector_tabs.setDocumentMode(True)
        self.inspector_tabs.setMinimumWidth(360)
        self.inspector_tabs.setMaximumWidth(400)
        self.inspector_tabs.addTab(detail_card, "详情")
        if self.chat_session is not None:
            self.chat_panel = GradingChatPanel(
                self.chat_session,
                self.records,
                api=self.context.get("api"),
                inherited=bool(self.chat_session.messages),
                parent=self.inspector_tabs,
            )
            self.chat_panel.revision_applied.connect(self._on_revision_applied)
            self.inspector_tabs.addTab(self.chat_panel, "AI 复核")
        else:
            placeholder = QFrame()
            placeholder.setObjectName("Card")
            placeholder_lay = QVBoxLayout(placeholder)
            placeholder_lay.setContentsMargins(14, 14, 14, 14)
            message = QLabel(self.chat_error or "当前结果缺少工作区，无法开始 AI 复核。")
            message.setObjectName("Muted")
            message.setWordWrap(True)
            placeholder_lay.addWidget(message)
            placeholder_lay.addStretch(1)
            self.inspector_tabs.addTab(placeholder, "AI 复核")
            self.btn_ai.setEnabled(False)
        self.inspector_tabs.currentChanged.connect(
            lambda _index: self._check_workspace_guard()
        )
        body.addWidget(self.inspector_tabs, 2)

        root.addLayout(body, 1)

        export_box = QFrame()
        export_box.setObjectName("PreviewPanel")
        export_lay = QVBoxLayout(export_box)
        export_lay.setContentsMargins(14, 10, 14, 10)
        export_lay.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(14)
        title = QLabel("导出选项")
        title.setObjectName("ItemTitle")
        row.addWidget(title)
        defaults = self.context.get("export_defaults") or {}
        self.chk_sheet = QCheckBox("成绩单 Excel")
        self.chk_sheet.setChecked(bool(defaults.get("sheet", True)))
        row.addWidget(self.chk_sheet)
        self.chk_summary = QCheckBox("全班总成绩单")
        self.chk_summary.setChecked(bool(defaults.get("summary", True)))
        row.addWidget(self.chk_summary)
        self.chk_report = QCheckBox("PNG 报告单")
        self.chk_report.setChecked(bool(defaults.get("report", True)))
        row.addWidget(self.chk_report)
        self.cmb_scope = QComboBox()
        self.cmb_scope.addItems(["全部学生", "仅当前选中"])
        self.cmb_scope.setEnabled(self.chk_report.isChecked())
        self.chk_report.toggled.connect(self.cmb_scope.setEnabled)
        row.addWidget(self.cmb_scope)
        row.addStretch(1)
        self.btn_export = QPushButton("导出")
        self.btn_export.setObjectName("Primary")
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.clicked.connect(self._export)
        row.addWidget(self.btn_export)
        export_lay.addLayout(row)

        tips = QLabel(
            "导出前可以先核对学生明细；不勾选的内容不会生成文件。PNG 报告会写入各学生提交目录。"
        )
        tips.setObjectName("Caption")
        tips.setWordWrap(True)
        export_lay.addWidget(tips)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.lbl_export_status = QLabel("尚未导出")
        self.lbl_export_status.setObjectName("Muted")
        self.lbl_export_status.setWordWrap(True)
        status_row.addWidget(self.lbl_export_status, 1)
        self.export_progress = QProgressBar()
        self.export_progress.setTextVisible(False)
        self.export_progress.setFixedWidth(140)
        self.export_progress.hide()
        status_row.addWidget(self.export_progress)
        export_lay.addLayout(status_row)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.btn_open_sheet = QPushButton("打开成绩单")
        self.btn_open_sheet.setObjectName("Ghost")
        self.btn_open_sheet.clicked.connect(lambda: self._open("sheet_path"))
        actions.addWidget(self.btn_open_sheet)
        self.btn_open_summary = QPushButton("打开总成绩单")
        self.btn_open_summary.setObjectName("Ghost")
        self.btn_open_summary.clicked.connect(lambda: self._open("summary_path"))
        actions.addWidget(self.btn_open_summary)
        self.btn_open_ws = QPushButton("打开工作区")
        self.btn_open_ws.setObjectName("Ghost")
        self.btn_open_ws.clicked.connect(
            lambda: self._open_path(str(self.result.get("workspace", "")))
        )
        actions.addWidget(self.btn_open_ws)
        if self.result.get("results_path"):
            btn_results = QPushButton("打开结果 JSON")
            btn_results.setObjectName("Ghost")
            btn_results.clicked.connect(lambda: self._open_path(str(self.result["results_path"])))
            actions.addWidget(btn_results)
        actions.addStretch(1)
        btn_close = QPushButton("关闭")
        btn_close.setObjectName("Ghost")
        btn_close.clicked.connect(self.accept)
        actions.addWidget(btn_close)
        export_lay.addLayout(actions)
        root.addWidget(export_box)

    def _stat_card(self, label: str, value: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("PreviewStat")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 8, 14, 9)
        lay.setSpacing(0)
        value_label = QLabel(value)
        value_label.setObjectName("PreviewStatValue")
        lay.addWidget(value_label)
        title = QLabel(label)
        title.setObjectName("PreviewStatTitle")
        lay.addWidget(title)
        return card, value_label

    def _refresh_stats(self) -> None:
        scores = [
            record.get("score")
            for record in self.records
            if record.get("score") is not None
        ]
        average = self.result.get("average")
        if average is None and scores:
            average = round(sum(float(score) for score in scores) / len(scores), 1)
        passed = sum(1 for score in scores if float(score) >= 60)
        flagged = sum(
            1
            for record in self.records
            if risk_service.level_for_record(record) != "normal"
        )
        values = {
            "份数": str(len(self.records)),
            "平均分": _fmt(average),
            "最高分": _fmt(max(scores)) if scores else "—",
            "及格率": f"{round(passed / len(scores) * 100)}%" if scores else "—",
            "需关注": str(flagged),
        }
        for label, value in values.items():
            widget = self.stat_values.get(label)
            if widget is not None:
                widget.setText(value)
        self._refresh_risk_chips()
        self._refresh_distribution()
        stats = self.result.get("risk_ai") if isinstance(self.result, dict) else None
        if not isinstance(stats, dict):
            stats = next(
                (
                    (record.get("risk") or {}).get("ai_stats")
                    for record in self.records
                    if isinstance(record.get("risk"), dict)
                    and isinstance((record.get("risk") or {}).get("ai_stats"), dict)
                ),
                None,
            )
        if isinstance(stats, dict) and stats:
            if stats.get("enabled"):
                text = (
                    f"AI 复核：调用 {int(stats.get('calls') or 0)} 次 · "
                    f"抽检 {int(stats.get('sampled') or 0)} 份"
                )
                if stats.get("failed"):
                    text += f" · 未完成 {int(stats.get('failed') or 0)} 次"
            else:
                text = "AI 复核：未启用"
            self.lbl_ai_review.setText(text)
            self.lbl_ai_review.show()
        else:
            self.lbl_ai_review.hide()

    def _refresh_risk_chips(self) -> None:
        while self.risk_chip_layout.count():
            item = self.risk_chip_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        counts = risk_service.risk_counts(self.records)
        for level in ("normal", "suspicious", "cheating", "attack", "similar", "failed"):
            count = int(counts.get(level, 0))
            if count <= 0:
                continue
            badge = RiskBadge(
                level,
                f"{risk_service.RISK_LABELS[level]} {count}",
            )
            badge.setToolTip(f"{risk_service.RISK_LABELS[level]}：{count} 人")
            self.risk_chip_layout.addWidget(badge)
        self.risk_chip_layout.addStretch(1)

    def _refresh_distribution(self) -> None:
        bins = {"0–59": 0, "60–69": 0, "70–79": 0, "80–89": 0, "90–100": 0}
        total = 0
        for record in self.records:
            score = record.get("score")
            if score is None:
                continue
            try:
                value = float(score)
            except (TypeError, ValueError):
                continue
            total += 1
            if value < 60:
                bins["0–59"] += 1
            elif value < 70:
                bins["60–69"] += 1
            elif value < 80:
                bins["70–79"] += 1
            elif value < 90:
                bins["80–89"] += 1
            else:
                bins["90–100"] += 1
        for label, (bar, count_label) in self.dist_bars.items():
            count = bins[label]
            bar.setRange(0, max(1, total))
            bar.setValue(count)
            count_label.setText(str(count))

    # ------------------------------------------------------------- 数据
    def _fill_table(self) -> None:
        self.table.setRowCount(len(self.records))
        for row, record in enumerate(self.records):
            risk = risk_service.risk_for_record(record)
            values = (
                str(record.get("name") or record.get("key") or ""),
                str(record.get("student_id") or ""),
                str(record.get("student_class") or ""),
                _fmt(record.get("score")),
                str(record.get("level") or ""),
                "",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in (3, 4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, record)
                    item.setToolTip(str(record.get("comment") or ""))
                if column == 3:
                    item.setForeground(QBrush(QColor(_score_color(record.get("score")))))
                if column == 5:
                    item.setSizeHint(QSize(104, 24))
                    titles = [
                        str(entry.get("title") or "")
                        for entry in (risk.get("items") or [])
                        if isinstance(entry, dict)
                    ]
                    item.setToolTip("；".join(titles) or risk_service.label_for_record(record))
                self.table.setItem(row, column, item)
                if column == 5:
                    wrapper = QWidget()
                    wrapper.setFixedHeight(24)
                    wrap_lay = QHBoxLayout(wrapper)
                    wrap_lay.setContentsMargins(6, 2, 6, 2)
                    wrap_lay.setSpacing(0)
                    badge = RiskBadge(
                        str(risk.get("level") or "normal"),
                        risk_service.badge_text(record),
                    )
                    badge.setToolTip("；".join(titles) if titles else risk_service.label_for_record(record))
                    badge.clicked.connect(
                        lambda _=False, r=record: self._open_risk(r)
                    )
                    wrap_lay.addWidget(badge)
                    wrap_lay.addStretch(1)
                    self.table.setCellWidget(row, 5, wrapper)
                    self.table.setRowHeight(row, 24)
        if self.records:
            self.table.selectRow(0)

    def _current_record(self) -> dict | None:
        row = self.table.currentRow()
        if 0 <= row < len(self.records):
            return self.records[row]
        return None

    def _show_detail(self) -> None:
        record = self._current_record()
        if record is None:
            self.lbl_name.setText("选择一名学生")
            self.lbl_meta.setText("")
            self.lbl_score.setText("")
            self.detail.setPlainText("")
            self.btn_risk.setVisible(False)
            return
        key = str(record.get("key") or "")
        if (
            self.chat_panel is not None
            and self.chat_panel.is_busy()
            and key
            and key != self.chat_panel.current_student_key()
        ):
            self.chat_panel.notify_busy_switch()
            locked_key = self.chat_panel.current_student_key()
            QTimer.singleShot(0, lambda: self._restore_table_selection(locked_key))
            return
        self.lbl_name.setText(str(record.get("name") or record.get("key") or "未命名"))
        meta = "　·　".join(
            part
            for part in (
                str(record.get("student_id") or ""),
                str(record.get("student_class") or ""),
                risk_service.label_for_record(record),
            )
            if part
        )
        self.lbl_meta.setText(meta)
        self.lbl_score.setText(
            f"{_fmt(record.get('score'))} 分"
            + (f"　·　等级 {record.get('level')}" if record.get("level") else "")
        )
        self.detail.setPlainText(_detail_text(record))
        risk = risk_service.risk_for_record(record)
        items = [item for item in (risk.get("items") or []) if isinstance(item, dict)]
        show_risk = str(risk.get("level") or "normal") != "normal" or any(
            item.get("source") != "ai" or item.get("status") == "failed"
            for item in items
        )
        self.btn_risk.setVisible(show_risk)
        self.btn_risk.setEnabled(show_risk)
        if self.chat_panel is not None:
            self.chat_panel.set_current_student(str(record.get("key") or ""))

    def _restore_table_selection(self, key: str) -> None:
        for row, record in enumerate(self.records):
            if str(record.get("key") or "") != str(key or ""):
                continue
            self.table.blockSignals(True)
            self.table.selectRow(row)
            self.table.blockSignals(False)
            self._show_detail()
            return

    def _open_ai_tab(self) -> None:
        if self.chat_panel is None:
            return
        self.inspector_tabs.setCurrentIndex(1)
        self._check_workspace_guard()

    def _prompt_material(self) -> None:
        self._dismiss_prompt()
        self._open_ai_tab()
        if self.chat_panel is not None:
            QTimer.singleShot(0, self.chat_panel.choose_attachment)

    def _prompt_ai(self) -> None:
        self._dismiss_prompt()
        self._open_ai_tab()
        if self.chat_panel is not None:
            self.chat_panel.prefill(
                "请检查本次批改，指出可调整项并给出修改建议。"
            )

    def _dismiss_prompt(self) -> None:
        self.prompt_bar.hide()
        self.context["show_completion_prompt"] = False

    def _result_revision(self) -> int:
        try:
            value = int(self.result.get("revision") or 0)
        except (TypeError, ValueError):
            value = 0
        if value:
            return value
        values = []
        for record in self.records:
            try:
                values.append(int(record.get("revision") or 0))
            except (TypeError, ValueError):
                continue
        return max(values, default=0)

    def _publish_workspace_path(self) -> str:
        if submit_server.running and submit_server.workspace:
            return str(submit_server.workspace)
        return str(self.current_workspace or self.result.get("workspace") or "")

    def _refresh_publish_state(self) -> None:
        workspace = self._publish_workspace_path()
        result_path = str(self.result.get("results_path") or "")
        status = grade_publish.publish_status(
            workspace,
            result_path,
            self._result_revision(),
        )
        if status == "published":
            self.btn_publish.setText("已发布 · 重新发布")
            self.btn_publish.setToolTip("本次结果已发布；再次发布会覆盖同一版本")
        elif status == "updated":
            self.btn_publish.setText("有新修订 · 重新发布")
            self.btn_publish.setToolTip("批改结果已有新修订，学生仍看到上次发布的版本")
        else:
            self.btn_publish.setText("发布成绩")
            self.btn_publish.setToolTip("手动发布本次正常记录到提交端")

    def _publish_grades(self) -> None:
        result_path = str(self.result.get("results_path") or "")
        if not result_path or not Path(result_path).is_file():
            QMessageBox.warning(self, "无法发布", "找不到当前批改结果文件。")
            return
        result_workspace = str(self.result.get("workspace") or self.current_workspace or "")
        target_workspace = self._publish_workspace_path()
        if not target_workspace:
            QMessageBox.warning(self, "无法发布", "当前没有可发布的工作区。")
            return
        confirm_workspace = False
        try:
            workspace_changed = Path(result_workspace).resolve() != Path(target_workspace).resolve()
        except OSError:
            workspace_changed = True
        if workspace_changed:
            answer = QMessageBox.question(
                self,
                "工作区不一致",
                "批改结果绑定的工作区与当前提交服务工作区不一致。\n"
                f"批改结果：{result_workspace}\n提交服务：{target_workspace}\n"
                "确认把成绩发布到当前提交服务工作区吗？",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            confirm_workspace = True
        self.btn_publish.setEnabled(False)
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        try:
            result = grade_publish.publish_workspace(
                result_path,
                target_workspace,
                {
                    "confirm_workspace": confirm_workspace,
                    "mode": str(self.context.get("mode") or "engineering"),
                    "report_background": str(self.context.get("report_background") or ""),
                },
            )
        except grade_publish.PublishError as exc:
            QMessageBox.warning(self, "发布失败", exc.message)
            return
        except Exception as exc:
            QMessageBox.warning(self, "发布失败", f"发布过程中出现异常：{exc}")
            return
        finally:
            self.btn_publish.setEnabled(True)
            self._refresh_publish_state()
        lines = [f"已发布 {result.get('published_count', 0)} 人"]
        excluded = result.get("excluded") or []
        if excluded:
            lines.append(f"排除 {len(excluded)} 人：")
            for item in excluded[:8]:
                lines.append(
                    f"· {item.get('name') or item.get('student_id') or '未命名'}"
                    f"：{item.get('reason') or '未说明'}"
                )
            if len(excluded) > 8:
                lines.append(f"……还有 {len(excluded) - 8} 人")
        QMessageBox.information(self, "发布完成", "\n".join(lines))
        callback = self.context.get("on_published")
        if callable(callback):
            try:
                callback()
            except Exception:
                pass

    def _finish_review(self) -> None:
        if self.chat_session is None:
            QMessageBox.information(self, "结束批改", "当前没有可结束的复核会话。")
            return
        if self.chat_session.status == "completed":
            return
        answer = QMessageBox.question(
            self,
            "结束本次批改？",
            "结束后会记录完成时间；历史记录仍可继续讨论，后续修改会产生新的 revision。",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            grading_chat.finish_session(self.chat_session)
        except Exception as exc:
            QMessageBox.warning(self, "无法结束批改", str(exc))
            return
        self.btn_finish.setText("已结束")
        self.btn_finish.setEnabled(False)
        if self.chat_panel is not None:
            self.chat_panel._add_info("本次批改已结束，仍可从历史继续讨论。")

    def _check_workspace_guard(self) -> None:
        self.guard_banner.hide()
        if self.chat_session is None:
            return
        current = str(self.current_workspace or "").strip()
        if not current:
            return
        old_workspace = str(self.chat_session.workspace or "")
        current_path = Path(current)
        old_path = Path(old_workspace) if old_workspace else None
        try:
            dir_changed = old_path is None or current_path.resolve() != old_path.resolve()
        except OSError:
            dir_changed = True
        if not current_path.is_dir():
            label = (
                "工作区已切换：本次对话绑定的是批改时的快照"
                + (f"（{old_workspace}）" if old_workspace else "")
                + "。当前工作区目录不存在，继续对话仍使用旧快照。"
            )
            ack = (current, "", "missing")
            if self._guard_ack == ack:
                return
            self._guard_ack = ack
            self.guard_label.setText(label)
            self.guard_banner.show()
            return
        snapshot = grading_chat.workspace_snapshot(current_path)
        old_snapshot = self.chat_session.workspace_snapshot or {}
        keys = ("file_count", "total_bytes", "max_mtime", "digest")
        changed = dir_changed or any(
            old_snapshot.get(key) != snapshot.get(key) for key in keys
        )
        digest = str(snapshot.get("digest") or "")
        ack = (str(current_path.resolve()), str(old_path.resolve()) if old_path else "", digest)
        if not changed or self._guard_ack == ack:
            return
        self._guard_ack = ack
        if dir_changed:
            label = (
                f"工作区已切换：本次对话绑定的是批改时的快照（{old_workspace}）。"
                f"当前工作区：{current}。继续对话仍使用旧快照，不会静默分析新目录。"
            )
        else:
            label = (
                "当前工作区内容已变化：本次对话绑定的是批改时的快照。"
                "继续对话仍使用旧快照，不会自动读取新目录内容。"
            )
        self.guard_label.setText(label)
        self.guard_banner.show()

    def _guard_continue(self) -> None:
        self.guard_banner.hide()
        if self.chat_panel is not None:
            self.chat_panel._add_info(
                "继续使用批改时快照；AI 不会读取当前目录的新文件。"
            )

    def _guard_regrade(self) -> None:
        if self.chat_session is None:
            return
        try:
            session = grading_chat.fork_session_for_workspace(
                self.chat_session,
                self.current_workspace,
            )
        except Exception as exc:
            QMessageBox.warning(self, "无法按当前目录重新批改", str(exc))
            return
        self.chat_session = session
        self.result["session_id"] = session.session_id
        self._guard_ack = None
        self.guard_banner.hide()
        self._replace_chat_panel(session)
        self.btn_finish.setText("结束批改")
        self.btn_finish.setEnabled(True)

    def _replace_chat_panel(self, session) -> None:
        if self.chat_panel is not None:
            self.inspector_tabs.removeTab(1)
            self.chat_panel.deleteLater()
        self.chat_panel = GradingChatPanel(
            session,
            self.records,
            api=self.context.get("api"),
            inherited=False,
            parent=self.inspector_tabs,
        )
        self.chat_panel.revision_applied.connect(self._on_revision_applied)
        self.inspector_tabs.insertTab(1, self.chat_panel, "AI 复核")
        self.inspector_tabs.setCurrentIndex(1)
        self.chat_panel._add_info(
            "已按当前目录新建复核会话；旧会话保留在历史中。"
        )

    def _open_selected_risk(self) -> None:
        record = self._current_record()
        if record is not None:
            self._open_risk(record)

    def _open_risk(self, record: dict) -> None:
        dialog = RiskDetailDialog(
            record,
            workspace=str(self.result.get("workspace") or ""),
            result_path=str(self.result.get("results_path") or ""),
            parent=self,
        )
        dialog.exec()

    def _on_revision_applied(self, payload: dict, revision_path: str) -> None:
        current = self._current_record()
        current_key = str((current or {}).get("key") or "")
        self.result = dict(payload or {})
        self.result["results_path"] = revision_path
        self.records = [
            item for item in (self.result.get("results") or []) if isinstance(item, dict)
        ]
        by_key = {str(item.get("key") or ""): item for item in self.records}
        for target in self.targets:
            record = target.get("record")
            if not isinstance(record, dict):
                continue
            updated = by_key.get(str(record.get("key") or ""))
            if updated is not None:
                target["record"] = updated
        self.result["report_targets"] = self.targets
        self._refresh_stats()
        self._fill_table()
        if current_key:
            for row, record in enumerate(self.records):
                if str(record.get("key") or "") == current_key:
                    self.table.selectRow(row)
                    break
        self._update_open_buttons()
        self._refresh_publish_state()
        callback = self.context.get("on_result_updated")
        if callable(callback):
            try:
                callback(self.result, revision_path)
            except Exception:
                pass

    # ------------------------------------------------------------- 导出
    def _export(self) -> None:
        if not any(
            (self.chk_sheet.isChecked(), self.chk_summary.isChecked(), self.chk_report.isChecked())
        ):
            self.lbl_export_status.setText("请至少勾选一项导出内容")
            return

        out_dir = Path(str(self.result.get("workspace", "")))
        if not out_dir.is_dir():
            self.lbl_export_status.setText("工作区不存在，无法导出")
            return

        self.btn_export.setEnabled(False)
        self.export_progress.show()
        self.export_progress.setRange(0, 0)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        messages: list[str] = []
        errors: list[str] = []

        if self.chk_sheet.isChecked():
            try:
                path = out_dir / f"成绩单_{stamp}.xlsx"
                write_score_sheet(
                    self.records, path, self.context.get("template_path") or None
                )
                self.exported["sheet_path"] = str(path)
                messages.append("成绩单")
            except Exception as exc:
                errors.append(f"成绩单导出失败：{exc}")

        if self.chk_summary.isChecked():
            try:
                path = out_dir / f"全班总成绩单_{stamp}.xlsx"
                write_class_summary(self.records, path)
                self.exported["summary_path"] = str(path)
                messages.append("全班总成绩单")
            except Exception as exc:
                errors.append(f"总成绩单导出失败：{exc}")

        if self.chk_report.isChecked():
            self.lbl_export_status.setText("正在生成 PNG 报告单…")
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            count, failed = self._export_reports()
            self.exported["report_count"] = count
            if count:
                messages.append(f"PNG 报告单 {count} 张")
            if failed:
                errors.append(f"{failed} 张报告单生成失败")

        self.export_progress.hide()
        self.btn_export.setEnabled(True)
        self._update_open_buttons()

        parts = []
        if messages:
            parts.append("已导出：" + "、".join(messages))
        if errors:
            parts.append("；".join(errors))
        self.lbl_export_status.setText("；".join(parts) or "没有生成文件")

    def _export_reports(self) -> tuple[int, int]:
        targets = list(self.targets)
        if self.cmb_scope.currentIndex() == 1:
            record = self._current_record()
            key = str((record or {}).get("key") or "")
            targets = [
                item
                for item in targets
                if str((item.get("record") or {}).get("key") or "") == key
            ]
        if not targets:
            return 0, 0

        mode = str(self.context.get("mode") or "engineering")
        h5 = str(self.context.get("h5_template") or "")
        renderer = None
        if mode != "teaching" and h5 and Path(h5).is_file():
            try:
                from .report_html import HtmlReportRenderer

                renderer = HtmlReportRenderer(h5)
            except Exception:
                renderer = None

        count = 0
        failed = 0
        total = len(targets)
        for index, target in enumerate(targets, start=1):
            self.lbl_export_status.setText(f"正在生成报告单 {index}/{total}…")
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            out = Path(str(target.get("folder", ""))) / str(target.get("filename", ""))
            record = target.get("record") or {}
            try:
                if renderer is not None:
                    ok = renderer.render(record, out)
                elif mode == "teaching":
                    render_teaching_report(
                        record, out, project_title=str(self.result.get("title", ""))
                    )
                    ok = True
                else:
                    render_report(
                        record,
                        out,
                        project_title=str(self.result.get("title", "")),
                        background=str(self.context.get("report_background") or ""),
                    )
                    ok = True
                if ok:
                    count += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
        if renderer is not None:
            renderer.close()
        return count, failed

    def _update_open_buttons(self) -> None:
        self.btn_open_sheet.setEnabled(
            bool(self._path("sheet_path")) and Path(self._path("sheet_path")).is_file()
        )
        self.btn_open_summary.setEnabled(
            bool(self._path("summary_path")) and Path(self._path("summary_path")).is_file()
        )

    def _path(self, key: str) -> str:
        return str(self.exported.get(key) or self.result.get(key) or "")

    def _open(self, key: str) -> None:
        self._open_path(self._path(key))

    def _open_path(self, path: str) -> None:
        if path and Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))


# ------------------------------------------------------------------ helpers
def _fmt(value) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(number)) if abs(number - int(number)) < 1e-6 else f"{number:.1f}"


def _status_text(record: dict) -> str:
    if record.get("error"):
        return "失败"
    if record.get("flags"):
        return "需复核"
    return "正常"


def _status_color(record: dict) -> str:
    if record.get("error"):
        return "#e05a5a"
    if record.get("flags"):
        return "#c97718"
    return "#10b981"


def _score_color(score) -> str:
    try:
        value = float(score)
    except (TypeError, ValueError):
        return "#9aa0a6"
    if value < 60:
        return "#ef4444"
    if value < 80:
        return "#f59e0b"
    if value < 90:
        return "#10b981"
    if value < 100:
        return "#059669"
    return "#eab308"


def _detail_text(record: dict) -> str:
    lines: list[str] = []
    if record.get("error"):
        lines.append(f"【批改失败】\n{record['error']}")
    risk = risk_service.risk_for_record(record)
    risk_items = [
        item for item in (risk.get("items") or []) if isinstance(item, dict)
    ]
    has_ai_failure = any(
        item.get("source") == "ai" and item.get("status") == "failed"
        for item in risk_items
    )
    if str(risk.get("level") or "normal") != "normal" or has_ai_failure:
        lines.append("【风险状态】\n" + str(risk.get("summary") or ""))
        for item in risk_items:
            lines.append("· " + str(item.get("title") or ""))
            if item.get("status") == "failed":
                lines.append("  - AI 复核未完成（不影响本地初判）")
            for evidence in item.get("evidence") or []:
                lines.append(f"  - {evidence}")
    if record.get("flags"):
        lines.append("【复核提示】\n" + "；".join(str(flag) for flag in record["flags"]))
    if record.get("comment"):
        lines.append("【综合评语】\n" + str(record["comment"]))

    details = [item for item in (record.get("details") or []) if isinstance(item, dict)]
    if details:
        rows = []
        for item in details:
            name = str(item.get("item") or "")
            score = _fmt(item.get("score"))
            note = str(item.get("note") or "")
            rows.append(f"- {name}：{score} 分" + (f"（{note}）" if note else ""))
        lines.append("【评分明细】\n" + "\n".join(rows))

    report = record.get("report") or {}
    for key, label in REPORT_KEYS:
        value = str(report.get(key) or "").strip()
        if value:
            lines.append(f"【{label}】\n{value}")
    if not lines:
        lines.append("暂无详情")
    return "\n\n".join(lines)
