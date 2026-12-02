"""历史项目页：搜索、排序、查看批改详情与删除"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..grade_publish import publish_status, report_targets as build_report_targets
from ..grading_chat import session_has_messages
from ..result_dialog import GradingResultDialog
from ..risk_badge import RiskBadge
from ..risk_service import badge_text
from ..store import ProjectStore
from ..transitions import StaggerRunner, dismiss_widget
from ..widgets import HoverLift, drop_hover_effects, show_toast

SORT_LABELS = {
    "time_desc": "时间（最新优先）",
    "time_asc": "时间（最早优先）",
    "name": "名称（A→Z）",
    "avg_desc": "平均分（高→低）",
}


class HistoryPage(QWidget):
    open_workspace = Signal(str)

    def __init__(self, store: ProjectStore, parent=None, current_workspace=None) -> None:
        super().__init__(parent)
        self.store = store
        self._current_workspace = current_workspace or (lambda: "")
        self.sort_key = "time_desc"
        self._multi = False
        self._selected: set[str] = set()
        self._stagger = StaggerRunner(self)
        self._content_sig: tuple | None = None
        self._staggered_sig: tuple | None = None
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(14)

        header = QVBoxLayout()
        header.setSpacing(3)
        title = QLabel("历史项目")
        title.setObjectName("PageTitle")
        subtitle = QLabel("查看以往批改记录，随时回到对应工作区")
        subtitle.setObjectName("PageSub")
        header.addWidget(title)
        header.addWidget(subtitle)
        root.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索项目名称或工作区路径")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        toolbar.addWidget(self.search, 1)

        self.btn_sort = QPushButton(f"排序：{SORT_LABELS[self.sort_key]}")
        self.btn_sort.setObjectName("Ghost")
        self.btn_sort.clicked.connect(self._show_sort_menu)
        toolbar.addWidget(self.btn_sort)
        root.addLayout(toolbar)

        self.multi_bar = QWidget()
        multi_lay = QHBoxLayout(self.multi_bar)
        multi_lay.setContentsMargins(0, 0, 0, 0)
        multi_lay.setSpacing(10)
        self.lbl_multi = QLabel("已选 0 项")
        self.lbl_multi.setObjectName("Muted")
        multi_lay.addWidget(self.lbl_multi)
        multi_lay.addStretch(1)
        self.btn_delete_selected = QPushButton("删除选中")
        self.btn_delete_selected.setObjectName("Ghost")
        self.btn_delete_selected.clicked.connect(self._delete_selected)
        multi_lay.addWidget(self.btn_delete_selected)
        self.btn_cancel_multi = QPushButton("取消")
        self.btn_cancel_multi.setObjectName("Ghost")
        self.btn_cancel_multi.clicked.connect(self._exit_multi)
        multi_lay.addWidget(self.btn_cancel_multi)
        self.multi_bar.hide()
        root.addWidget(self.multi_bar)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("HistoryScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.body = QWidget()
        self.list_layout = QVBoxLayout(self.body)
        self.list_layout.setContentsMargins(0, 0, 6, 0)
        self.list_layout.setSpacing(10)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.body)
        root.addWidget(self.scroll, 1)

    def _show_sort_menu(self) -> None:
        menu = QMenu(self)
        for key, label in SORT_LABELS.items():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(key == self.sort_key)
            action.triggered.connect(lambda _=False, k=key: self._set_sort(k))
        menu.exec(self.btn_sort.mapToGlobal(self.btn_sort.rect().bottomLeft()))

    def _set_sort(self, key: str) -> None:
        self.sort_key = key
        self.btn_sort.setText(f"排序：{SORT_LABELS[key]}")
        self.refresh()

    def refresh(self) -> None:
        self._stagger.cancel()
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        keyword = self.search.text().strip().lower()
        records = self.store.all()

        if keyword:
            records = [
                r
                for r in records
                if keyword in str(r.get("title", "")).lower()
                or keyword in str(r.get("workspace", "")).lower()
            ]

        if self.sort_key == "time_asc":
            records.sort(key=lambda r: str(r.get("created_at", "")))
        elif self.sort_key == "name":
            records.sort(key=lambda r: str(r.get("title", "")))
        elif self.sort_key == "avg_desc":
            records.sort(key=lambda r: float(r.get("avg") or 0), reverse=True)
        else:
            records.sort(key=lambda r: str(r.get("created_at", "")), reverse=True)

        self._content_sig = (
            tuple(str(record.get("id", "")) for record in records),
            bool(keyword),
            len(records),
        )

        if not records:
            self.multi_bar.hide()
            empty = QLabel("还没有批改记录，去「主页」开始第一次批改吧。")
            empty.setObjectName("Muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(160)
            self.list_layout.insertWidget(0, empty)
            return

        self.multi_bar.setVisible(self._multi)
        self.lbl_multi.setText(f"已选 {len(self._selected)} 项")

        index = 0
        for record in records:
            self.list_layout.insertWidget(index, self._build_card(record))
            index += 1

    def on_page_entered(self) -> None:
        """翻页回调：内容签名变化才错峰；搜索/局部刷新不会走到这里。"""
        if not self.isVisible() or self.search.text().strip():
            return
        sig = self._content_sig
        if sig is None or sig == self._staggered_sig:
            return
        cards = []
        for index in range(self.list_layout.count()):
            widget = self.list_layout.itemAt(index).widget()
            if (
                isinstance(widget, QFrame)
                and widget.objectName() == "Card"
                and widget.isVisible()
            ):
                cards.append(widget)
            if len(cards) >= 6:
                break
        self._stagger.start(cards)
        self._staggered_sig = sig

    def cancel_motion(self) -> None:
        self._stagger.cancel()
        drop_hover_effects(self)

    def hideEvent(self, event) -> None:
        self.cancel_motion()
        super().hideEvent(event)

    def _build_card(self, record: dict) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 13, 16, 13)
        lay.setSpacing(7)
        HoverLift(card)
        card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        card.customContextMenuRequested.connect(
            lambda pos, r=record, c=card: self._card_menu(c, pos, r)
        )

        top = QHBoxLayout()
        record_id = str(record.get("id", ""))
        if self._multi:
            check = QCheckBox()
            check.setChecked(record_id in self._selected)
            check.toggled.connect(
                lambda checked, rid=record_id: self._toggle_select(rid, checked)
            )
            top.addWidget(check)
        title = QLabel(str(record.get("title") or "未命名项目"))
        title.setObjectName("ItemTitle")
        top.addWidget(title, 1)
        risk = record.get("risk") if isinstance(record.get("risk"), dict) else {}
        risk_level = str(risk.get("level") or ("suspicious" if record.get("flagged") else "normal"))
        if risk_level != "normal":
            badge = RiskBadge(
                risk_level,
                badge_text(record),
            )
            badge.setToolTip(str(risk.get("summary") or "有需复核记录"))
            top.addWidget(badge)
        when = QLabel(str(record.get("created_at", "")))
        when.setObjectName("Muted")
        top.addWidget(when)
        lay.addLayout(top)

        workspace = str(record.get("workspace", ""))
        meta = QLabel(
            f"共 {record.get('total', 0)} 份　平均分 {record.get('avg', '-')}　{workspace}"
        )
        meta.setObjectName("Muted")
        meta.setWordWrap(True)
        lay.addWidget(meta)
        publish = publish_status(
            workspace,
            str(record.get("results_path") or ""),
            int(record.get("revision") or 0),
        )
        if publish == "published":
            publish_text = "已发布"
            publish_color = "#12805c"
        elif publish == "updated":
            publish_text = "有新修订未发布"
            publish_color = "#a15c00"
        else:
            publish_text = "未发布"
            publish_color = "#8b9096"
        publish_note = QLabel(publish_text)
        publish_note.setObjectName("PreviewChip")
        publish_note.setStyleSheet(f"color: {publish_color};")
        lay.addWidget(publish_note)
        if risk_level != "normal":
            risk_note = QLabel(str(risk.get("summary") or "有记录需人工复核"))
            risk_note.setObjectName("Muted")
            risk_note.setWordWrap(True)
            lay.addWidget(risk_note)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch(1)

        detail = QPushButton("查看批改详情")
        detail.setObjectName("Ghost")
        detail.clicked.connect(lambda _=False, r=record: self._show_result(r))
        btns.addWidget(detail)

        has_chat = session_has_messages(
            workspace,
            str(record.get("results_path") or ""),
            str(record.get("review_session_id") or ""),
        )
        chat = QPushButton("继续讨论" if has_chat else "开始讨论")
        chat.setObjectName("Ghost")
        chat.clicked.connect(
            lambda _=False, r=record: self._show_result(r, open_chat=True)
        )
        btns.addWidget(chat)

        open_ws = QPushButton("打开工作区")
        open_ws.setObjectName("Ghost")
        open_ws.clicked.connect(lambda _=False, p=workspace: self._open_path(p))
        btns.addWidget(open_ws)

        delete = QPushButton("删除")
        delete.setObjectName("Ghost")
        delete.clicked.connect(
            lambda _=False, r=record, c=card: self._delete(r, c)
        )
        btns.addWidget(delete)
        btns.addWidget(delete)

        lay.addLayout(btns)
        return card

    def _show_result(self, record: dict, *, open_chat: bool = False) -> None:
        payload = self._load_result(record)
        if payload is None:
            return
        context = {
            "mode": str(record.get("mode") or "engineering"),
            "template_path": str(record.get("template_path") or ""),
            "h5_template": str(record.get("h5_template") or ""),
            "rubric_path": str(record.get("rubric_path") or ""),
            "exam_path": str(record.get("exam_path") or ""),
            "answer_path": str(record.get("answer_path") or ""),
            "report_background": str(record.get("report_background") or ""),
            "export_defaults": {"sheet": True, "summary": True, "report": True},
            "current_workspace": str(self._current_workspace() or ""),
        }

        def on_updated(updated: dict, revision_path: str) -> None:
            record["results_path"] = revision_path
            record["review_session_id"] = str(updated.get("session_id") or "")
            record["revision"] = int(updated.get("revision") or 0)
            record["avg"] = updated.get("average", record.get("avg", 0))
            self.store.update(record)

        context["on_result_updated"] = on_updated
        context["on_published"] = self.refresh
        dialog = GradingResultDialog(payload, context, self, open_chat=open_chat)
        dialog.exec()
        session = getattr(dialog, "chat_session", None)
        if session is not None and session.file_path().is_file():
            record["review_session_id"] = session.session_id
            record["revision"] = int(session.revision or 0)
            record["results_path"] = str(
                dialog.result.get("results_path") or record.get("results_path", "")
            )
            self.store.update(record)
        exported = dialog.exported or {}
        if exported:
            if exported.get("sheet_path"):
                record["sheet_path"] = exported["sheet_path"]
            if exported.get("summary_path"):
                record["summary_path"] = exported["summary_path"]
            if "report_count" in exported:
                record["report_count"] = exported.get("report_count", 0)
            self.store.update(record)
        self.refresh()

    def _load_result(self, record: dict) -> dict | None:
        path = str(record.get("results_path") or "")
        if not path or not Path(path).is_file():
            QMessageBox.information(
                self,
                "无法查看详情",
                "这条记录没有可用的结果文件，可能是旧版本记录或结果文件已被删除。",
            )
            return None
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            QMessageBox.warning(self, "结果文件损坏", f"读取结果文件失败：{exc}")
            return None
        if not isinstance(data, dict):
            QMessageBox.warning(self, "结果文件损坏", "结果文件格式不正确。")
            return None

        data.setdefault("workspace", record.get("workspace", ""))
        data.setdefault("title", record.get("title", ""))
        data.setdefault("average", record.get("avg", 0))
        data.setdefault("total", record.get("total", 0))
        data.setdefault("results", [])
        data.setdefault("results_path", path)
        data["report_targets"] = self._report_targets(data)
        return data

    def _report_targets(self, payload: dict) -> list[dict]:
        root = Path(str(payload.get("workspace") or ""))
        records = [
            item for item in (payload.get("results") or []) if isinstance(item, dict)
        ]
        roots = {}
        for record in records:
            key = str(record.get("key") or "")
            folder = root / key if key else root
            if not folder.is_dir():
                folder = root
            roots[key] = folder
        return build_report_targets(records, roots, root)

    def _card_menu(self, card: QFrame, pos, record: dict) -> None:
        menu = QMenu(self)
        act_delete = menu.addAction("删除")
        act_multi = menu.addAction("多选")
        act_cancel = menu.addAction("取消")
        chosen = menu.exec(card.mapToGlobal(pos))
        if chosen is act_delete:
            self._delete(record)
        elif chosen is act_multi:
            self._enter_multi(str(record.get("id", "")))
        elif chosen is act_cancel:
            self._exit_multi()

    def _enter_multi(self, record_id: str = "") -> None:
        self._multi = True
        if record_id:
            self._selected.add(record_id)
        self.refresh()

    def _exit_multi(self) -> None:
        self._multi = False
        self._selected.clear()
        self.refresh()

    def _toggle_select(self, record_id: str, checked: bool) -> None:
        if checked:
            self._selected.add(record_id)
        else:
            self._selected.discard(record_id)
        self.lbl_multi.setText(f"已选 {len(self._selected)} 项")

    def _delete_selected(self) -> None:
        record_ids = list(self._selected)
        if not record_ids:
            QMessageBox.information(self, "删除记录", "请先勾选要删除的记录。")
            return
        answer = QMessageBox.question(
            self,
            "删除记录",
            f"确定删除选中的 {len(record_ids)} 条记录吗？\n（不会删除本地文件）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        for record_id in record_ids:
            self.store.delete(record_id)
        self._selected.clear()
        self._multi = False
        self.refresh()

    def _open_path(self, path: str) -> None:
        if path and Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            QMessageBox.warning(self, "路径不存在", path or "记录中没有该路径")

    def _delete(self, record: dict, card: QWidget | None = None) -> None:
        answer = QMessageBox.question(
            self,
            "删除记录",
            f"确定删除记录「{record.get('title', '未命名项目')}」吗？\n（不会删除本地文件）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            record_id = str(record.get("id", ""))
            self.store.delete(record_id)
            self._selected.discard(record_id)
            if card is not None and card.isVisible():
                card.setEnabled(False)
                dismiss_widget(card, on_finished=self.refresh)
            else:
                self.refresh()
            show_toast(self.window(), "已删除记录")
