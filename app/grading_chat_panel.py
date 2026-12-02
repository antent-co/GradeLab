"""批改结果窗右侧的 AI 复核检查器。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import grading_chat
from .config import Config
from .grading_chat import GradingChatError
from .llm_client import LLMError, resolve_api_config
from .transitions import fade_in
from .workers import GradingChatWorker


class ChatComposer(QPlainTextEdit):
    send_requested = Signal()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self.send_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class GradingChatPanel(QWidget):
    revision_applied = Signal(dict, str)

    def __init__(
        self,
        session: grading_chat.GradingSession,
        records: list[dict],
        *,
        api: tuple[str, str, str] | None = None,
        inherited: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.records = records
        self.api = api
        self.inherited = inherited
        self._worker: GradingChatWorker | None = None
        self._busy = False
        self._selected_key = ""
        self._attachment_ids: list[str] = []
        self._pending_text = ""
        self._build_ui()
        self._load_students()
        self._render_messages()
        self._update_controls()

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        title = QLabel("AI 复核")
        title.setObjectName("ItemTitle")
        top.addWidget(title)
        sub = QLabel("同一份批改")
        sub.setObjectName("Muted")
        top.addWidget(sub)
        top.addStretch(1)
        self.lbl_round = QLabel("")
        self.lbl_round.setObjectName("Caption")
        top.addWidget(self.lbl_round)
        root.addLayout(top)

        context_row = QHBoxLayout()
        context_row.setSpacing(6)
        self.cmb_student = QComboBox()
        self.cmb_student.setMinimumWidth(120)
        context_row.addWidget(self.cmb_student)
        self.lbl_context = QLabel("")
        self.lbl_context.setObjectName("Muted")
        self.lbl_context.setWordWrap(True)
        context_row.addWidget(self.lbl_context, 1)
        root.addLayout(context_row)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("ChatScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.messages_body = QWidget()
        self.messages_layout = QVBoxLayout(self.messages_body)
        self.messages_layout.setContentsMargins(2, 6, 8, 6)
        self.messages_layout.setSpacing(10)
        self.scroll.setWidget(self.messages_body)
        root.addWidget(self.scroll, 1)

        self.attach_row = QHBoxLayout()
        self.attach_row.setSpacing(6)
        root.addLayout(self.attach_row)
        self._refresh_attachments()

        composer_box = QFrame()
        composer_box.setObjectName("PreviewPanel")
        composer_lay = QVBoxLayout(composer_box)
        composer_lay.setContentsMargins(10, 8, 10, 8)
        composer_lay.setSpacing(6)
        self.composer = ChatComposer()
        self.composer.setObjectName("ComposerInput")
        self.composer.setPlaceholderText("说明你的补充要求……（Ctrl+Enter 发送）")
        self.composer.setFixedHeight(64)
        self.composer.send_requested.connect(self._send)
        composer_lay.addWidget(self.composer)
        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        self.cmb_category = QComboBox()
        self.cmb_category.addItems(grading_chat.ATTACHMENT_CATEGORIES)
        bottom.addWidget(self.cmb_category)
        self.btn_attach = QPushButton("添加材料")
        self.btn_attach.setObjectName("Ghost")
        self.btn_attach.clicked.connect(self.choose_attachment)
        bottom.addWidget(self.btn_attach)
        self.lbl_turn = QLabel("")
        self.lbl_turn.setObjectName("Caption")
        bottom.addWidget(self.lbl_turn, 1)
        self.btn_undo = QPushButton("撤销最近修改")
        self.btn_undo.setObjectName("Ghost")
        self.btn_undo.clicked.connect(self._undo)
        bottom.addWidget(self.btn_undo)
        self.btn_send = QPushButton("发送")
        self.btn_send.setObjectName("Primary")
        self.btn_send.clicked.connect(self._send)
        bottom.addWidget(self.btn_send)
        composer_lay.addLayout(bottom)
        root.addWidget(composer_box)

    def _load_students(self) -> None:
        self.cmb_student.blockSignals(True)
        self.cmb_student.clear()
        for record in self.records:
            key = str(record.get("key") or "")
            label = str(record.get("name") or key or "未命名")
            sid = str(record.get("student_id") or "")
            if sid:
                label += f"（{sid}）"
            self.cmb_student.addItem(label, key)
        self.cmb_student.blockSignals(False)
        if self.cmb_student.count():
            self._selected_key = str(self.cmb_student.itemData(0) or "")
        self.cmb_student.currentIndexChanged.connect(self._on_student_changed)

    def set_current_student(self, key: str) -> None:
        if not key or str(key) == str(self._selected_key):
            return
        if self._busy:
            self.notify_busy_switch()
            return
        index = self.cmb_student.findData(key)
        if index >= 0 and index != self.cmb_student.currentIndex():
            self.cmb_student.setCurrentIndex(index)

    def is_busy(self) -> bool:
        return self._busy

    def current_student_key(self) -> str:
        return self._selected_key

    def _student_name(self, key: str) -> str:
        for record in self.records:
            if str(record.get("key") or "") == str(key or ""):
                return str(record.get("name") or record.get("key") or "")
        return str(key or "")

    def notify_busy_switch(self) -> None:
        name = self._student_name(self._selected_key) or "当前学生"
        self._add_info(f"正在等待 {name} 的回复，完成后可切换")

    def _on_student_changed(self, _index: int) -> None:
        key = str(self.cmb_student.currentData() or "")
        if self._busy or not key or key == self._selected_key:
            return
        self._selected_key = key
        name = str(self.cmb_student.currentText() or key)
        self.session.messages.append(
            {"role": "info", "content": f"已切换到 {name}", "time": grading_chat._now()}
        )
        self.session.save()
        self._render_messages()

    # ------------------------------------------------------------- messages
    def _clear_messages(self) -> None:
        while self.messages_layout.count():
            item = self.messages_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _render_messages(self) -> None:
        self._clear_messages()
        for message in self.session.messages:
            role = str(message.get("role") or "info")
            content = str(message.get("content") or "")
            if role == "info":
                self._add_info(content)
            elif role == "user":
                self._add_bubble(content, "user")
            else:
                self._add_bubble(
                    content,
                    "assistant",
                    revision=message.get("revision"),
                    applied=bool(message.get("applied")),
                    scope=self._student_name(str(message.get("student_key") or "")),
                )
        self.messages_layout.addStretch(1)
        QTimer.singleShot(0, self._scroll_bottom)

    def _add_info(self, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("InfoText")
        label.setWordWrap(True)
        self.messages_layout.addWidget(label)

    def _add_bubble(
        self,
        text: str,
        role: str,
        *,
        revision: dict | None = None,
        applied: bool = False,
        scope: str = "",
    ) -> None:
        bubble = QFrame()
        bubble.setObjectName("UserBubble" if role == "user" else "AiBubble")
        box = QVBoxLayout(bubble)
        if role == "user":
            box.setContentsMargins(12, 9, 12, 9)
        else:
            box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        if role == "assistant":
            tag = QLabel("AI" + (f" · {scope}" if scope else ""))
            tag.setObjectName("InfoText")
            box.addWidget(tag)
        label = QLabel(text)
        label.setObjectName("BubbleText")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(label)
        if role == "assistant" and isinstance(revision, dict):
            box.addWidget(self._suggestion_card(revision, applied=applied))
        bubble.setMaximumWidth(320 if role == "user" else 330)
        wrapper = QWidget()
        wrap = QHBoxLayout(wrapper)
        wrap.setContentsMargins(0, 0, 0, 0)
        if role == "user":
            wrap.addStretch(1)
            wrap.addWidget(bubble)
        else:
            wrap.addWidget(bubble)
            wrap.addStretch(1)
        self.messages_layout.addWidget(wrapper)
        fade_in(wrapper, 160)
        self._scroll_bottom()

    def _suggestion_card(self, revision: dict, *, applied: bool) -> QFrame:
        card = QFrame()
        card.setObjectName("PreviewPanel")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        target_key = str(revision.get("student_key") or "")
        target_name = next(
            (
                str(record.get("name") or record.get("key") or "")
                for record in self.records
                if str(record.get("key") or "") == target_key
            ),
            target_key,
        )
        scope = f" · 仅 {target_name}" if target_name else ""
        title = QLabel("建议修改" + scope + (" · 已应用" if applied else ""))
        title.setObjectName("ItemTitle")
        lay.addWidget(title)
        lines = []
        if "score" in revision:
            lines.append(f"总分：改为 {revision.get('score')}")
        if "level" in revision:
            lines.append(f"等级：改为 {revision.get('level')}")
        if "comment" in revision:
            lines.append("评语：" + str(revision.get("comment"))[:140])
        details = revision.get("details")
        if isinstance(details, list) and details:
            lines.append(
                "分项："
                + "；".join(
                    f"{item.get('item')} {item.get('score')}"
                    for item in details[:5]
                    if isinstance(item, dict)
                )
            )
        if revision.get("reason"):
            lines.append("依据：" + str(revision.get("reason"))[:160])
        detail = QLabel("\n".join(lines) or "无具体字段")
        detail.setObjectName("Muted")
        detail.setWordWrap(True)
        lay.addWidget(detail)
        row = QHBoxLayout()
        row.setSpacing(6)
        apply_btn = QPushButton("应用修改")
        apply_btn.setObjectName("Primary")
        apply_btn.setEnabled(not applied)
        apply_btn.clicked.connect(
            lambda _=False, r=dict(revision), c=card: self._apply_revision(r, c)
        )
        row.addWidget(apply_btn)
        ignore = QPushButton("仅讨论")
        ignore.setObjectName("Ghost")
        ignore.clicked.connect(lambda _=False, c=card: c.hide())
        row.addWidget(ignore)
        row.addStretch(1)
        lay.addLayout(row)
        return card

    def _mark_applied(self, revision: dict) -> None:
        for message in self.session.messages:
            if message.get("revision") == revision and not message.get("applied"):
                message["applied"] = True
                break
        self.session.save()

    def _apply_revision(self, revision: dict, card: QFrame) -> None:
        answer = QMessageBox.question(
            self,
            "应用这次修改？",
            "将更新当前学生的成绩与详情，不会自动重新发布成绩。",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = grading_chat.apply_revision(
                self.session,
                student_key=str(revision.get("student_key") or self._selected_key),
                revision=revision,
            )
        except GradingChatError as exc:
            QMessageBox.warning(self, "无法应用修改", str(exc))
            return
        self._mark_applied(revision)
        self.session.messages.append(
            {
                "role": "info",
                "content": f"已应用修改 · 第 {result['revision']} 版",
                "time": grading_chat._now(),
            }
        )
        self.session.save()
        self._render_messages()
        self._update_controls()
        self.revision_applied.emit(result["payload"], result["revision_path"])

    def _undo(self) -> None:
        if QMessageBox.question(
            self, "撤销最近修改？", "只撤销最近一次已应用的修改。"
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            result = grading_chat.undo_revision(self.session)
        except GradingChatError as exc:
            QMessageBox.warning(self, "无法撤销", str(exc))
            return
        if result is None:
            return
        for message in reversed(self.session.messages):
            if message.get("revision") and message.get("applied"):
                message["applied"] = False
                break
        self.session.messages.append(
            {
                "role": "info",
                "content": "已撤销最近一次修改",
                "time": grading_chat._now(),
            }
        )
        self.session.save()
        self._render_messages()
        self._update_controls()
        self.revision_applied.emit(result["payload"], result["revision_path"])

    # ------------------------------------------------------------- compose
    def _update_controls(self) -> None:
        rounds = self.session.rounds
        self.lbl_round.setText(f"第 {rounds}/{grading_chat.MAX_ROUNDS} 轮")
        remaining = grading_chat.MAX_ROUNDS - rounds
        self.lbl_turn.setText(
            "已达 20 轮上限" if remaining <= 0 else f"剩余 {remaining} 轮"
        )
        self.lbl_turn.setStyleSheet(
            "color: #b7791f;" if remaining <= 3 else ""
        )
        self.composer.setReadOnly(self._busy or remaining <= 0)
        self.cmb_student.setEnabled(not self._busy)
        self.btn_attach.setEnabled(not self._busy and remaining > 0)
        self.btn_send.setEnabled(not self._busy and remaining > 0)
        self.btn_undo.setVisible(self.session.revision > 0)
        if self.inherited and self.session.messages:
            self.lbl_context.setText(
                f"已继承本次批改的上下文 · 共 {rounds} 轮 · 上次 {self.session.updated_at}"
            )
        elif self.session.messages:
            self.lbl_context.setText(f"同一份批改 · 共 {rounds} 轮")
        else:
            self.lbl_context.setText("这条记录没有历史讨论，将新建一次复核对话")

    def _scroll_bottom(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _send(self) -> None:
        if self._busy:
            return
        if self.session.rounds >= grading_chat.MAX_ROUNDS:
            QMessageBox.information(
                self,
                "已达轮次上限",
                "本次复核已达 20 轮。请另起一次复核对话；当前记录会保留在历史中。",
            )
            return
        text = self.composer.toPlainText().strip()
        if not text and not self._attachment_ids:
            return
        try:
            api = self.api or resolve_api_config(Config())
        except LLMError as exc:
            QMessageBox.warning(self, "API 未就绪", str(exc))
            return
        self._busy = True
        self._pending_text = text
        send_key = self._selected_key
        self.composer.clear()
        self._update_controls()
        self._render_messages()
        if text:
            self._add_bubble(text, "user")
        self._add_info("AI 正在复核…")
        worker = GradingChatWorker(
            self.session,
            student_key=send_key,
            user_text=text,
            attachment_ids=list(self._attachment_ids),
            api=api,
            parent=self,
        )
        self._worker = worker
        worker.succeeded.connect(self._on_reply)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._on_worker_finished)
        worker.start()

    def _on_reply(self, payload: dict) -> None:
        self._busy = False
        self._attachment_ids = []
        self._pending_text = ""
        self._refresh_attachments()
        self._render_messages()
        self._update_controls()
        QTimer.singleShot(0, self._scroll_bottom)

    def _on_failed(self, message: str) -> None:
        self._busy = False
        if self._pending_text:
            self.composer.setPlainText(self._pending_text)
        self._pending_text = ""
        self._render_messages()
        self._add_info("复核失败：" + message)
        self._update_controls()
        QMessageBox.warning(self, "复核失败", message)

    def _on_worker_finished(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()

    def prefill(self, text: str) -> None:
        self.composer.setPlainText(text)
        self.composer.setFocus()

    def choose_attachment(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "添加补充材料",
            "",
            "材料 (*.txt *.md *.docx *.pdf *.xlsx *.png *.jpg *.jpeg)",
        )
        if not path:
            return
        try:
            entry = grading_chat.add_attachment(
                self.session,
                source_path=path,
                category=self.cmb_category.currentText(),
            )
        except GradingChatError as exc:
            QMessageBox.warning(self, "无法添加材料", str(exc))
            return
        self._attachment_ids.append(str(entry["id"]))
        self._refresh_attachments()
        self._render_messages()

    def _refresh_attachments(self) -> None:
        while self.attach_row.count():
            item = self.attach_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        selected = {
            str(item.get("id") or ""): item for item in self.session.attachments
        }
        if not self._attachment_ids:
            hint = QLabel("可添加补充说明、补充规则或标准答案")
            hint.setObjectName("Caption")
            self.attach_row.addWidget(hint, 1)
            return
        for attachment_id in self._attachment_ids:
            attachment = selected.get(attachment_id)
            if not attachment:
                continue
            size = int(attachment.get("size") or 0)
            size_text = (
                f"{size / 1024:.0f}KB" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f}MB"
            )
            chip = QLabel(
                f"{attachment.get('category')} · {attachment.get('name')} · {size_text}"
            )
            chip.setObjectName("Muted")
            chip.setToolTip(
                f"{size} 字节"
                + (f"；{attachment.get('error')}" if attachment.get("error") else "")
            )
            self.attach_row.addWidget(chip)
            remove = QPushButton("×")
            remove.setObjectName("BubbleAction")
            remove.setFixedWidth(22)
            remove.clicked.connect(
                lambda _=False, aid=attachment_id: self._drop_attachment(aid)
            )
            self.attach_row.addWidget(remove)
        self.attach_row.addStretch(1)

    def _drop_attachment(self, attachment_id: str) -> None:
        self._attachment_ids = [
            item for item in self._attachment_ids if item != attachment_id
        ]
        self._refresh_attachments()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(1500)
        super().closeEvent(event)
