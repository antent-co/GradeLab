"""批改结果窗口：逐个查看学生详情，按需导出 Excel 与 PNG 报告单。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEventLoop, Qt, QUrl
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
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .excel_service import write_class_summary, write_score_sheet
from .report_renderer import render_report, render_teaching_report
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
    def __init__(self, result: dict, context: dict | None = None, parent=None) -> None:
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
        self.setWindowTitle("批改结果")
        self.resize(1180, 800)
        self.setMinimumSize(980, 680)
        self._build_ui()
        self._fill_table()
        self._update_open_buttons()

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
        root.addLayout(header)

        stats = QHBoxLayout()
        stats.setSpacing(10)
        scores = [r.get("score") for r in self.records if r.get("score") is not None]
        average = self.result.get("average")
        if average is None and scores:
            average = round(sum(float(s) for s in scores) / len(scores), 1)
        passed = sum(1 for s in scores if float(s) >= 60)
        flagged = sum(1 for r in self.records if r.get("flags") or r.get("error"))
        cards = (
            ("份数", str(len(self.records))),
            ("平均分", _fmt(average)),
            ("最高分", _fmt(max(scores)) if scores else "—"),
            ("及格率", f"{round(passed / len(scores) * 100)}%" if scores else "—"),
            ("需关注", str(flagged)),
        )
        for label, value in cards:
            stats.addWidget(self._stat_card(label, value), 1)
        root.addLayout(stats)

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
        self.detail = QPlainTextEdit()
        self.detail.setObjectName("PreviewAnalysis")
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("这里显示该学生的评语、分项得分与报告要点")
        detail_lay.addWidget(self.detail, 1)
        body.addWidget(detail_card, 2)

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

    def _stat_card(self, label: str, value: str) -> QFrame:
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
        return card

    # ------------------------------------------------------------- 数据
    def _fill_table(self) -> None:
        self.table.setRowCount(len(self.records))
        for row, record in enumerate(self.records):
            values = (
                str(record.get("name") or record.get("key") or ""),
                str(record.get("student_id") or ""),
                str(record.get("student_class") or ""),
                _fmt(record.get("score")),
                str(record.get("level") or ""),
                _status_text(record),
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
                    item.setForeground(QBrush(QColor(_status_color(record))))
                    flags = record.get("flags") or []
                    if flags:
                        item.setToolTip("；".join(str(flag) for flag in flags))
                self.table.setItem(row, column, item)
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
            return
        self.lbl_name.setText(str(record.get("name") or record.get("key") or "未命名"))
        meta = "　·　".join(
            part
            for part in (
                str(record.get("student_id") or ""),
                str(record.get("student_class") or ""),
                _status_text(record),
            )
            if part
        )
        self.lbl_meta.setText(meta)
        self.lbl_score.setText(
            f"{_fmt(record.get('score'))} 分"
            + (f"　·　等级 {record.get('level')}" if record.get("level") else "")
        )
        self.detail.setPlainText(_detail_text(record))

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
