"""批改台：选择模板弹窗

列表区域可上下滑动，底部「导入模板」按钮固定，不随列表滚动。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .template_fields import mode_label
from .template_store import TemplateStore


class TemplatePickerPopup(QFrame):
    selected = Signal(dict)
    import_requested = Signal()

    def __init__(self, store: TemplateStore, parent=None, current_id: str = "") -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.store = store
        self.current_id = str(current_id or "")
        self.setObjectName("TemplatePopup")
        self.setFixedWidth(340)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        head = QHBoxLayout()
        title = QLabel("选择报告单模板")
        title.setObjectName("FieldLabel")
        head.addWidget(title)
        head.addStretch(1)
        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("Caption")
        head.addWidget(self.lbl_count)
        lay.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("PickerScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setFixedHeight(262)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.body = QWidget()
        self.list_layout = QVBoxLayout(self.body)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(4)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll)

        self.btn_import = QPushButton("导入模板")
        self.btn_import.setObjectName("Ghost")
        self.btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import.clicked.connect(self._do_import)
        lay.addWidget(self.btn_import)

    # ---------------------------------------------------------------- 列表
    def refresh(self) -> None:
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        templates = self.store.list()
        self.lbl_count.setText(f"{len(templates)} 个自定义" if templates else "")
        if not templates:
            empty = QLabel(
                "当前使用系统默认报告单模板。\n"
                "也可以先用下方的「导入模板」，或到「模板」页创建自定义模板。"
            )
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            self.list_layout.insertWidget(0, empty)
        else:
            for index, template in enumerate(templates):
                button = QPushButton(
                    f"{template.get('name') or '未命名模板'}　·　"
                    f"{mode_label(str(template.get('mode') or ''))}"
                    + ("　·　当前" if str(template.get("id") or "") == self.current_id else "")
                )
                button.setObjectName("TemplateRow")
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setToolTip(str(template.get("summary") or ""))
                button.clicked.connect(lambda _=False, item=template: self._pick(item))
                self.list_layout.insertWidget(index, button)

        # 系统默认模板固定在列表最前，随时可以切回内置版式
        default_button = QPushButton(
            "系统默认模板　·　内置版式" + ("　·　当前" if not self.current_id else "")
        )
        default_button.setObjectName("TemplateRow")
        default_button.setCursor(Qt.CursorShape.PointingHandCursor)
        default_button.setToolTip("使用内置报告单版式与通用评语要求，不依赖自定义模板")
        default_button.clicked.connect(
            lambda: self._pick({"id": "", "name": "系统默认模板"})
        )
        self.list_layout.insertWidget(0, default_button)

    def _pick(self, template: dict) -> None:
        self.selected.emit(template)
        self.close()

    def _do_import(self) -> None:
        self.import_requested.emit()
        self.close()

    def popup_at(self, global_pos) -> None:
        self.adjustSize()
        self.move(global_pos)
        self.show()
        self.raise_()
