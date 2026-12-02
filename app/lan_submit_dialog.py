"""局域网工作区提交页的桌面信息弹窗：地址、口令、二维码与停止入口。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .qr_util import make_qr_pixmap
from .transitions import AnimatedDialog


class LanSubmitDialog(AnimatedDialog):
    stop_requested = Signal()
    restart_requested = Signal()

    def __init__(self, info: dict, parent=None) -> None:
        super().__init__(parent)
        self.info = dict(info or {})
        self.setWindowTitle("局域网工作区 · 提交端（学生用）")
        self.resize(700, 700)
        self.setMinimumWidth(620)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self._body)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)

        title = QLabel("提交端（学生用）已开启")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        hint = QLabel(
            "学生在同一局域网内打开下面的地址（或扫码），先确认姓名/学号，再上传文件。\n"
            "文件只会写入当前工作区，不会自动开始批改；批改与成绩请用教师桌面端。"
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.lbl_qr = QLabel()
        self.lbl_qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_qr.setStyleSheet("background:#ffffff; border-radius:12px; padding:8px;")
        root.addWidget(self.lbl_qr, 0, Qt.AlignmentFlag.AlignHCenter)

        addr_box = QWidget()
        addr_lay = QVBoxLayout(addr_box)
        addr_lay.setContentsMargins(0, 0, 0, 0)
        addr_lay.setSpacing(4)

        self.lbl_addr = QLabel("")
        self.lbl_addr.setObjectName("BubbleText")
        self.lbl_addr.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.lbl_addr.setWordWrap(True)
        addr_lay.addWidget(self.lbl_addr)

        self.lbl_code = QLabel("")
        self.lbl_code.setObjectName("Muted")
        addr_lay.addWidget(self.lbl_code)

        self.lbl_batch = QLabel("")
        self.lbl_batch.setObjectName("Caption")
        self.lbl_batch.setWordWrap(True)
        addr_lay.addWidget(self.lbl_batch)

        target = str(self.info.get("workspace") or "")
        self.lbl_target = QLabel(f"写入目录：{target}")
        self.lbl_target.setObjectName("Caption")
        self.lbl_target.setWordWrap(True)
        self.lbl_target.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        addr_lay.addWidget(self.lbl_target)

        self.lbl_restart_hint = QLabel(
            "修改口令后如未立即生效，点下方「重启提交页」使新设置生效。"
        )
        self.lbl_restart_hint.setObjectName("Muted")
        self.lbl_restart_hint.setWordWrap(True)
        addr_lay.addWidget(self.lbl_restart_hint)
        root.addWidget(addr_box)

        root.addStretch(1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_copy = QPushButton("复制地址")
        self.btn_copy.setObjectName("Ghost")
        self.btn_copy.clicked.connect(self._copy)
        row.addWidget(self.btn_copy)

        self.btn_open = QPushButton("打开提交目录")
        self.btn_open.setObjectName("Ghost")
        self.btn_open.clicked.connect(self._open_dir)
        row.addWidget(self.btn_open)

        self.btn_admin = QPushButton("查看提交")
        self.btn_admin.setObjectName("Ghost")
        self.btn_admin.clicked.connect(self._open_admin)
        row.addWidget(self.btn_admin)

        self.btn_restart = QPushButton("重启提交页")
        self.btn_restart.setObjectName("Ghost")
        self.btn_restart.clicked.connect(self.restart_requested.emit)
        row.addWidget(self.btn_restart)

        self.btn_stop = QPushButton("停止服务")
        self.btn_stop.setObjectName("Ghost")
        self.btn_stop.clicked.connect(self._stop)
        row.addWidget(self.btn_stop)

        row.addStretch(1)
        self.btn_done = QPushButton("完成")
        self.btn_done.setObjectName("Primary")
        self.btn_done.clicked.connect(self.accept)
        row.addWidget(self.btn_done)
        root.addLayout(row)

        self._apply_info()

    def _apply_info(self) -> None:
        url = str(self.info.get("url") or "")
        self.lbl_addr.setText(f"学生提交地址：\n{url}" if url else "学生提交地址：未运行")
        code = str(self.info.get("token") or "")
        self.lbl_code.setText(
            f"访问口令：{code}" if code else "访问口令：未开启（同网设备可直接提交）"
        )
        target = str(self.info.get("workspace") or "")
        self.lbl_target.setText(f"写入目录：{target}")
        batch_port = self.info.get("batch_port")
        batch_url = str(self.info.get("batch_url") or "")
        if batch_url:
            self.lbl_batch.setText(
                f"批改端是另一个地址（当前 {batch_port}）：{batch_url} —— 不要让学生打开。"
            )
        else:
            self.lbl_batch.setText(
                f"批改端是另一个地址（当前端口 {batch_port or '未知'}）—— 不要让学生打开。"
            )
        pixmap = make_qr_pixmap(url)
        if pixmap is not None:
            self.lbl_qr.setPixmap(pixmap)
            self.lbl_qr.setMinimumHeight(0)
            self.lbl_qr.setMaximumHeight(16777215)
            self.lbl_qr.setObjectName("")
        else:
            self.lbl_qr.clear()
            self.lbl_qr.setText("二维码不可用\n请手动输入地址")
            self.lbl_qr.setObjectName("Caption")
            self.lbl_qr.setFixedHeight(120)

    def refresh_info(self, info: dict) -> None:
        self.info = dict(info or {})
        self._apply_info()

    def mark_stopped(self) -> None:
        self.lbl_qr.clear()
        self.lbl_qr.setText("服务已停止")
        self.lbl_qr.setObjectName("Caption")
        self.lbl_addr.setText("学生提交地址：服务已停止")
        self.lbl_code.setText("")

    def _copy(self) -> None:
        QApplication.clipboard().setText(str(self.info.get("url") or ""))
        self.btn_copy.setText("已复制")

    def _open_dir(self) -> None:
        path = str(self.info.get("workspace") or "")
        if path and Path(path).is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _open_admin(self) -> None:
        port = int(self.info.get("port") or 0)
        if port > 0:
            QDesktopServices.openUrl(
                QUrl(f"http://127.0.0.1:{port}/admin")
            )

    def _stop(self) -> None:
        self.mark_stopped()
        self.stop_requested.emit()
        self.accept()
