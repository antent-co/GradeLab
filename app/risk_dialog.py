"""风险详情与误判反馈。只展示证据、记录反馈，不改分数/状态。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from . import risk_service
from .risk_badge import RiskBadge
from .transitions import AnimatedDialog


class RiskDetailDialog(AnimatedDialog):
    def __init__(
        self,
        record: dict,
        *,
        workspace: str = "",
        result_path: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.record = dict(record or {})
        self.workspace = str(workspace or "")
        self.result_path = str(result_path or "")
        self.risk = risk_service.risk_for_record(self.record)
        self.setWindowTitle("风险详情")
        self.resize(760, 600)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self._body)
        root.setContentsMargins(22, 20, 22, 16)
        root.setSpacing(10)

        title_row = QHBoxLayout()
        title = QLabel("风险详情")
        title.setObjectName("PageTitle")
        title_row.addWidget(title)
        title_row.addStretch(1)
        self.badge = RiskBadge(
            str(self.risk.get("level") or "normal"),
            risk_service.badge_text(self.record),
        )
        title_row.addWidget(self.badge)
        root.addLayout(title_row)

        name = str(self.record.get("name") or self.record.get("key") or "未命名")
        sid = str(self.record.get("student_id") or "")
        meta = QLabel(f"{name}" + (f" · {sid}" if sid else ""))
        meta.setObjectName("Muted")
        root.addWidget(meta)

        summary = QLabel(str(self.risk.get("summary") or "无风险依据"))
        summary.setObjectName("SectionTitle")
        summary.setWordWrap(True)
        root.addWidget(summary)

        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setObjectName("PreviewAnalysis")
        self.detail.setPlainText(self._format_items())
        root.addWidget(self.detail, 1)

        footer = QHBoxLayout()
        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setObjectName("Muted")
        footer.addWidget(self.lbl_feedback, 1)
        self.btn_feedback = QPushButton("误判？提交反馈")
        self.btn_feedback.setObjectName("Ghost")
        self.btn_feedback.clicked.connect(self._feedback)
        footer.addWidget(self.btn_feedback)
        close = QPushButton("关闭")
        close.setObjectName("Ghost")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        root.addLayout(footer)

    def _format_items(self) -> str:
        items = self.risk.get("items") or []
        if not items:
            return "未检测到风险依据。"
        blocks: list[str] = []
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "风险项")
            category = str(item.get("category") or "")
            severity = str(item.get("severity") or "")
            blocks.append(
                f"{index}. 【{title}】\n"
                f"类型：{category} · 级别：{severity} · 来源：{item.get('source') or 'local'}"
            )
            if item.get("status") == "failed":
                blocks.append("状态：AI 复核未完成（不影响本地初判）")
            if any(
                key in item
                for key in ("overall_jaccard", "function_hits", "function_coverage")
            ):
                overall = risk_service.percent_text(
                    float(item.get("overall_jaccard") or 0)
                )
                hits = int(item.get("function_hits") or 0)
                coverage = risk_service.percent_text(
                    float(item.get("function_coverage") or 0)
                )
                blocks.append(
                    f"数值：整份 Jaccard {overall} · 函数命中 {hits} 个 · "
                    f"函数覆盖率 {coverage}"
                )
                if item.get("match_type") == "partial":
                    blocks.append("判定：疑似部分抄袭（函数级命中，非整份相似）")
            evidence = item.get("evidence") or []
            if evidence:
                blocks.append("依据：\n" + "\n".join(f"- {line}" for line in evidence))
        return "\n\n".join(blocks) or "未检测到风险依据。"

    def _feedback(self) -> None:
        dialog = RiskFeedbackDialog(self.record, self)
        if dialog.exec():
            self.lbl_feedback.setText("已反馈，等待复核；风险状态不会自动改变。")
            self.btn_feedback.setEnabled(False)

    def append_feedback(self, reason: str, note: str) -> None:
        risk_items = []
        for item in self.risk.get("items") or []:
            if not isinstance(item, dict):
                continue
            risk_items.append(
                {
                    "title": str(item.get("title") or ""),
                    "category": str(item.get("category") or ""),
                    "source": str(item.get("source") or ""),
                    "related_keys": list(item.get("related_keys") or []),
                    "similarity": item.get("similarity"),
                    "overall_jaccard": item.get("overall_jaccard"),
                    "function_hits": item.get("function_hits"),
                    "function_coverage": item.get("function_coverage"),
                    "match_type": item.get("match_type"),
                }
            )
        risk_service.append_feedback(
            self.workspace,
            self.result_path,
            str(self.record.get("key") or ""),
            str(self.risk.get("level") or ""),
            reason,
            note,
            session_id=str(self.record.get("session_id") or ""),
            risk_items=risk_items,
        )


class RiskFeedbackDialog(AnimatedDialog):
    def __init__(self, record: dict, parent=None) -> None:
        super().__init__(parent)
        self.record = dict(record or {})
        self.setWindowTitle("误判反馈")
        self.resize(420, 300)
        root = QVBoxLayout(self._body)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(10)
        title = QLabel("提交误判反馈")
        title.setObjectName("SectionTitle")
        root.addWidget(title)
        hint = QLabel("只记录反馈，不会自动改状态或分数；教师确认后才变更。")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.cmb_reason = QComboBox()
        self.cmb_reason.addItems(
            ["相似度误报", "同一模板或开源库", "同组合作已说明", "OCR/解析错误", "其他"]
        )
        root.addWidget(self.cmb_reason)
        self.ed_note = QLineEdit()
        self.ed_note.setMaxLength(200)
        self.ed_note.setPlaceholderText("补充说明（可选，最多 200 字）")
        root.addWidget(self.ed_note)
        root.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        submit = QPushButton("提交反馈")
        submit.setObjectName("Primary")
        submit.clicked.connect(self._submit)
        row.addWidget(submit)
        root.addLayout(row)

        self._target = parent

    def _submit(self) -> None:
        parent = self._target
        if isinstance(parent, RiskDetailDialog):
            parent.append_feedback(
                self.cmb_reason.currentText(),
                self.ed_note.text().strip(),
            )
        self.accept()
