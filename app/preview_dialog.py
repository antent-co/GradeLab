"""作业预览对话框：学生列表、类型与工程摘要、文件清单与文本 / OCR 预览。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .submission_inspector import SubmissionPreview
from .transitions import AnimatedDialog
from .workers import PreviewScanWorker

KIND_ORDER = ("code", "doc", "sheet", "image", "binary", "build")
KIND_NAME = {
    "code": "代码",
    "doc": "文档",
    "sheet": "表格",
    "image": "图片",
    "binary": "可执行",
    "build": "构建",
    "other": "其他",
}


class SubmissionPreviewDialog(AnimatedDialog):
    def __init__(self, workspace: str, students: list[dict], parent=None) -> None:
        super().__init__(parent)
        self.workspace = str(workspace)
        self.students = list(students or [])
        self._previews: dict[str, SubmissionPreview] = {}
        self._worker: PreviewScanWorker | None = None
        self.summary_values: dict[str, QLabel] = {}
        self.setWindowTitle("作业预览")
        self.resize(1180, 800)
        self.setMinimumSize(980, 680)
        self._build_ui()
        self._start_scan()

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self._body)
        root.setContentsMargins(22, 20, 22, 16)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("作业预览")
        title.setObjectName("PageTitle")
        titles.addWidget(title)
        sub = QLabel(self.workspace)
        sub.setObjectName("Caption")
        sub.setWordWrap(True)
        titles.addWidget(sub)
        head.addLayout(titles, 1)

        self.btn_refresh = QPushButton("重新扫描")
        self.btn_refresh.setObjectName("Ghost")
        self.btn_refresh.clicked.connect(self._start_scan)
        head.addWidget(self.btn_refresh)

        self.btn_open = QPushButton("打开工作区")
        self.btn_open.setObjectName("Ghost")
        self.btn_open.clicked.connect(self._open_workspace)
        head.addWidget(self.btn_open)
        root.addLayout(head)

        # 全局概览：提交数、文件数、OCR 图片、需关注
        summary = QHBoxLayout()
        summary.setSpacing(10)
        for key, label in (
            ("total", "提交份数"),
            ("roster", "名单人数"),
            ("files", "文件总数"),
            ("ocr", "OCR 图片"),
            ("flags", "需关注"),
        ):
            summary.addWidget(self._summary_card(key, label), 1)
        root.addLayout(summary)

        body = QHBoxLayout()
        body.setSpacing(14)

        side = QVBoxLayout()
        side.setSpacing(8)
        self.search = QLineEdit()
        self.search.setObjectName("PreviewSearch")
        self.search.setPlaceholderText("搜索姓名 / 学号 / 班级 / 类型")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_list)
        side.addWidget(self.search)

        self.lbl_list_count = QLabel("正在扫描…")
        self.lbl_list_count.setObjectName("Caption")
        side.addWidget(self.lbl_list_count)

        self.list = QListWidget()
        self.list.setObjectName("PreviewList")
        self.list.setFixedWidth(286)
        self.list.currentItemChanged.connect(self._on_selected)
        side.addWidget(self.list, 1)
        body.addLayout(side)

        card = QFrame()
        card.setObjectName("Card")
        right = QVBoxLayout(card)
        right.setContentsMargins(18, 16, 18, 14)
        right.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.lbl_name = QLabel("选择一个学生")
        self.lbl_name.setObjectName("ItemTitle")
        top.addWidget(self.lbl_name)
        top.addStretch(1)
        self.lbl_type = QLabel("")
        self.lbl_type.setObjectName("StepChip")
        top.addWidget(self.lbl_type)
        right.addLayout(top)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        self.lbl_meta = QLabel("")
        self.lbl_meta.setObjectName("Caption")
        meta_row.addWidget(self.lbl_meta)
        self.badge_holder = QWidget()
        self.badge_layout = QHBoxLayout(self.badge_holder)
        self.badge_layout.setContentsMargins(0, 0, 0, 0)
        self.badge_layout.setSpacing(6)
        meta_row.addWidget(self.badge_holder)
        meta_row.addStretch(1)
        right.addLayout(meta_row)

        self.stat_holder = QWidget()
        self.stat_layout = QHBoxLayout(self.stat_holder)
        self.stat_layout.setContentsMargins(0, 0, 0, 0)
        self.stat_layout.setSpacing(6)
        right.addWidget(self.stat_holder)

        self.analysis_panel = QFrame()
        self.analysis_panel.setObjectName("PreviewPanel")
        analysis_lay = QVBoxLayout(self.analysis_panel)
        analysis_lay.setContentsMargins(12, 9, 12, 10)
        analysis_lay.setSpacing(4)
        analysis_title = QLabel("工程识别")
        analysis_title.setObjectName("FieldLabel")
        analysis_lay.addWidget(analysis_title)
        self.lbl_project = QLabel("")
        self.lbl_project.setObjectName("Muted")
        self.lbl_project.setWordWrap(True)
        analysis_lay.addWidget(self.lbl_project)
        self.analysis_panel.hide()
        right.addWidget(self.analysis_panel)

        self.warn_panel = QFrame()
        self.warn_panel.setObjectName("PreviewWarn")
        warn_lay = QVBoxLayout(self.warn_panel)
        warn_lay.setContentsMargins(12, 8, 12, 9)
        warn_lay.setSpacing(2)
        warn_title = QLabel("需要留意")
        warn_title.setObjectName("FieldLabel")
        warn_lay.addWidget(warn_title)
        self.lbl_warn = QLabel("")
        self.lbl_warn.setObjectName("Muted")
        self.lbl_warn.setWordWrap(True)
        warn_lay.addWidget(self.lbl_warn)
        self.warn_panel.hide()
        right.addWidget(self.warn_panel)

        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.lbl_tabs_hint = QLabel("内容预览与正式批改使用同一套扫描与文本提取逻辑")
        self.lbl_tabs_hint.setObjectName("Caption")
        tools.addWidget(self.lbl_tabs_hint, 1)
        self.btn_copy = QPushButton("复制内容")
        self.btn_copy.setObjectName("Ghost")
        self.btn_copy.clicked.connect(self._copy_text)
        tools.addWidget(self.btn_copy)
        right.addLayout(tools)

        self.tabs = QTabWidget()
        self.txt = QPlainTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setMaximumBlockCount(8000)
        self.txt.setPlaceholderText("这里显示与批改请求一致的文本内容")
        self.tree = QTreeWidget()
        self.tree.setObjectName("PreviewTree")
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["文件", "类型", "大小", "状态"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            self.tree.header().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self.analysis_txt = QPlainTextEdit()
        self.analysis_txt.setObjectName("PreviewAnalysis")
        self.analysis_txt.setReadOnly(True)
        self.analysis_txt.setPlaceholderText("这里显示工程类型、构建方式与文件统计")
        self.tabs.addTab(self.txt, "内容预览")
        self.tabs.addTab(self.tree, "文件清单")
        self.tabs.addTab(self.analysis_txt, "工程分析")
        right.addWidget(self.tabs, 1)

        body.addWidget(card, 1)
        root.addLayout(body, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        self.lbl_status = QLabel("正在扫描…")
        self.lbl_status.setObjectName("Muted")
        footer.addWidget(self.lbl_status, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(180)
        footer.addWidget(self.progress)
        btn_close = QPushButton("关闭")
        btn_close.setObjectName("Ghost")
        btn_close.clicked.connect(self._stop_and_accept)
        footer.addWidget(btn_close)
        root.addLayout(footer)

    def _summary_card(self, key: str, label: str) -> QFrame:
        card = QFrame()
        card.setObjectName("PreviewStat")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 8, 14, 9)
        lay.setSpacing(0)
        value = QLabel("—")
        value.setObjectName("PreviewStatValue")
        lay.addWidget(value)
        title = QLabel(label)
        title.setObjectName("PreviewStatTitle")
        lay.addWidget(title)
        self.summary_values[key] = value
        return card

    # ---------------------------------------------------------------- 扫描
    def _start_scan(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._previews.clear()
        self.list.clear()
        self.summary_values["total"].setText("—")
        self.summary_values["roster"].setText(str(len(self.students)) if self.students else "—")
        self.summary_values["files"].setText("—")
        self.summary_values["ocr"].setText("—")
        self.summary_values["flags"].setText("—")
        self.lbl_list_count.setText("正在扫描…")
        self._clear_detail("正在扫描工作区…")
        self.btn_refresh.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.lbl_status.setText("正在扫描工作区…")

        worker = PreviewScanWorker(self.workspace, self.students, self)
        worker.progress.connect(self._on_progress)
        worker.succeeded.connect(self._on_ready)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda: self.btn_refresh.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_progress(self, done: int, total: int, name: str) -> None:
        if total > 0:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
        self.lbl_status.setText(f"正在读取 {done}/{total}：{name}")

    def _on_ready(self, previews) -> None:
        self.progress.hide()
        self._previews = {item.key: item for item in previews}
        if not previews:
            self.lbl_status.setText("没有找到可预览的提交")
            self.lbl_list_count.setText("0 份提交")
            self._clear_detail("工作区里没有可预览的文件")
            return

        total_files = sum(len(item.files) for item in previews)
        ocr_images = sum(
            1
            for item in previews
            for file in item.files
            if file.kind == "image" and file.ocr
        )
        flagged = sum(
            1
            for item in previews
            if item.warnings or any(file.error for file in item.files)
        )
        self.summary_values["total"].setText(str(len(previews)))
        self.summary_values["roster"].setText(
            str(len(self.students)) if self.students else "—"
        )
        self.summary_values["files"].setText(str(total_files))
        self.summary_values["ocr"].setText(str(ocr_images))
        self.summary_values["flags"].setText(str(flagged))

        self.list.blockSignals(True)
        self.list.clear()
        for item in previews:
            row = QListWidgetItem(
                f"{item.name}\n{item.student_id or '未匹配学号'}　·　{item.label}"
            )
            row.setData(Qt.ItemDataRole.UserRole, item.key)
            row.setData(
                Qt.ItemDataRole.UserRole + 1,
                " ".join(
                    [item.name, item.student_id, item.student_class, item.label, item.key]
                ).lower(),
            )
            row.setSizeHint(QSize(0, 54))
            row.setToolTip(
                f"{item.student_id or '未匹配学号'} · {item.student_class or '未匹配班级'}"
                f"\n文件 {len(item.files)} 个 · {item.label}"
            )
            self.list.addItem(row)
        self.list.blockSignals(False)

        self._filter_list(self.search.text())
        first = next(
            (self.list.item(i) for i in range(self.list.count()) if not self.list.item(i).isHidden()),
            None,
        )
        if first is not None:
            self.list.setCurrentItem(first)
        self.lbl_status.setText(
            f"共 {len(previews)} 份提交 · {total_files} 个文件"
            + (f" · {flagged} 份需留意" if flagged else "")
        )

    def _filter_list(self, text: str) -> None:
        needle = (text or "").strip().lower()
        visible = 0
        for index in range(self.list.count()):
            item = self.list.item(index)
            haystack = str(item.data(Qt.ItemDataRole.UserRole + 1) or "")
            hidden = bool(needle) and needle not in haystack
            item.setHidden(hidden)
            if not hidden:
                visible += 1
        self.lbl_list_count.setText(
            f"显示 {visible} / {self.list.count()} 份" if needle else f"共 {self.list.count()} 份"
        )

    def _on_failed(self, message: str) -> None:
        self.progress.hide()
        self.lbl_status.setText(f"扫描失败：{message}")
        self.lbl_list_count.setText("扫描失败")
        self._clear_detail("扫描失败")

    # ---------------------------------------------------------------- 渲染
    def _on_selected(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            return
        key = str(current.data(Qt.ItemDataRole.UserRole) or "")
        preview = self._previews.get(key)
        if preview is not None:
            self._render(preview)

    def _clear_detail(self, message: str) -> None:
        self.lbl_name.setText(message)
        self.lbl_meta.setText("")
        self.lbl_type.setText("")
        self.lbl_project.setText("")
        self.analysis_panel.hide()
        self.lbl_warn.setText("")
        self.warn_panel.hide()
        self._clear_badges(self.badge_layout)
        self._clear_badges(self.stat_layout)
        self.txt.setPlainText("")
        self.tree.clear()
        self.analysis_txt.setPlainText("")

    @staticmethod
    def _clear_badges(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _add_chip(self, layout, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("PreviewChip")
        layout.addWidget(label)

    def _render(self, preview: SubmissionPreview) -> None:
        self.lbl_name.setText(preview.name or preview.key)
        parts = [preview.student_id, preview.student_class]
        meta = "　·　".join(part for part in parts if part)
        self.lbl_meta.setText(meta or "未匹配到名单")

        self.lbl_type.setText(preview.label)
        self._clear_badges(self.badge_layout)
        for badge in preview.badges[:5]:
            self._add_chip(self.badge_layout, badge)
        if len(preview.badges) > 5:
            self._add_chip(self.badge_layout, f"+{len(preview.badges) - 5}")

        stats = self._file_stats(preview)
        self._clear_badges(self.stat_layout)
        chips = [f"文件 {stats['total']}", f"文本 {stats['chars']} 字"]
        for key in KIND_ORDER:
            if stats[key]:
                chips.append(f"{KIND_NAME[key]} {stats[key]}")
        if stats["errors"]:
            chips.append(f"读取失败 {stats['errors']}")
        if len(chips) > 7:
            chips = chips[:6] + [f"+{len(chips) - 6}"]
        for text in chips:
            self._add_chip(self.stat_layout, text)
        self.stat_layout.addStretch(1)

        if preview.analysis:
            self.lbl_project.setText("\n".join(preview.analysis))
            self.analysis_panel.show()
        else:
            self.analysis_panel.hide()

        if preview.warnings:
            self.lbl_warn.setText("；".join(preview.warnings[:6]))
            self.warn_panel.show()
        else:
            self.warn_panel.hide()

        self.txt.setPlainText(preview.text or "没有提取到可预览的文本")
        self.txt.moveCursor(QTextCursor.MoveOperation.Start)

        self.analysis_txt.setPlainText(self._analysis_text(preview, stats))
        self.analysis_txt.moveCursor(QTextCursor.MoveOperation.Start)

        self.tree.clear()
        for item in preview.files:
            if item.error:
                status = "读取失败"
            elif item.kind == "image":
                status = f"OCR {item.chars} 字" if item.ocr else "未识别到文字"
            elif item.kind == "binary":
                status = "PE 静态分析"
            else:
                status = f"{item.chars} 字"
            row = QTreeWidgetItem(
                [item.rel, item.label, _human_size(item.size), status]
            )
            if item.error:
                row.setToolTip(3, item.error)
                row.setForeground(3, QColor("#e05a5a"))
            elif item.kind == "image" and not item.ocr:
                row.setForeground(3, QColor("#c97718"))
            self.tree.addTopLevelItem(row)

    def _file_stats(self, preview: SubmissionPreview) -> dict[str, int]:
        stats = {"total": len(preview.files), "chars": 0, "errors": 0}
        for key in KIND_ORDER:
            stats[key] = 0
        for item in preview.files:
            if item.kind in stats:
                stats[item.kind] += 1
            if item.error:
                stats["errors"] += 1
            else:
                stats["chars"] += max(0, item.chars)
        return stats

    def _analysis_text(self, preview: SubmissionPreview, stats: dict[str, int]) -> str:
        lines = [f"【提交类型】{preview.label}"]
        if preview.badges:
            lines.append("【类型构成】" + "、".join(preview.badges))
        if preview.notes:
            lines.append("【压缩包】\n" + "\n".join(preview.notes))
        lines.append(
            "【文件统计】共 {total} 个文件，可读文本 {chars} 字；"
            "代码 {code}、文档 {doc}、表格 {sheet}、图片 {image}、"
            "可执行 {binary}、构建 {build}".format(**stats)
        )
        if preview.ocr_used:
            ocr_count = sum(1 for item in preview.files if item.kind == "image" and item.ocr)
            ocr_chars = sum(item.chars for item in preview.files if item.kind == "image")
            lines.append(f"【OCR】已识别 {ocr_count} 张图片，共 {ocr_chars} 字")
        lines.extend(preview.analysis or ["【工程识别】未识别到特定工程类型，按普通代码 / 文档提交处理"])
        if preview.warnings:
            lines.append("【提示】" + "；".join(preview.warnings))
        return "\n\n".join(lines)

    def _copy_text(self) -> None:
        text = self.txt.toPlainText()
        if not text:
            self.lbl_status.setText("当前没有可复制的内容")
            return
        QApplication.clipboard().setText(text)
        self.lbl_status.setText(f"已复制预览内容（{len(text)} 字）")

    def _open_workspace(self) -> None:
        path = Path(self.workspace)
        if path.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ---------------------------------------------------------------- 关闭
    def _stop_worker(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(6000)

    def _stop_and_accept(self) -> None:
        self._stop_worker()
        self.accept()

    def closeEvent(self, event) -> None:
        self._stop_worker()
        super().closeEvent(event)


def _human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024 / 1024:.1f} MB"
