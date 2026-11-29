"""管理模板：已保存模板的列表、预览与删除"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .template_fields import mode_label
from .template_store import TemplateStore
from .transitions import AnimatedDialog, dismiss_widget


class TemplateManagerDialog(AnimatedDialog):
    edit_requested = Signal(dict)

    def __init__(self, store: TemplateStore, config=None, parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.config = config
        self.setWindowTitle("管理模板")
        self.resize(620, 660)
        self._build_ui()
        self.refresh()

    def _current_id(self) -> str:
        if self.config is None:
            return ""
        return str(self.config.get("app.grade_template_id", "") or "")

    def _set_current(self, template: dict) -> None:
        if self.config is None:
            return
        self.config.set("app.grade_template_id", str(template.get("id") or ""))
        self.config.save()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self._body)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("管理报告单模板")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("Caption")
        head.addWidget(self.lbl_count)
        root.addLayout(head)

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

        footer = QHBoxLayout()
        footer.addStretch(1)
        btn_close = QPushButton("关闭")
        btn_close.setObjectName("Ghost")
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        root.addLayout(footer)

    # ---------------------------------------------------------------- 列表
    def refresh(self) -> None:
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        templates = self.store.list()
        self.list_layout.insertWidget(0, self._default_card())
        self.lbl_count.setText(
            f"自定义 {len(templates)} 个" if templates else "当前使用系统默认"
        )
        if not templates:
            empty = QLabel(
                "还没有自定义模板。\n"
                "回到「模板」页，用「快速创建」或「高级创建」做一个；"
                "不创建时也可以直接用系统默认模板。"
            )
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            self.list_layout.insertWidget(1, empty)
            return

        groups = [
            ("教学模板", [item for item in templates if item.get("mode") == "teaching"]),
            ("工程模板", [item for item in templates if item.get("mode") != "teaching"]),
        ]
        position = 1
        for title, items in groups:
            if not items:
                continue
            header = QLabel(f"{title}　·　{len(items)}")
            header.setObjectName("SectionTitle")
            self.list_layout.insertWidget(position, header)
            position += 1
            for template in items:
                self.list_layout.insertWidget(position, self._card(template))
                position += 1

    def _default_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        name = QLabel("系统默认模板")
        name.setObjectName("ItemTitle")
        top.addWidget(name)
        chip = QLabel("内置")
        chip.setObjectName("Caption")
        top.addWidget(chip)
        is_current = not self._current_id()
        if is_current:
            badge = QLabel("当前")
            badge.setObjectName("Caption")
            badge.setStyleSheet("color: #4176e6; font-weight: 600;")
            top.addWidget(badge)
        top.addStretch(1)
        if not is_current:
            btn_use = QPushButton("使用")
            btn_use.setObjectName("Ghost")
            btn_use.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_use.setToolTip("切回内置报告单版式与通用评语要求")
            btn_use.clicked.connect(lambda: self._set_current({"id": ""}))
            top.addWidget(btn_use)
        lay.addLayout(top)

        desc = QLabel(
            "内置报告单版式与通用评语要求，不需要自定义模板。"
            "报告单模板只影响 PNG 报告单，不改变成绩单 Excel 与评分标准。"
        )
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        return card

    def _card(self, template: dict) -> QWidget:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        name = QLabel(str(template.get("name") or "未命名模板"))
        name.setObjectName("ItemTitle")
        top.addWidget(name)
        chip = QLabel(mode_label(str(template.get("mode") or "")))
        chip.setObjectName("Caption")
        top.addWidget(chip)

        is_current = str(template.get("id") or "") == self._current_id()
        is_html = str(template.get("kind") or "") == "html"
        if is_html:
            tag = QLabel("HTML")
            tag.setObjectName("Caption")
            top.addWidget(tag)
        if is_current:
            badge = QLabel("当前")
            badge.setObjectName("Caption")
            badge.setStyleSheet("color: #4176e6; font-weight: 600;")
            top.addWidget(badge)
        top.addStretch(1)

        if not is_current:
            btn_use = QPushButton("使用")
            btn_use.setObjectName("Ghost")
            btn_use.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_use.setToolTip("设为批改台当前使用的模板")
            btn_use.clicked.connect(lambda: self._set_current(template))
            top.addWidget(btn_use)

        if not is_html:
            btn_edit = QPushButton("编辑")
            btn_edit.setObjectName("Ghost")
            btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_edit.clicked.connect(lambda: self._edit(template))
            top.addWidget(btn_edit)

        btn_preview = QPushButton("预览")
        btn_preview.setObjectName("Ghost")
        btn_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_preview.clicked.connect(lambda: self._preview(template))
        top.addWidget(btn_preview)

        btn_delete = QPushButton("删除")
        btn_delete.setObjectName("Ghost")
        btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_delete.clicked.connect(
            lambda _=False, t=template, c=card: self._delete(t, c)
        )
        top.addWidget(btn_delete)
        lay.addLayout(top)

        summary = str(template.get("summary") or "").strip()
        if summary:
            desc = QLabel(summary)
            desc.setObjectName("Muted")
            desc.setWordWrap(True)
            lay.addWidget(desc)

        meta = QLabel(str(template.get("created_at") or ""))
        meta.setObjectName("Caption")
        lay.addWidget(meta)
        return card

    def _preview(self, template: dict) -> None:
        path = self.store.preview_path(template)
        if path is None:
            QMessageBox.information(self, "预览", "这个模板没有预览图。")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _edit(self, template: dict) -> None:
        self.edit_requested.emit(template)
        self.accept()

    def _delete(self, template: dict, card: QWidget | None = None) -> None:
        answer = QMessageBox.question(
            self,
            "删除模板",
            f"确定删除「{template.get('name')}」吗？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        template_id = str(template.get("id") or "")
        self.store.delete(template_id)
        if template_id and template_id == self._current_id() and self.config is not None:
            self.config.set("app.grade_template_id", "")
            self.config.save()
        if card is not None and card.isVisible():
            card.setEnabled(False)
            dismiss_widget(card, on_finished=self.refresh)
        else:
            self.refresh()
